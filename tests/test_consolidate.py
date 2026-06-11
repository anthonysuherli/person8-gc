"""Pure-core tests for the consolidation layer.

Covers the IO-free decision logic: similarity/novelty, the importance/dedup gate,
the deterministic fallback proposer, merge plumbing, and the bi-temporal
invalidation planner. The LLM proposer (`propose_llm`) and the orchestrator's ES
writes are IO, left to integration.
"""
from __future__ import annotations

from person8.consolidate import (
    Proposal,
    Verdict,
    deterministic_op,
    gate_proposal,
    is_redundant,
    max_similarity,
    merge_text,
    novelty,
    plan_mutations,
    text_similarity,
)

NOW = "2026-06-07T12:00:00+00:00"
CAND = {"title": "T", "content": "new fact", "person": "Mara", "source_ids": ["em-6"]}


def test_text_similarity_bounds():
    assert text_similarity("same text", "same text") == 1.0
    assert text_similarity("alpha beta", "zzz qqq") < 0.3


def test_novelty_and_redundancy_gate():
    assert novelty(0.25) == 0.75
    assert is_redundant(0.9, tau=0.15) is True   # near-duplicate -> redundant
    assert is_redundant(0.5, tau=0.15) is False  # novel enough


def test_max_similarity_picks_closest():
    assert max_similarity("hello world", []) == 0.0
    assert max_similarity("hello world", ["totally different", "hello world"]) == 1.0


def test_deterministic_op_dedup_only():
    # No similar (sim 0) -> ADD; near-duplicate -> NOOP; never destructive.
    assert deterministic_op(0.0, tau=0.15) == "ADD"
    assert deterministic_op(0.95, tau=0.15) == "NOOP"


def test_merge_text_line_dedupes():
    assert merge_text("A\nB", "B\nC") == "A\nB\nC"


def test_plan_add_writes_new_with_timestamps():
    plan = plan_mutations("ADD", CAND, new_id="fnd-1", now_iso=NOW)
    assert plan.add_id == "fnd-1"
    assert plan.add["valid_at"] == NOW and plan.add["created_at"] == NOW
    assert plan.add["content"] == "new fact"
    assert plan.invalidate == []


def test_plan_noop_is_empty():
    plan = plan_mutations("NOOP", CAND, new_id="fnd-1", now_iso=NOW)
    assert plan.add is None and plan.invalidate == []


def test_plan_update_invalidates_non_lossy_and_merges():
    plan = plan_mutations("UPDATE", CAND, new_id="fnd-2", now_iso=NOW,
                          target_id="fnd-old", content="merged body", title="merged")
    # merged content/title flow into the new doc
    assert plan.add["content"] == "merged body" and plan.add["title"] == "merged"
    # exactly one invalidation, recency-wins + transactional + link, no deletion
    assert len(plan.invalidate) == 1
    inv = plan.invalidate[0]
    assert inv.finding_id == "fnd-old"
    assert inv.invalid_at == NOW == plan.add["valid_at"]  # invalid_at = new.valid_at
    assert inv.expired_at == NOW
    assert inv.invalidated_by == "fnd-2"


def test_plan_delete_supersedes_with_new_content():
    plan = plan_mutations("DELETE", CAND, new_id="fnd-3", now_iso=NOW,
                          target_id="fnd-old")
    assert plan.add["content"] == "new fact"        # the new fact replaces the old
    assert plan.invalidate[0].invalidated_by == "fnd-3"


# ── proposer-critic gate (w2) ────────────────────────────────────────────────

def test_gate_off_is_passthrough():
    p = Proposal(op="DELETE", target_id="fnd-old")
    out, note = gate_proposal(p, critic_enabled=False, critique=lambda: Verdict(False))
    assert out is p and note is None  # single-LLM fallback: proposer commits directly


def test_gate_non_destructive_skips_critic():
    called: list[int] = []

    def critique():
        called.append(1)
        return Verdict(False)

    p = Proposal(op="ADD")
    out, note = gate_proposal(p, critic_enabled=True, critique=critique)
    assert out is p and not called  # ADD/NOOP are non-destructive -> critic not invoked


def test_gate_approved_keeps_destructive():
    p = Proposal(op="DELETE", target_id="fnd-old")
    out, _ = gate_proposal(p, critic_enabled=True,
                           critique=lambda: Verdict(True, "real contradiction"))
    assert out.op == "DELETE" and out.target_id == "fnd-old"  # invalidation will commit


def test_gate_rejected_downgrades_to_add_non_lossy():
    p = Proposal(op="UPDATE", target_id="fnd-old", content="merged")
    out, note = gate_proposal(p, critic_enabled=True,
                              critique=lambda: Verdict(False, "paraphrase"))
    assert out.op == "ADD" and out.target_id is None  # no wrongful invalidation
    assert note and "rejected" in note


def test_gate_unavailable_downgrades_non_lossy():
    p = Proposal(op="DELETE", target_id="fnd-old")
    out, note = gate_proposal(p, critic_enabled=True, critique=lambda: None)
    assert out.op == "ADD" and note and "unavailable" in note
