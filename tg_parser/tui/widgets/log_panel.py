from __future__ import annotations

from textual.widgets import RichLog


class LogPanel(RichLog):
    """RichLog for receiving logger messages (connected via TuiLogHandler)."""

    DEFAULT_CSS = """
    LogPanel {
        border: round $primary;
        height: 1fr;
        min-height: 6;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(highlight=True, markup=True, wrap=False, **kwargs)
