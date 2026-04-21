from __future__ import annotations

import asyncio
import logging

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static

from ...fetcher import sync_channel
from ..reporter import TuiProgressReporter
from ..widgets.channel_progress import ChannelProgressRow

log = logging.getLogger(__name__)


class SyncRunScreen(Screen):
    """Runs sync_channel for a list of refs; shows progress and log."""

    DEFAULT_CSS = """
    SyncRunScreen VerticalScroll.rows {
        height: 1fr;
        border: round $primary;
    }
    SyncRunScreen Static.title {
        text-style: bold;
        padding: 1 2;
    }
    SyncRunScreen Static#summary {
        padding: 0 2;
        color: $text-muted;
    }
    SyncRunScreen Horizontal.buttons {
        height: 3;
        align: right middle;
    }
    SyncRunScreen Horizontal.buttons Button {
        margin-left: 2;
    }
    """

    BINDINGS = [
        ("ctrl+c", "cancel_run", "Отмена"),
        ("escape", "close_when_done", "Закрыть"),
    ]

    def __init__(self, params) -> None:  # params: SyncParams
        super().__init__()
        self._params = params
        self._rows: dict[str, ChannelProgressRow] = {}
        self._task: asyncio.Task | None = None
        self._done = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(self._describe_mode(), classes="title")
        yield VerticalScroll(classes="rows")
        yield Static("", id="summary")
        yield Horizontal(
            Button("Отмена", id="cancel", variant="warning"),
            Button("Закрыть", id="close", disabled=True, variant="primary"),
            classes="buttons",
        )
        yield Footer()

    def _describe_mode(self) -> str:
        m = self._params.mode
        if m.all_history:
            mode_s = "вся история"
        elif m.since:
            mode_s = f"с {m.since.date().isoformat()}"
        elif m.date_from or m.date_to:
            lo = m.date_from.date().isoformat() if m.date_from else "-"
            hi = m.date_to.date().isoformat() if m.date_to else "-"
            mode_s = f"диапазон {lo}…{hi}"
        else:
            mode_s = "инкрементально"
        media_s = "—" if not self._params.media_filter else ",".join(sorted(self._params.media_filter))
        flags = []
        if self._params.force:
            flags.append("force")
        if self._params.dry_run:
            flags.append("dry-run")
        flags_s = (" · " + ",".join(flags)) if flags else ""
        return f"Режим: {mode_s} · медиа: {media_s}{flags_s}"

    def on_mount(self) -> None:
        rows = self.query_one(VerticalScroll)
        for ref in self._params.refs:
            row = ChannelProgressRow(ref=ref, title=str(ref))
            self._rows[str(ref)] = row
            rows.mount(row)
        self._task = asyncio.create_task(self._run_all_guarded())

    async def _run_all_guarded(self) -> None:
        """Outer wrapper: surface any unhandled error instead of silently dying.

        Without this, failures before the first sync_channel call (bad
        credentials, connect error, empty refs) would leave the screen stuck
        with the "Закрыть" button disabled.
        """
        try:
            await self._run_all()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("SyncRunScreen: необработанная ошибка %s", e)
            self._fatal_error(str(e))

    async def _run_all(self) -> None:
        if not self._params.refs:
            self._fatal_error("Нет каналов для синхронизации.")
            return
        client = await self.app.ensure_client()
        state = self.app.state
        total_saved = 0
        total_skipped = 0
        failed: list[str] = []
        try:
            for ref in self._params.refs:
                row = self._rows.get(str(ref))
                if row is None:
                    log.warning("SyncRunScreen: нет строки для ref=%r", ref)
                    continue
                reporter = TuiProgressReporter(row)
                try:
                    res = await sync_channel(
                        client,
                        ref,
                        state,
                        self._params.mode,
                        self._params.media_filter,
                        force=self._params.force,
                        dry_run=self._params.dry_run,
                        progress=reporter,
                    )
                    total_saved += res.saved
                    total_skipped += res.skipped
                except asyncio.CancelledError:
                    row.set_status("отменено")
                    raise
                except Exception as e:
                    log.exception("Канал %s: ошибка %s", ref, e)
                    failed.append(str(ref))
                    row.set_status(f"ошибка: {e}")
        except asyncio.CancelledError:
            self._finalize(total_saved, total_skipped, failed, cancelled=True)
            raise
        finally:
            try:
                state.save()
            except Exception:
                log.exception("Не удалось сохранить state после sync")
        self._finalize(total_saved, total_skipped, failed, cancelled=False)

    def _fatal_error(self, message: str) -> None:
        """Abort: show the error in summary and release the 'Close' button."""
        self._done = True
        try:
            self.query_one("#summary", Static).update(f"Ошибка: {message}")
            self.query_one("#cancel", Button).disabled = True
            self.query_one("#close", Button).disabled = False
        except Exception:
            log.exception("Не удалось отрисовать fatal_error в SyncRunScreen")

    def _finalize(self, saved: int, skipped: int, failed: list[str], *, cancelled: bool) -> None:
        self._done = True
        suffix = " (отменено)" if cancelled else ""
        fail_s = f", failed={len(failed)}" if failed else ""
        self.query_one("#summary", Static).update(
            f"Итого: saved={saved}, skipped={skipped}{fail_s}{suffix}"
        )
        self.query_one("#cancel", Button).disabled = True
        self.query_one("#close", Button).disabled = False

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.action_cancel_run()
        elif event.button.id == "close":
            self.dismiss(None)

    def action_cancel_run(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()

    def action_close_when_done(self) -> None:
        if self._done:
            self.dismiss(None)
