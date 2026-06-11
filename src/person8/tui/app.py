"""person8 KB TUI — Textual application entry point.

    startup ──► MainScreen

Palette: light — #ffffff canvas, #0071e3 accent, #1d1d1f text.
"""

from __future__ import annotations

from textual.app import App


class Person8TUI(App):
    """Three-pane KB explorer: browse indices, inspect findings/profiles/emails."""

    TITLE = "person8"
    DARK = False

    CSS = """
    /* ── Global ─────────────────────────────────── */
    Screen {
        background: #ffffff;
        color: #1d1d1f;
    }

    /* ── Panel headers ──────────────────────────── */
    .panel-header {
        height: 1;
        background: #f5f5f7;
        color: #6e6e73;
        text-style: bold;
        padding: 0 1;
        border-bottom: tall #d2d2d7;
    }

    /* ── Layout containers ──────────────────────── */
    #main-area {
        height: 1fr;
    }

    #sidebar-wrap {
        width: 18;
        border-right: tall #d2d2d7;
    }

    #center-wrap {
        width: 3fr;
        border-right: tall #d2d2d7;
    }

    #detail-wrap {
        width: 2fr;
    }

    /* ── Status bar ─────────────────────────────── */
    #status-bar {
        dock: bottom;
        height: 1;
        background: #f5f5f7;
        border-top: tall #d2d2d7;
    }

    #brand {
        width: 14;
        padding: 0 1;
        color: #6e6e73;
    }

    #status {
        width: 1fr;
        padding: 0 1;
        color: #6e6e73;
    }

    /* ── Index list (sidebar) ───────────────────── */
    IndexList {
        background: #ffffff;
        color: #1d1d1f;
        height: 1fr;
        scrollbar-background: #ffffff;
        scrollbar-color: #d2d2d7;
        scrollbar-color-active: #0071e3;
    }

    IndexList Label {
        color: #1d1d1f;
        background: transparent;
    }

    IndexList > ListItem {
        height: 1;
        padding: 0 2;
        background: #ffffff;
        color: #1d1d1f;
    }

    IndexList > ListItem:hover {
        background: #e8e8ed;
        color: #1d1d1f;
    }

    IndexList > ListItem.--highlight {
        background: #d6e8ff;
        border-left: tall #0071e3;
        color: #1d1d1f;
    }

    /* ── Items list (center) ────────────────────── */
    ItemsList {
        background: #ffffff;
        color: #1d1d1f;
        height: 1fr;
        scrollbar-background: #ffffff;
        scrollbar-color: #d2d2d7;
        scrollbar-color-active: #0071e3;
    }

    ItemsList ListItem {
        height: auto;
        padding: 1 2;
        background: #ffffff;
        border-bottom: dashed #d2d2d7;
    }

    ItemsList ListItem:hover {
        background: #e8e8ed;
    }

    ItemsList ListItem.--highlight {
        background: #d6e8ff;
        border-left: tall #0071e3;
    }

    /* ── Detail panel ───────────────────────────── */
    DetailPanel {
        background: #ffffff;
        padding: 0 1;
        scrollbar-background: #ffffff;
        scrollbar-color: #d2d2d7;
        scrollbar-color-active: #0071e3;
    }

    /* ── Loading indicator ──────────────────────── */
    LoadingIndicator {
        background: #ffffff;
        color: #0071e3;
    }

    /* ── Scrollbars ─────────────────────────────── */
    ScrollBar {
        background: #ffffff;
    }

    ScrollBar > .scrollbar--bar {
        color: #d2d2d7;
    }

    ScrollBar > .scrollbar--bar-hover {
        color: #aeaeb2;
    }
    """

    async def on_mount(self) -> None:
        from person8.tui.screens.main import MainScreen

        await self.push_screen(MainScreen())
