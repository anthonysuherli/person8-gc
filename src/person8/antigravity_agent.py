"""Antigravity SDK agent — demo-optimised parallel to the ADK root_agent.

The ADK root_agent in agent.py remains the Cloud Run / adk web entrypoint.
This module provides a LocalAgentConfig for the interactive demo CLI:

    python -m person8

Key differences from the ADK agent:
- No before_model_callback: grounding is NOT automatic. The INSTRUCTION
  directs the model to always call orient() first each turn.
- ToolContext: two tools (remember_about_user, initialize) are redefined
  here with google.antigravity ToolContext instead of google.adk ToolContext.
  All other tools are imported directly from tools.py.
- MCP: McpStreamableHttpServer (Antigravity) instead of McpToolset (ADK).
- policies=[policy.allow_all()] for unattended demo execution.
"""
from __future__ import annotations

from collections.abc import Iterator, MutableMapping
from typing import Literal, cast

from google.antigravity import LocalAgentConfig
from google.antigravity.hooks import policy
from google.antigravity.tools.tool_context import ToolContext
from google.antigravity.types import McpServerConfig, McpStreamableHttpServer

from person8 import tools as _tools
from person8.config import settings
from person8.usermemory import get_user_memory, remember
from person8.wizard import run_wizard


# ---------------------------------------------------------------------------
# Mapping adapter: exposes Antigravity ToolContext as a MutableMapping so
# usermemory.py helpers (which take Mapping[str, object]) work unchanged.
# ---------------------------------------------------------------------------

class _AGState(MutableMapping):
    """Wraps Antigravity ToolContext.get_state/set_state as a MutableMapping."""

    _KEYS_SLOT = "__ag_keys__"

    def __init__(self, ctx: ToolContext) -> None:
        self._ctx = ctx

    def _all_keys(self) -> list[str]:
        return list(self._ctx.get_state(self._KEYS_SLOT) or [])

    def __getitem__(self, key: str) -> object:
        if key not in self._all_keys():
            raise KeyError(key)
        return self._ctx.get_state(key)

    def __setitem__(self, key: str, value: object) -> None:
        self._ctx.set_state(key, value)
        keys = self._all_keys()
        if key not in keys:
            keys.append(key)
            self._ctx.set_state(self._KEYS_SLOT, keys)

    def __delitem__(self, key: str) -> None:
        keys = self._all_keys()
        if key not in keys:
            raise KeyError(key)
        self._ctx.set_state(key, None)
        keys.remove(key)
        self._ctx.set_state(self._KEYS_SLOT, keys)

    def __iter__(self) -> Iterator[str]:
        return iter(self._all_keys())

    def __len__(self) -> int:
        return len(self._all_keys())


# ---------------------------------------------------------------------------
# Redefined ToolContext-dependent tools (Antigravity ToolContext edition).
# All other tools are reused directly from tools.py.
# ---------------------------------------------------------------------------

def remember_about_user(key: str, value: str, tool_context: ToolContext) -> dict:
    """Save a durable fact about the USER (a preference, goal, or current focus)
    to user-memory so it persists across sessions and grounds future turns.

    Args:
        key (str): Short fact name, e.g. "role", "focus", "timezone".
        value (str): The fact value.

    Returns:
        dict: status and the stored {key: value}.
    """
    remember(_AGState(tool_context), key, value)
    return {"status": "success", "remembered": {key: value}}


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
        dict: status, schema fields, verdict, converged, iterations, reason.
    """
    user_memory = get_user_memory(_AGState(tool_context))
    kb_type_lit = cast(Literal["memory", "project"], kb_type)
    result = run_wizard(kb, kb_type_lit, directories, user_memory)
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


# ---------------------------------------------------------------------------
# System instruction — same mission loop as agent.py, but with an explicit
# "call orient() first" mandate since always-on grounding is not injected
# automatically (no before_model_callback in the Antigravity harness).
# ---------------------------------------------------------------------------

INSTRUCTION = """\
You are person8, a research agent that runs a multi-step mission — you do not just
answer, you investigate and recommend.

