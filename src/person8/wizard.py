"""Schema wizard: scan dirs -> propose schema -> Toulmin loop -> store.

Pure cores (ScanContext, scan_dirs, revision_prompt_targets) are IO-free and
unit-tested. LLM IO functions (propose_schema_llm, revise_schema_llm) and the
run_wizard orchestrator live below and degrade gracefully on any failure.

  scan_dirs -> propose_schema_llm -> [toulmin_argue_llm -> evaluate_argument_llm
                                      -> revise_schema_llm (weak grounds only)]
                                   -> HITL returns approved schema -> store_schema
"""
from __future__ import annotations

import json
import logging
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Literal

from person8.config import settings
from person8.llm import gemini
from person8.schema import KGSchema
from person8.toulmin import (
    EvaluatorVerdict,
    GroundScore,
    ToulminArg,
    evaluate_argument_llm,
    make_verdict,
    toulmin_argue_llm,
    GROUND_NAMES,
)

_log = logging.getLogger(__name__)


# ── pure cores ───────────────────────────────────────────────────────────────


@dataclass
class ScanContext:
    directories: list[str]
    file_summary: str
    git_repos: list[str]
    readme_excerpts: list[str]
    # recency/activity signals: the interview weights its assumptions by these
    recent_files: list[tuple[str, str]] = field(default_factory=list)  # (path, ISO date), newest first
    activity: dict[str, int] = field(default_factory=dict)  # files modified in last {"7d","30d","90d"}
    repo_activity: dict[str, str] = field(default_factory=dict)  # git repo -> ISO date of last activity

    def as_text(self) -> str:
        parts = [f"Directories: {', '.join(self.directories)}",
                 f"Files: {self.file_summary}"]
        if self.git_repos:
            parts.append(f"Git repos: {', '.join(self.git_repos)}")
        if self.repo_activity:
            acts = ", ".join(f"{repo} (last active {d})" for repo, d in self.repo_activity.items())
            parts.append(f"Repo activity: {acts}")
        if self.recent_files:
            recent = ", ".join(f"{p} ({d})" for p, d in self.recent_files)
            parts.append(f"Recently modified (newest first): {recent}")
        if self.activity:
            parts.append("Activity: " + ", ".join(
                f"{n} files touched in last {w}" for w, n in self.activity.items()))
        if self.readme_excerpts:
            parts.append("READMEs:\n" + "\n---\n".join(self.readme_excerpts))
        return "\n".join(parts)


_GIT_ACTIVITY_FILES = ("index", "HEAD", "FETCH_HEAD")


