"""ADK FunctionTools: the agent's non-search actions.

Each returns a dict {"status": "success"|"error", ...} per ADK convention.
Search/retrieve are provided by the Elastic Agent Builder MCP toolset, not here.
"""
from __future__ import annotations

from datetime import datetime, timezone

from google.adk.tools.tool_context import ToolContext

from person8.config import settings
from person8.consolidate import consolidate
from person8.elastic import hybrid_search
from person8.enrich import run_enrichment
from person8.ingest import ingest_paths
from person8.preamble import build_preamble
from person8.profiles import load_profile, merge_profile, upsert_profile
from person8.synopsis import load_synopsis
from person8.synthesize import check_action_anchored
from person8.usermemory import get_user_memory, remember
from person8.schema import KGSchema, load_schema, store_schema
from person8.wizard import run_wizard, scan_dirs


def orient(query: str) -> dict:
    """Build the grounding preamble for a query: synopsis spine + banded email
    hits + a coverage verdict (rich/sparse/gap). Call this FIRST every mission.

    Args:
        query (str): The user's question or the focus of the investigation.

    Returns:
        dict: status, preamble (xml string), coverage, hit_ids (cited email ids),
        and prior_findings (knowledge indexed by earlier runs — reuse + cite these).
    """
    synopsis = load_synopsis()
    evidence_indices = f"{settings.emails_index},{settings.documents_index}"
    result = build_preamble(query, index=evidence_indices,
                            semantic_field="body", synopsis=synopsis)
    # The compounding layer: findings written back by earlier missions.
    prior = hybrid_search(settings.findings_index, query, size=5,
                          semantic_field="content", valid_only=True, decay=True)
    result["prior_findings"] = [
        {"id": h["id"], "title": h["source"].get("title", ""),
         "content": (h["source"].get("content") or "")[:200]}
        for h in prior
    ]
    return {"status": "success", **result}


def record_finding(title: str, content: str, person: str, source_ids: list[str]) -> dict:
    """Record a finding into Elastic through the consolidation layer so knowledge
    compounds without drifting: the new finding is deduped against existing valid
    findings and either added, merged (UPDATE), supersedes a contradicted one
    (DELETE -> bi-temporal invalidation, non-lossy), or skipped (NOOP).

    Args:
        title (str): Short finding title.
        content (str): The finding text (a fact or summary derived from evidence).
        person (str): The person this finding is about.
        source_ids (list[str]): Email/doc ids this finding is grounded in.

    Returns:
        dict: status, the consolidation op, finding_id (None on NOOP), and any
        invalidated finding ids.
    """
    result = consolidate(title, content, person, source_ids)
    return {"status": "success", **result}


def enrich(goal: str) -> dict:
    """Learn what's missing ONLINE to close a knowledge gap, when grounding shows
    coverage is sparse/gap on something worth developing. Decomposes the goal into
    a small dependency-ordered plan and researches each part with Google Search,
    in prerequisite order, compounding the findings into the knowledge base. Call
    this when you see an <enrichment_hint> and the gap is worth filling.

    Args:
        goal (str): What to figure out / develop (the gap to close).

    Returns:
        dict: status, whether anything was learned (enriched), the stop reason,
        and the ids of findings learned (reuse/cite them on the next turn).
    """
    result = run_enrichment(goal)
    return {"status": "success", **result}


def update_person(person: str, new_summary: str, new_threads: list[str]) -> dict:
    """Update a person's evolving profile (the compounding, portable unit).

    Args:
        person (str): The person's full name.
        new_summary (str): A new one-line fact to append to their summary.
        new_threads (list[str]): Open threads to add.

    Returns:
        dict: status and the updated profile summary.
    """
    merged = merge_profile(load_profile(person), person=person,
                           new_summary=new_summary, new_threads=new_threads)
    upsert_profile(merged)
    return {"status": "success", "summary": merged["summary"]}


def validate_action(action: str, cited_ids: list[str]) -> dict:
    """Check that a suggested next action is anchored to cited evidence ids.
    Call this on your proposed action BEFORE presenting it.

    Args:
        action (str): The suggested action text, with inline [id] citations.
        cited_ids (list[str]): The evidence ids you retrieved this mission.

    Returns:
        dict: status ("success" if anchored, else "error" with a message).
    """
    ok, msg = check_action_anchored(action, set(cited_ids))
    return {"status": "success"} if ok else {"status": "error", "error_message": msg}


def export_pack(person: str) -> dict:
    """Export a portable context pack (markdown) = the person's profile + a note
    that findings are indexed in Elastic.

    Args:
        person (str): The person to export.

    Returns:
        dict: status and the markdown pack.
    """
    p = load_profile(person) or {}
    md = (f"# Context pack — {person}\n\n"
          f"**Role:** {p.get('role','?')}\n\n"
          f"**Summary:**\n{p.get('summary','(none)')}\n\n"
          f"**Open threads:** {p.get('open_threads','(none)')}\n")
    return {"status": "success", "markdown": md}


