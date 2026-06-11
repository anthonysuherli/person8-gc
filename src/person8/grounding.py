"""Always-on grounding assembly.

`render_grounding` is the pure formatter (unit-tested). `build_grounding` is the IO
orchestrator that builds the query's <preamble> (Elastic) and folds in prior
findings — it is what the before_model_callback calls each turn. Mirrors the logic
that `tools.orient` exposes as an explicit re-ground tool.
"""
from __future__ import annotations

from xml.sax.saxutils import escape

from person8.config import settings
from person8.elastic import hybrid_search
from person8.enrich import (judge_significance_llm, query_on_spine,
                            render_enrichment_hint, significance_gate)
from person8.preamble import build_preamble
from person8.schema import any_schema
from person8.synopsis import load_synopsis


def render_grounding(preamble: str, prior_findings: list[dict],
                     hint: str | None = None) -> str:
    """Combine the preamble with a compact prior-findings note and an optional
    enrichment hint."""
    if not prior_findings:
        base = preamble
    else:
        rows = []
        for f in prior_findings:
            row = f"- [{escape(f['id'])}] {escape(f.get('title', ''))}".rstrip()
            snippet = f.get("content")
            if snippet:
                row += f" — {escape(snippet)}"
            rows.append(row)
        body = "\n".join(rows)
        base = f"{preamble}\n<prior_findings>\n{body}\n</prior_findings>"
    return f"{base}\n{hint}" if hint else base


def build_grounding(query: str, kb: str = "default") -> str:
    """IO: assemble the grounding block for `query`, optionally scoped by KB schema."""
    synopsis = load_synopsis()
    evidence_indices = f"{settings.emails_index},{settings.documents_index}"
    result = build_preamble(
        query, index=evidence_indices, semantic_field="body", synopsis=synopsis
    )
    prior = hybrid_search(
        settings.findings_index, query, size=5, semantic_field="content",
        valid_only=True, decay=True
    )
    prior_findings = [
        {
            "id": h["id"],
            "title": h["source"].get("title", ""),
            "content": (h["source"].get("content") or "")[:200],
        }
        for h in prior
    ]
    hint = None
    if settings.enrich_enabled:
        on_spine = query_on_spine(query, synopsis)
        score = judge_significance_llm(query) if settings.enrich_significance else None
        if significance_gate(result["coverage"], on_spine, score,
                             enabled=settings.enrich_significance,
                             threshold=settings.enrich_significance_threshold):
            hint = render_enrichment_hint(query, result["coverage"])

    schema_block = None
    try:
        # any-schema, not by-name: the agent names the kb at commit time
        schema = any_schema()
        if schema is not None and (schema.node_types or schema.competency_questions):
            lines = ["<kb_schema>"]
            if schema.node_types:
                lines.append(f"  <node_types>{escape(', '.join(schema.node_types))}</node_types>")
            if schema.competency_questions:
                cqs = escape("; ".join(schema.competency_questions[:5]))
                lines.append(f"  <competency_questions>{cqs}</competency_questions>")
            lines.append("</kb_schema>")
            schema_block = "\n".join(lines)
    except Exception:
        pass

    base = render_grounding(result["preamble"], prior_findings, hint)
    return f"{base}\n{schema_block}" if schema_block else base
