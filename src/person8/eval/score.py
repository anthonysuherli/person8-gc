"""Pure scoring core for the memory-eval ablation.

Aggregates judge records into per-arm / per-dimension tallies, accuracy (abstain
excluded), Wilson confidence intervals, and arm deltas. The EXTERNAL anchor
constants and the anchored comparison table are assembled here (spec §6). All
functions are pure and unit-tested.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Published benchmark baselines (spec §1) — external anchors, not measured by us.
ANCHORS: dict[str, float] = {
    "Gemini (no memory)": 55.2,
    "Published baseline — memory system A": 68.0,
    "Published baseline — memory system B": 8.3,
    "Published baseline — memory system C": 6.0,
    "Published baseline — memory system D": 5.1,
}


@dataclass(frozen=True)
class Tally:
    correct: int = 0
    incorrect: int = 0
    abstain: int = 0

    @property
    def scored(self) -> int:
        return self.correct + self.incorrect


def tally(records: list[dict], *, arm: str, dimension: str | None = None) -> Tally:
    c = i = a = 0
    for r in records:
        if r["arm"] != arm:
            continue
        if dimension is not None and r["dimension"] != dimension:
            continue
        label = r["label"]
        c += label == "correct"
        i += label == "incorrect"
        a += label == "abstain"
    return Tally(c, i, a)


def accuracy(t: Tally) -> float:
    return t.correct / t.scored if t.scored else 0.0


def wilson_ci(correct: int, scored: int, *, z: float = 1.96) -> tuple[float, float]:
    if scored == 0:
        return (0.0, 0.0)
    p = correct / scored
    denom = 1 + z * z / scored
    center = (p + z * z / (2 * scored)) / denom
    margin = z * math.sqrt(p * (1 - p) / scored + z * z / (4 * scored * scored)) / denom
    return (max(0.0, center - margin), min(1.0, center + margin))


def arm_overall(records: list[dict], arm: str) -> Tally:
    return tally(records, arm=arm)


def delta(a: Tally, b: Tally) -> float:
    return accuracy(a) - accuracy(b)


def anchor_table(records: list[dict], arm_keys: list[str],
                 arm_names: dict[str, str]) -> str:
    """Render a markdown table: measured arms (overall accuracy + Wilson CI +
    abstain count) followed by published external anchors. Pure."""
    rows = ["| System | Accuracy | 95% CI | n (scored) | abstain |",
            "|---|---|---|---|---|"]
    for key in arm_keys:
        t = arm_overall(records, key)
        lo, hi = wilson_ci(t.correct, t.scored)
        name = arm_names.get(key, key)
        rows.append(
            f"| person8 · arm {key} ({name}) | {accuracy(t) * 100:.1f}% | "
            f"[{lo * 100:.1f}, {hi * 100:.1f}] | {t.scored} | {t.abstain} |"
        )
    rows.append("| | | | | |")
    for name, pct in ANCHORS.items():
        rows.append(f"| _{name}_ (published) | {pct:.1f}% | — | — | — |")
    return "\n".join(rows)
