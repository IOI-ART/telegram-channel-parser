from __future__ import annotations

import logging

from textual.widgets import RichLog


class TuiLogHandler(logging.Handler):
    """Writes logger events to a RichLog widget.

    Registered in app.on_mount() on the `tg_parser` logger (not root — to avoid
    pulling noise from telethon). Removed in app.on_unmount().
    """

    def __init__(self, rich_log: RichLog) -> None:
        super().__init__()
        self._rich_log = rich_log
        self.setFormatter(
            logging.Formatter(fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
                              datefmt="%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            # textual app and fetcher run in the same asyncio loop —
            # direct write is correct; if sync is ever moved to a thread,
            # switch to app.call_from_thread.
            self._rich_log.write(msg)
        except Exception:
            self.handleError(record)
