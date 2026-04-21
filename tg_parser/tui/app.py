from __future__ import annotations

import asyncio
import logging

from textual.app import App

from ..client import MissingCredentials, build_client, login_flow
from ..state import State
from ..utils import ensure_dirs, setup_logging
from .log_handler import TuiLogHandler
from .login import TuiAuthProviders
from .screens.main import MainScreen
from .screens.welcome import WelcomeScreen
from .widgets.log_panel import LogPanel

log = logging.getLogger(__name__)


class TgParserApp(App):
    """Main application: screen routing, client, state, log handler."""

    CSS = """
    Screen {
        layout: vertical;
    }
    """

    TITLE = "tg_parser"
    SUB_TITLE = "TUI-дашборд"

    def __init__(self, *, verbose: bool = False) -> None:
        super().__init__()
        ensure_dirs()
        setup_logging(verbose=verbose)
        self.state: State = State.load()
        self._client = None  # lazy initialization via ensure_client()
        self._log_handler: TuiLogHandler | None = None
        # Serialize ensure_client — otherwise two concurrent screens could
        # both push AuthScreen and step on each other.
        self._auth_lock: asyncio.Lock | None = None
        self.exit_code: int = 0

    # ---- lifecycle ----

    async def on_mount(self) -> None:
        try:
            # Early .env check: build_client doesn't connect, just reads API_ID/API_HASH.
            self._client = build_client()
        except MissingCredentials as e:
            self.push_screen(
                WelcomeScreen(missing_env=True, missing_session=True, error=str(e)),
                self._on_welcome,
            )
            return
        self.push_screen(MainScreen(), self._on_main_closed)

    def _attach_log_handler(self) -> None:
        """After MainScreen mounts, LogPanel is in the tree — attach the handler."""
        try:
            panel = self.query_one(LogPanel)
        except Exception:
            return
        if self._log_handler is not None:
            return
        handler = TuiLogHandler(panel)
        handler.setLevel(logging.INFO)
        logging.getLogger("tg_parser").addHandler(handler)
        self._log_handler = handler

    def _detach_log_handler(self) -> None:
        if self._log_handler is not None:
            logging.getLogger("tg_parser").removeHandler(self._log_handler)
            self._log_handler = None

    async def on_unmount(self) -> None:
        self._detach_log_handler()
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:
                pass

    # ---- client & auth ----

    async def ensure_client(self):
        """Return a connected, authorized TelegramClient.

        Opens AuthScreen and runs login_flow if needed.
        """
        if self._auth_lock is None:
            self._auth_lock = asyncio.Lock()
        async with self._auth_lock:
            if self._client is None:
                self._client = build_client()
            client = self._client
            if not client.is_connected():
                await client.connect()
            if await client.is_user_authorized():
                return client
            await self.do_login(force=False)
            return client

    async def do_login(self, *, force: bool) -> None:
        """Run login_flow via TUI providers."""
        if self._client is None:
            self._client = build_client()
        client = self._client
        if not client.is_connected():
            await client.connect()
        if not force and await client.is_user_authorized():
            return
        providers = TuiAuthProviders(self)
        try:
            await login_flow(
                client,
                phone_provider=providers.phone,
                code_provider=providers.code,
                password_provider=providers.password,
            )
        finally:
            providers.close()

    # ---- screen callbacks ----

    async def _on_welcome(self, result: object | None) -> None:
        if result == "login":
            self.push_screen(MainScreen(), self._on_main_closed)
            # auth will run on the first ensure_client() call or via 'a'
        elif result == "import_tdata":
            self.exit(message="Запустите: python -m tg_parser import-tdata")
        # quit / None — ничего не делаем, app.exit() отработал из экрана

    async def _on_main_closed(self, _: object | None) -> None:
        # MainScreen exits only via app.exit(); callback is just a safety net.
        pass

    # ---- public hooks used by screens ----

    def attach_log_handler(self) -> None:
        """Public entry point for MainScreen.on_mount — attaches LogPanel to the logger."""
        self._attach_log_handler()
