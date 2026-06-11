"""Sidebar: static index selector for Findings / Profiles / Emails.

    IndexList.IndexSelected ──► MainScreen loads the chosen index
"""

from __future__ import annotations

from textual.message import Message
from textual.widgets import Label, ListItem, ListView

_INDICES: list[tuple[str, str]] = [
    ("findings", "Findings"),
    ("profiles", "Profiles"),
    ("emails", "Emails"),
]


class IndexList(ListView):
    """Three-item sidebar: one entry per browsable ES index."""

    DEFAULT_CSS = """
    IndexList {
        height: 1fr;
        background: #080808;
    }
    """

    class IndexSelected(Message):
        """Posted when the user selects an index."""

        def __init__(self, index_key: str) -> None:
            super().__init__()
            self.index_key = index_key

    def on_mount(self) -> None:
        for key, label in _INDICES:
            self.append(ListItem(Label(label), id=f"idx-{key}"))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item_id = event.item.id or ""
        if item_id.startswith("idx-"):
            self.post_message(self.IndexSelected(item_id[4:]))
        event.stop()
