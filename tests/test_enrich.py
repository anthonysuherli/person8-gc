from person8.enrich import LearnNode, LearningPlan, validate_plan


def _plan(ids, edges):
    return LearningPlan(nodes=[LearnNode(i, f"q{i}", "") for i in ids], edges=edges)


def test_valid_plan_returns_empty():
    assert validate_plan(_plan(["a", "b"], [("a", "b")])) == []


def test_empty_plan_is_valid():
    assert validate_plan(LearningPlan()) == []


def test_duplicate_node_id_flagged():
    p = LearningPlan(nodes=[LearnNode("a", "q", ""), LearnNode("a", "q2", "")], edges=[])
    assert "duplicate node id: a" in validate_plan(p)


def test_edge_unknown_id_flagged():
    assert "edge references unknown id: z" in validate_plan(_plan(["a"], [("a", "z")]))


def test_self_loop_flagged():
    assert "self-loop on node: a" in validate_plan(_plan(["a"], [("a", "a")]))


def test_duplicate_edge_flagged():
    assert "duplicate edge: a -> b" in validate_plan(_plan(["a", "b"], [("a", "b"), ("a", "b")]))


def test_multiple_problems_all_returned():
    p = LearningPlan(nodes=[LearnNode("a", "q", ""), LearnNode("a", "q2", "")],
                     edges=[("a", "z")])
    probs = validate_plan(p)
    assert "duplicate node id: a" in probs
    assert "edge references unknown id: z" in probs


import pytest

from person8.enrich import CycleError, topo_sort


def _ids(nodes):
    return [n.id for n in nodes]


def test_topo_empty_returns_empty():
    assert topo_sort([], []) == []


def test_topo_single_node():
    p = _plan(["a"], [])
    assert _ids(topo_sort(p.nodes, p.edges)) == ["a"]


def test_topo_linear_chain():
    p = _plan(["a", "b", "c"], [("a", "b"), ("b", "c")])
    assert _ids(topo_sort(p.nodes, p.edges)) == ["a", "b", "c"]


def test_topo_diamond_root_first_sink_last():
    p = _plan(["a", "b", "c", "d"], [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])
    out = _ids(topo_sort(p.nodes, p.edges))
    assert out[0] == "a" and out[-1] == "d" and out.index("b") < out.index("c")


def test_topo_disconnected_stable_original_order():
    p = _plan(["a", "b"], [])  # two roots, no edges
    assert _ids(topo_sort(p.nodes, p.edges)) == ["a", "b"]


def test_topo_cycle_raises():
    p = _plan(["a", "b"], [("a", "b"), ("b", "a")])
    with pytest.raises(CycleError) as ei:
        topo_sort(p.nodes, p.edges)
    assert ei.value.cyclic_ids == {"a", "b"}


def test_topo_three_node_cycle_raises():
    p = _plan(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])
    with pytest.raises(CycleError):
        topo_sort(p.nodes, p.edges)


def test_topo_edge_to_unknown_id_no_keyerror():
    p = _plan(["a", "b"], [("a", "z")])  # bypasses validation
    assert set(_ids(topo_sort(p.nodes, p.edges))) == {"a", "b"}


from person8.enrich import dag_depth


def test_dag_depth_empty_is_zero():
    assert dag_depth([], []) == 0


def test_dag_depth_single_is_one():
    p = _plan(["a"], [])
    assert dag_depth(p.nodes, p.edges) == 1


def test_dag_depth_linear_chain():
    p = _plan(["a", "b", "c"], [("a", "b"), ("b", "c")])
    assert dag_depth(p.nodes, p.edges) == 3


def test_dag_depth_flat_is_one():
    p = _plan(["a", "b", "c"], [])
    assert dag_depth(p.nodes, p.edges) == 1


def test_dag_depth_diamond_is_three():
    p = _plan(["a", "b", "c", "d"], [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])
    assert dag_depth(p.nodes, p.edges) == 3


def test_dag_depth_takes_longest_chain():
    p = _plan(["a", "b", "c", "d", "e"], [("a", "b"), ("c", "d"), ("d", "e")])
    assert dag_depth(p.nodes, p.edges) == 3


from person8.enrich import query_on_spine

_SYNOPSIS = [{"topic": "Project Atlas", "gloss": "x"},
             {"topic": "Mara Lindqvist", "gloss": "Product Lead"}]