def remember_about_user(key: str, value: str, tool_context: ToolContext) -> dict:
    """Save a durable fact about the USER (a preference, goal, or current focus)
    to user-memory so it persists across sessions and grounds future turns.

    Args:
        key (str): Short fact name, e.g. "role", "focus", "timezone".
        value (str): The fact value.

    Returns:
        dict: status and the stored {key: value}.
    """
    remember(tool_context.state, key, value)
    return {"status": "success", "remembered": {key: value}}


def scan_directories(directories: list[str]) -> dict:
    """Scan the user's directories to break down the work found there — file
    types, git repos and their last activity, most recently modified files,
    and activity counts. Use this DURING the onboarding interview, before any
    schema is proposed, to ground your assumptions about the user's interests
    (weight them by recency and activity) and turn them into multiple-choice
    questions.

    Args:
        directories (list[str]): Absolute paths to scan.

    Returns:
        dict: status, file_summary, git_repos, repo_activity (repo -> last
        active date), recent_files (newest first), activity (files touched in
        last 7/30/90 days), readme_excerpts.
    """
    ctx = scan_dirs(directories)
    return {
        "status": "success",
        "directories": ctx.directories,
        "file_summary": ctx.file_summary,
        "git_repos": ctx.git_repos,
        "repo_activity": ctx.repo_activity,
        "recent_files": [{"path": p, "modified": d} for p, d in ctx.recent_files],
        "activity": ctx.activity,
        "readme_excerpts": ctx.readme_excerpts,
    }


def ingest_documents(directories: list[str]) -> dict:
    """Sweep the approved directories and index their content into the KB so
    grounding can cite it. Recency-bounded (most recently modified files first,
    capped); supports text/code/markdown plus docx/xlsx/pdf. Idempotent —
    re-ingesting updates rather than duplicates. Call this right AFTER
    commit_schema(), then tell the user how many documents were indexed.

    Args:
        directories (list[str]): Absolute paths to sweep (same ones the user
            approved during onboarding).

    Returns:
        dict: status, selected/indexed/skipped counts, and the target index.
    """
    result = ingest_paths(directories)
    return {"status": "success", **result}


def initialize(kb: str, kb_type: str, directories: list[str],
               tool_context: ToolContext) -> dict:
    """Initialize a KB schema via the Toulmin-gated wizard. Scans the given
    directories, proposes a schema grounded in what's found, runs a Toulmin
    argument loop (up to schema_max_iterations) to raise confidence, then
    returns the proposed schema for user review. Call commit_schema() after
    the user approves.

    Args:
        kb (str): KB name (e.g. "default", "memory", project name).
        kb_type (str): "memory" or "project".
        directories (list[str]): Absolute paths to scan.

    Returns:
        dict: status, schema fields, verdict (confidence score + weak grounds
        if any), converged, iterations, reason. Present schema to user and ask
        them to confirm or edit before calling commit_schema().
    """
    user_memory = get_user_memory(tool_context.state)
    result = run_wizard(kb, kb_type, directories, user_memory)  # type: ignore[arg-type]
    if result["schema"] is None:
        return {"status": "error", "error_message": "Schema proposal failed. Try again."}
    schema = result["schema"]
    verdict = result["verdict"]
    return {
        "status": "success",
        "schema": schema.to_doc(),
        "confidence": verdict.overall_confidence if verdict else None,
        "weak_grounds": [{"name": g.name, "critique": g.critique}
                         for g in verdict.weak_grounds] if verdict else [],
        "converged": result["converged"],
        "iterations": result["iterations"],
        "reason": result["reason"],
    }


def commit_schema(kb: str, intent: str, competency_questions: list[str],
                  node_types: list[str], relation_types: list[str]) -> dict:
    """Persist the user-approved schema to Elasticsearch. Call this AFTER the
    user has reviewed and approved (or edited) the schema proposed by initialize().

    Args:
        kb (str): KB name.
        intent (str): What this KB is for.
        competency_questions (list[str]): Questions it should answer.
        node_types (list[str]): Entity types to track.
        relation_types (list[str]): Relationship types.

    Returns:
        dict: status and the stored schema.
    """
    existing = load_schema(kb)
    kb_type_val = existing.kb_type if existing else "project"
    schema = KGSchema(
        kb=kb,
        kb_type=kb_type_val,  # type: ignore[arg-type]
        intent=intent,
        competency_questions=competency_questions,
        node_types=node_types,
        relation_types=relation_types,
        created_at=datetime.now(timezone.utc).isoformat(),
        version=(existing.version + 1) if existing else 1,
    )
    store_schema(schema)
    return {"status": "success", "schema": schema.to_doc()}
