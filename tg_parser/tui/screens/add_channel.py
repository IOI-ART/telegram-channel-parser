from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from ...channels import append_to_txt
from ...utils import normalize_channel_ref


class AddChannelScreen(ModalScreen[int]):
    """Modal for manually adding a channel to channels.txt.

    Accepts @username, t.me/xxx, https://t.me/xxx or a numeric id.
    dismiss(N) where N = number of lines added (0 on cancel/duplicate).
    """

    DEFAULT_CSS = """
    AddChannelScreen {
        align: center middle;
    }
    AddChannelScreen Vertical {
        background: $surface;
        border: round $primary;
        padding: 1 2;
        width: 70;
        height: auto;
    }
    AddChannelScreen Static.title {
        text-style: bold;
        margin-bottom: 1;
    }
    AddChannelScreen Static.hint {
        color: $text-muted;
        margin-bottom: 1;
    }
    AddChannelScreen Input {
        margin-bottom: 1;
    }
    AddChannelScreen Static#error {
        color: $error;
        margin-bottom: 1;
    }
    AddChannelScreen Horizontal.buttons {
        height: 3;
        align: right middle;
    }
    AddChannelScreen Horizontal.buttons Button {
        margin-left: 2;
    }
    AddChannelScreen Static.keys {
        color: $text-muted;
        margin-top: 1;
    }
    """

    BINDINGS = [
        ("enter", "confirm", "Добавить"),
        ("escape", "cancel", "Отмена"),
    ]

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static("Добавить канал", classes="title"),
            Static(
                "Формат: @username, t.me/xxx, https://t.me/xxx или числовой id",
                classes="hint",
            ),
            Input(placeholder="@channelname", id="ref"),
            Static("", id="error"),
            Horizontal(
                Button("Отмена", id="cancel"),
                Button("Добавить", id="add", variant="primary"),
                classes="buttons",
            ),
            Static("Enter — добавить · Esc — отмена · Tab — фокус", classes="keys"),
        )

    def on_mount(self) -> None:
        self.query_one("#ref", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._confirm()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(0)
        elif event.button.id == "add":
            self._confirm()

    def action_cancel(self) -> None:
        self.dismiss(0)

    def action_confirm(self) -> None:
        self._confirm()

    def _confirm(self) -> None:
        error = self.query_one("#error", Static)
        raw = self.query_one("#ref", Input).value.strip()
        if not raw:
            error.update("Введите ссылку на канал.")
            return
        ref = normalize_channel_ref(raw)
        if ref is None:
            error.update("Не удалось распознать ссылку. Проверьте формат.")
            return
        added = append_to_txt([ref])
        if added == 0:
            error.update(f"Канал {ref} уже есть в списке.")
            return
        self.dismiss(added)
