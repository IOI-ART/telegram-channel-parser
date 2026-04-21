from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import ProgressBar, Static


class ChannelProgressRow(Horizontal):
    """Single channel progress row on SyncRunScreen: name, bar, status."""

    DEFAULT_CSS = """
    ChannelProgressRow {
        height: 3;
        padding: 0 1;
    }
    ChannelProgressRow .name {
        width: 30;
        content-align: left middle;
    }
    ChannelProgressRow ProgressBar {
        width: 1fr;
    }
    ChannelProgressRow .status {
        width: 28;
        content-align: right middle;
        color: $text-muted;
    }
    """

    def __init__(self, ref: str | int, title: str) -> None:
        super().__init__()
        self._ref = ref
        self._title = title

    def compose(self) -> ComposeResult:
        yield Static(self._title, classes="name")
        # total=None → indeterminate bar: we rarely know the final count in advance
        yield ProgressBar(total=None, show_eta=False, show_percentage=False)
        yield Static("ждёт...", classes="status")

    def advance(self, step: int = 1) -> None:
        bar = self.query_one(ProgressBar)
        bar.advance(step)

    def set_status(self, text: str) -> None:
        self.query(".status").first(Static).update(text)

    def mark_done(self) -> None:
        # After on_finish the bar freezes at accumulated progress; the "done" indicator
        # can be highlighted via CSS in the future, for now only the status changes.
        self.add_class("done")
