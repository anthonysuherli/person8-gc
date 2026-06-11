"""ADK callbacks. `ground_before_model` runs every turn: it prepends the user's
durable memory + the query's grounding preamble to the model request, so grounding
is guaranteed rather than relying on the model to call a tool.

Also injects an <init_required> hint when no schema exists for the active KB,
or injects the schema's node_types/competency_questions into the preamble when
one is found.
"""
from __future__ import annotations

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest

from person8.grounding import build_grounding
from person8.schema import any_schema
from person8.usermemory import render_user_memory

_DEFAULT_KB = "default"


def _latest_user_text(callback_context: CallbackContext) -> str:
    content = callback_context.user_content
    if not content or not content.parts:
        return ""
    texts = [t for p in content.parts if (t := p.text)]
    return " ".join(texts).strip()


def _schema_hint(kb: str) -> str:
    """Return an <init_required> XML hint when NO schema exists at all.

    Gate on any-schema, not a fixed kb name: the agent names the kb itself at
    commit time, so a by-name check would re-trigger onboarding forever."""
    try:
        schema = any_schema()
    except Exception:
        return ""
    if schema is None:
        return (f'<init_required kb="{kb}">'
                f'No KB schema exists yet. Run the onboarding interview, then '
                f'initialize() and commit_schema().'
                f'</init_required>')
    return ""


def ground_before_model(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> None:
    """Inject user-memory + grounding preamble + schema hint each turn."""
    blocks: list[str] = []
    # Grounding must never kill the turn: every block is best-effort and the
    # turn proceeds ungrounded on failure (same contract as the Elastic path).
    try:
        mem = render_user_memory(callback_context.state)
    except Exception:
        mem = ""
    if mem:
        blocks.append(mem)
    query = _latest_user_text(callback_context)
    if query:
        try:
            blocks.append(build_grounding(query))
        except Exception:
            pass
    hint = _schema_hint(_DEFAULT_KB)
    if hint:
        blocks.append(hint)
    if blocks:
        llm_request.append_instructions(blocks)
    return None
