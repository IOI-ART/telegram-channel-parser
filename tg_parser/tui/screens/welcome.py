from __future__ import annotations

import importlib.util

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static


class WelcomeScreen(Screen):
    """Start screen when .env or session is missing.

    Shows instructions and actions — open AuthScreen or run
    tdata import (button hidden if opentele is not installed).
    """

    DEFAULT_CSS = """
    WelcomeScreen Vertical {
        padding: 2 4;
    }
    WelcomeScreen Static.title {
        text-style: bold;
        margin-bottom: 1;
    }
    WelcomeScreen Button {
        margin: 1 0;
    }
    """

    BINDINGS = [("q", "quit_app", "Выход")]

    def __init__(self, *, missing_env: bool, missing_session: bool, error: str | None = None) -> None:
        super().__init__()
        self._missing_env = missing_env
        self._missing_session = missing_session
        self._error = error

    def compose(self) -> ComposeResult:
        yield Header()
        opentele_available = importlib.util.find_spec("opentele") is not None
        lines = ["[b]Добро пожаловать в tg_parser TUI[/b]", ""]
        if self._error:
            lines.append(f"[red]Ошибка: {self._error}[/red]")
            lines.append("")
        if self._missing_env:
            lines += [
                "[yellow]Не найден .env или не заданы API_ID/API_HASH.[/yellow]",
                "",
                "Варианты:",
                "  1. Скопируйте .env.example в .env, заполните API_ID/API_HASH",
                "     (получить: https://my.telegram.org → API development tools).",
                "  2. Либо импортируйте сессию из Telegram Desktop — кнопка ниже.",
            ]
        elif self._missing_session:
            lines += [
                "Сессия не создана. Войдите в Telegram, чтобы продолжить.",
            ]
        yield Vertical(
            Static("\n".join(lines), classes="title"),
            Button("Войти по телефону", id="login", variant="primary"),
            Button(
                "Импорт из Telegram Desktop",
                id="import_tdata",
                disabled=not opentele_available,
                tooltip=(
                    None
                    if opentele_available
                    else "Установите opentele: pip install -r requirements-import.txt"
                ),
            ),
            Button("Выход", id="quit"),
        )
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "login":
            self.dismiss("login")
        elif event.button.id == "import_tdata":
            self.dismiss("import_tdata")
        elif event.button.id == "quit":
            self.app.exit()

    def action_quit_app(self) -> None:
        self.app.exit()
