"""Consolidation: turn append-only writes into a managed knowledge lifecycle.

Replaces record_finding's blind append with the field's four-lever pattern:
importance/dedup gate -> entity-res merge -> 4-op selection (ADD/UPDATE/DELETE/
NOOP) -> recency-wins bi-temporal invalidation (non-lossy). The decision logic
here is PURE and unit-tested; the LLM proposer and the Elastic writes are thin IO
that degrade to a safe deterministic policy (dedup-gated append, never
destructive) when no model is reachable. The proposer-critic gate (w2) wraps
`propose`.

  candidate ─▶ search similar ─▶ propose op ─▶ plan mutations ─▶ execute
                  (IO)            (LLM/fallback)   (pure)         (IO)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Callable, Literal

# The shared pre-created Gemini client (person8.llm) — constructed before any
# Elasticsearch client exists (see llm.py). None without creds: propose/critique
# degrade to the deterministic dedup path.
from person8.llm import gemini

from person8.config import settings
from person8.elastic import entity_scan_hits, hybrid_search, index_doc, invalidate_finding

Op = Literal["ADD", "UPDATE", "DELETE", "NOOP"]


# ── pure core (unit-tested) ──────────────────────────────────────────────────

def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def text_similarity(a: str, b: str) -> float:
    """Cheap lexical similarity in [0,1] (no embeddings needed for the fallback)."""
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def max_similarity(content: str, existing: list[str]) -> float:
    return max((text_similarity(content, e) for e in existing), default=0.0)


def novelty(max_sim: float) -> float:
    return 1.0 - max_sim


def is_redundant(max_sim: float, *, tau: float) -> bool:
    """Redundant (skip) when novelty falls below the importance threshold."""
    return novelty(max_sim) < tau


def deterministic_op(max_sim: float, *, tau: float) -> Op:
    """Safe fallback proposer (no LLM): dedup-gate only, never destructive.
    NOOP a near-duplicate; otherwise ADD. UPDATE/DELETE require the LLM proposer.
    """
    return "NOOP" if is_redundant(max_sim, tau=tau) else "ADD"


def merge_text(old: str, new: str) -> str:
    """Collapse near-duplicate content into one body (line-deduped append)."""
    seen: set[str] = set()
    out: list[str] = []
    for line in [*old.splitlines(), *new.splitlines()]:
        key = _norm(line)
        if key and key not in seen:
            seen.add(key)
            out.append(line.strip())
    return "\n".join(out)


def merge_candidates(hybrid: list[dict], entity: list[dict], *, cap: int = 10) -> list[dict]:
    """Union hybrid-similar and same-entity candidates, dedup by id (hybrid
    first), cap the total. Pure — gives the proposer implicit-conflict context
    that lexical similarity alone would miss (spec §3)."""
    seen: set[str] = set()
    out: list[dict] = []
    for h in [*hybrid, *entity]:
        if h["id"] in seen:
            continue
        seen.add(h["id"])
        out.append(h)
        if len(out) >= cap:
            break
    return out


@dataclass
class Invalidation:
    finding_id: str
    invalid_at: str
    expired_at: str
    invalidated_by: str


@dataclass
class Plan:
    add: dict | None = None
    add_id: str | None = None
    invalidate: list[Invalidation] = field(default_factory=list)


def plan_mutations(op: Op, candidate: dict, *, new_id: str, now_iso: str,
                   target_id: str | None = None, content: str | None = None,
                   title: str | None = None) -> Plan:
    """Pure: translate a chosen op into bi-temporal mutations.

    ADD    -> add the new finding.
    NOOP   -> nothing.
    UPDATE -> invalidate the target (non-lossy) + add the merged finding.
    DELETE -> invalidate the contradicted target + add the new finding.

    Invalidation sets invalid_at = the new finding's valid_at (= now, recency-wins),
    stamps the transactional expired_at, and links invalidated_by; the old doc is
    retained (we never delete), so "what did we believe at T?" stays answerable.
    """
    if op == "NOOP":
        return Plan()
    doc = dict(candidate)
    if content is not None:
        doc["content"] = content
    if title is not None:
        doc["title"] = title
    doc["valid_at"] = now_iso
    doc["created_at"] = now_iso
    plan = Plan(add=doc, add_id=new_id)
    if op in ("UPDATE", "DELETE") and target_id:
        plan.invalidate.append(Invalidation(
            finding_id=target_id,
            invalid_at=now_iso,   # = new.valid_at (recency-wins)
            expired_at=now_iso,   # transactional timeline
            invalidated_by=new_id,
        ))
    return plan


# ── IO orchestration (integration; LLM proposer degrades to fallback) ─────────

@dataclass
class Proposal:
    op: Op
    target_id: str | None = None
    title: str | None = None
    content: str | None = None


@dataclass
class Verdict:
    approved: bool
    reason: str = ""


DESTRUCTIVE = ("UPDATE", "DELETE")


def downgrade_to_safe(proposal: Proposal) -> Proposal:
    """Non-lossy fallback when a destructive op is rejected/unverifiable: keep both
    facts (ADD the new, leave the existing finding valid) — never wrongly invalidate."""
    return Proposal(op="ADD")


def gate_proposal(proposal: Proposal, *, critic_enabled: bool,
                  critique: Callable[[], "Verdict | None"]) -> tuple[Proposal, str | None]:
    """Proposer-critic gate. Only destructive ops (UPDATE/DELETE, which invalidate an
    existing finding) are gated; ADD/NOOP pass through untouched. Critic off ->
    single-LLM passthrough (the always-demoable fallback). Reject or critic
    unavailable -> non-lossy downgrade to ADD. Pure (critique is injected)."""
    if not critic_enabled or proposal.op not in DESTRUCTIVE:
        return proposal, None
    verdict = critique()
    if verdict is None:
        return downgrade_to_safe(proposal), "critic unavailable -> kept both (non-lossy)"
    if verdict.approved:
        return proposal, None
    return downgrade_to_safe(proposal), f"critic rejected: {verdict.reason}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def propose_llm(candidate: dict, similar: list[dict]) -> Proposal | None:
    """LLM proposer (Gemini): pick ADD/UPDATE/DELETE/NOOP over the similar
    findings and, for a merge, return the merged title/content. Returns None on
    ANY failure (no creds, parse error) so the caller falls back to the
    deterministic policy — the demo never breaks on consolidation."""
    if not similar:
        return Proposal(op="ADD")
    try:
        listing = "\n".join(
            f'{i}. id={s["id"]} title={s["source"].get("title", "")!r} '
            f'content={(s["source"].get("content") or "")[:200]!r}'
            for i, s in enumerate(similar)
        )
        prompt = (
            "You maintain a personal knowledge base. A NEW finding arrived. "
            "Choose ONE operation against the existing similar findings:\n"
            "- ADD: genuinely new info, keep it alongside.\n"
            "- UPDATE: same fact augmented — merge into one (return merged text).\n"
            "- DELETE: the NEW finding CONTRADICTS an existing one — supersede it.\n"
            "- NOOP: duplicate, nothing to do.\n\n"
            f"NEW: title={candidate.get('title', '')!r} "
            f"content={candidate.get('content', '')!r}\n"
            f"EXISTING:\n{listing}\n\n"
            'Reply with JSON only: {"op":"ADD|UPDATE|DELETE|NOOP",'
            '"target_id":<existing id or null>,'
            '"title":<merged title or null>,"content":<merged content or null>}'
        )
        resp = gemini().models.generate_content(
            model=settings.model, contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not resp.text:
            return None
        data = json.loads(resp.text)
        op = data.get("op")
        if op not in ("ADD", "UPDATE", "DELETE", "NOOP"):
            return None
        return Proposal(op=op, target_id=data.get("target_id"),
                        title=data.get("title"), content=data.get("content"))
    except Exception:
        return None


def critique_llm(candidate: dict, similar: list[dict], proposal: Proposal) -> "Verdict | None":
    """LLM critic: validate a destructive proposal (UPDATE/DELETE that would
    invalidate an existing finding) before commit — is the contradiction real (not a
    paraphrase)? does the merge keep every still-valid distinct fact? Returns a
    Verdict; None on any failure, which the gate treats as 'unverified' and
    downgrades non-lossily."""
    try:
        target = next((s for s in similar if s["id"] == proposal.target_id), None)
        prompt = (
            "You strictly review a knowledge-base UPDATE/DELETE that would INVALIDATE "
            "an existing finding. Approve ONLY if the new finding genuinely supersedes "
            "or contradicts the target (not a mere paraphrase) and no still-valid "
            "distinct fact would be lost.\n\n"
            f"PROPOSED OP: {proposal.op} on target_id={proposal.target_id}\n"
            f"NEW: title={candidate.get('title', '')!r} "
            f"content={candidate.get('content', '')!r}\n"
            f"TARGET: {target['source'] if target else None}\n\n"
            'Reply with JSON only: {"approved": true|false, "reason": "<short>"}'
        )
        resp = gemini().models.generate_content(
            model=settings.model, contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not resp.text:
            return None
        data = json.loads(resp.text)
        return Verdict(approved=bool(data.get("approved")), reason=str(data.get("reason", "")))
    except Exception:
        return None


def consolidate(title: str, content: str, person: str, source_ids: list[str], *,
                propose: Callable[[dict, list[dict]], "Proposal | None"] = propose_llm,
                critique: Callable[[dict, list[dict], Proposal], "Verdict | None"] = critique_llm,
                tau: float | None = None, now_iso: str | None = None,
                index: str | None = None, entity_scan: bool | None = None) -> dict:
    """Run a new finding through the consolidation lifecycle and apply the result.

    `index` overrides the findings index (used by the eval for per-arm isolation).
    `entity_scan` unions same-entity candidates into the proposer's view (arm-3
    lever); both default to settings. Returns {op, finding_id, invalidated}.
    """
    tau = settings.consolidation_tau if tau is None else tau
    index = index or settings.findings_index
    entity_scan = settings.consolidation_entity_scan if entity_scan is None else entity_scan
    now_iso = now_iso or _now()
    candidate = {"title": title, "content": content, "person": person,
                 "source_ids": source_ids}

    similar = hybrid_search(index, content, size=5,
                            semantic_field="content", valid_only=True)
    if entity_scan and person:
        similar = merge_candidates(
            similar, entity_scan_hits(index, person, size=20))
    proposal = propose(candidate, similar)
    if proposal is None:  # LLM unavailable -> safe deterministic dedup-gate
        max_sim = max_similarity(content, [s["source"].get("content", "") for s in similar])
        proposal = Proposal(op=deterministic_op(max_sim, tau=tau))

    # proposer-critic gate (w2): vet destructive ops before commit; off -> passthrough
    proposal, _note = gate_proposal(
        proposal,
        critic_enabled=settings.consolidation_critic,
        critique=lambda p=proposal: critique(candidate, similar, p),
    )

    new_id = f"fnd-{datetime.fromisoformat(now_iso).strftime('%Y%m%d%H%M%S%f')}"
    plan = plan_mutations(proposal.op, candidate, new_id=new_id, now_iso=now_iso,
                          target_id=proposal.target_id,
                          content=proposal.content, title=proposal.title)

    for inv in plan.invalidate:
        invalidate_finding(inv.finding_id, invalid_at=inv.invalid_at,
                           expired_at=inv.expired_at, invalidated_by=inv.invalidated_by,
                           index=index)
    if plan.add is not None and plan.add_id is not None:
        index_doc(index, plan.add_id, plan.add)

    return {"op": proposal.op, "finding_id": plan.add_id,
            "invalidated": [i.finding_id for i in plan.invalidate]}
