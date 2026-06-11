"""Preamble: orientation spine + rank-banded hits + coverage verdict.

Hybrid preamble assembly adapted to Elastic RRF
(rank-based bands, since fused scores aren't cosine-comparable). Pure functions
(band_and_assess / render_preamble) have no IO and are unit-tested; build_preamble
wraps them with a hybrid search.
"""
from __future__ import annotations

from typing import Literal
from xml.sax.saxutils import escape

from person8.config import Settings, settings
from person8.elastic import hybrid_search

Coverage = Literal["rich", "sparse", "gap"]


def band_and_assess(hits: list[dict], cfg: Settings) -> tuple[dict[int, list[dict]], Coverage]:
    bands: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    b1, b2 = cfg.band1_size, cfg.band1_size + cfg.band2_size
    for i, h in enumerate(hits):
        band = 1 if i < b1 else 2 if i < b2 else 3
        bands[band].append(h)
    if not hits:
        coverage: Coverage = "gap"
    elif len(hits) >= cfg.rich_hit_count:
        coverage = "rich"
    else:
        coverage = "sparse"
    return bands, coverage


def render_preamble(synopsis: list[dict], bands: dict[int, list[dict]], coverage: Coverage) -> str:
    parts = [f'<preamble coverage="{coverage}">']
    if synopsis:
        parts.append("  <synopsis>")
        for e in synopsis:
            topic = escape(str(e.get("topic", "")), {'"': "&quot;"})
            gloss = escape(str(e.get("gloss", "")))
            parts.append(f'    <entry topic="{topic}">{gloss}</entry>')
        parts.append("  </synopsis>")
    selected = bands.get(1, []) + bands.get(2, [])  # bands 1-2 in the preamble body
    if selected:
        parts.append("  <hits>")
        for h in selected:
            src = h.get("source", {})
            title = escape(str(src.get("subject") or src.get("person") or ""))
            snippet = escape(str(src.get("body") or src.get("summary") or "")[:300])
            parts.append(f'    <hit id="{escape(h["id"])}" index="{escape(h.get("index",""))}">')
            parts.append(f"      <title>{title}</title><snippet>{snippet}</snippet></hit>")
        parts.append("  </hits>")
    elif not synopsis:
        parts.append("  <empty/>")
    parts.append("</preamble>")
    return "\n".join(parts)


def build_preamble(query: str, *, index: str, semantic_field: str,
                   synopsis: list[dict] | None = None, cfg: Settings | None = None) -> dict:
    cfg = cfg or settings
    hits = hybrid_search(index, query, size=cfg.top_k, semantic_field=semantic_field)
    bands, coverage = band_and_assess(hits, cfg)
    xml = render_preamble(synopsis or [], bands, coverage)
    return {"preamble": xml, "coverage": coverage,
            "hit_ids": [h["id"] for h in bands[1] + bands[2]]}