def _iso_date(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()


def scan_dirs(directories: list[str], *, max_depth: int = 3,
              recent_n: int = 15, now: datetime | None = None) -> ScanContext:
    """Pure FS reads: dir tree (depth-limited), file-type counts, git root
    detection, README excerpts, plus recency/activity signals (file mtimes,
    last-activity per git repo). No LLM involved. `now` is injectable for tests."""
    now = now or datetime.now(timezone.utc)
    ext_counts: Counter[str] = Counter()
    git_repos: list[str] = []
    readme_excerpts: list[str] = []
    mtimes: list[tuple[float, str]] = []  # (mtime, display path)
    windows = {"7d": 7.0, "30d": 30.0, "90d": 90.0}
    activity = {w: 0 for w in windows}
    repo_activity: dict[str, str] = {}
    for base in directories:
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            depth = root.replace(base, "").count(os.sep)
            if depth >= max_depth:
                dirs.clear()
                continue
            # hidden dirs slow the walk and add noise
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            if ".git" in os.listdir(root):
                git_repos.append(root)
                # .git/index & friends move on commit/fetch: a cheap last-activity stamp
                stamps = []
                for gf in _GIT_ACTIVITY_FILES:
                    try:
                        stamps.append(os.path.getmtime(os.path.join(root, ".git", gf)))
                    except OSError:
                        pass
                if stamps:
                    repo_activity[root] = _iso_date(max(stamps))
            for fname in files:
                _, ext = os.path.splitext(fname)
                ext_lower = ext.lower()
                ext_counts[ext_lower] += 1
                full = os.path.join(root, fname)
                try:
                    mtime = os.path.getmtime(full)
                except OSError:
                    mtime = None
                if mtime is not None:
                    mtimes.append((mtime, os.path.relpath(full, base)))
                    age_days = (now.timestamp() - mtime) / 86400.0
                    for w, limit in windows.items():
                        if age_days <= limit:
                            activity[w] += 1
                if fname.lower() in ("readme.md", "readme.txt", "readme"):
                    try:
                        with open(os.path.join(root, fname), encoding="utf-8", errors="ignore") as f:
                            readme_excerpts.append(f.read(500))
                    except OSError:
                        pass

    top = ext_counts.most_common(8)
    summary = ", ".join(f"{ext or 'no-ext'}:{n}" for ext, n in top) if top else "(empty)"
    mtimes.sort(key=lambda t: t[0], reverse=True)
    recent_files = [(path, _iso_date(ts)) for ts, path in mtimes[:recent_n]]
    return ScanContext(
        directories=list(directories),
        file_summary=summary,
        git_repos=git_repos,
        readme_excerpts=readme_excerpts,
        recent_files=recent_files,
        activity=activity,
        repo_activity=repo_activity,
    )


def revision_prompt_targets(weak_grounds: list[GroundScore]) -> str:
    """Build the targeted revision instruction from weak ground critiques.
    Only mentions the grounds that failed — stable grounds are not re-opened."""
    lines = ["Revise ONLY the schema elements that address these specific weaknesses:"]
    for gs in weak_grounds:
        lines.append(f"  [{gs.name}] {gs.critique}")
    lines.append("Do not change schema elements covered by grounds not listed above.")
    return "\n".join(lines)


# ── LLM IO ───────────────────────────────────────────────────────────────────


_PROPOSE_PROMPT = (
    "You are initialising a personal knowledge-base schema for a developer. "
    "KB type: {kb_type}. "
    "User memory: {user_memory}.\n"
    "Scan context:\n{scan_summary}\n\n"
    "Produce a schema that captures WHAT this KB is for, WHAT questions it should answer, "
    "WHAT entity types to track, and HOW those entities relate.\n"
    "Reply with JSON only:\n"
    '{{"intent":"...","competency_questions":["..."],'
    '"node_types":["..."],"relation_types":["..."]}}'
)


def propose_schema_llm(
    kb: str,
    kb_type: Literal["memory", "project"],
    scan_ctx: ScanContext,
    user_memory: dict,
    *,
    model: str | None = None,
) -> KGSchema | None:
    """LLM: propose a KGSchema grounded in the scan context. None on failure."""
    try:

        prompt = _PROPOSE_PROMPT.format(
            kb_type=kb_type,
            user_memory=json.dumps(user_memory)[:400],
            scan_summary=scan_ctx.as_text()[:1500],
        )
        resp = gemini().models.generate_content(
            model=model or settings.model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not resp.text:
            return None
        data = json.loads(resp.text)
        return KGSchema(
            kb=kb,
            kb_type=kb_type,
            intent=str(data.get("intent", "")),
            competency_questions=[str(q) for q in data.get("competency_questions", [])],
            node_types=[str(n) for n in data.get("node_types", [])],
            relation_types=[str(r) for r in data.get("relation_types", [])],
            created_at=datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        _log.exception("LLM call failed")
        return None


def revise_schema_llm(
    schema: KGSchema,
    weak_grounds: list[GroundScore],
    scan_ctx: ScanContext,
    *,
    model: str | None = None,
) -> KGSchema | None:
    """LLM: revise only the schema elements covered by the weak grounds. None on failure."""
    try:

        targets = revision_prompt_targets(weak_grounds)
        prompt = (
            f"Current schema: {json.dumps(schema.to_doc())}\n"
            f"Scan context: {scan_ctx.as_text()[:1000]}\n\n"
            f"{targets}\n\n"
            "Return the FULL revised schema as JSON (same structure as current):\n"
            '{{"intent":"...","competency_questions":["..."],'
            '"node_types":["..."],"relation_types":["..."]}}'
        )
        resp = gemini().models.generate_content(
            model=model or settings.model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not resp.text:
            return None
        data = json.loads(resp.text)
        import dataclasses
        return dataclasses.replace(
            schema,
            intent=str(data.get("intent", schema.intent)),
            competency_questions=[str(q) for q in data.get("competency_questions",
                                                            schema.competency_questions)],
            node_types=[str(n) for n in data.get("node_types", schema.node_types)],
            relation_types=[str(r) for r in data.get("relation_types", schema.relation_types)],
        )
    except Exception:
        _log.exception("LLM call failed")
        return None


# ── orchestrator ─────────────────────────────────────────────────────────────


def run_wizard(
    kb: str,
    kb_type: Literal["memory", "project"],
    directories: list[str],
    user_memory: dict,
    *,
    propose_fn: Callable[..., "KGSchema | None"] = propose_schema_llm,
    argue_fn: Callable[..., "ToulminArg | None"] = toulmin_argue_llm,
    evaluate_fn: Callable[..., "EvaluatorVerdict | None"] = evaluate_argument_llm,
    revise_fn: Callable[..., "KGSchema | None"] = revise_schema_llm,
) -> dict:
    """Scan -> propose -> Toulmin loop -> return schema + verdict for HITL.

    Returns:
        {
            "schema": KGSchema | None,
            "verdict": EvaluatorVerdict | None,
            "converged": bool,
            "iterations": int,
            "reason": str,   # "converged"|"max_iterations"|"propose_failed"|"no_toulmin"
        }
    """
    scan_ctx = scan_dirs(directories)
    threshold = settings.schema_toulmin_threshold
    max_iter = settings.schema_max_iterations

    schema = propose_fn(kb, kb_type, scan_ctx, user_memory)
    if schema is None:
        return {"schema": None, "verdict": None, "converged": False,
                "iterations": 0, "reason": "propose_failed"}

    verdict: EvaluatorVerdict | None = None
    for iteration in range(1, max_iter + 1):
        arg = argue_fn(schema.to_doc(), scan_ctx.as_text())
        if arg is None:
            # Toulmin loop unavailable: go straight to HITL with unscored schema
            return {"schema": schema, "verdict": None, "converged": False,
                    "iterations": iteration, "reason": "no_toulmin"}

        verdict = evaluate_fn(schema.to_doc(), arg, scan_ctx.as_text(),
                              threshold=threshold)
        if verdict is None:
            # Evaluator unavailable: treat as all-weak, fire revision
            verdict = make_verdict(
                [GroundScore(name=n, score=0.0, critique="evaluator unavailable",
                             is_weak=True) for n in GROUND_NAMES],
                threshold=threshold,
            )
        assert verdict is not None

        if verdict.passes:
            return {"schema": schema, "verdict": verdict, "converged": True,
                    "iterations": iteration, "reason": "converged"}

        revised = revise_fn(schema, verdict.weak_grounds, scan_ctx)
        if revised is not None:
            schema = revised

    return {"schema": schema, "verdict": verdict, "converged": False,
            "iterations": max_iter, "reason": "max_iterations"}
