"""TUI brand mark — person8 lockup in dark palette."""

from __future__ import annotations

from textual.widgets import Static

# One bold blue "8" — the digit is the mark.
_COMPACT = "[bold #0071e3]8[/bold #0071e3]  [#86868b]person8[/]"


class BrandMark(Static):
    """Figure-8 brand mark — compact single-line status-bar form."""

    DEFAULT_CSS = """
    BrandMark {
        width: auto;
        background: transparent;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(_COMPACT, **kwargs)
