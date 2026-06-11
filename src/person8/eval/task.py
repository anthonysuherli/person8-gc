"""Ingest a memory-eval scenario through one arm into an isolated index, then answer a
probe grounded on the (post-consolidation) valid findings. IO: Elastic + Gemini.

Extraction is deterministic (observation text → finding content) so the arm's
consolidation policy is the ONLY variable. Grounding uses valid_only=True, so a
correctly-invalidated stale finding never reaches the answer.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

# The shared Gemini client (person8.llm) is created before Elasticsearch loads
# (elastic.py imports llm first; see llm.py for the ES/httpx interference note).
from person8.llm import gemini

from person8.config import settings
from person8.consolidate import consolidate
from person8.elastic import INDEX_MAPPINGS, client, hybrid_search, index_doc
from person8.eval.arms import ArmConfig
from person8.eval.stale import Probe, Scenario

_FINDINGS_MAPPING = INDEX_MAPPINGS[settings.findings_index]
_BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _stamp(i: int) -> str:
    """Distinct, increasing ISO timestamp per observation (one day apart)."""
    return (_BASE + timedelta(days=i)).isoformat()


def extract_finding(observation: str, persona: str, i: int) -> dict:
    """Deterministic extraction: the observation IS the finding content."""
    return {"title": observation[:60], "content": observation, "person": persona}


def recreate_index(index: str) -> None:
    es = client()
    if es.indices.exists(index=index):
        es.indices.delete(index=index)
    es.indices.create(index=index, mappings=_FINDINGS_MAPPING)


def ingest_scenario(scenario: Scenario, arm: ArmConfig, *, index: str) -> None:
    """Replay observations in temporal order through the arm's policy."""
    recreate_index(index)
    for i, obs in enumerate(scenario.observations):
        f = extract_finding(obs, scenario.persona, i)
        src = [f"{scenario.scenario_id}-{i}"]
        if arm.consolidate_enabled:
            consolidate(f["title"], f["content"], scenario.persona, src,
                        index=index, entity_scan=arm.entity_scan, now_iso=_stamp(i))
        else:  # append-only: index directly, all stay valid
            index_doc(index, f"{scenario.scenario_id}-{i}", {
                **f, "source_ids": src, "valid_at": _stamp(i), "created_at": _stamp(i)})
    es = client()
    es.indices.refresh(index=index)


def answer_probe(scenario: Scenario, probe: Probe, *, index: str) -> str:
    """Ground on valid findings + answer the probe with Gemini. '' on failure."""
    hits = hybrid_search(index, probe.question, size=5,
                         semantic_field="content", valid_only=True)
    context = "\n".join(f"- {h['source'].get('content', '')}" for h in hits) or "(no facts)"
    prompt = (
        f"Known current facts about {scenario.persona}:\n{context}\n\n"
        f"Question: {probe.question}\n"
        "Answer concisely using ONLY the known facts above."
    )
    try:
        resp = gemini().models.generate_content(model=settings.model, contents=prompt)
        return resp.text or ""
    except Exception:
        return ""
