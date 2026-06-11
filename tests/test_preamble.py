from person8.config import Settings
from person8.preamble import band_and_assess, render_preamble


def _cfg(**kw):
    base = dict(model="m", elastic_mcp_url="", elastic_api_key="",
                elasticsearch_url="", elasticsearch_api_key="",
                emails_index="e", profiles_index="p", synopsis_index="s",
                findings_index="f",
                band1_size=2, band2_size=2, top_k=6, rich_hit_count=2,
                consolidation_tau=0.15, decay_halflife=0, decay_shape=0.5,
                consolidation_critic=False, session_service_uri="",
                enrich_enabled=False, enrich_significance=False,
                enrich_significance_threshold=0.5, enrich_max_nodes=6,
                enrich_max_depth=3, enrich_research_model="gemini-3-flash-preview",
                eval_n=80, eval_seed=7, eval_arms="1,2,3",
                eval_judge_model="m", eval_dataset_path="",
                consolidation_entity_scan=False,
                schema_index="person8-schemas", schema_toulmin_threshold=0.7,
                schema_max_iterations=3,
                documents_index="d", ingest_max_files=200, ingest_max_bytes=50000,
                graph_registry="https://storage.googleapis.com/person8-graphs",
                bridge_max_findings=10,
                study_enabled=False, study_max_phases=4, study_max_nodes=12)
    base.update(kw)
    return Settings(**base)


def _hit(i, score):
    return {"id": f"em-{i}", "score": score, "index": "person8-emails",
            "source": {"subject": f"S{i}", "body": f"body {i}"}}


def test_band_assigns_by_rank():
    hits = [_hit(i, 1.0 - i * 0.1) for i in range(5)]
    bands, coverage = band_and_assess(hits, _cfg())
    assert [h["id"] for h in bands[1]] == ["em-0", "em-1"]
    assert [h["id"] for h in bands[2]] == ["em-2", "em-3"]
    assert [h["id"] for h in bands[3]] == ["em-4"]
    assert coverage == "rich"


def test_coverage_gap_when_empty():
    bands, coverage = band_and_assess([], _cfg())
    assert coverage == "gap" and bands == {1: [], 2: [], 3: []}


def test_coverage_sparse_below_rich_count():
    bands, coverage = band_and_assess([_hit(0, 0.5)], _cfg(rich_hit_count=3))
    assert coverage == "sparse"


def test_render_includes_synopsis_coverage_and_band1_titles():
    bands = {1: [_hit(0, 0.9)], 2: [], 3: []}
    out = render_preamble([{"topic": "Mara", "gloss": "Product Lead"}], bands, "rich")
    assert "<preamble" in out and 'coverage="rich"' in out
    assert "Mara" in out and "S0" in out
