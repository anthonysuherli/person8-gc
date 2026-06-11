"""Pure-core tests for schema.py: KGSchema construction and version bump."""
from __future__ import annotations

from person8.schema import KGSchema, bump_version


def test_kgschema_fields():
    s = KGSchema(
        kb="my-project",
        kb_type="project",
        intent="Track decisions and ownership for my-project.",
        competency_questions=["Who owns the auth module?", "What was decided last sprint?"],
        node_types=["person", "decision", "module"],
        relation_types=["owns", "made", "affects"],
        created_at="2026-06-07T00:00:00+00:00",
    )
    assert s.kb == "my-project"
    assert s.kb_type == "project"
    assert s.version == 1
    assert "person" in s.node_types


def test_bump_version_increments():
    s = KGSchema(
        kb="x", kb_type="memory", intent="i", competency_questions=[],
        node_types=[], relation_types=[], created_at="2026-06-07T00:00:00+00:00",
    )
    s2 = bump_version(s)
    assert s2.version == 2
    assert s2.kb == s.kb  # other fields unchanged


def test_to_doc_roundtrip():
    s = KGSchema(
        kb="proj", kb_type="project", intent="intent text",
        competency_questions=["q1", "q2"],
        node_types=["person"], relation_types=["owns"],
        created_at="2026-06-07T00:00:00+00:00",
    )
    doc = s.to_doc()
    assert doc["kb"] == "proj"
    assert doc["competency_questions"] == ["q1", "q2"]
    assert doc["version"] == 1
