"""User-memory tier (the assistant's self/relationship model).

Pure helpers over an ADK `State`-like mapping. User-memory lives in the `user:`
scope, which the session service persists across sessions for a given user. No IO
here — the mapping is passed in (a session `State` or a plain dict in tests).
"""
from __future__ import annotations

from collections.abc import Mapping, MutableMapping

# Mirrors google.adk.sessions.state.State.USER_PREFIX (kept local to stay IO-free).
USER_PREFIX = "user:"


def remember(state: MutableMapping[str, object], key: str, value: object) -> None:
    """Write a durable user-memory fact (prefs, goals, current focus)."""
    state[f"{USER_PREFIX}{key}"] = value


def get_user_memory(state: Mapping[str, object]) -> dict[str, object]:
    """Return the `user:` scope as a plain dict, prefix-stripped."""
    # ADK's State is not a Mapping — no .items(); it exposes to_dict() instead.
    items = state.to_dict() if hasattr(state, "to_dict") else dict(state)
    return {k[len(USER_PREFIX):]: v for k, v in items.items() if k.startswith(USER_PREFIX)}


def render_user_memory(state: Mapping[str, object]) -> str:
    """Render the user-memory block for preamble injection; "" if none."""
    mem = get_user_memory(state)
    if not mem:
        return ""
    lines = "\n".join(f"- {k}: {v}" for k, v in sorted(mem.items()))
    return f"<user_memory>\n{lines}\n</user_memory>"
