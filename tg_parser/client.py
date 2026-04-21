from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Awaitable, Callable

from dotenv import load_dotenv, set_key
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import SQLiteSession, StringSession

from .utils import PROJECT_ROOT, SESSION_DIR, SESSION_FILE

log = logging.getLogger(__name__)

StringProvider = Callable[[], Awaitable[str]]

# Public Telegram Desktop API credentials used for session import.
# These are not user-specific secrets.
T_DESKTOP_API_ID = 2040
T_DESKTOP_API_HASH = "b18441a1ff607e10a989891a5462e627"
MTCUTE_HELPER = PROJECT_ROOT / "scripts" / "tdata-to-telethon.mjs"
MTCUTE_FALLBACK_MARKERS = (
    "no account has been loaded",
    "unknown key type in encrypted map",
    "accountscount is zero",
    "unsupported version",
    "invalid version",
    "version tag",
    "could not read encrypted map",
    "invalid encrypted map",
)
MTCUTE_MISSING_INSTALL_MARKERS = (
    "err_module_not_found",
    "cannot find package '@mtcute/convert'",
    "cannot find module '@mtcute/convert'",
    "cannot find package '@mtcute/node'",
    "cannot find module '@mtcute/node'",
)


class MissingCredentials(RuntimeError):
    pass


class OpenTeleImportError(RuntimeError):
    pass


def _load_env() -> tuple[int, str, str | None]:
    load_dotenv(PROJECT_ROOT / ".env")
    api_id_raw = os.getenv("API_ID")
    api_hash = os.getenv("API_HASH")
    phone = os.getenv("PHONE") or None
    if not api_id_raw or not api_hash:
        raise MissingCredentials(
            "В .env не заданы API_ID/API_HASH. Получите их на https://my.telegram.org "
            "и скопируйте .env.example в .env."
        )
    try:
        api_id = int(api_id_raw)
    except ValueError as e:
        raise MissingCredentials(f"API_ID должен быть числом, а не '{api_id_raw}'") from e
    return api_id, api_hash, phone


def build_client(session_path: Path = SESSION_FILE) -> TelegramClient:
    """Create TelegramClient. Session is stored in session/parser.session."""
    api_id, api_hash, _ = _load_env()
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    return TelegramClient(str(session_path), api_id, api_hash)


def _format_tdata_read_error(tdata_path: Path) -> str:
    return (
        f"Не удалось прочитать tdata по пути {tdata_path}. "
        "Проверьте путь; если в TDesktop включён Local Passcode — передайте --passcode."
    )


def _should_use_mtcute_fallback(error: BaseException) -> bool:
    text = " ".join(str(error).lower().split())
    if any(marker in text for marker in MTCUTE_FALLBACK_MARKERS):
        return True
    return "map" in text and any(marker in text for marker in ("unknown", "unsupported", "version"))


def _persist_string_session(session_string: str) -> None:
    session = StringSession(session_string)
    sqlite_session = SQLiteSession(str(SESSION_FILE))
    sqlite_session.set_dc(session.dc_id, session.server_address, session.port)
    sqlite_session.auth_key = session.auth_key
    sqlite_session.takeout_id = session.takeout_id
    sqlite_session.save()
    sqlite_session.close()


def _write_public_tdesktop_api() -> None:
    env_path = PROJECT_ROOT / ".env"
    env_path.touch(exist_ok=True)
    set_key(str(env_path), "API_ID", str(T_DESKTOP_API_ID), quote_mode="never")
    set_key(str(env_path), "API_HASH", T_DESKTOP_API_HASH, quote_mode="never")


async def _verify_imported_client(client: TelegramClient) -> dict:
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError(
                "Импорт завершился, но сессия не авторизована. Возможно, tdata устарела."
            )
        me = await client.get_me()
    finally:
        await client.disconnect()

    _write_public_tdesktop_api()
    return {
        "first_name": getattr(me, "first_name", "") or "",
        "username": getattr(me, "username", None),
        "session_path": str(SESSION_FILE) + ".session",
    }


