from __future__ import annotations

import logging
import os
import platform
import re
import sys
from datetime import datetime, time, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
CONFIG_DIR = PROJECT_ROOT / "config"
SESSION_DIR = PROJECT_ROOT / "session"
STATE_FILE = CONFIG_DIR / "state.json"
CHANNELS_FILE = PROJECT_ROOT / "channels.txt"
SESSION_FILE = SESSION_DIR / "parser"

_CYRILLIC_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_UNSAFE_FS = re.compile(r"[^\w\-.]+", re.UNICODE)


def slugify(value: str, fallback: str = "channel") -> str:
    if not value:
        return fallback
    out = []
    for ch in value.lower():
        out.append(_CYRILLIC_MAP.get(ch, ch))
    text = "".join(out)
    text = _UNSAFE_FS.sub("_", text, )
    text = text.strip("._-")
    return text or fallback


def parse_date(value: str) -> datetime:
    """Parse YYYY-MM-DD → datetime at the start of the day in UTC."""
    try:
        d = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as e:
        raise ValueError(f"Некорректная дата '{value}', ожидается YYYY-MM-DD") from e
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def end_of_day(dt: datetime) -> datetime:
    return dt.replace(hour=23, minute=59, second=59, microsecond=999999)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def ensure_dirs() -> None:
    for d in (DATA_DIR, CONFIG_DIR, SESSION_DIR):
        d.mkdir(parents=True, exist_ok=True)


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    # Telethon is too noisy at INFO — keep only warnings.
    logging.getLogger("telethon").setLevel(logging.WARNING)


def default_tdata_path() -> Path:
    """Default tdata folder location for the installed Telegram Desktop."""
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Telegram Desktop" / "tdata"
    if system == "Windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "Telegram Desktop" / "tdata"
    # Linux / other POSIX
    return Path.home() / ".local" / "share" / "TelegramDesktop" / "tdata"


def normalize_channel_ref(raw: str) -> str | int | None:
    """Normalize various channel link formats to @username or int id."""
    s = raw.strip()
    if not s or s.startswith("#"):
        return None
    # Numeric id (private channel)
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    # t.me/xxx, https://t.me/xxx, @xxx
    s = re.sub(r"^https?://", "", s)
    s = re.sub(r"^t\.me/", "", s)
    s = s.lstrip("@")
    # Only letters/digits/underscores for username
    if re.fullmatch(r"[A-Za-z][\w\d_]{3,}", s):
        return f"@{s}"
    return None
