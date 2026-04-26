from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from tqdm import tqdm

from .media import download_if_allowed
from .state import ChannelState, State
from .storage import post_exists, save_post
from .utils import slugify, utc_now_iso

log = logging.getLogger(__name__)

STATE_FLUSH_EVERY = 25  # save state.json every N posts


@dataclass
class SyncMode:
    """Sync depth parameters."""
    since: datetime | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    all_history: bool = False
    # if none of the above fields are set, incremental mode is used (new messages only)

    @property
    def incremental(self) -> bool:
        return not (self.all_history or self.since or self.date_from or self.date_to)


@dataclass
class SyncResult:
    channel: str
    saved: int = 0
    skipped: int = 0
    errors: int = 0


class ProgressReporter(Protocol):
    """Observer for sync_channel progress.

    CLI uses _TqdmReporter; TUI passes its own TuiProgressReporter.
    """

    def on_start(self, channel: str, title: str) -> None: ...
    def on_message(self, msg_id: int) -> None: ...
    def on_flood_wait(self, seconds: int) -> None: ...
    def on_finish(self, result: SyncResult) -> None: ...


class _TqdmReporter:
    """Default implementation — preserves current CLI behavior one-to-one."""

    def __init__(self) -> None:
        self._pbar: tqdm | None = None

    def on_start(self, channel: str, title: str) -> None:
        self._pbar = tqdm(desc=title, unit="msg", leave=False)

    def on_message(self, msg_id: int) -> None:
        if self._pbar is not None:
            self._pbar.update(1)

    def on_flood_wait(self, seconds: int) -> None:
        if self._pbar is not None:
            tqdm.write(f"FloodWait: ждём {seconds} сек")

    def on_finish(self, result: SyncResult) -> None:
        if self._pbar is not None:
            self._pbar.close()
            self._pbar = None