def test_on_spine_token_match_true():
    assert query_on_spine("what is the latest from Mara", _SYNOPSIS) is True


def test_on_spine_project_token_true():
    assert query_on_spine("develop the atlas launch plan", _SYNOPSIS) is True


def test_on_spine_no_overlap_false():
    assert query_on_spine("what is the weather in Paris", _SYNOPSIS) is False


def test_on_spine_empty_synopsis_false():
    assert query_on_spine("anything", []) is False


def test_on_spine_case_insensitive():
    assert query_on_spine("LINDQVIST timeline", _SYNOPSIS) is True


def test_on_spine_short_tokens_ignored():
    assert query_on_spine("of an", [{"topic": "of an", "gloss": ""}]) is False


from person8.enrich import significance_gate


def test_gate_disabled_gap_on_spine_true():
    assert significance_gate("gap", True, None, enabled=False, threshold=0.5) is True


def test_gate_disabled_gap_off_spine_false():
    assert significance_gate("gap", False, None, enabled=False, threshold=0.5) is False


def test_gate_disabled_rich_false():
    assert significance_gate("rich", True, None, enabled=False, threshold=0.5) is False


def test_gate_disabled_sparse_on_spine_true():
    assert significance_gate("sparse", True, None, enabled=False, threshold=0.5) is True


def test_gate_judge_none_falls_back_to_deterministic():
    assert significance_gate("gap", True, None, enabled=True, threshold=0.5) is True


def test_gate_judge_below_threshold_false():
    assert significance_gate("gap", True, 0.2, enabled=True, threshold=0.5) is False


def test_gate_judge_above_threshold_true():
    assert significance_gate("gap", True, 0.8, enabled=True, threshold=0.5) is True


def test_gate_judge_cannot_widen_off_spine():
    assert significance_gate("gap", False, 0.99, enabled=True, threshold=0.5) is False


from person8.enrich import should_continue, stop_reason


def _sr(nodes_done, total, depth, cov, budget, max_nodes=6, max_depth=3):
    return stop_reason(nodes_done, total, depth, cov, budget,
                       max_nodes=max_nodes, max_depth=max_depth)


def test_continues_mid_plan():
    assert _sr(1, 4, 2, "sparse", 1) is None
    assert should_continue(1, 4, 2, "sparse", 1, max_nodes=6, max_depth=3) is True


def test_stops_when_plan_exhausted():
    assert _sr(4, 4, 2, "sparse", 2) == "completed"


def test_stops_on_budget_cap():
    assert _sr(2, 8, 1, "sparse", 6, max_nodes=6) == "max_nodes"


def test_rejects_plan_too_deep():
    assert _sr(0, 3, 5, "gap", 0, max_depth=3) == "max_depth"


def test_stops_early_on_rich():
    assert _sr(1, 4, 2, "rich", 1) == "coverage_rich"


def test_rich_never_vetoes_before_first_node():
    # the explicit enrich call IS the missing-knowledge signal; pre-existing
    # findings going "rich" must not stop the run at node 0 (live regression)
    assert _sr(0, 4, 2, "rich", 0) is None


def test_precedence_depth_before_rich():
    assert _sr(0, 3, 9, "rich", 0, max_depth=3) == "max_depth"


def test_precedence_rich_before_completed():
    assert _sr(4, 4, 2, "rich", 2) == "coverage_rich"


def test_should_continue_matches_stop_reason():
    covs = ("gap", "sparse", "rich")
    for nd in range(4):
        for tot in range(4):
            for dep in range(5):
                for cov in covs:
                    for bud in range(4):
                        sc = should_continue(nd, tot, dep, cov, bud, max_nodes=3, max_depth=3)
                        sr = stop_reason(nd, tot, dep, cov, bud, max_nodes=3, max_depth=3)
                        assert sc == (sr is None)


def test_grounded_research_extracts_text_and_sources(monkeypatch):

    class _Web:
        uri = "http://a.example"
        title = "A"

    class _Chunk:
        web = _Web()

    class _GM:
        grounding_chunks = [_Chunk()]
        web_search_queries = ["q1"]

    class _Cand:
        grounding_metadata = _GM()

    class _Resp:
        text = "the answer"
        candidates = [_Cand()]

    class _Client:
        class models:
            @staticmethod
            def generate_content(**kw):
                return _Resp()

    monkeypatch.setattr("person8.llm._client", _Client())
    from person8.enrich import grounded_research
    out = grounded_research("q")
    assert out["text"] == "the answer"
    assert out["sources"] == [{"uri": "http://a.example", "title": "A"}]
    assert out["queries"] == ["q1"]


