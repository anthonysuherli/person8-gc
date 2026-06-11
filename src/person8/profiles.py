"""Per-person profile: the evolving, compounding, portable unit."""
from __future__ import annotations

from datetime import datetime, timezone

from person8.config import settings
from person8.elastic import client, get_by_id


def merge_profile(existing: dict | None, *, person: str | None = None,
                  new_summary: str = "", new_threads: list[str] | None = None) -> dict:
    base = dict(existing or {})
    if person:
        base.setdefault("person", person)
    if new_summary:
        prior = base.get("summary", "").strip()
        base["summary"] = f"{prior}\n{new_summary}".strip() if prior else new_summary
    if new_threads:
        prior_threads = base.get("open_threads", "")
        existing_lines = {ln.strip() for ln in prior_threads.split(";") if ln.strip()}
        for t in new_threads:
            if t.strip() and t.strip() not in existing_lines:
                prior_threads = f"{prior_threads}; {t}".strip("; ")
        base["open_threads"] = prior_threads
    base["updated_at"] = datetime.now(timezone.utc).isoformat()
    return base


def _slug(name: str) -> str:
    return name.lower().replace(" ", "-")


def load_profile(person: str) -> dict | None:
    return get_by_id(settings.profiles_index, _slug(person))


def upsert_profile(profile: dict) -> None:
    client().index(index=settings.profiles_index, id=_slug(profile["person"]), document=profile)
