"""Pure-core tests for the bitemporal field model + validity filtering.

elastic.py is the IO boundary (no live-ES tests here); these cover the pure,
IO-free pieces: the findings index mapping and the validity/retriever builders.
"""
from __future__ import annotations

from datetime import datetime, timezone

from person8.config import settings
from person8.elastic import (
    INDEX_MAPPINGS,
    apply_decay,
    build_rrf_retriever,
    decay_weight,
    validity_filter,
)

NOW_DT = datetime(2026, 6, 7, tzinfo=timezone.utc)


def test_findings_mapping_has_bitemporal_fields():
    props = INDEX_MAPPINGS[settings.findings_index]["properties"]
    # Event timeline + transactional timeline, all dates.
    for field in ("valid_at", "invalid_at", "created_at", "expired_at"):
        assert props[field] == {"type": "date"}, field


def test_validity_filter_default_excludes_invalidated():
    clauses = validity_filter()
    # One clause: invalid_at missing OR invalid_at > now (currently-valid only).
    assert len(clauses) == 1
    should = clauses[0]["bool"]["should"]
    assert {"bool": {"must_not": {"exists": {"field": "invalid_at"}}}} in should
    assert {"range": {"invalid_at": {"gt": "now"}}} in should


def test_validity_filter_as_of_adds_point_in_time():
    ts = "2026-02-01T00:00:00+00:00"
    clauses = validity_filter(as_of=ts)
    # Adds valid_at <= as_of, and the invalid_at horizon becomes as_of.
    assert {"range": {"valid_at": {"lte": ts}}} in clauses
    horizons = [c for c in clauses if "bool" in c][0]["bool"]["should"]
    assert {"range": {"invalid_at": {"gt": ts}}} in horizons


def test_rrf_retriever_default_is_plain_match():
    r = build_rrf_retriever("hello", "content", size=12)
    legs = r["rrf"]["retrievers"]
    assert legs[0] == {"standard": {"query": {"match": {"content": "hello"}}}}
    assert legs[1] == {"standard": {"query": {"match": {"content_semantic": "hello"}}}}
    assert r["rrf"]["rank_window_size"] == 12


def test_rrf_retriever_valid_only_wraps_with_filter():
    r = build_rrf_retriever("hello", "content", size=5, valid_only=True)
    for leg in r["rrf"]["retrievers"]:
        q = leg["standard"]["query"]["bool"]
        assert q["must"] == [{"match": {list(q["must"][0]["match"])[0]: "hello"}}]
        assert q["filter"] == validity_filter()
    # rank_window_size floors at 10 (ES requires >= size, min 10)
    assert r["rrf"]["rank_window_size"] == 10


def test_decay_weight_monotonic_bounded_and_off():
    assert decay_weight(0, halflife=30, shape=0.5) == 1.0
    assert decay_weight(50, halflife=30, shape=0.5) < decay_weight(10, halflife=30, shape=0.5)
    assert 0.0 < decay_weight(100, halflife=30, shape=0.5) <= 1.0
    assert decay_weight(100, halflife=0, shape=0.5) == 1.0  # halflife<=0 disables


def test_apply_decay_noop_when_off():
    hits = [{"id": "a", "score": 1.0, "source": {"valid_at": "2020-01-01T00:00:00+00:00"}}]
    assert apply_decay(hits, now=NOW_DT, halflife=0, shape=0.5) is hits


def test_apply_decay_preserves_order_for_equal_age():
    ts = "2026-01-01T00:00:00+00:00"
    hits = [{"id": "a", "score": 2.0, "source": {"valid_at": ts}},
            {"id": "b", "score": 1.0, "source": {"valid_at": ts}}]
    out = apply_decay(hits, now=NOW_DT, halflife=30, shape=0.5)
    assert [h["id"] for h in out] == ["a", "b"]  # equal age -> fused order preserved


def test_apply_decay_modulates_not_dominates():
    old = "2026-03-01T00:00:00+00:00"      # ~98 days
    recent = "2026-06-06T00:00:00+00:00"   # ~1 day
    hits = [{"id": "high_old", "score": 10.0, "source": {"valid_at": old}},
            {"id": "low_recent", "score": 1.0, "source": {"valid_at": recent}}]
    out = apply_decay(hits, now=NOW_DT, halflife=30, shape=0.5)
    assert out[0]["id"] == "high_old"  # strong semantic match wins despite age
