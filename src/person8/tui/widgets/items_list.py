"""Center panel — item list for findings / profiles / emails.

    ItemsList.ItemSelected ──► DetailPanel shows the item
"""

from __future__ import annotations

from textual.message import Message
from textual.widgets import ListItem, ListView, Static


def _card_markup(item: dict, item_type: str) -> str:
    if item_type == "findings":
        title = item.get("title") or "(untitled)"
        person = item.get("person") or ""
        date = (item.get("valid_at") or item.get("created_at") or "")[:10]
        meta = "  ·  ".join(p for p in [person, date] if p)
        return f"[bold]{title}[/bold]\n[dim]{meta or '—'}[/dim]"

    if item_type == "profiles":
        name = item.get("person") or "(unnamed)"
        role = item.get("role") or ""
        snippet = (item.get("summary") or "")[:80]
        meta = "  ·  ".join(p for p in [role, snippet] if p)
        return f"[bold]{name}[/bold]\n[dim]{meta or '—'}[/dim]"

    if item_type == "emails":
        subject = item.get("subject") or "(no subject)"
        sender = item.get("from") or ""
        date = (item.get("date") or "")[:10]
        meta = "  ·  ".join(p for p in [sender, date] if p)
        return f"[bold]{subject}[/bold]\n[dim]{meta or '—'}[/dim]"

    # fallback
    title = item.get("title") or item.get("person") or item.get("subject") or item.get("id") or "?"
    return f"[bold]{title}[/bold]"


class ItemsList(ListView):
    """Generic item list — renders cards for findings, profiles, or emails."""

    class ItemSelected(Message):
        def __init__(self, item_id: str, item: dict, item_type: str) -> None:
            super().__init__()
            self.item_id = item_id
            self.item = item
            self.item_type = item_type

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._rows: list[dict] = []
        self._item_type: str = "findings"

    def load(self, items: list[dict], item_type: str) -> None:
        """Replace cards with new items data."""
        self._rows = items
        self._item_type = item_type
        self.clear()
        if not items:
            self.append(
                ListItem(Static(f"[dim]no {item_type} yet[/dim]"), id="__empty__")
            )
            return
        for item in items:
            self.append(
                ListItem(Static(_card_markup(item, item_type)), id=f"i-{item['id']}")
            )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item_id_raw = event.item.id or ""
        if not item_id_raw.startswith("i-"):
            event.stop()
            return
        item_id = item_id_raw[2:]
        item = next((r for r in self._rows if r["id"] == item_id), None)
        if item:
            self.post_message(
                self.ItemSelected(item_id=item_id, item=item, item_type=self._item_type)
            )
        event.stop()