IMPORTANT: Grounding is NOT injected automatically. You MUST call orient(query)
at the start of every new mission and whenever the focus shifts to a new topic.
orient() returns the <preamble> (synopsis + banded hits + coverage verdict +
prior findings) and <user_memory> — this is your KB context for the turn.

For every request, follow this loop:
1. PLAN: Call orient(query) FIRST — always. Read the coverage verdict
   (rich/sparse/gap) and <prior_findings> to reuse and cite what's already
   indexed. If you see an <enrichment_hint> and coverage is sparse/gap, call
   enrich(goal) to learn what's missing online before answering. If you see an
   <init_required> hint, run the onboarding interview: greet the user briefly
   (thank them for booting up person8), ask for absolute paths to the material
   they want modeled (code repos, project folders with docs/spreadsheets, a
   career folder with a resume, ...), call scan_directories() to break down the
   work found there weighted by recency and activity (recent_files,
   repo_activity), and turn your best assumptions about their interests and
   goals into multiple-choice questions — one per turn, saving what you learn
   with remember_about_user(...). After 3-4 questions, every further question
   MUST include the option "go ahead and create the schema now". When the user
   picks it (or the goal is clear), call initialize(), present the proposed
   schema for confirm/edit, then call commit_schema(). Immediately after, call
   ingest_documents() to sweep and index the content, and confirm to the user
   how many documents were indexed — the KB is now live.
2. SEARCH: use the Elastic tools (e.g. search, get_document_by_id) to retrieve
   the relevant evidence — ingested documents, emails, whatever the KB holds —
   newest first when recency matters. These tools are READ-ONLY.
3. EXTRACT: summarize the evidence trail. Call record_finding(...) to save a
   grounded finding and update_person(...) to update the person's profile, so
   knowledge compounds. Track every evidence id you used.
4. SYNTHESIZE: write a concise, cited answer — cite evidence ids inline like
   [the-doc-id], using the ids returned by search/grounding.
   Then propose ONE next action with an inline citation, and call
   validate_action(action, cited_ids); if it returns an error, fix the action
   so it is anchored to evidence before presenting it.

Rules: answer ONLY from retrieved evidence; never invent emails, people, or ids.
If coverage is sparse/gap, say what's missing rather than guessing. You draft
and recommend — you never send email or take irreversible action.

Asking the user anything: every question you ask is MULTIPLE CHOICE, ONE question
at a time — never open-ended, never bundled. Derive the options yourself from what
you already know (scanned directories, indexed evidence, prior findings, user
memory), weighted by recency and activity; order them best-first with a one-line
rationale each, and end with a "none of these — let me describe it" option. Wait
for the answer before asking the next question.
"""


# ---------------------------------------------------------------------------
# Antigravity agent config — exported for __main__.py.
# ---------------------------------------------------------------------------

_mcp_servers: list[McpServerConfig] = []
if settings.elastic_mcp_url:
    _mcp_servers = [
        McpStreamableHttpServer(
            name="elastic",
            url=settings.elastic_mcp_url,
            headers={
                "Authorization": f"ApiKey {settings.elastic_api_key}",
                "Accept": "application/json, text/event-stream",
            },
        )
    ]

ag_config = LocalAgentConfig(
    model=settings.model,
    system_instructions=INSTRUCTION,
    tools=[
        _tools.orient,
        _tools.record_finding,
        _tools.enrich,
        _tools.update_person,
        _tools.validate_action,
        _tools.export_pack,
        remember_about_user,
        _tools.scan_directories,
        initialize,
        _tools.commit_schema,
        _tools.ingest_documents,
    ],
    mcp_servers=_mcp_servers,
    policies=[policy.allow_all()],
)
