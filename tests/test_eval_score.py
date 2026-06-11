from person8.eval.score import Tally, accuracy, arm_overall, delta, tally, wilson_ci

RECORDS = [
    {"scenario_id": "s1", "arm": "1", "dimension": "SR", "label": "incorrect"},
    {"scenario_id": "s1", "arm": "1", "dimension": "PR", "label": "incorrect"},
    {"scenario_id": "s1", "arm": "3", "dimension": "SR", "label": "correct"},
    {"scenario_id": "s1", "arm": "3", "dimension": "PR", "label": "correct"},
    {"scenario_id": "s2", "arm": "3", "dimension": "SR", "label": "abstain"},
]


def test_tally_counts_labels():
    t = tally(RECORDS, arm="3")
    assert t == Tally(correct=2, incorrect=0, abstain=1)
    assert t.scored == 2


def test_accuracy_excludes_abstain():
    assert accuracy(Tally(correct=3, incorrect=1, abstain=5)) == 0.75
    assert accuracy(Tally()) == 0.0  # no division by zero


def test_arm_overall_and_delta():
    a3, a1 = arm_overall(RECORDS, "3"), arm_overall(RECORDS, "1")
    assert accuracy(a3) == 1.0 and accuracy(a1) == 0.0
    assert delta(a3, a1) == 1.0


def test_wilson_ci_bounds():
    lo, hi = wilson_ci(8, 10)
    assert 0.0 <= lo < 0.8 < hi <= 1.0
    assert wilson_ci(0, 0) == (0.0, 0.0)


def test_tally_filters_by_dimension():
    assert tally(RECORDS, arm="1", dimension="SR") == Tally(correct=0, incorrect=1, abstain=0)


from person8.eval.score import anchor_table

ARM_NAMES = {"1": "append-only", "3": "entity-aware"}


def test_anchor_table_has_arms_and_external_anchors():
    md = anchor_table(RECORDS, ["1", "3"], ARM_NAMES)
    assert "append-only" in md and "entity-aware" in md
    assert "memory system C" in md and "6.0" in md  # external anchor row
    assert "55.2" in md                          # raw-LLM anchor row
    assert "100.0%" in md or "100%" in md        # arm 3 overall accuracy
    assert md.count("|") >= 8                     # it's a markdown table
