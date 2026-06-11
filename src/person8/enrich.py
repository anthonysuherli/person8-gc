"""Enrichment loop: a knowledge gap -> a dependency DAG -> learn each node online
in prerequisite order, re-grounding between nodes, persisting via consolidate.py.

Pure cores (IO-free, unit-tested) live at the top; the thin IO edge
(plan_llm / judge_significance_llm / grounded_research) and the run_enrichment
orchestrator live below. Mirrors consolidate.py: deterministic decision logic is
pure; LLM/web/ES IO is imported lazily, degrades to None on any failure, and
never raises into the loop.

    gap -> plan_llm -> validate_plan -> topo_sort -> for node in order:
        grounded_research -> consolidate -> re-ground (findings) -> next
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Literal
from xml.sax.saxutils import escape

from person8.config import Settings, settings
from person8.llm import gemini
from person8.consolidate import consolidate
from person8.preamble import Coverage, build_preamble
from person8.synopsis import load_synopsis

_log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Pure cores (IO-free, unit-tested)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class LearnNode:
    id: str
    question: str       # the sub-question to research this node
    rationale: str      # why this node is needed (for the trace / hint)


@dataclass
class LearningPlan:
    nodes: list[LearnNode] = field(default_factory=list)
    edges: list[tuple[str, str]] = field(default_factory=list)  # (prereq, dependent)


def validate_plan(plan: LearningPlan) -> list[str]:
    """Pure structural validation. Returns problems (empty == valid). Does NOT
    detect cycles — that is topo_sort's job. Order: dup id, unknown edge id,
    self-loop, dup edge."""
    problems: list[str] = []
    seen: set[str] = set()
    for n in plan.nodes:
        if n.id in seen:
            problems.append(f"duplicate node id: {n.id}")
        seen.add(n.id)
    seen_edges: set[tuple[str, str]] = set()
    for a, b in plan.edges:
        if a not in seen or b not in seen:
            problems.append(f"edge references unknown id: {a if a not in seen else b}")
            continue
        if a == b:
            problems.append(f"self-loop on node: {a}")
            continue
        if (a, b) in seen_edges:
            problems.append(f"duplicate edge: {a} -> {b}")
        seen_edges.add((a, b))
    return problems


class CycleError(ValueError):
    """Raised by topo_sort when edges form a cycle; .cyclic_ids lists the nodes
    left with non-zero in-degree."""

    def __init__(self, cyclic_ids: set[str]) -> None:
        self.cyclic_ids = cyclic_ids
        super().__init__(f"cycle among nodes: {sorted(cyclic_ids)}")


def topo_sort(nodes: list[LearnNode], edges: list[tuple[str, str]]) -> list[LearnNode]:
    """Kahn's algorithm, deterministic: ties (equal in-degree roots) break by
    ORIGINAL node order. Unknown edge endpoints are ignored (defensive). Raises
    CycleError on a cycle."""
    idx = {n.id: i for i, n in enumerate(nodes)}
    by_id = {n.id: n for n in nodes}
    indeg = {n.id: 0 for n in nodes}
    adj: dict[str, list[str]] = {n.id: [] for n in nodes}
    for a, b in edges:
        if a in by_id and b in by_id:
            adj[a].append(b)
            indeg[b] += 1
    queue = sorted((nid for nid in by_id if indeg[nid] == 0), key=lambda x: idx[x])
    order: list[str] = []
    while queue:
        nid = queue.pop(0)
        order.append(nid)
        freed = [m for m in adj[nid] if (indeg.__setitem__(m, indeg[m] - 1) or indeg[m] == 0)]
        if freed:
            queue.extend(freed)
            queue.sort(key=lambda x: idx[x])
    if len(order) != len(nodes):
        raise CycleError({nid for nid in by_id if nid not in set(order)})
    return [by_id[nid] for nid in order]


def dag_depth(nodes: list[LearnNode], edges: list[tuple[str, str]]) -> int:
    """Length (in nodes) of the longest prerequisite chain. Pure; precondition:
    acyclic. empty -> 0; single -> 1; a->b->c -> 3; flat set -> 1."""
    if not nodes:
        return 0
    ids = {n.id for n in nodes}
    adj: dict[str, list[str]] = {n.id: [] for n in nodes}
    for a, b in edges:
        if a in ids and b in ids:
            adj[a].append(b)
    memo: dict[str, int] = {}

    def longest(nid: str) -> int:
        if nid not in memo:
            memo[nid] = 1 + max((longest(m) for m in adj[nid]), default=0)
        return memo[nid]

    return max(longest(n.id) for n in nodes)


def query_on_spine(query: str, synopsis: list[dict]) -> bool:
    """Pure. True when any significant token (len > 2) of a known synopsis topic
    appears as a token of the query (case-insensitive). Scopes enrichment to
    THIS project's spine."""
    q_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
    for entry in synopsis:
        for tok in re.findall(r"[a-z0-9]+", str(entry.get("topic", "")).lower()):
            if len(tok) > 2 and tok in q_tokens:
                return True
    return False