async def _import_with_opentele(
    tdata_path: Path,
    passcode: str | None,
) -> TelegramClient:
    # Lazy import: opentele pulls in PyQt5, regular users don't need it.
    try:
        from opentele.api import UseCurrentSession  # type: ignore
        from opentele.exception import OpenTeleException  # type: ignore
        from opentele.td import TDesktop  # type: ignore
    except ImportError as e:
        raise MissingCredentials(
            "Для import-tdata нужна библиотека opentele. "
            "Установите: pip install -r requirements-import.txt"
        ) from e

    try:
        tdesk = TDesktop(str(tdata_path), passcode=passcode)
        if not tdesk.isLoaded():
            raise RuntimeError(_format_tdata_read_error(tdata_path))
        SESSION_DIR.mkdir(parents=True, exist_ok=True)
        return await tdesk.ToTelethon(
            session=str(SESSION_FILE),
            flag=UseCurrentSession,
        )
    except OpenTeleException as e:
        raise OpenTeleImportError(str(e)) from e
    except Exception as e:
        raise OpenTeleImportError(str(e)) from e


async def _run_mtcute_helper(tdata_path: Path, passcode: str | None) -> str:
    if not MTCUTE_HELPER.exists():
        raise RuntimeError(f"Не найден helper fallback: {MTCUTE_HELPER}")

    cmd = ["node", str(MTCUTE_HELPER), str(tdata_path)]
    if passcode:
        cmd.append(passcode)

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as e:
        raise RuntimeError(
            "Не найден `node`. Установите Node.js и выполните `npm install` в корне репозитория."
        ) from e

    stdout, stderr = await process.communicate()
    session_string = stdout.decode("utf-8", errors="replace").strip()
    error_text = stderr.decode("utf-8", errors="replace").strip()

    if process.returncode != 0:
        normalized = error_text.lower()
        if any(marker in normalized for marker in MTCUTE_MISSING_INSTALL_MARKERS):
            raise RuntimeError(
                "Node fallback не готов: пакет `@mtcute/convert` не установлен. "
                "Выполните `npm install` в корне репозитория."
            )
        raise RuntimeError(error_text or "Node helper завершился с ошибкой без сообщения.")

    if not session_string:
        raise RuntimeError("Node helper не вернул Telethon string session.")
    return session_string


async def _import_with_mtcute(
    tdata_path: Path,
    passcode: str | None,
) -> TelegramClient:
    session_string = await _run_mtcute_helper(tdata_path, passcode)
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    _persist_string_session(session_string)
    return TelegramClient(StringSession(session_string), T_DESKTOP_API_ID, T_DESKTOP_API_HASH)


async def import_from_tdata(tdata_path: Path, passcode: str | None = None) -> dict:
    """Convert a Telegram Desktop session (tdata folder) to a Telethon session.

    Requires an already logged-in TDesktop. Bypasses send_code_request (not needed
    when tdata is available) and own api_id (uses the public TDesktop key,
    written to .env so subsequent sync can bring up TelegramClient).
    """
    if not tdata_path.exists():
        raise FileNotFoundError(f"tdata не найдена: {tdata_path}")
    try:
        client = await _import_with_opentele(tdata_path, passcode)
    except OpenTeleImportError as e:
        if not _should_use_mtcute_fallback(e):
            raise RuntimeError(
                f"Не удалось прочитать tdata ({tdata_path}): {e}. "
                "Проверьте путь; если в TDesktop включён Local Passcode — передайте --passcode."
            ) from e
        log.warning("OpenTele не смог прочитать tdata, переключаюсь на fallback через mtcute: %s", e)
        client = await _import_with_mtcute(tdata_path, passcode)

    return await _verify_imported_client(client)


async def login_flow(
    client: TelegramClient,
    *,
    phone_provider: StringProvider,
    code_provider: StringProvider,
    password_provider: StringProvider,
) -> None:
    """Authorization core — unaware of CLI/TUI.

    Providers are async callables returning a string. Only phone_provider
    is called if PHONE in .env is empty. password_provider is called
    only on SessionPasswordNeededError (2FA enabled).
    """
    _, _, phone = _load_env()
    await client.connect()
    if await client.is_user_authorized():
        return
    if not phone:
        phone = (await phone_provider()).strip()
    await client.send_code_request(phone)
    code = (await code_provider()).strip()
    try:
        await client.sign_in(phone=phone, code=code)
    except SessionPasswordNeededError:
        pwd = await password_provider()
        await client.sign_in(password=pwd)


async def ensure_authorized(client: TelegramClient) -> None:
    """CLI wrapper for login_flow: providers are blocking input() + getpass."""

    async def phone_p() -> str:
        return input("Телефон (международный формат, напр. +70000000000): ")

    async def code_p() -> str:
        return input("Код из Telegram: ")

    async def password_p() -> str:
        import getpass
        return getpass.getpass("Пароль 2FA: ")

    await login_flow(
        client,
        phone_provider=phone_p,
        code_provider=code_p,
        password_provider=password_p,
    )
