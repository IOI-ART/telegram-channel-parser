from __future__ import annotations

from typing import Awaitable, Callable

from .screens.auth import AuthScreen


class TuiAuthProviders:
    """Provider triad for login_flow(), communicating with AuthScreen.

    AuthScreen is pushed lazily — only on the first field request. If PHONE
    exists in .env, phone_provider is never called and the screen never shown.
    """

    def __init__(self, app) -> None:
        self._app = app
        self._screen: AuthScreen | None = None

    async def _ensure_screen(self) -> AuthScreen:
        if self._screen is None:
            self._screen = AuthScreen()
            # push_screen in textual is not awaitable in normal mode; AuthScreen itself
            # waits for widget readiness in _begin_stage via ready_event.
            self._app.push_screen(self._screen)
        return self._screen

    async def phone(self) -> str:
        screen = await self._ensure_screen()
        return await screen.ask_phone()

    async def code(self) -> str:
        screen = await self._ensure_screen()
        return await screen.ask_code()

    async def password(self) -> str:
        screen = await self._ensure_screen()
        return await screen.ask_password()

    def close(self) -> None:
        screen = self._screen
        if screen is None:
            return
        if getattr(screen, "is_mounted", False):
            try:
                screen.dismiss()
            except Exception:
                pass
        self._screen = None


def make_providers(app) -> tuple[TuiAuthProviders, Callable[[], Awaitable[str]], Callable[[], Awaitable[str]], Callable[[], Awaitable[str]]]:
    """Factory: returns manager and three bound methods for login_flow."""
    mgr = TuiAuthProviders(app)
    return mgr, mgr.phone, mgr.code, mgr.password
