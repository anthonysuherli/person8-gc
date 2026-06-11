from person8.config import Settings


def test_from_env_reads_all_fields(monkeypatch):
    for k in ["PERSON8_MODEL", "ELASTIC_MCP_URL", "ELASTIC_API_KEY",
              "ELASTICSEARCH_URL", "ELASTICSEARCH_API_KEY"]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ELASTICSEARCH_URL", "https://es.example:443")
    monkeypatch.setenv("ELASTICSEARCH_API_KEY", "abc")
    s = Settings.from_env()
    assert s.model == "gemini-3.1-pro-preview"          # default
    assert s.elasticsearch_url == "https://es.example:443"
    assert s.emails_index == "person8-emails"           # default
    assert s.rich_hit_count >= 1                         # banding knob default


def test_session_service_uri_defaults_empty(monkeypatch):
    monkeypatch.delenv("PERSON8_SESSION_SERVICE_URI", raising=False)
    from person8.config import Settings
    assert Settings.from_env().session_service_uri == ""


def test_session_service_uri_from_env(monkeypatch):
    monkeypatch.setenv("PERSON8_SESSION_SERVICE_URI", "postgresql://x/db")
    from person8.config import Settings
    assert Settings.from_env().session_service_uri == "postgresql://x/db"


def test_enrich_defaults(monkeypatch):
    for k in ("PERSON8_ENRICH_ENABLED", "PERSON8_ENRICH_SIGNIFICANCE",
              "PERSON8_ENRICH_SIGNIFICANCE_THRESHOLD", "PERSON8_ENRICH_MAX_NODES",
              "PERSON8_ENRICH_MAX_DEPTH", "PERSON8_ENRICH_RESEARCH_MODEL"):
        monkeypatch.delenv(k, raising=False)
    s = Settings.from_env()
    assert s.enrich_enabled is False
    assert s.enrich_significance is False
    assert s.enrich_significance_threshold == 0.5
    assert s.enrich_max_nodes == 6
    assert s.enrich_max_depth == 3
    assert s.enrich_research_model == "gemini-3-flash-preview"


def test_enrich_overrides(monkeypatch):
    monkeypatch.setenv("PERSON8_ENRICH_ENABLED", "true")
    monkeypatch.setenv("PERSON8_ENRICH_SIGNIFICANCE", "yes")
    monkeypatch.setenv("PERSON8_ENRICH_SIGNIFICANCE_THRESHOLD", "0.8")
    monkeypatch.setenv("PERSON8_ENRICH_MAX_NODES", "4")
    monkeypatch.setenv("PERSON8_ENRICH_MAX_DEPTH", "2")
    monkeypatch.setenv("PERSON8_ENRICH_RESEARCH_MODEL", "gemini-3.1-pro-preview")
    s = Settings.from_env()
    assert s.enrich_enabled is True and s.enrich_significance is True
    assert s.enrich_significance_threshold == 0.8
    assert s.enrich_max_nodes == 4 and s.enrich_max_depth == 2
    assert s.enrich_research_model == "gemini-3.1-pro-preview"


def test_eval_defaults(monkeypatch):
    for k in ("PERSON8_EVAL_N", "PERSON8_EVAL_SEED", "PERSON8_EVAL_ARMS",
              "PERSON8_EVAL_JUDGE_MODEL", "PERSON8_EVAL_DATASET_PATH",
              "PERSON8_CONSOLIDATION_ENTITY_SCAN"):
        monkeypatch.delenv(k, raising=False)
    s = Settings.from_env()
    assert s.eval_n == 80
    assert s.eval_seed == 7
    assert s.eval_arms == "1,2,3"
    assert s.eval_judge_model == s.model        # defaults to the agent model
    assert s.eval_dataset_path == ""
    assert s.consolidation_entity_scan is False  # dark by default


def test_eval_overrides(monkeypatch):
    monkeypatch.setenv("PERSON8_EVAL_N", "20")
    monkeypatch.setenv("PERSON8_EVAL_ARMS", "1,3")
    monkeypatch.setenv("PERSON8_EVAL_JUDGE_MODEL", "gemini-3.1-pro-preview")
    monkeypatch.setenv("PERSON8_CONSOLIDATION_ENTITY_SCAN", "true")
    s = Settings.from_env()
    assert s.eval_n == 20 and s.eval_arms == "1,3"
    assert s.eval_judge_model == "gemini-3.1-pro-preview"
    assert s.consolidation_entity_scan is True
