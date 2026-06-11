"""Synthesis discipline: citation formatting + suggested-action anchoring.

The agent writes the answer; these helpers enforce the spec's rule that every
suggested action must be anchored to a cited evidence id.
"""
from __future__ import annotations

import re

_CITE = re.compile(r"\[(em-[\w-]+|fnd-[\w-]+|[\w-]+)\]")


def format_citation(hit: dict) -> str:
    subject = hit.get("source", {}).get("subject") or hit.get("source", {}).get("person") or ""
    return f"[{hit['id']}: {subject}]".replace(": ]", "]")


def check_action_anchored(action: str, cited_ids: set[str]) -> tuple[bool, str]:
    found = set(_CITE.findall(action))
    if not found:
        return False, "Suggested action must anchor to a cited evidence id, e.g. '... [doc-id]'."
    unknown = found - cited_ids
    if unknown:
        return False, f"Action cites unknown id(s): {', '.join(sorted(unknown))}."
    return True, ""
