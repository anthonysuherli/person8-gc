"""KG schema: the intent model for a KB.

Pure core (KGSchema, bump_version, to_doc) + thin ES IO (store_schema, load_schema).
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Literal

from person8.config import settings
from person8.elastic import client


KbType = Literal["memory", "project", "reasoning"]


def _coerce_kb_type(val: str) -> KbType:
    if val in ("memory", "project", "reasoning"):
        return val  # type: ignore[return-value]
    return "project"  # safe default for legacy values


@dataclass
class KGSchema:
    kb: str
    kb_type: KbType
    intent: str
    competency_questions: list[str]
    node_types: list[str]
    relation_types: list[str]
    created_at: str
    version: int = 1

    def to_doc(self) -> dict:
        return dataclasses.asdict(self)


def bump_version(schema: KGSchema) -> KGSchema:
    """Return a new KGSchema with version incremented by 1."""
    return dataclasses.replace(schema, version=schema.version + 1)


# ── IO ──────────────────────────────────────────────────────────────────────


def store_schema(schema: KGSchema) -> None:
    """Persist (upsert) a schema to ES, keyed by kb name."""
    client().index(
        index=settings.schema_index,
        id=schema.kb,
        document=schema.to_doc(),
    )


def load_schema(kb: str) -> KGSchema | None:
    """Load a schema from ES by kb name. Returns None if not found."""
    es = client()
    if not es.exists(index=settings.schema_index, id=kb):
        return None
    doc = es.get(index=settings.schema_index, id=kb)["_source"]
    doc["kb_type"] = _coerce_kb_type(doc.get("kb_type", "project"))
    return KGSchema(**doc)


def any_schema() -> KGSchema | None:
    """The most recently created schema, regardless of kb name.

    The onboarding gate asks "has this KB been set up?", not "does a schema
    with a fixed name exist" — the agent names the kb itself at commit time
    (e.g. "project_atlas"), so gating on one name re-triggers onboarding
    forever. Returns None when the index is empty or missing.
    """
    try:
        resp = client().search(
            index=settings.schema_index, size=1,
            sort=[{"created_at": {"order": "desc", "unmapped_type": "date"}}],
            query={"match_all": {}},
        )
        hits = resp["hits"]["hits"]
        if not hits:
            return None
        doc = hits[0]["_source"]
        doc["kb_type"] = _coerce_kb_type(doc.get("kb_type", "project"))
        return KGSchema(**doc)
    except Exception:
        return None
