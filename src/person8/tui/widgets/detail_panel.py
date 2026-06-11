"""Right panel — detail view for a selected finding, profile, or email.

Rich markup (colours, bold, dim) throughout for dark visual hierarchy.
All content goes into a single Static widget updated via .update().
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

_C_TEXT = "#1d1d1f"
_C_DIM = "#6e6e73"
_C_BLUE = "#0071e3"
_C_GREEN = "#1c8c3e"
_C_AMBER = "#c45c00"
_C_RED = "#c5221f"

_RULE = f"[{_C_DIM}]{'─' * 48}[/]"
_PLACEHOLDER = f"[{_C_DIM}]  select an item to inspect[/]"


class DetailPanel(VerticalScroll):
    """Scrollable panel that renders a finding, profile, or email."""

    DEFAULT_CSS = """
    DetailPanel {
        width: 1fr;
        padding: 0 1;
    }
    DetailPanel Static {
        background: transparent;
        color: #1d1d1f;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static(_PLACEHOLDER, id="detail-body")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show_item(self, item: dict, item_type: str) -> None:
        if item_type == "findings":
            self._show_finding(item)
        elif item_type == "profiles":
            self._show_profile(item)
        elif item_type == "emails":
            self._show_email(item)

    def clear(self) -> None:
        self.query_one("#detail-body", Static).update(_PLACEHOLDER)

    # ------------------------------------------------------------------
    # Per-type renderers
    # ------------------------------------------------------------------

    def _show_finding(self, f: dict) -> None:
        title = f.get("title") or "(untitled)"
        person = f.get("person") or "—"
        valid_at = (f.get("valid_at") or "")[:19] or "—"
        created_at = (f.get("created_at") or "")[:19] or "—"
        source_ids = ", ".join(f.get("source_ids") or []) or "—"
        content = f.get("content") or ""

        parts = [
            f"[bold {_C_TEXT}]{title}[/]",
            "",
            f"[{_C_DIM}]person[/]  {person}",
            f"[{_C_DIM}]valid_at[/]  {valid_at}   [{_C_DIM}]created_at[/]  {created_at}",
            f"[{_C_DIM}]sources[/]  [{_C_DIM}]{source_ids}[/]",
        ]

        if content:
            parts += ["", _RULE, "", f"[bold {_C_DIM}]CONTENT[/]", "", content]

        self._update(parts)

    def _show_profile(self, p: dict) -> None:
        name = p.get("person") or "(unnamed)"
        role = p.get("role") or "—"
        updated_at = (p.get("updated_at") or "")[:19] or "—"
        summary = p.get("summary") or ""
        open_threads = p.get("open_threads") or ""

        parts = [
            f"[bold {_C_TEXT}]{name}[/]",
            "",
            f"[{_C_DIM}]role[/]  {role}",
            f"[{_C_DIM}]updated_at[/]  {updated_at}",
        ]

        if summary:
            parts += ["", _RULE, "", f"[bold {_C_DIM}]SUMMARY[/]", "", summary]

        if open_threads:
            parts += ["", _RULE, "", f"[bold {_C_DIM}]OPEN THREADS[/]", "", open_threads]

        self._update(parts)

    def _show_email(self, e: dict) -> None:
        subject = e.get("subject") or "(no subject)"
        sender = e.get("from") or "—"
        to = e.get("to")
        if isinstance(to, list):
            to_str = ", ".join(to)
        else:
            to_str = str(to) if to else "—"
        date = (e.get("date") or "")[:19] or "—"
        thread_id = e.get("thread_id") or "—"
        body = e.get("body") or ""

        parts = [
            f"[bold {_C_TEXT}]{subject}[/]",
            "",
            f"[{_C_DIM}]from[/]  {sender}",
            f"[{_C_DIM}]to[/]    {to_str}",
            f"[{_C_DIM}]date[/]  {date}   [{_C_DIM}]thread[/]  {thread_id}",
        ]

        if body:
            parts += ["", _RULE, "", f"[bold {_C_DIM}]BODY[/]", "", body]

        self._update(parts)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _update(self, parts: list[str]) -> None:
        self.query_one("#detail-body", Static).update("\n".join(parts))
        self.scroll_home(animate=False)
