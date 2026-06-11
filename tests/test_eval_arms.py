from person8.eval.arms import ARMS, ArmConfig, parse_arms


def test_three_arms_defined():
    assert set(ARMS) == {"1", "2", "3"}
    assert ARMS["1"] == ArmConfig("1", "append-only", consolidate_enabled=False, entity_scan=False)
    assert ARMS["2"] == ArmConfig("2", "as-coded", consolidate_enabled=True, entity_scan=False)
    assert ARMS["3"] == ArmConfig("3", "entity-aware", consolidate_enabled=True, entity_scan=True)


def test_parse_arms_preserves_order_and_dedupes():
    parsed = parse_arms("1,3,3")
    assert [a.key for a in parsed] == ["1", "3"]


def test_parse_arms_rejects_unknown():
    import pytest
    with pytest.raises(ValueError):
        parse_arms("1,9")
