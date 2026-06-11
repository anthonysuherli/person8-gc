"""Synopsis spine: deterministic {topic, gloss} entries from people profiles."""
from __future__ import annotations

from datetime import datetime, timezone

from person8.config import settings
from person8.elastic import client, get_by_id


def build_synopsis(profiles: list[dict], *, project: str) -> list[dict]:
    entries = [{"topic": project,
                "gloss": f"{len(profiles)} people tracked; ask about any by name."}]
    for p in profiles:
        entries.append({
            "topic": p["person"],
            "gloss": f"{p.get('role', '')} — {p.get('summary', '')}".strip(" —"),
        })
    return entries


def store_synopsis(entries: list[dict], *, project: str = "default") -> None:
    client().index(index=settings.synopsis_index, id=project, document={
        "project": project, "entries": entries,
        "built_at": datetime.now(timezone.utc).isoformat(),
    })


def load_synopsis(project: str = "default") -> list[dict]:
    doc = get_by_id(settings.synopsis_index, project)
    return (doc or {}).get("entries", [])