def test_grounded_research_degrades_to_none(monkeypatch):

    monkeypatch.setattr("person8.llm._client", None)
    from person8.enrich import grounded_research
    assert grounded_research("q") is None


def _fake_genai(monkeypatch, json_text):

    class _Resp:
        text = json_text

    class _Client:
        class models:
            @staticmethod
            def generate_content(**kw):
                return _Resp()

    monkeypatch.setattr("person8.llm._client", _Client())


def test_plan_llm_parses_plan(monkeypatch):
    _fake_genai(monkeypatch, '{"nodes":[{"id":"a","question":"qa","rationale":"r"},'
                             '{"id":"b","question":"qb"}],"edges":[["a","b"]]}')
    from person8.enrich import plan_llm
    plan = plan_llm("goal", [], {})
    assert [n.id for n in plan.nodes] == ["a", "b"]
    assert plan.edges == [("a", "b")]


def test_plan_llm_none_on_empty_nodes(monkeypatch):
    _fake_genai(monkeypatch, '{"nodes":[],"edges":[]}')
    from person8.enrich import plan_llm
    assert plan_llm("goal", [], {}) is None


def test_plan_llm_none_on_failure(monkeypatch):
    monkeypatch.setattr("person8.llm._client", None)
    from person8.enrich import plan_llm
    assert plan_llm("goal", [], {}) is None


def test_judge_returns_score(monkeypatch):
    _fake_genai(monkeypatch, '{"score":0.7,"reason":"r"}')
    from person8.enrich import judge_significance_llm
    assert judge_significance_llm("goal") == 0.7


def test_judge_none_on_out_of_range(monkeypatch):
    _fake_genai(monkeypatch, '{"score":1.9}')
    from person8.enrich import judge_significance_llm
    assert judge_significance_llm("goal") is None


def test_judge_none_on_failure(monkeypatch):
    monkeypatch.setattr("person8.llm._client", None)
    from person8.enrich import judge_significance_llm
    assert judge_significance_llm("goal") is None


def test_render_enrichment_hint_contains_goal_and_coverage():
    from person8.enrich import render_enrichment_hint
    hint = render_enrichment_hint("Q3 launch", "gap")
    assert hint.startswith('<enrichment_hint coverage="gap">')
    assert "Q3 launch" in hint and "enrich(" in hint
    assert hint.rstrip().endswith("</enrichment_hint>")


def test_reground_findings_returns_coverage(monkeypatch):
    import person8.enrich as e
    monkeypatch.setattr(e, "build_preamble", lambda *a, **k: {"coverage": "rich"})
    assert e._reground_findings("goal") == "rich"


from dataclasses import replace

from person8.config import settings as _settings


def _on(**kw):
    kw.setdefault("enrich_max_nodes", 6)
    kw.setdefault("enrich_max_depth", 3)
    return replace(_settings, enrich_enabled=True, **kw)


def _ok_research(q):
    return {"text": f"learned:{q}", "sources": [{"uri": f"http://x/{q}", "title": q}]}


def _ok_consolidate(title, content, person, source_ids):
    assert person == ""  # enrichment findings are world-knowledge
    return {"op": "ADD", "finding_id": f"fnd-{title}", "invalidated": []}


def test_run_disabled_short_circuits():
    from person8.enrich import run_enrichment
    out = run_enrichment("g", cfg=replace(_settings, enrich_enabled=False),
                         plan_fn=lambda *a: _plan(["a"], []))
    assert out["enriched"] is False and out["reason"] == "disabled"


def test_run_learns_in_dependency_order():
    from person8.enrich import run_enrichment
    seen = []
    plan = _plan(["a", "b", "c"], [("a", "b"), ("b", "c")])
    out = run_enrichment(
        "g", cfg=_on(), synopsis_fn=lambda: [],
        plan_fn=lambda *a: plan,
        research_fn=lambda q: (seen.append(q), _ok_research(q))[1],
        consolidate_fn=_ok_consolidate,
        reground_fn=lambda g: "sparse",
    )
    assert seen == ["qa", "qb", "qc"]  # topo order (questions are q<id>)
    assert out["stop_reason"] == "completed" and len(out["learned"]) == 3


