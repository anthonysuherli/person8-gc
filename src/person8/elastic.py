"""Elasticsearch access: client, index mappings, and hybrid search.

This module is the ONLY place that talks to the Elasticsearch client directly.
The agent's evidence retrieval goes through the Elastic Agent Builder MCP; this
client path is used for (a) seeding, (b) the preamble's coverage hybrid query,
and (c) writing findings/profiles back (the MCP built-ins are read-only).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from functools import lru_cache

# MUST precede the elasticsearch import: the ES transport breaks genai clients
# constructed after it loads, so the shared Gemini client is created here first.
from person8 import llm as _llm  # noqa: F401

from elasticsearch import Elasticsearch

from person8.config import settings

_SEMANTIC = {"type": "semantic_text"}


def _text_to_semantic(field: str) -> dict:
    return {"type": "text", "copy_to": f"{field}_semantic"}


INDEX_MAPPINGS: dict[str, dict] = {
    settings.emails_index: {
        "properties": {
            "thread_id": {"type": "keyword"},
            "from": {"type": "keyword"},
            "to": {"type": "keyword"},
            "date": {"type": "date"},
            "subject": {"type": "text"},
            "body": _text_to_semantic("body"),
            "body_semantic": _SEMANTIC,
        }
    },
    settings.documents_index: {
        "properties": {
            # same searchable shape as emails (subject/body) so grounding can
            # multi-index search emails + documents with one retriever
            "subject": {"type": "text"},
            "body": _text_to_semantic("body"),
            "body_semantic": _SEMANTIC,
            "path": {"type": "keyword"},
            "directory": {"type": "keyword"},
            "date": {"type": "date"},
        }
    },
    settings.profiles_index: {
        "properties": {
            "person": {"type": "keyword"},
            "role": {"type": "text"},
            "summary": _text_to_semantic("summary"),
            "summary_semantic": _SEMANTIC,
            "open_threads": {"type": "text"},
            "updated_at": {"type": "date"},
        }
    },
    settings.synopsis_index: {
        "properties": {
            "project": {"type": "keyword"},
            "entries": {"type": "object", "enabled": False},
            "built_at": {"type": "date"},
        }
    },
    settings.findings_index: {
        "properties": {
            "title": {"type": "text"},
            "content": _text_to_semantic("content"),
            "content_semantic": _SEMANTIC,
            "person": {"type": "keyword"},
            "source_ids": {"type": "keyword"},
            # bi-temporal: event timeline (valid_at/invalid_at = real-world truth
            # window) + transactional timeline (created_at/expired_at = when the
            # row entered/left the index). See validity_filter().
            "valid_at": {"type": "date"},
            "invalid_at": {"type": "date"},
            "created_at": {"type": "date"},
            "expired_at": {"type": "date"},
            "invalidated_by": {"type": "keyword"},
        }
    },
    settings.schema_index: {
        "properties": {
            "kb": {"type": "keyword"},
            "kb_type": {"type": "keyword"},
            "intent": {"type": "text"},
            "competency_questions": {"type": "text"},
            "node_types": {"type": "keyword"},
            "relation_types": {"type": "keyword"},
            "created_at": {"type": "date"},
            "version": {"type": "integer"},
        }
    },
}


@lru_cache(maxsize=1)
def client() -> Elasticsearch:
    return Elasticsearch(settings.elasticsearch_url, api_key=settings.elasticsearch_api_key)


def ensure_indices() -> None:
    es = client()
    for name, mappings in INDEX_MAPPINGS.items():
        if not es.indices.exists(index=name):
            es.indices.create(index=name, mappings=mappings)


def index_doc(index: str, doc_id: str, document: dict) -> None:
    client().index(index=index, id=doc_id, document=document)


def invalidate_finding(finding_id: str, *, invalid_at: str, expired_at: str,
                       invalidated_by: str, index: str | None = None) -> None:
    """Recency-wins, non-lossy: stamp a finding's event-time invalid_at +
    transactional expired_at + the invalidated_by link. Never deletes the doc.
    `index` defaults to the findings index (eval passes a per-arm index)."""
    client().update(index=index or settings.findings_index, id=finding_id, doc={
        "invalid_at": invalid_at, "expired_at": expired_at,
        "invalidated_by": invalidated_by,
    })


def get_by_id(index: str, doc_id: str) -> dict | None:
    es = client()
    if not es.exists(index=index, id=doc_id):
        return None
    return es.get(index=index, id=doc_id)["_source"]


def validity_filter(*, as_of: str | None = None) -> list[dict]:
    """ES filter clauses selecting only currently-valid findings.

    Default ("now" semantics): invalid_at is missing OR invalid_at > now — i.e.
    not-yet-invalidated facts. With `as_of` (ISO ts) it becomes a point-in-time
    query: valid_at <= as_of AND (invalid_at missing OR invalid_at > as_of), so
    you can ask "what did we believe at T?". Backward-compatible: findings written
    before the bitemporal fields existed (no invalid_at) still match.
    """
    horizon = as_of or "now"
    not_invalidated = {
        "bool": {
            "should": [
                {"bool": {"must_not": {"exists": {"field": "invalid_at"}}}},
                {"range": {"invalid_at": {"gt": horizon}}},
            ],
            "minimum_should_match": 1,
        }
    }
    clauses: list[dict] = [not_invalidated]
    if as_of is not None:
        clauses.append({"range": {"valid_at": {"lte": as_of}}})
    return clauses


def build_rrf_retriever(query: str, text_field: str, *, size: int,
                        valid_only: bool = False, as_of: str | None = None) -> dict:
    """Build the RRF retriever body (BM25 leg + semantic-twin leg).

    When `valid_only` (or `as_of`) is set, each leg's match is wrapped in a bool
    whose `filter` is the validity filter, so invalidated findings drop out of
    both legs before fusion. Pure (no IO) — unit-tested.
    """
    def leg(field: str) -> dict:
        match = {"match": {field: query}}
        if valid_only or as_of is not None:
            return {"standard": {"query": {
                "bool": {"must": [match], "filter": validity_filter(as_of=as_of)}
            }}}
        return {"standard": {"query": match}}

    return {
        "rrf": {
            # rank_window_size must be >= size (ES validation); default floor 10.
            "rank_window_size": max(size, 10),
            "retrievers": [leg(text_field), leg(f"{text_field}_semantic")],
        }
    }


def decay_weight(delta_days: float, *, halflife: float, shape: float) -> float:
    """Weibull recency weight in (0,1]: exp(-(Δτ/τ̂)^k), 0<k<1. `halflife`<=0
    disables decay (returns 1.0). Δτ is clamped at 0 (future stamps don't boost)."""
    if halflife <= 0:
        return 1.0
    d = max(delta_days, 0.0)
    return math.exp(-((d / halflife) ** shape))


def _age_days(ts_iso: str, now: datetime) -> float:
    try:
        t = datetime.fromisoformat(ts_iso)
    except (TypeError, ValueError):
        return 0.0
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (now - t).total_seconds() / 86400.0


def apply_decay(hits: list[dict], *, now: datetime, halflife: float, shape: float,
                time_field: str = "valid_at") -> list[dict]:
    """Rerank hits by R = score × decay_weight(age): ranking-time recency decay
    that *modulates* (weight ≤ 1), never dominates — a strong semantic match still
    outranks a fresher weak one. No-op when `halflife`<=0; stable for equal R, so
    same-age hits keep their fused order. Pure (now injected). Handles only
    low-relevance staleness; high-relevance staleness is consolidation's
    invalidation job (see consolidate.py)."""
    if halflife <= 0:
        return hits

    def rscore(h: dict) -> float:
        src = h.get("source", {})
        ts = src.get(time_field) or src.get("created_at")
        age = _age_days(ts, now) if ts else 0.0
        return h.get("score", 0.0) * decay_weight(age, halflife=halflife, shape=shape)

    return sorted(hits, key=rscore, reverse=True)


def hybrid_search(index: str, query: str, *, size: int, semantic_field: str,
                  valid_only: bool = False, as_of: str | None = None,
                  decay: bool = False) -> list[dict]:
    """RRF hybrid (BM25 on the text field + semantic on its _semantic twin).

    `semantic_field` is the text field name (e.g. "body"); its semantic twin is
    "{field}_semantic". `valid_only`/`as_of` apply the bi-temporal validity filter;
    `decay` applies ranking-time recency decay (use both for findings; leave off
    for emails/profiles). `index` may be a comma-separated multi-index target
    (e.g. "emails,documents"); not-yet-created indices are skipped, not errors.
    Returns a list of {id, score, source} dicts, rank order.
    """
    resp = client().search(
        index=index,
        size=size,
        ignore_unavailable=True,
        retriever=build_rrf_retriever(query, semantic_field, size=size,
                                      valid_only=valid_only, as_of=as_of),
    )
    hits = [
        {"id": h["_id"], "score": h.get("_score", 0.0), "source": h["_source"],
         "index": h.get("_index", index)}
        for h in resp["hits"]["hits"]
    ]
    if decay:
        hits = apply_decay(hits, now=datetime.now(timezone.utc),
                           halflife=settings.decay_halflife, shape=settings.decay_shape)
    return hits


def entity_scan_hits(index: str, person: str, *, size: int = 20) -> list[dict]:
    """All currently-valid findings about one entity (`person` keyword), newest
    first. Returns the same {id, score, source, index} shape as hybrid_search.
    Surfaces implicit-conflict candidates that lexical similarity misses."""
    resp = client().search(index=index, size=size, query={
        "bool": {"must": [{"term": {"person": person}}], "filter": validity_filter()}
    }, sort=[{"valid_at": {"order": "desc", "unmapped_type": "date"}}])
    return [
        {"id": h["_id"], "score": h.get("_score", 0.0), "source": h["_source"], "index": index}
        for h in resp["hits"]["hits"]
    ]