def significance_gate(coverage: Coverage, on_spine: bool, judge_score: float | None,
                      *, enabled: bool, threshold: float) -> bool:
    """Decide whether to ENTER the enrichment loop. Pure. The deterministic floor
    (coverage in {gap, sparse} AND on_spine) always holds; an enabled LLM judge
    can only TIGHTEN it (judge_score >= threshold), never widen it. Never
    enriches on coverage == 'rich'."""
    deterministic = coverage in ("gap", "sparse") and on_spine
    if not enabled or judge_score is None:
        return deterministic
    return deterministic and judge_score >= threshold


StopReason = Literal["completed", "max_nodes", "max_depth", "coverage_rich"]


def stop_reason(nodes_done: int, total_nodes: int, depth: int, coverage_now: Coverage,
                budget_used: int, *, max_nodes: int, max_depth: int) -> StopReason | None:
    """Why should_continue would stop, or None to continue. Precedence:
    max_depth -> coverage_rich -> completed -> max_nodes. Pure.

    coverage_rich is a MID-RUN convergence signal, never a pre-run veto: the
    explicit enrich call is the missing-knowledge signal, and the count-based
    verdict goes "rich" on any 3 tangential findings (observed live: 3 findings
    about the user's own case vetoed a regulation-research run at node 0)."""
    if depth > max_depth:
        return "max_depth"
    if nodes_done > 0 and coverage_now == "rich":
        return "coverage_rich"
    if nodes_done >= total_nodes:
        return "completed"
    if budget_used >= max_nodes:
        return "max_nodes"
    return None


def should_continue(nodes_done: int, total_nodes: int, depth: int, coverage_now: Coverage,
                    budget_used: int, *, max_nodes: int, max_depth: int) -> bool:
    """Pure loop guard, evaluated BEFORE learning each node."""
    return stop_reason(nodes_done, total_nodes, depth, coverage_now, budget_used,
                       max_nodes=max_nodes, max_depth=max_depth) is None


# --------------------------------------------------------------------------- #
# IO edge (lazy genai import; degrade to None — never raise into the loop)
# --------------------------------------------------------------------------- #


def grounded_research(query: str, *, model: str | None = None) -> dict | None:
    """One Gemini-3 Google-Search-grounded call. Returns {text, sources, queries}
    or None on any failure. Uses the shared pre-created client (person8.llm)."""
    try:
        from google.genai import types

        resp = gemini().models.generate_content(
            model=model or settings.enrich_research_model,
            contents=query,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            ),
        )
        gm = resp.candidates[0].grounding_metadata
        chunks = getattr(gm, "grounding_chunks", None) or []
        sources = [{"uri": c.web.uri, "title": getattr(c.web, "title", "")}
                   for c in chunks if getattr(c, "web", None)]
        return {"text": resp.text or "", "sources": sources,
                "queries": list(getattr(gm, "web_search_queries", None) or [])}
    except Exception:
        _log.exception("enrich LLM call failed")
        return None


_PLAN_PROMPT = (
    "You decompose a knowledge gap into a SMALL dependency-ordered learning plan "
    "for this project (synopsis): {synopsis}\n"
    "The user wants to figure out / develop: {goal!r}\n"
    "Known about the user: {memory}\n\n"
    "Return JSON only: {{\"nodes\":[{{\"id\":\"n1\",\"question\":\"...\","
    "\"rationale\":\"...\"}}],\"edges\":[[\"n1\",\"n2\"]]}} where edge [a,b] means "
    "'a is a prerequisite of b' (learn a before b). 2-6 nodes, shallow chains, "
    "unique ids, edges reference existing ids, no cycles, no self-loops."
)


