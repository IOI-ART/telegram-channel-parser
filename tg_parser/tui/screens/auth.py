from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Input, Static


class AuthScreen(Screen):
    """Step-by-step auth form: phone → code → (optionally) 2FA.

    Fields are shown one at a time. login_flow() calls ask_phone/ask_code/ask_password
    in the required order — each method creates an asyncio.Future resolved
    on Enter/Submit button press.
    """

    DEFAULT_CSS = """
    AuthScreen Vertical {
        padding: 2 4;
    }
    AuthScreen Static.title {
        text-style: bold;
        margin-bottom: 1;
    }
    AuthScreen Static#hint {
        color: $text-muted;
        margin-bottom: 1;
    }
    AuthScreen Static#error {
        color: $error;
        margin-top: 1;
    }
    AuthScreen Input {
        margin-bottom: 1;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._stage: str = "idle"  # "phone" | "code" | "pwd" | "done"
        self._phone_fut: asyncio.Future[str] | None = None
        self._code_fut: asyncio.Future[str] | None = None
        self._pwd_fut: asyncio.Future[str] | None = None
        # Widget readiness (on_mount completed). Lazy initialization — asyncio.Event
        # cannot be reliably created before the event loop.
        self._ready_event: asyncio.Event | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield Vertical(
            Static("Авторизация в Telegram", classes="title"),
            Static("", id="hint"),
            Input(placeholder="+70000000000", id="phone_input"),
            Input(placeholder="Код из Telegram", id="code_input"),
            Input(placeholder="Пароль 2FA", id="pwd_input", password=True),
            Button("Продолжить", id="submit", variant="primary"),
            Static("", id="error"),
        )
        yield Footer()

    def on_mount(self) -> None:
        for i in ("phone_input", "code_input", "pwd_input"):
            self.query_one(f"#{i}").display = False
        self._ensure_ready_event().set()

    def _ensure_ready_event(self) -> asyncio.Event:
        if self._ready_event is None:
            self._ready_event = asyncio.Event()
        return self._ready_event

    async def ask_phone(self) -> str:
        return await self._begin_stage(
            "phone",
            input_id="phone_input",
            hint="Введите номер в международном формате, например +70000000000",
        )

    async def ask_code(self) -> str:
        return await self._begin_stage(
            "code",
            input_id="code_input",
            hint="Код из Telegram отправлен — введите его здесь",
        )

    async def ask_password(self) -> str:
        return await self._begin_stage(
            "pwd",
            input_id="pwd_input",
            hint="Включён 2FA — введите пароль",
        )

    async def _begin_stage(self, stage: str, *, input_id: str, hint: str) -> str:
        # Wait until on_mount completes — without this query_one may fail
        # if login_flow starts before textual's first refresh.
        await self._ensure_ready_event().wait()
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[str] = loop.create_future()
        if stage == "phone":
            self._phone_fut = fut
        elif stage == "code":
            self._code_fut = fut
        elif stage == "pwd":
            self._pwd_fut = fut
        self._stage = stage
        self._show_only(input_id, hint=hint)
        self.query_one(f"#{input_id}").focus()
        return await fut

    def _show_only(self, input_id: str, hint: str) -> None:
        for i in ("phone_input", "code_input", "pwd_input"):
            self.query_one(f"#{i}").display = (i == input_id)
        self.query_one("#hint").update(hint)

    def show_error(self, msg: str) -> None:
        self.query_one("#error").update(msg)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._resolve_current(event.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "submit":
            current = self._current_input_id()
            if current:
                value = self.query_one(f"#{current}", Input).value
                self._resolve_current(value)

    def _current_input_id(self) -> str | None:
        if self._stage == "phone":
            return "phone_input"
        if self._stage == "code":
            return "code_input"
        if self._stage == "pwd":
            return "pwd_input"
        return None

    def _resolve_current(self, value: str) -> None:
        fut: asyncio.Future[str] | None = None
        if self._stage == "phone":
            fut = self._phone_fut
        elif self._stage == "code":
            fut = self._code_fut
        elif self._stage == "pwd":
            fut = self._pwd_fut
        if fut is not None and not fut.done():
            fut.set_result(value)
