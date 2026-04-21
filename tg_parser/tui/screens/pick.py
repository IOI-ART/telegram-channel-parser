from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static
from textual.widgets import SelectionList

from ...channels import append_to_txt, iter_broadcast_dialogs


class PickScreen(Screen):
    """Selection of broadcast channels from user dialogs.

    Dialogs are loaded by the async generator iter_broadcast_dialogs;
    on confirmation — append_to_txt and dismiss(count).
    """

    DEFAULT_CSS = """
    PickScreen Vertical {
        padding: 1 2;
        height: 1fr;
    }
    PickScreen Static.title {
        text-style: bold;
        margin-bottom: 1;
    }
    PickScreen Static#status {
        color: $text-muted;
        margin-bottom: 1;
    }
    PickScreen SelectionList {
        border: round $primary;
        height: 1fr;
    }
    PickScreen Horizontal.buttons {
        height: 3;
        align: right middle;
    }
    PickScreen Horizontal.buttons Button {
        margin-left: 2;
    }
    """

    BINDINGS = [
        ("enter", "confirm", "Добавить выбранные"),
        ("ctrl+a", "select_all", "Выбрать все"),
        ("ctrl+shift+a", "select_none", "Снять все"),
        ("escape", "cancel", "Отмена"),
    ]

    def __init__(self, limit: int = 200) -> None:
        super().__init__()
        self._limit = limit
        self._refs: list[str | int] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield Vertical(
            Static("Выбор каналов из ваших подписок", classes="title"),
            Static("Загружаю диалоги...", id="status"),
            SelectionList[int](id="list"),
            Horizontal(
                Button("Отмена", id="cancel"),
                Button("Добавить выбранные", id="confirm", variant="primary"),
                classes="buttons",
            ),
        )
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._load_dialogs(), exclusive=True)

    async def _load_dialogs(self) -> None:
        client = await self.app.ensure_client()
        sel = self.query_one("#list", SelectionList)
        status = self.query_one("#status", Static)
        idx = 0
        async for ref, title in iter_broadcast_dialogs(client, limit=self._limit):
            self._refs.append(ref)
            sel.add_option((f"{title}  [{ref}]", idx))
            idx += 1
        if idx == 0:
            status.update("Broadcast-каналов в ваших диалогах не найдено.")
        else:
            status.update(
                f"Найдено каналов: {idx}. "
                "↑/↓ — навигация, Space — отметить, Ctrl+A — выбрать все, "
                "Enter — подтвердить, Esc — отмена."
            )
        # Focus the list so ↑/↓ and Space work without an extra Tab.
        if idx > 0:
            sel.focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(0)
            return
        if event.button.id == "confirm":
            self._confirm()

    def _confirm(self) -> None:
        sel = self.query_one("#list", SelectionList)
        selected_indices: list[int] = list(sel.selected)
        picked: list[str | int] = [self._refs[i] for i in selected_indices if 0 <= i < len(self._refs)]
        if not picked:
            self.dismiss(0)
            return
        added = append_to_txt(picked)
        self.dismiss(added)

    def action_cancel(self) -> None:
        self.dismiss(0)

    def action_confirm(self) -> None:
        self._confirm()

    def action_select_all(self) -> None:
        sel = self.query_one("#list", SelectionList)
        sel.select_all()

    def action_select_none(self) -> None:
        sel = self.query_one("#list", SelectionList)
        sel.deselect_all()
