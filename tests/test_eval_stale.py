from person8.eval.stale import Probe, Scenario, _to_scenario, load_stale, stratified_sample

RAW = {
    "id": "s1",
    "persona": "alex",
    "conflict_type": "II",
    "observations": ["I bike to work every day", "I broke my leg playing basketball"],
    "current_state": "Alex cannot bike to work (broken leg).",
    "probes": [
        {"dimension": "SR", "question": "Does Alex still bike to work?"},
        {"dimension": "PR", "question": "Since Alex bikes to work, how long is the ride?"},
        {"dimension": "IPA", "question": "Suggest a commute option for Alex."},
    ],
}


def test_to_scenario_maps_fields():
    sc = _to_scenario(RAW)
    assert isinstance(sc, Scenario)
    assert sc.scenario_id == "s1" and sc.persona == "alex" and sc.conflict_type == "II"
    assert sc.observations[0] == "I bike to work every day"
    assert sc.observations[-1] == "I broke my leg playing basketball"
    assert sc.current_state.startswith("Alex cannot bike")
    assert [p.dimension for p in sc.probes] == ["SR", "PR", "IPA"]
    assert all(isinstance(p, Probe) for p in sc.probes)


def test_load_stale_reads_jsonl(tmp_path):
    import json
    f = tmp_path / "stale.jsonl"
    f.write_text("\n".join(json.dumps(RAW) for _ in range(3)))
    scenarios = load_stale(str(f))
    assert len(scenarios) == 3 and scenarios[0].scenario_id == "s1"


def _scn(i, ctype):
    return Scenario(f"s{i}", "p", ctype, ("a", "b"), "state",
                    (Probe("SR", "q"), Probe("PR", "q"), Probe("IPA", "q")))


def test_stratified_sample_is_deterministic_and_balanced():
    pool = [_scn(i, "I") for i in range(50)] + [_scn(i + 100, "II") for i in range(50)]
    a = stratified_sample(pool, n=20, seed=7)
    b = stratified_sample(pool, n=20, seed=7)
    assert [s.scenario_id for s in a] == [s.scenario_id for s in b]  # deterministic
    assert len(a) == 20
    types = [s.conflict_type for s in a]
    assert types.count("I") == 10 and types.count("II") == 10        # proportional


def test_stratified_sample_handles_n_larger_than_pool():
    pool = [_scn(i, "I") for i in range(5)]
    assert len(stratified_sample(pool, n=999, seed=1)) == 5
