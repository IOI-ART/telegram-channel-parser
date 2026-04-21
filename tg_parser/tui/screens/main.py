from __future__ import annotations

import logging

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, Label, ListItem, ListView

from ...channels import load_from_txt, remove_from_txt
from ...state import ChannelState, State
from ..widgets.channel_details import ChannelDetails
from ..widgets.log_panel import LogPanel

log = logging.getLogger(__name__)


class MainScreen(Screen):
    """Main dashboard: channel list on the left, details on the right, logs at the bottom."""

    DEFAULT_CSS = """
    MainScreen Horizontal.top {
        height: 1fr;
    }
    MainScreen ListView {
        width: 40;
        border: round $primary;
    }
    MainScreen .right {
        width: 1fr;
    }
    MainScreen ChannelDetails {
        height: 1fr;
    }
    MainScreen Label.empty {
        padding: 1 2;
        color: $text-muted;
    }
    """

    BINDINGS = [
        ("p", "pick_channels", "Выбрать из подписок"),
        ("a", "add_channel", "Добавить вручную"),
        ("d", "delete_channel", "Удалить"),
        ("s", "sync", "Синк (настройки → F5)"),
        ("r", "refresh", "Обновить"),
        ("q", "quit_app", "Выход"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._state: State = State.load()
        self._refs_order: list[str] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield Horizontal(
            ListView(id="channels"),
            Vertical(
                ChannelDetails(id="details"),
                classes="right",
            ),
            classes="top",
        )
        yield LogPanel(id="log_panel")
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_channels()
        # LogPanel is already in the tree — attach the logger handler.
        if hasattr(self.app, "attach_log_handler"):
            self.app.attach_log_handler()

    def refresh_channels(self) -> None:
        self._state = State.load()
        lv = self.query_one("#channels", ListView)
        lv.clear()
        self._refs_order = []

        # Synced channels: already present in state.json.
        synced = list(self._state.channels.values())
        synced.sort(key=lambda c: (c.last_synced_at or "", c.ref), reverse=True)

        # Pending channels: live in channels.txt but haven't been synced yet.
        # Without this, newly picked/added channels would be invisible on the
        # main list until the first successful sync.
        pending_refs = self._pending_refs_from_txt()

        if not synced and not pending_refs:
            lv.append(ListItem(Label(
                "Список пуст — нажмите [b]p[/b] или [b]a[/b]", classes="empty",
            )))
            self.query_one("#details", ChannelDetails).show(None)
            return

        for ch in synced:
            lv.append(ListItem(Label(f"{ch.title or ch.ref}")))
            self._refs_order.append(ch.ref)

        for ref in pending_refs:
            lv.append(ListItem(Label(f"[dim]{ref}  (не синхронизирован)[/dim]")))
            self._refs_order.append(str(ref))

        lv.index = 0
        self._update_details(0)

    def _pending_refs_from_txt(self) -> list[str | int]:
        """Refs from channels.txt that have no matching entry in state."""
        try:
            refs = load_from_txt()
        except Exception:
            log.exception("Не удалось прочитать channels.txt")
            return []
        known = set(self._state.channels.keys())
        pending: list[str | int] = []
        for ref in refs:
            if self._match_state_key(ref, known) is None:
                pending.append(ref)
        return pending

    @staticmethod
    def _match_state_key(ref: str | int, known: set[str]) -> str | None:
        """Return the state-key that corresponds to `ref`, or None if no match.

        state uses `@username` verbatim or `str(entity.id)` (positive id, no -100
        prefix). channels.txt may store either `-100<id>` or raw id. Cover both.
        """
        if isinstance(ref, str):
            return ref if ref in known else None
        # numeric
        variants = {str(ref)}
        if ref > 0:
            variants.add(str(-1000000000000 - ref))
        elif ref < -1000000000000:
            variants.add(str(-(ref + 1000000000000)))
        for v in variants:
            if v in known:
                return v
        return None

    def _update_details(self, index: int | None) -> None:
        details = self.query_one("#details", ChannelDetails)
        if index is None or index < 0 or index >= len(self._refs_order):
            details.show(None)
            return
        ref = self._refs_order[index]
        ch: ChannelState | None = self._state.channels.get(ref)
        if ch is None:
            # Pending channel from channels.txt — show a minimal placeholder
            # so the user sees that it's queued but not yet synced.
            ch = ChannelState(ref=ref, title=ref)
        details.show(ch)

    def _selected_ref(self) -> str | None:
        lv = self.query_one("#channels", ListView)
        idx = lv.index
        if idx is None or idx < 0 or idx >= len(self._refs_order):
            return None
        return self._refs_order[idx]

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        lv = self.query_one("#channels", ListView)
        self._update_details(lv.index)

    def action_refresh(self) -> None:
        self.refresh_channels()

    def action_quit_app(self) -> None:
        self.app.exit()

    def action_pick_channels(self) -> None:
        from .pick import PickScreen

        async def _after_pick(added: int | None) -> None:
            if added:
                self.refresh_channels()

        self.app.push_screen(PickScreen(), _after_pick)

    def action_add_channel(self) -> None:
        from .add_channel import AddChannelScreen

        async def _after_add(added: int | None) -> None:
            if added:
                self.refresh_channels()

        self.app.push_screen(AddChannelScreen(), _after_add)

    def action_delete_channel(self) -> None:
        ref = self._selected_ref()
        if ref is None:
            return
        ch = self._state.channels.get(ref)
        title = ch.title if (ch and ch.title) else ref

        from .confirm import ConfirmScreen

        async def _after_confirm(confirmed: bool | None) -> None:
            if not confirmed:
                return
            self._delete_channel(ref)

        message = (
            f"Удалить канал [b]{title}[/b] ({ref})?\n\n"
            "Будут удалены запись в state.json и строка в channels.txt. "
            "Скачанные файлы в data/ останутся нетронутыми."
        )
        self.app.push_screen(
            ConfirmScreen(
                message,
                title="Удалить канал",
                confirm_label="Удалить",
                danger=True,
            ),
            _after_confirm,
        )

    def _delete_channel(self, ref: str) -> None:
        # state.json — remove entry; reload app state to stay in sync.
        state = State.load()
        removed_state = state.channels.pop(ref, None) is not None
        if removed_state:
            try:
                state.save()
            except Exception:
                log.exception("Не удалось сохранить state после удаления %s", ref)
        # Keep app-level state in sync so other screens see the change immediately.
        if hasattr(self.app, "state"):
            try:
                self.app.state.channels.pop(ref, None)
            except Exception:
                pass

        # channels.txt — try both the exact ref and common numeric variants
        # (-100 prefix is added/stripped by different parts of the pipeline).
        targets: list[str | int] = [ref]
        try:
            as_int = int(ref)
            targets.append(as_int)
            # Telethon entity.id is positive; channels.txt often carries the
            # MTProto -100<id> form. Cover both directions.
            if as_int > 0:
                targets.append(-1000000000000 - as_int)
            elif as_int < -1000000000000:
                targets.append(-(as_int + 1000000000000))
        except ValueError:
            pass
        try:
            remove_from_txt(targets)
        except Exception:
            log.exception("Не удалось обновить channels.txt при удалении %s", ref)

        self.refresh_channels()

    def action_sync(self) -> None:
        from .sync_config import SyncConfigScreen

        async def _after_sync(_: object | None) -> None:
            self.refresh_channels()

        self.app.push_screen(SyncConfigScreen(), _after_sync)
