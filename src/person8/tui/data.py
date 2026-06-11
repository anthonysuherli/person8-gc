"""Thin async data layer for the TUI — Elasticsearch backend.

    index_counts()              ──► {index: doc_count}
    list_findings / get_finding ──► findings panel
    list_profiles               ──► profiles panel
    list_emails / get_email     ──► emails panel

All ES calls are sync; _in_thread() wraps them for async Textual handlers.
"""

from __future__ import annotations

import asyncio

from person8.config import settings
from person8.elastic import client as es_client, get_by_id


async def _in_thread(fn, *args, **kwargs):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))


async def ensure_seeded() -> None:
    """Ensure the KB indices exist. Idempotent (content comes from onboarding
    ingestion, not a bundled corpus)."""
    from person8.elastic import ensure_indices

    await _in_thread(ensure_indices)


# ---------------------------------------------------------------------------
# Index stats
# ---------------------------------------------------------------------------


async def index_counts() -> dict[str, int]:
    """Return {index_name: doc_count} for the 3 browsable indices."""

    def _call() -> dict[str, int]:
        es = es_client()
        result: dict[str, int] = {}
        for idx in (settings.findings_index, settings.profiles_index, settings.emails_index):
            try:
                result[idx] = es.count(index=idx)["count"]
            except Exception:
                result[idx] = 0
        return result

    return await _in_thread(_call)


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


async def list_findings(*, query: str | None = None, limit: int = 50) -> list[dict]:
    """Return findings newest-first, optionally filtered by title substring."""

    def _call() -> list[dict]:
        es = es_client()
        q = {"match": {"title": query}} if query else {"match_all": {}}
        try:
            resp = es.search(
                index=settings.findings_index,
                query=q,
                size=limit,
                sort=[{"created_at": {"order": "desc", "missing": "_last"}}],
            )
        except Exception:
            resp = es.search(index=settings.findings_index, query=q, size=limit)
        return [{"id": h["_id"], **h["_source"]} for h in resp["hits"]["hits"]]

    return await _in_thread(_call)


async def get_finding(finding_id: str) -> dict | None:
    src = await _in_thread(get_by_id, settings.findings_index, finding_id)
    if src is None:
        return None
    return {"id": finding_id, **src}


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


async def list_profiles() -> list[dict]:
    def _call() -> list[dict]:
        es = es_client()
        try:
            resp = es.search(
                index=settings.profiles_index,
                query={"match_all": {}},
                size=100,
                sort=[{"person": {"order": "asc"}}],
            )
        except Exception:
            return []
        return [{"id": h["_id"], **h["_source"]} for h in resp["hits"]["hits"]]

    return await _in_thread(_call)


# ---------------------------------------------------------------------------
# Emails
# ---------------------------------------------------------------------------


async def list_emails(*, query: str | None = None, limit: int = 50) -> list[dict]:
    """Return emails newest-first, optionally filtered by subject substring."""

    def _call() -> list[dict]:
        es = es_client()
        q = {"match": {"subject": query}} if query else {"match_all": {}}
        try:
            resp = es.search(
                index=settings.emails_index,
                query=q,
                size=limit,
                sort=[{"date": {"order": "desc", "missing": "_last"}}],
            )
        except Exception:
            resp = es.search(index=settings.emails_index, query=q, size=limit)
        return [{"id": h["_id"], **h["_source"]} for h in resp["hits"]["hits"]]

    return await _in_thread(_call)


async def get_email(email_id: str) -> dict | None:
    src = await _in_thread(get_by_id, settings.emails_index, email_id)
    if src is None:
        return None
    return {"id": email_id, **src}