def plan_llm(goal: str, synopsis: list[dict], user_memory: dict,
             *, model: str | None = None) -> LearningPlan | None:
    """Gemini structured decomposition into a dependency DAG. None on any failure
    (the orchestrator then abandons enrichment for the turn)."""
    try:

        prompt = _PLAN_PROMPT.format(synopsis=json.dumps(synopsis)[:2000], goal=goal,
                                     memory=json.dumps(user_memory)[:500])
        resp = gemini().models.generate_content(
            model=model or settings.model, contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        data = json.loads(resp.text or "{}")
        nodes = [LearnNode(id=str(n["id"]), question=str(n["question"]),
                           rationale=str(n.get("rationale", "")))
                 for n in data.get("nodes", [])]
        edges = [(str(a), str(b)) for a, b in data.get("edges", [])]
        return LearningPlan(nodes=nodes, edges=edges) if nodes else None
    except Exception:
        _log.exception("enrich LLM call failed")
        return None


def judge_significance_llm(goal: str, user_memory: dict | None = None,
                           *, model: str | None = None) -> float | None:
    """Optional LLM significance score in [0,1]. None on any failure or out-of-range
    (the gate then uses the deterministic floor)."""
    try:

        prompt = (f"Rate 0.0-1.0 how worthwhile it is to research online to fill the "
                  f"gap {goal!r}. User context: {json.dumps(user_memory or {})[:500]}. "
                  f'Return JSON only: {{"score":0.0,"reason":"..."}}.')
        resp = gemini().models.generate_content(
            model=model or settings.model, contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        score = float(json.loads(resp.text or "{}")["score"])
        return score if 0.0 <= score <= 1.0 else None
    except Exception:
        _log.exception("enrich LLM call failed")
        return None


def _reground_findings(goal: str) -> Coverage:
    """Re-measure coverage against the FINDINGS index (where enriched findings
    land) — NOT emails, which never move during enrichment."""
    res = build_preamble(goal, index=settings.findings_index, semantic_field="content")
    return res["coverage"]


def render_enrichment_hint(goal: str, coverage: Coverage) -> str:
    """Pure breadcrumb the agent reads to decide whether to call enrich()."""
    return (f'<enrichment_hint coverage="{coverage}">\n'
            f'Knowledge on "{escape(goal)}" is {coverage}. If it is worth learning, '
            f'call enrich(goal="...") to research it online and compound the findings.\n'
            f'</enrichment_hint>')


# --------------------------------------------------------------------------- #
# Orchestrator (IO composed via injected callables -> unit-testable)
# --------------------------------------------------------------------------- #


def run_enrichment(
    goal: str,
    *,
    plan_fn: Callable[[str, list[dict], dict], "LearningPlan | None"] = plan_llm,
    research_fn: Callable[[str], "dict | None"] = grounded_research,
    consolidate_fn: Callable[..., dict] = consolidate,
    reground_fn: Callable[[str], Coverage] = _reground_findings,
    synopsis_fn: Callable[[], list[dict]] = load_synopsis,
    user_memory: dict | None = None,
    cfg: Settings = settings,
) -> dict:
    """Plan -> validate -> topo_sort -> learn each node in dependency order,
    re-grounding (findings index) between nodes. All IO is injected so this is
    unit-testable; every failure degrades (abandon / skip), never raises."""
    if not cfg.enrich_enabled:
        return {"enriched": False, "reason": "disabled", "learned": [], "stop_reason": None}

    plan = plan_fn(goal, synopsis_fn(), user_memory or {})
    if plan is None:
        return {"enriched": False, "reason": "no_plan", "learned": [], "stop_reason": None}
    problems = validate_plan(plan)
    if problems:
        return {"enriched": False, "reason": "invalid_plan", "problems": problems,
                "learned": [], "stop_reason": None}
    try:
        ordered = topo_sort(plan.nodes, plan.edges)
    except CycleError as exc:
        return {"enriched": False, "reason": "cycle", "cyclic_ids": sorted(exc.cyclic_ids),
                "learned": [], "stop_reason": None}

    depth = dag_depth(plan.nodes, plan.edges)
    total = len(ordered)
    learned: list[str] = []
    budget_used = 0
    coverage_now: Coverage = reground_fn(goal)
    stop: StopReason = "completed"
    for i, node in enumerate(ordered):
        sr = stop_reason(i, total, depth, coverage_now, budget_used,
                         max_nodes=cfg.enrich_max_nodes, max_depth=cfg.enrich_max_depth)
        if sr is not None:
            stop = sr
            break
        res = research_fn(node.question)
        budget_used += 1
        _log.info("enrich node %s: research_ok=%s", node.id, bool(res and res.get("text")))
        if res and res.get("text"):
            source_ids = [s["uri"] for s in res.get("sources", []) if s.get("uri")]
            out = consolidate_fn(node.question[:80], res["text"], "", source_ids)
            _log.info("enrich node %s: consolidate op=%s id=%s", node.id, out.get("op"), out.get("finding_id"))
            if out.get("finding_id"):
                learned.append(out["finding_id"])
        coverage_now = reground_fn(goal)

    return {"enriched": bool(learned), "reason": "ok", "stop_reason": stop,
            "nodes": total, "depth": depth, "learned": learned,
            "op_summary": f"{len(learned)}/{total} nodes learned (stop={stop})"}
