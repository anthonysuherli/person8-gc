"""Memory-eval benchmark adapter: load scenarios + stratified sampling.

Pure except `load_stale` (one file read). `_to_scenario` is the ONLY place tied
to the dataset's field names — adjust it when the dataset schema changes
(spec §8 R1). Scenario shape: a persona's temporally-ordered observations whose
last one (implicitly) invalidates an earlier belief, plus 3 probes (SR/PR/IPA).
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Probe:
    dimension: str   # "SR" | "PR" | "IPA"
    question: str


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    persona: str
    conflict_type: str          # "I" (co-referential) | "II" (propagated)
    observations: tuple[str, ...]  # temporal order: m_o ... m_n
    current_state: str          # post-conflict correct state (for the judge)
    probes: tuple[Probe, ...]


def _to_scenario(raw: dict) -> Scenario:
    return Scenario(
        scenario_id=str(raw["id"]),
        persona=str(raw["persona"]),
        conflict_type=str(raw.get("conflict_type", "I")),
        observations=tuple(raw["observations"]),
        current_state=str(raw.get("current_state", "")),
        probes=tuple(Probe(str(p["dimension"]), str(p["question"]))
                     for p in raw["probes"]),
    )


def load_stale(path: str) -> list[Scenario]:
    """Read a JSONL memory-eval file (one scenario record per line)."""
    out: list[Scenario] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(_to_scenario(json.loads(line)))
    return out


def stratified_sample(scenarios: list[Scenario], *, n: int, seed: int = 7) -> list[Scenario]:
    """Deterministic stratified subsample across conflict_type. Proportional
    allocation per bucket; a seeded shuffle picks within each bucket. n>=len
    returns all (shuffled deterministically). Pure (seed injected)."""
    if n >= len(scenarios):
        out = list(scenarios)
        random.Random(seed).shuffle(out)
        return out
    buckets: dict[str, list[Scenario]] = {}
    for s in scenarios:
        buckets.setdefault(s.conflict_type, []).append(s)
    rng = random.Random(seed)
    picked: list[Scenario] = []
    for ctype in sorted(buckets):
        group = sorted(buckets[ctype], key=lambda s: s.scenario_id)
        rng.shuffle(group)
        take = round(n * len(buckets[ctype]) / len(scenarios))
        picked.extend(group[:take])
    # correct rounding drift to land exactly on n
    if len(picked) > n:
        picked = picked[:n]
    elif len(picked) < n:
        remaining = [s for s in scenarios if s not in picked]
        remaining.sort(key=lambda s: s.scenario_id)
        rng.shuffle(remaining)
        picked.extend(remaining[: n - len(picked)])
    return picked
