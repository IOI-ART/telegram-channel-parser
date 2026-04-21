from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from .channels import append_to_txt, load_from_txt, pick_interactive
from .client import MissingCredentials, build_client, ensure_authorized, import_from_tdata
from .fetcher import build_sync_mode, sync_channel
from .media import parse_media_filter
from .state import State
from .utils import (
    CHANNELS_FILE,
    default_tdata_path,
    ensure_dirs,
    normalize_channel_ref,
    parse_date,
    setup_logging,
    end_of_day,
)

log = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tg_parser",
        description="Парсер Telegram-каналов: сохранение постов в data/<канал>/YYYY-MM-DD/<id>.json",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="Подробные логи")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Авторизация в Telegram (создание session-файла)")
    sub.add_parser("pick", help="Интерактивный выбор каналов из собственных диалогов")
    sub.add_parser(
        "ui",
        help="Интерактивный TUI-дашборд (требует textual: pip install -r requirements-ui.txt)",
    )

    p_tdata = sub.add_parser(
        "import-tdata",
        help="Импорт сессии из Telegram Desktop — без своего api_id и без SMS-кода",
    )
    p_tdata.add_argument(
        "--tdata", metavar="PATH",
        help="Путь к папке tdata Telegram Desktop (по умолчанию — стандартное место для ОС)",
    )
    p_tdata.add_argument(
        "--passcode", action="store_true",
        help="Запросить Local Passcode TDesktop (если он включён)",
    )

    p_add = sub.add_parser("add", help="Добавить канал(ы) вручную в channels.txt")
    p_add.add_argument("refs", nargs="+", help="@username, t.me/xxx или числовой id")

    sub.add_parser("list", help="Показать сохранённые каналы и прогресс")

    p_sync = sub.add_parser("sync", help="Скачать посты каналов")
    p_sync.add_argument("--channel", help="Ограничить одним каналом (@username или id)")
    depth = p_sync.add_mutually_exclusive_group()
    depth.add_argument("--since", metavar="YYYY-MM-DD", help="Всё с даты (включительно)")
    depth.add_argument("--all", dest="all_history", action="store_true", help="Вся история канала")
    # --from/--to work together; without --since and --all this is the third mode.
    p_sync.add_argument("--from", dest="date_from", metavar="YYYY-MM-DD",
                        help="Нижняя граница диапазона дат (включительно)")
    p_sync.add_argument("--to", dest="date_to", metavar="YYYY-MM-DD",
                        help="Верхняя граница диапазона дат (включительно)")
    p_sync.add_argument(
        "--media",
        default="photo",
        help="Типы медиа через запятую: photo,video,document,voice,round,sticker "
             "(по умолчанию: photo)",
    )
    p_sync.add_argument("--no-media", action="store_true", help="Не скачивать медиа")
    p_sync.add_argument("--force", action="store_true", help="Перезаписывать существующие посты")
    p_sync.add_argument("--dry-run", action="store_true", help="Ничего не писать, только считать")

    return p


async def _cmd_init() -> int:
    client = build_client()
    try:
        await ensure_authorized(client)
        me = await client.get_me()
        username = getattr(me, "username", None)
        name = getattr(me, "first_name", "") or ""
        print(f"Авторизация успешна: {name} (@{username})" if username else f"Авторизация успешна: {name}")
        return 0
    finally:
        await client.disconnect()


async def _cmd_import_tdata(args: argparse.Namespace) -> int:
    from pathlib import Path
    tdata = Path(args.tdata) if args.tdata else default_tdata_path()
    if not tdata.exists():
        print(f"Ошибка: папка tdata не найдена по пути {tdata}", file=sys.stderr)
        print("Укажите путь явно через --tdata PATH.", file=sys.stderr)
        return 1
    passcode = None
    if args.passcode:
        import getpass
        passcode = getpass.getpass("Local Passcode Telegram Desktop: ") or None

    try:
        info = await import_from_tdata(tdata, passcode=passcode)
    except MissingCredentials as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 3
    except FileNotFoundError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Ошибка импорта tdata: {e}", file=sys.stderr)
        return 1

    who = info["first_name"]
    if info["username"]:
        who += f" (@{info['username']})"
    print(f"Импорт успешен. Авторизован как: {who or '—'}")
    print(f"Сессия: {info['session_path']}")
    print("API_ID/API_HASH Telegram Desktop записаны в .env — больше ничего делать не нужно.")
    return 0


