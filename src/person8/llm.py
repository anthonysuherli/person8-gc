"""Shared Gemini client, constructed BEFORE Elasticsearch ever loads.

The ES transport modifies global httpx state in a way that breaks
`genai.Client()` instances constructed afterwards (observed live: the agent's
interview turns worked but the wizard's lazily-created client failed every
call). The invariant is enforced structurally: `elastic.py` imports this
module first, so by the time any ES client exists, the Gemini client does too.

No credentials in the environment must not crash the import (tests, misconfig)
— `gemini()` returns None and every caller degrades to its no-model path.
"""
from __future__ import annotations

from google import genai as _genai

try:
    _client = _genai.Client()
except Exception:
    _client = None


def gemini() -> "_genai.Client | None":
    """The process-wide Gemini client; None when no credentials exist."""
    return _client
