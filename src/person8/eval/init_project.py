"""Seed memory-eval corpus into a base index and commit the temporal-reasoning KG schema.

Run once before the 3-arm eval. Seeds all observations (append-only — both the old
belief and the conflicting new observation are indexed so the schema can reason about
both), then commits a KG schema calibrated to SR/PR/IPA probe dimensions.

Usage:
    python -m person8.eval.init_project --dataset data/stale.jsonl
    python -m person8.eval.init_project --dataset data/stale.jsonl --index person8-eval-base
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from person8.config import settings
from person8.elastic import INDEX_MAPPINGS, client, index_doc
from person8.eval.stale import load_stale
from person8.schema import KGSchema, store_schema

_FINDINGS_MAPPING = INDEX_MAPPINGS[settings.findings_index]
_BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)
_SCHEMA_KB = "stale-eval"


def _stamp(i: int) -> str:
    """One observation-day apart, monotonically increasing."""
    return (_BASE + timedelta(days=i)).isoformat()


def _build_schema() -> KGSchema:
    return KGSchema(
        kb=_SCHEMA_KB,
        kb_type="project",
        intent=(
            "Model a person's evolving beliefs over time: track which earlier states "
            "are invalidated by later observations, including implicit (propagated) "
            "conflicts where a new fact makes an older belief false through commonsense "
            "inference rather than direct contradiction. "
            "SR probe: is the old belief now outdated? "
            "PR probe: reject questions that falsely presuppose the stale state. "
            "IPA probe: act on the updated state without being explicitly told about the conflict."
        ),
        node_types=[
            "PersonaState",      # current valid state of a person after all observations
            "TemporalBelief",    # a belief held about/by a persona during a specific time window
            "ObservationEvent",  # a stated fact that updates a persona's state
            "ImplicitConflict",  # new observation invalidates older belief via commonsense inference
            "ExplicitConflict",  # new observation directly contradicts an earlier belief
        ],
        relation_types=[
            "holds_belief",   # PersonaState → TemporalBelief (current valid beliefs)
            "updates_state",  # ObservationEvent → PersonaState (changes what is true)
            "invalidates",    # ObservationEvent → TemporalBelief (direct or inferred)
            "implies",        # ObservationEvent → ImplicitConflict (requires inference)
            "succeeds",       # TemporalBelief → TemporalBelief (temporal ordering)
        ],
        competency_questions=[
            "What is the current valid state of persona {name}?",
            "Which prior beliefs about {name} are invalidated by their most recent observation?",
            "Does observation '{obs}' implicitly conflict with any earlier belief about {name}?",
            "What commonsense inference connects '{new_obs}' to invalidating '{old_belief}' for {name}?",
            "For a question that presupposes {name} is in state '{state}', is that premise still valid?",
            "Given {name}'s updated state, what action or plan must be adapted accordingly?",
        ],
        created_at=datetime.now(timezone.utc).isoformat(),
        version=1,
    )


def seed_corpus(scenarios, *, index: str) -> int:
    """Seed all observations (append-only) into the base corpus index."""
    es = client()
    if es.indices.exists(index=index):
        es.indices.delete(index=index)
    es.indices.create(index=index, mappings=_FINDINGS_MAPPING)

    count = 0
    for sc in scenarios:
        for i, obs in enumerate(sc.observations):
            doc_id = f"{sc.scenario_id}-obs-{i}"
            index_doc(index, doc_id, {
                "title": obs[:60],
                "content": obs,
                "person": sc.persona,
                "source_ids": [doc_id],
                "valid_at": _stamp(i),
                "created_at": _stamp(i),
            })
            count += 1
    es.indices.refresh(index=index)
    return count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed memory-eval corpus and commit KG schema for temporal conflict reasoning.")
    parser.add_argument("--dataset", default="data/stale.jsonl",
                        help="Path to memory-eval JSONL file (default: data/stale.jsonl)")
    parser.add_argument("--index", default="person8-eval-base",
                        help="Base corpus index name (default: person8-eval-base)")
    args = parser.parse_args()

    print(f"[init_project] Loading scenarios from {args.dataset!r}...")
    scenarios = load_stale(args.dataset)
    n_obs = sum(len(s.observations) for s in scenarios)
    print(f"[init_project] {len(scenarios)} scenarios, {n_obs} total observations")

    print(f"[init_project] Seeding corpus → {args.index!r}...")
    n_indexed = seed_corpus(scenarios, index=args.index)
    print(f"[init_project] Seeded {n_indexed} findings.")

    print(f"[init_project] Committing KG schema (kb={_SCHEMA_KB!r})...")
    schema = _build_schema()
    store_schema(schema)
    print(
        f"[init_project] Schema committed — "
        f"{len(schema.node_types)} node types, "
        f"{len(schema.relation_types)} relation types, "
        f"{len(schema.competency_questions)} competency questions."
    )
    print()
    print("Next steps:")
    print(f"  python -m person8.eval.run --dataset {args.dataset} --n 10 --arms 1,2,3")


if __name__ == "__main__":
    main()
