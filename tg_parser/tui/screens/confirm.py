from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class ConfirmScreen(ModalScreen[bool]):
    """Modal yes/no dialog. dismiss(True) on confirm, dismiss(False) otherwise."""

    DEFAULT_CSS = """
    ConfirmScreen {
        align: center middle;
    }
    ConfirmScreen Vertical {
        background: $surface;
        border: round $primary;
        padding: 1 2;
        width: 60;
        height: auto;
    }
    ConfirmScreen Static.title {
        text-style: bold;
        margin-bottom: 1;
    }
    ConfirmScreen Static#body {
        margin-bottom: 1;
    }
    ConfirmScreen Static.hint {
        color: $text-muted;
        margin-top: 1;
    }
    ConfirmScreen Horizontal.buttons {
        height: 3;
        align: right middle;
    }
    ConfirmScreen Horizontal.buttons Button {
        margin-left: 2;
    }
    """

    BINDINGS = [
        ("enter", "confirm", "Да"),
        ("y", "confirm", "Да"),
        ("escape", "cancel", "Отмена"),
        ("n", "cancel", "Нет"),
    ]

    def __init__(
        self,
        message: str,
        *,
        title: str = "Подтвердите действие",
        confirm_label: str = "Да",
        cancel_label: str = "Отмена",
        danger: bool = False,
    ) -> None:
        super().__init__()
        self._message = message
        self._title = title
        self._confirm_label = confirm_label
        self._cancel_label = cancel_label
        self._danger = danger

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static(self._title, classes="title"),
            Static(self._message, id="body"),
            Horizontal(
                Button(self._cancel_label, id="cancel"),
                Button(
                    self._confirm_label,
                    id="confirm",
                    variant="error" if self._danger else "primary",
                ),
                classes="buttons",
            ),
            Static("Enter/Y — подтвердить · Esc/N — отмена · Tab — фокус", classes="hint"),
        )

    def on_mount(self) -> None:
        # Safe default: focus the non-destructive button. User still has Enter
        # for the primary action regardless of focus.
        self.query_one("#cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "confirm":
            self.dismiss(True)
        else:
            self.dismiss(False)

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)