def test_run_stops_early_on_rich():
    from person8.enrich import run_enrichment
    calls = []
    cov = iter(["gap", "rich"])
    out = run_enrichment(
        "g", cfg=_on(), synopsis_fn=lambda: [],
        plan_fn=lambda *a: _plan(["a", "b", "c"], [("a", "b"), ("b", "c")]),
        research_fn=lambda q: (calls.append(q), _ok_research(q))[1],
        consolidate_fn=_ok_consolidate,
        reground_fn=lambda g: next(cov, "rich"),
    )
    assert calls == ["qa"] and out["stop_reason"] == "coverage_rich"


def test_run_abandons_invalid_plan():
    from person8.enrich import run_enrichment
    plan = LearningPlan(nodes=[LearnNode("a", "qa", ""), LearnNode("a", "qb", "")], edges=[])
    out = run_enrichment("g", cfg=_on(), synopsis_fn=lambda: [], plan_fn=lambda *a: plan,
                         reground_fn=lambda g: "gap")
    assert out["enriched"] is False and out["reason"] == "invalid_plan"


def test_run_abandons_cycle():
    from person8.enrich import run_enrichment
    out = run_enrichment("g", cfg=_on(), synopsis_fn=lambda: [],
                         plan_fn=lambda *a: _plan(["a", "b"], [("a", "b"), ("b", "a")]),
                         reground_fn=lambda g: "gap")
    assert out["reason"] == "cycle" and out["cyclic_ids"] == ["a", "b"]


def test_run_rejects_too_deep():
    from person8.enrich import run_enrichment
    calls = []
    out = run_enrichment(
        "g", cfg=_on(enrich_max_depth=2), synopsis_fn=lambda: [],
        plan_fn=lambda *a: _plan(["a", "b", "c"], [("a", "b"), ("b", "c")]),
        research_fn=lambda q: calls.append(q), reground_fn=lambda g: "gap")
    assert calls == [] and out["stop_reason"] == "max_depth" and out["enriched"] is False


def test_run_budget_caps_breadth():
    from person8.enrich import run_enrichment
    calls = []
    out = run_enrichment(
        "g", cfg=_on(enrich_max_nodes=2, enrich_max_depth=5), synopsis_fn=lambda: [],
        plan_fn=lambda *a: _plan(["a", "b", "c", "d"], []),
        research_fn=lambda q: (calls.append(q), _ok_research(q))[1],
        consolidate_fn=_ok_consolidate, reground_fn=lambda g: "gap")
    assert len(calls) == 2 and out["stop_reason"] == "max_nodes"


def test_run_research_failure_skips_node():
    from person8.enrich import run_enrichment
    out = run_enrichment(
        "g", cfg=_on(), synopsis_fn=lambda: [],
        plan_fn=lambda *a: _plan(["a", "b"], []),
        research_fn=lambda q: None if q == "qa" else _ok_research(q),
        consolidate_fn=_ok_consolidate, reground_fn=lambda g: "gap")
    assert out["learned"] == ["fnd-qb"]


def test_run_no_plan_when_plan_none():
    from person8.enrich import run_enrichment
    out = run_enrichment("g", cfg=_on(), synopsis_fn=lambda: [],
                         plan_fn=lambda *a: None, reground_fn=lambda g: "gap")
    assert out["enriched"] is False and out["reason"] == "no_plan"


def test_run_noop_finding_not_appended():
    from person8.enrich import run_enrichment
    out = run_enrichment(
        "g", cfg=_on(), synopsis_fn=lambda: [],
        plan_fn=lambda *a: _plan(["a"], []),
        research_fn=lambda q: _ok_research(q),
        consolidate_fn=lambda *a: {"op": "NOOP", "finding_id": None, "invalidated": []},
        reground_fn=lambda g: "gap")
    assert out["learned"] == [] and out["enriched"] is False


def test_enrich_tool_wraps_run_enrichment(monkeypatch):
    import person8.tools as t
    monkeypatch.setattr(t, "run_enrichment",
                        lambda goal: {"enriched": True, "reason": "ok", "learned": ["f1"]})
    out = t.enrich("figure out X")
    assert out["status"] == "success" and out["enriched"] is True and out["learned"] == ["f1"]
