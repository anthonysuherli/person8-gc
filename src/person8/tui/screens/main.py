"""Main three-pane screen.

IndexList.IndexSelected ──► _load_index() ──► ItemsList
ItemsList.ItemSelected  ──► DetailPanel.show_item()

Layout: sidebar(IndexList) | center(ItemsList) | detail(DetailPanel)

┌──────────────────────────────────────────────────────────────┐
│ INDICES     │ FINDINGS (23)         │ DETAIL                 │
│  Findings   │  [card list]          │  [item detail]         │
│  Profiles   │                       │                        │
│  Emails     │                       │                        │
├─────────────┴───────────────────────┴────────────────────────┤
│  8  person8  ·  ● rich  ·  findings: 23  ·  profiles: 4    │
└──────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Label

from person8.tui.widgets.brand_mark import BrandMark
from person8.tui.widgets.detail_panel import DetailPanel
from person8.tui.widgets.index_list import IndexList
from person8.tui.widgets.items_list import ItemsList


class MainScreen(Screen):
    """Root screen: index selector sidebar, item list, detail panel."""

    BINDINGS = [
        ("r", "refresh", "Refresh"),
        ("question_mark", "show_help", "Cheat sheet"),
        ("h", "show_help", "Cheat sheet"),
        ("q", "app.quit", "Quit"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._current_index: str = "findings"
        self._counts: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Compose
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Horizontal(id="main-area"):
            with Vertical(id="sidebar-wrap"):
                yield Label("INDICES", classes="panel-header")
                yield IndexList(id="sidebar")
            with Vertical(id="center-wrap"):
                yield Label("FINDINGS", id="center-header", classes="panel-header")
                yield ItemsList(id="items")
            with Vertical(id="detail-wrap"):
                yield Label("DETAIL", classes="panel-header")
                yield DetailPanel(id="detail")
        with Horizontal(id="status-bar"):
            yield BrandMark(id="brand")
            yield Label("loading…", id="status")

    async def on_mount(self) -> None:
        from person8.tui import data

        self._set_status("initializing…")
        await data.ensure_seeded()
        await self._load_index("findings")

    # ------------------------------------------------------------------
    # Index selection
    # ------------------------------------------------------------------

    @on(IndexList.IndexSelected)
    async def on_index_selected(self, event: IndexList.IndexSelected) -> None:
        self._current_index = event.index_key
        self.query_one("#detail", DetailPanel).clear()
        await self._load_index(event.index_key)

    async def _load_index(self, index_key: str) -> None:
        from person8.tui import data

        self._set_status(f"loading {index_key}…")
        self._set_center_header(index_key, loading=True)
        self.query_one("#items", ItemsList).clear()

        try:
            if index_key == "findings":
                items, counts = await asyncio.gather(
                    data.list_findings(),
                    data.index_counts(),
                )
                self._counts = counts
            elif index_key == "profiles":
                items, counts = await asyncio.gather(
                    data.list_profiles(),
                    data.index_counts(),
                )
                self._counts = counts
            else:  # emails
                items, counts = await asyncio.gather(
                    data.list_emails(),
                    data.index_counts(),
                )
                self._counts = counts
        except Exception as exc:
            self._set_status(f"[red]error: {exc}[/red]")
            self._set_center_header(index_key)
            return

        self.query_one("#items", ItemsList).load(items, index_key)
        self._set_center_header(index_key, count=len(items))
        self._update_status()

    # ------------------------------------------------------------------
    # Item selection → detail
    # ------------------------------------------------------------------

    @on(ItemsList.ItemSelected)
    def on_item_selected(self, event: ItemsList.ItemSelected) -> None:
        self.query_one("#detail", DetailPanel).show_item(event.item, event.item_type)

    # ------------------------------------------------------------------
    # Key actions
    # ------------------------------------------------------------------

    async def action_refresh(self) -> None:
        await self._load_index(self._current_index)

    async def action_show_help(self) -> None:
        from person8.tui.screens.help import HelpScreen

        await self.app.push_screen(HelpScreen())

    # ------------------------------------------------------------------
    # UI helpers
    # ------------------------------------------------------------------

    def _set_center_header(
        self, index_key: str, *, loading: bool = False, count: int | None = None
    ) -> None:
        label = index_key.upper()
        if loading:
            text = f"[dim]{label} — loading…[/dim]"
        elif count is not None:
            text = f"[bold]{label}[/bold] [dim]({count})[/dim]"
        else:
            text = f"[dim]{label}[/dim]"
        self.query_one("#center-header", Label).update(text)

    def _set_status(self, text: str) -> None:
        self.query_one("#status", Label).update(text)

    def _update_status(self) -> None:
        from person8.config import settings

        fc = self._counts.get(settings.findings_index, 0)
        pc = self._counts.get(settings.profiles_index, 0)
        ec = self._counts.get(settings.emails_index, 0)

        if fc == 0:
            cov = "[#c5221f]●[/] gap"
        elif fc >= 10:
            cov = "[#1c8c3e]●[/] rich"
        else:
            cov = "[#c45c00]●[/] sparse"

        self._set_status(
            f"{cov}  ·  [dim]findings:[/dim] {fc}"
            f"  ·  [dim]profiles:[/dim] {pc}"
            f"  ·  [dim]emails:[/dim] {ec}"
            f"  [dim]  ?=help  q=quit[/dim]"
        )
