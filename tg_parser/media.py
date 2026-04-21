from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from telethon.tl.types import (
    DocumentAttributeAudio,
    DocumentAttributeSticker,
    DocumentAttributeVideo,
    MessageMediaDocument,
    MessageMediaPhoto,
)

from .storage import media_dir

log = logging.getLogger(__name__)

ALL_MEDIA_TYPES = {"photo", "video", "document", "voice", "round", "sticker"}


def parse_media_filter(flag: str | None, *, no_media: bool) -> set[str]:
    """Parse --media=photo,video flag into a set of types. --no-media → empty set."""
    if no_media:
        return set()
    if not flag:
        return {"photo"}  # дефолт
    parts = {p.strip().lower() for p in flag.split(",") if p.strip()}
    unknown = parts - ALL_MEDIA_TYPES
    if unknown:
        raise ValueError(
            f"Неизвестные типы медиа: {', '.join(sorted(unknown))}. "
            f"Допустимы: {', '.join(sorted(ALL_MEDIA_TYPES))}."
        )
    return parts


def classify_media(message) -> str | None:
    """Detect message media type: photo/video/voice/round/sticker/document/None."""
    media = getattr(message, "media", None)
    if media is None:
        return None
    if isinstance(media, MessageMediaPhoto):
        return "photo"
    if isinstance(media, MessageMediaDocument):
        doc = media.document
        if doc is None:
            return None
        is_video = False
        is_round = False
        is_voice = False
        is_sticker = False
        for attr in getattr(doc, "attributes", []) or []:
            if isinstance(attr, DocumentAttributeVideo):
                is_video = True
                if getattr(attr, "round_message", False):
                    is_round = True
            elif isinstance(attr, DocumentAttributeAudio):
                if getattr(attr, "voice", False):
                    is_voice = True
            elif isinstance(attr, DocumentAttributeSticker):
                is_sticker = True
        if is_sticker:
            return "sticker"
        if is_voice:
            return "voice"
        if is_round:
            return "round"
        if is_video:
            return "video"
        return "document"
    return None


async def download_if_allowed(
    client,
    message,
    slug: str,
    date: datetime,
    allowed: set[str],
) -> dict | None:
    """Download media if the type is allowed. Returns a media entry for JSON or None."""
    kind = classify_media(message)
    if kind is None:
        return None
    entry: dict = {"type": kind}
    if kind not in allowed:
        entry["path"] = None
        entry["reason"] = "skipped_by_filter"
        return entry
    target_dir = media_dir(slug, date)
    filename_base = target_dir / f"{message.id}_{kind}"
    try:
        saved = await client.download_media(message, file=str(filename_base))
    except Exception as e:  # network failures, broken links, etc.
        log.warning("Не удалось скачать медиа %s из поста %s: %s", kind, message.id, e)
        entry["path"] = None
        entry["reason"] = f"download_error: {e}"
        return entry
    if saved is None:
        entry["path"] = None
        entry["reason"] = "not_downloadable"
        return entry
    rel = Path(saved).relative_to(target_dir.parent)
    entry["path"] = str(rel).replace("\\", "/")
    try:
        entry["size"] = Path(saved).stat().st_size
    except OSError:
        pass
    return entry
