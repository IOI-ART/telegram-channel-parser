from __future__ import annotations

import logging
from pathlib import Path
from typing import AsyncIterator, Iterable

from telethon import TelegramClient

from .utils import CHANNELS_FILE, normalize_channel_ref

log = logging.getLogger(__name__)


def load_from_txt(path: Path = CHANNELS_FILE) -> list[str | int]:
    """Read channels.txt and return a list of normalized refs (@username or int id)."""
    if not path.exists():
        return []
    refs: list[str | int] = []
    seen: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        ref = normalize_channel_ref(raw)
        if ref is None:
            continue
        key = str(ref)
        if key in seen:
            continue
        seen.add(key)
        refs.append(ref)
    return refs


def append_to_txt(new_refs: Iterable[str | int], path: Path = CHANNELS_FILE) -> int:
    """Append new refs to channels.txt, avoiding duplicates. Returns the number added."""
    existing = {str(r) for r in load_from_txt(path)}
    added = 0
    with path.open("a", encoding="utf-8") as f:
        for ref in new_refs:
            key = str(ref)
            if key in existing:
                continue
            f.write(f"{ref}\n")
            existing.add(key)
            added += 1
    return added


def remove_from_txt(refs_to_remove: Iterable[str | int], path: Path = CHANNELS_FILE) -> int:
    """Remove given refs from channels.txt. Matching is done by normalized form.

    Preserves comments and blank lines. Returns the number of lines removed.
    """
    if not path.exists():
        return 0
    targets = {str(r) for r in refs_to_remove}
    kept: list[str] = []
    removed = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        ref = normalize_channel_ref(raw)
        if ref is not None and str(ref) in targets:
            removed += 1
            continue
        kept.append(raw)
    if removed:
        path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
    return removed


async def iter_broadcast_dialogs(
    client: TelegramClient,
    limit: int = 200,
) -> AsyncIterator[tuple[str | int, str]]:
    """Pure generator: iterates dialogs and yields (ref, title) for broadcast channels.

    No UI — used by both CLI (pick_interactive) and TUI (PickScreen).
    Strictly broadcast: dialog.is_channel=True also covers megagroups, but the parser
    is designed for one-way channels with views/forwards/reactions.
    """
    async for dialog in client.iter_dialogs(limit=limit):
        entity = dialog.entity
        if not getattr(entity, "broadcast", False):
            continue
        username = getattr(entity, "username", None)
        ref: str | int = f"@{username}" if username else int(entity.id)
        title = dialog.name or getattr(entity, "title", "") or str(ref)
        yield ref, title


async def pick_interactive(client: TelegramClient, limit: int = 200) -> list[str | int]:
    """CLI wrapper: shows user channels and lets the user pick numbers via comma."""
    print(f"Загружаю ваши диалоги (до {limit})...")
    channels: list[tuple[str | int, str]] = []
    async for ref, title in iter_broadcast_dialogs(client, limit=limit):
        channels.append((ref, title))

    if not channels:
        print("Broadcast-каналов в ваших диалогах не найдено.")
        return []

    print()
    for i, (ref, title) in enumerate(channels, 1):
        print(f"  {i:>3}. {title}  [{ref}]")
    print()
    raw = input("Введите номера через запятую (или 'all' для всех, пусто — отмена): ").strip()
    if not raw:
        return []
    if raw.lower() == "all":
        return [ref for ref, _ in channels]

    picked: list[str | int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part.isdigit():
            continue
        idx = int(part)
        if 1 <= idx <= len(channels):
            picked.append(channels[idx - 1][0])
    return picked
