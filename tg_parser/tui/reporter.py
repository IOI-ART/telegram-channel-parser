from __future__ import annotations

from ..fetcher import SyncResult


class TuiProgressReporter:
    """ProgressReporter for TUI: updates ChannelProgressRow widget.

    Implements the duck-typed interface of tg_parser.fetcher.ProgressReporter.
    """

    def __init__(self, row) -> None:
        self._row = row
        self._count = 0

    def on_start(self, channel: str, title: str) -> None:
        self._row.set_status("идёт...")

    def on_message(self, msg_id: int) -> None:
        self._count += 1
        self._row.advance()

    def on_flood_wait(self, seconds: int) -> None:
        self._row.set_status(f"FloodWait {seconds}с")

    def on_finish(self, result: SyncResult) -> None:
        self._row.set_status(
            f"готово: saved={result.saved}, skipped={result.skipped}"
            + (f", errors={result.errors}" if result.errors else "")
        )
        self._row.mark_done()