def build_sync_mode(
    *,
    since: datetime | None = None,
    all_history: bool = False,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> SyncMode:
    """Build SyncMode, checking mutual flag compatibility.

    Raises ValueError on conflict (e.g., --all with --from/--to).
    Used by both CLI (_cmd_sync) and TUI (SyncConfigScreen) — single validation point.
    """
    if all_history and (date_from or date_to):
        raise ValueError("--all несовместим с --from/--to")
    if since and (date_from or date_to):
        raise ValueError("--since несовместим с --from/--to")
    if since and all_history:
        raise ValueError("--since несовместим с --all")
    if (date_from and not date_to) or (date_to and not date_from):
        raise ValueError("--from и --to задаются вместе")
    return SyncMode(
        since=since,
        date_from=date_from,
        date_to=date_to,
        all_history=all_history,
    )


def _serialize_reactions(message) -> list[dict]:
    out = []
    reactions = getattr(message, "reactions", None)
    if not reactions:
        return out
    for rr in getattr(reactions, "results", []) or []:
        emoticon = getattr(getattr(rr, "reaction", None), "emoticon", None)
        document_id = getattr(getattr(rr, "reaction", None), "document_id", None)
        out.append({
            "emoji": emoticon,
            "custom_emoji_id": document_id,
            "count": getattr(rr, "count", 0),
        })
    return out


def _message_to_payload(message, channel_ref: str, channel_title: str) -> dict:
    return {
        "id": message.id,
        "channel": channel_ref,
        "channel_title": channel_title,
        "date": message.date.isoformat() if message.date else None,
        "text": message.message or "",
        "views": getattr(message, "views", None),
        "forwards": getattr(message, "forwards", None),
        "reactions": _serialize_reactions(message),
        "reply_to_msg_id": getattr(getattr(message, "reply_to", None), "reply_to_msg_id", None),
        "grouped_id": getattr(message, "grouped_id", None),
        "edited_at": message.edit_date.isoformat() if getattr(message, "edit_date", None) else None,
        "scraped_at": utc_now_iso(),
        "media": [],
    }


async def _safe_iter_messages(
    client: TelegramClient,
    entity,
    *,
    on_flood_wait: Callable[[int], None] | None = None,
    **kwargs,
):
    """iter_messages with FloodWait handling: wait and resume from the same point via offset_id."""
    last_id = kwargs.get("offset_id", 0) or 0
    while True:
        try:
            async for msg in client.iter_messages(entity, **kwargs):
                last_id = msg.id
                yield msg
            return
        except FloodWaitError as e:
            wait = e.seconds + 1
            if on_flood_wait is not None:
                on_flood_wait(wait)
            else:
                log.warning("FloodWait: ждём %d сек", wait)
            await asyncio.sleep(wait)
            # resume from the last received id
            if last_id:
                kwargs["offset_id"] = last_id


async def sync_channel(
    client: TelegramClient,
    ref: str | int,
    state: State,
    mode: SyncMode,
    media_filter: set[str],
    *,
    force: bool = False,
    dry_run: bool = False,
    progress: ProgressReporter | None = None,
) -> SyncResult:
    """Main loop for downloading posts from a single channel."""
    entity = await client.get_entity(ref)
    title = getattr(entity, "title", None) or str(ref)
    state_key = f"@{getattr(entity, 'username', None)}" if getattr(entity, "username", None) else str(entity.id)
    # If the channel was seen before — keep the slug from state (channel may have been renamed,
    # but the folder must stay the same, otherwise post_exists will miss the entire history).
    existing = state.channels.get(state_key)
    slug = existing.slug if (existing and existing.slug) else slugify(title)
    ch: ChannelState = state.upsert(
        state_key,
        title=title,
        slug=slug,
        id=getattr(entity, "id", None),
    )
    result = SyncResult(channel=state_key)

    iter_kwargs: dict = {"reverse": False}  # newest to oldest
    if mode.all_history:
        iter_kwargs["reverse"] = True # go from old to new, so we can save state.
    elif mode.date_from or mode.date_to:
        if mode.date_to:
            iter_kwargs["offset_date"] = mode.date_to
    elif mode.since:
        # offset_date не нужен — идём с свежих, обрываем когда message.date < since
        pass
    else:
        # incremental: only messages with id > last_message_id
        iter_kwargs["reverse"] = True # To allow resuming, fetch from old to new
        if ch.last_message_id:
            iter_kwargs["min_id"] = ch.last_message_id

    log.info("[%s] старт: mode=%s, last_message_id=%s", state_key,
             "all" if mode.all_history else (
                 "since" if mode.since else (
                     "range" if (mode.date_from or mode.date_to) else "incremental"
                 )
             ),
             ch.last_message_id)

    reporter: ProgressReporter = progress if progress is not None else _TqdmReporter()
    reporter.on_start(state_key, title)
    processed_since_flush = 0

    try:
        async for message in _safe_iter_messages(
            client,
            entity,
            on_flood_wait=reporter.on_flood_wait,
            **iter_kwargs,
        ):
            reporter.on_message(message.id)

            # Break the tail for modes with a lower date boundary.
            msg_date = message.date
            if msg_date and msg_date.tzinfo is None:
                msg_date = msg_date.replace(tzinfo=timezone.utc)
            if mode.since and msg_date and msg_date < mode.since:
                break
            if mode.date_from and msg_date and msg_date < mode.date_from:
                break
            if mode.date_to and msg_date and msg_date > mode.date_to:
                # with a large offset_date this is possible in early iterations — just skip
                continue

            date_for_path = msg_date or datetime.now(timezone.utc)

            # Advance cursor on EVERY seen message, including those skipped by post_exists —
            # otherwise a lost/reset state.json would force a full history rescan
            # on every incremental sync (files exist on disk but last_message_id=0).
            if message.id > ch.last_message_id:
                ch.last_message_id = message.id
            if ch.first_message_id is None or message.id < ch.first_message_id:
                ch.first_message_id = message.id
            processed_since_flush += 1

            if not force and post_exists(slug, date_for_path, message.id):
                result.skipped += 1
            elif dry_run:
                result.saved += 1
            else:
                payload = _message_to_payload(message, state_key, title)

                # Media (including albums). In an album each message is a separate post with one media item.
                media_entry = await download_if_allowed(client, message, slug, date_for_path, media_filter)
                if media_entry is not None:
                    payload["media"].append(media_entry)

                created = save_post(slug, date_for_path, message.id, payload, force=force)
                if created:
                    result.saved += 1
                    ch.total_saved += 1
                else:
                    result.skipped += 1

            if processed_since_flush >= STATE_FLUSH_EVERY:
                ch.last_synced_at = utc_now_iso()
                state.save()
                processed_since_flush = 0
    finally:
        # Save progress even on CancelledError/exception — so Ctrl+C doesn't roll back the cursor.
        ch.last_synced_at = utc_now_iso()
        try:
            state.save()
        except Exception:
            log.exception("Не удалось сохранить state при завершении sync канала %s", state_key)
        reporter.on_finish(result)

    log.info(
        "[%s] готово: saved=%d, skipped=%d, errors=%d, last_id=%d",
        state_key, result.saved, result.skipped, result.errors, ch.last_message_id,
    )
    return result
