from person8.config import Settings
from person8.schema import KGSchema


def test_graph_registry_default():
    s = Settings.from_env()
    assert s.graph_registry.startswith("https://")


def test_bridge_max_findings_default():
    s = Settings.from_env()
    assert s.bridge_max_findings == 10


def test_kb_type_reasoning_accepted():
    s = KGSchema(kb="test", kb_type="reasoning", intent="x",
                 competency_questions=[], node_types=[], relation_types=[],
                 created_at="2026-01-01T00:00:00+00:00")
    assert s.kb_type == "reasoning"


def test_kb_type_project_still_loads():
    # backward-compat alias
    from person8.schema import _coerce_kb_type
    assert _coerce_kb_type("project") == "project"
    assert _coerce_kb_type("memory") == "memory"
    assert _coerce_kb_type("reasoning") == "reasoning"
