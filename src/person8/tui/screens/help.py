"""Cheat sheet overlay — modal, push/dismiss, toggled by ? or h."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static

_CHEAT = """\
 ╭────────────────────────────────────────────────────────────────────────────╮
 │                        person8 kb · cheat sheet                           │
 ╰────────────────────────────────────────────────────────────────────────────╯

  NAVIGATION                               INDICES
  ─────────────────────────────────        ─────────────────────────────────
  Tab / Shift+Tab  cycle panes             Findings   knowledge distilled
  ↑ / ↓            move cursor             Profiles   per-person summaries
  Enter            select item             Emails     evidence index

  APP                                      COVERAGE SIGNAL (status bar)
  ─────────────────────────────────        ─────────────────────────────────
  r                refresh current index   [#1c8c3e]●[/] rich    ≥10 findings
  ? or h           this cheat sheet        [#c45c00]●[/] sparse  1–9 findings
  q                quit                    [#c5221f]●[/] gap     no findings yet

 ────────────────────────────────────────────────────────────────────────────
  [dim]Press [bold]?[/bold]  [bold]h[/bold]  or  [bold]Esc[/bold] to close[/dim]
"""


class HelpScreen(ModalScreen):
    """Cheat sheet overlay — dismissed by Esc, ? or h."""

    BINDINGS = [
        ("escape", "dismiss", "Close"),
        ("question_mark", "dismiss", "Close"),
        ("h", "dismiss", "Close"),
    ]

    CSS = """
    HelpScreen {
        align: center middle;
    }
    HelpScreen > Static {
        background: #f5f5f7;
        color: #1d1d1f;
        border: tall #0071e3;
        padding: 1 2;
        width: 84;
        height: auto;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static(_CHEAT, markup=True)
