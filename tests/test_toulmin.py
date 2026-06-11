"""Pure-core tests for the Toulmin gate: score aggregation, threshold logic,
weak-ground extraction, EvaluatorVerdict construction."""
from __future__ import annotations

import pytest

from person8.toulmin import (
    GroundScore,
    ToulminArg,
    make_verdict,
    GROUND_NAMES,
)


def _score(name: str, score: float, threshold: float = 0.7) -> GroundScore:
    return GroundScore(name=name, score=score, critique="c",
                       is_weak=score < threshold)


def test_ground_names_are_six():
    assert len(GROUND_NAMES) == 6


def test_make_verdict_passes_when_all_above_threshold():
    scores = [_score(n, 0.8) for n in GROUND_NAMES]
    v = make_verdict(scores, threshold=0.7)
    assert v.passes is True
    assert v.overall_confidence == pytest.approx(0.8)
    assert v.weak_grounds == []


def test_make_verdict_weak_ground_flagged_even_when_overall_passes():
    scores = [_score(GROUND_NAMES[0], 0.4)] + [_score(n, 0.9) for n in GROUND_NAMES[1:]]
    v = make_verdict(scores, threshold=0.7)
    # mean = (0.4 + 0.9*5)/6 = 0.817 -> passes; but the one weak ground is flagged
    assert v.weak_grounds[0].name == GROUND_NAMES[0]


def test_make_verdict_fails_when_overall_below_threshold():
    scores = [_score(n, 0.5) for n in GROUND_NAMES]
    v = make_verdict(scores, threshold=0.7)
    assert v.passes is False
    assert len(v.weak_grounds) == 6


def test_toulmin_arg_has_six_fields():
    arg = ToulminArg(
        claim="c", ground="g", warrant="w",
        backing="b", qualifier="q", rebuttal="r",
    )
    assert arg.claim == "c"
    assert arg.rebuttal == "r"