async def _cmd_pick() -> int:
    client = build_client()
    try:
        await ensure_authorized(client)
        picked = await pick_interactive(client)
        if not picked:
            print("Ничего не выбрано.")
            return 0
        added = append_to_txt(picked)
        print(f"Добавлено в channels.txt: {added} (выбрано: {len(picked)})")
        return 0
    finally:
        await client.disconnect()


def _cmd_add(refs: list[str]) -> int:
    normalized = []
    for raw in refs:
        n = normalize_channel_ref(raw)
        if n is None:
            print(f"Пропущено: '{raw}' не похоже на ссылку на канал", file=sys.stderr)
            continue
        normalized.append(n)
    if not normalized:
        return 1
    added = append_to_txt(normalized)
    print(f"Добавлено в {CHANNELS_FILE}: {added}")
    return 0


def _cmd_list() -> int:
    state = State.load()
    refs = load_from_txt()
    print(f"channels.txt: {len(refs)} записей")
    if not state.channels:
        print("Состояние пустое. Запустите 'sync', чтобы начать.")
        return 0
    print()
    print(f"{'Канал':<32} {'last_id':>10} {'saved':>7}  last_synced_at")
    print("-" * 80)
    for ch in state:
        print(f"{ch.ref:<32} {ch.last_message_id:>10} {ch.total_saved:>7}  {ch.last_synced_at or '-'}")
    return 0


async def _cmd_sync(args: argparse.Namespace) -> int:
    try:
        mode = build_sync_mode(
            since=parse_date(args.since) if args.since else None,
            all_history=args.all_history,
            date_from=parse_date(args.date_from) if args.date_from else None,
            date_to=end_of_day(parse_date(args.date_to)) if args.date_to else None,
        )
    except ValueError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2

    try:
        media_filter = parse_media_filter(args.media, no_media=args.no_media)
    except ValueError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2

    if args.channel:
        refs = [normalize_channel_ref(args.channel)]
        if refs[0] is None:
            print(f"Ошибка: '{args.channel}' не похоже на канал", file=sys.stderr)
            return 2
    else:
        refs = load_from_txt()
        if not refs:
            print(f"channels.txt пуст. Добавьте каналы через 'add' или 'pick'.", file=sys.stderr)
            return 1

    state = State.load()
    client = build_client()
    try:
        await ensure_authorized(client)
        total_saved = 0
        total_skipped = 0
        failed: list[str] = []
        for ref in refs:
            try:
                res = await sync_channel(
                    client, ref, state, mode, media_filter,
                    force=args.force, dry_run=args.dry_run,
                )
                total_saved += res.saved
                total_skipped += res.skipped
            except Exception as e:
                log.exception("Канал %s: ошибка %s", ref, e)
                failed.append(str(ref))
        state.save()
        suffix = f", failed={len(failed)}" if failed else ""
        print(f"Итого: saved={total_saved}, skipped={total_skipped}{suffix}")
        if failed:
            print(f"Упали: {', '.join(failed)}", file=sys.stderr)
            return 1
        return 0
    finally:
        await client.disconnect()


def main(argv: list[str] | None = None) -> int:
    ensure_dirs()
    parser = _build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    try:
        if args.cmd == "init":
            return asyncio.run(_cmd_init())
        if args.cmd == "import-tdata":
            return asyncio.run(_cmd_import_tdata(args))
        if args.cmd == "pick":
            return asyncio.run(_cmd_pick())
        if args.cmd == "add":
            return _cmd_add(args.refs)
        if args.cmd == "list":
            return _cmd_list()
        if args.cmd == "sync":
            return asyncio.run(_cmd_sync(args))
        if args.cmd == "ui":
            # Lazy import: textual is an optional dependency (requirements-ui.txt).
            # Catch ImportError around run_tui (textual is imported inside app.py).
            try:
                from .tui import run_tui
                return run_tui(verbose=args.verbose)
            except ImportError as e:
                print(
                    "Для TUI-режима нужен textual. Установите: "
                    "pip install -r requirements-ui.txt",
                    file=sys.stderr,
                )
                log.debug("ImportError: %s", e)
                return 3
    except MissingCredentials as e:
        print(f"Ошибка конфигурации: {e}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("\nПрервано пользователем.", file=sys.stderr)
        return 130
    return 1
