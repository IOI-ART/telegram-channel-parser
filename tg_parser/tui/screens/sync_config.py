from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import (
    Button,
    Checkbox,
    Footer,
    Header,
    Input,
    Label,
    RadioButton,
    RadioSet,
    Select,
    SelectionList,
    Static,
)

from ...channels import load_from_txt
from ...fetcher import SyncMode, build_sync_mode
from ...media import ALL_MEDIA_TYPES, parse_media_filter
from ...utils import CONFIG_DIR, end_of_day, normalize_channel_ref, parse_date

log = logging.getLogger(__name__)


@dataclass
class SyncParams:
    """Набор параметров, который SyncRunScreen получает от конфигуратора."""
    mode: SyncMode
    media_filter: set[str]
    refs: list[str | int]
    force: bool
    dry_run: bool


DEFAULT_MEDIA = ("photo",)
SETTINGS_FILE = CONFIG_DIR / "tui_sync_settings.json"
VALID_MODES = {"m_incremental", "m_since", "m_range", "m_all"}


def _load_settings() -> dict:
    """Read saved sync-form defaults; return {} if file is absent/broken."""
    if not SETTINGS_FILE.exists():
        return {}
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        log.warning("Не удалось прочитать %s, использую дефолты", SETTINGS_FILE)
        return {}


def _save_settings(data: dict) -> None:
    """Atomic write to tui_sync_settings.json."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=".tui_sync_settings-", suffix=".json", dir=SETTINGS_FILE.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, SETTINGS_FILE)
    except Exception:
        Path(tmp_path).unlink(missing_ok=True)
        raise


class SyncConfigScreen(Screen):
    """Sync parameters form. Depth validation is done by build_sync_mode()."""

    DEFAULT_CSS = """
    SyncConfigScreen VerticalScroll.form {
        height: 1fr;
        padding: 1 2;
    }
    SyncConfigScreen Vertical.footer-bar {
        height: auto;
        background: $panel;
        border-top: solid $primary;
        padding: 1 2;
    }
    SyncConfigScreen Static.title {
        text-style: bold;
        margin-bottom: 1;
    }
    SyncConfigScreen Label.section {
        margin-top: 1;
        color: $accent;
        text-style: bold;
    }
    SyncConfigScreen RadioSet, SyncConfigScreen SelectionList {
        border: round $primary;
        margin-bottom: 1;
    }
    SyncConfigScreen Input {
        margin-bottom: 1;
    }
    SyncConfigScreen Horizontal.buttons {
        height: 3;
        align: right middle;
    }
    SyncConfigScreen Horizontal.buttons Button {
        margin-left: 2;
    }
    SyncConfigScreen Static#status {
        color: $success;
    }
    SyncConfigScreen Static#error {
        color: $error;
        margin-bottom: 1;
    }
    SyncConfigScreen Static.hint {
        color: $text-muted;
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        ("f5", "run", "Запустить"),
        ("ctrl+s", "save", "Сохранить"),
        ("escape", "back", "Назад"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        refs_from_file = load_from_txt()
        channel_options = [("Все из channels.txt", "__all__")]
        for r in refs_from_file:
            channel_options.append((str(r), str(r)))

        saved = _load_settings()

        mode_id = saved.get("mode") if saved.get("mode") in VALID_MODES else "m_incremental"
        media_saved = saved.get("media")
        media_set = set(media_saved) if isinstance(media_saved, list) else set(DEFAULT_MEDIA)

        saved_channel = saved.get("channel", "__all__")
        if saved_channel != "__all__" and not any(
            opt[1] == saved_channel for opt in channel_options
        ):
            saved_channel = "__all__"

        yield VerticalScroll(
            Static("Параметры синхронизации", classes="title"),
            Label("Глубина", classes="section"),
            RadioSet(
                RadioButton(
                    "Только новые (incremental)",
                    value=(mode_id == "m_incremental"),
                    id="m_incremental",
                ),
                RadioButton("С даты (--since)", value=(mode_id == "m_since"), id="m_since"),
                RadioButton(
                    "Диапазон дат (--from/--to)",
                    value=(mode_id == "m_range"),
                    id="m_range",
                ),
                RadioButton("Вся история (--all)", value=(mode_id == "m_all"), id="m_all"),
                id="mode",
            ),
            Input(
                value=saved.get("since", ""),
                placeholder="--since YYYY-MM-DD",
                id="since",
            ),
            Input(
                value=saved.get("date_from", ""),
                placeholder="--from YYYY-MM-DD",
                id="date_from",
            ),
            Input(
                value=saved.get("date_to", ""),
                placeholder="--to   YYYY-MM-DD",
                id="date_to",
            ),
            Label("Медиа", classes="section"),
            SelectionList[str](
                *[(t, t, t in media_set) for t in sorted(ALL_MEDIA_TYPES)],
                id="media",
            ),
            Checkbox(
                "Не скачивать медиа (--no-media)",
                value=bool(saved.get("no_media", False)),
                id="no_media",
            ),
            Label("Каналы", classes="section"),
            Select(
                options=channel_options,
                value=saved_channel,
                allow_blank=False,
                id="channel",
            ),
            Label("Опции", classes="section"),
            Checkbox(
                "Перезаписывать существующие (--force)",
                value=bool(saved.get("force", False)),
                id="force",
            ),
            Checkbox(
                "Только считать, не писать (--dry-run)",
                value=bool(saved.get("dry_run", False)),
                id="dry_run",
            ),
            Static("", id="status"),
            classes="form",
        )
        yield Vertical(
            Static(
                "F5 — запустить парсинг · Ctrl+S — сохранить · Esc — назад",
                classes="hint",
            ),
            Static("", id="error"),
            Horizontal(
                Button("Назад", id="back"),
                Button("Сохранить", id="save"),
                Button("▶ Запустить парсинг (F5)", id="run", variant="primary"),
                classes="buttons",
            ),
            classes="footer-bar",
        )
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "back":
            self.dismiss(None)
        elif event.button.id == "save":
            self._save_and_back()
        elif event.button.id == "run":
            self._run()

    def action_back(self) -> None:
        self.dismiss(None)

    def action_save(self) -> None:
        self._save_and_back()

    def action_run(self) -> None:
        self._run()

    def _selected_mode(self) -> str:
        radio = self.query_one("#mode", RadioSet)
        pressed = radio.pressed_button
        return pressed.id if pressed is not None else "m_incremental"

    def _collect_settings(self) -> dict:
        """Snapshot of the form values, safe to persist as JSON."""
        media_sel = list(self.query_one("#media", SelectionList).selected)
        channel_val = self.query_one("#channel", Select).value
        return {
            "mode": self._selected_mode(),
            "since": self.query_one("#since", Input).value.strip(),
            "date_from": self.query_one("#date_from", Input).value.strip(),
            "date_to": self.query_one("#date_to", Input).value.strip(),
            "media": media_sel,
            "no_media": self.query_one("#no_media", Checkbox).value,
            "channel": str(channel_val) if channel_val is not None else "__all__",
            "force": self.query_one("#force", Checkbox).value,
            "dry_run": self.query_one("#dry_run", Checkbox).value,
        }

    def _save_and_back(self) -> None:
        """Persist the form and return to the main screen."""
        try:
            _save_settings(self._collect_settings())
        except Exception as e:
            self.query_one("#error", Static).update(f"Не удалось сохранить: {e}")
            return
        self.dismiss(None)

    def _run(self) -> None:
        error_widget = self.query_one("#error", Static)
        error_widget.update("")
        try:
            params = self._build_params()
        except ValueError as e:
            error_widget.update(str(e))
            return

        # Persist last-used values so next open restores the same form.
        try:
            _save_settings(self._collect_settings())
        except Exception:
            log.exception("Не удалось сохранить %s перед запуском", SETTINGS_FILE)

        from .sync_run import SyncRunScreen

        async def _after(result: object | None) -> None:
            self.dismiss(result)

        self.app.push_screen(SyncRunScreen(params), _after)

    def _build_params(self) -> SyncParams:
        mode_id = self._selected_mode()
        since_txt = self.query_one("#since", Input).value.strip()
        from_txt = self.query_one("#date_from", Input).value.strip()
        to_txt = self.query_one("#date_to", Input).value.strip()

        kwargs = {"all_history": False, "since": None, "date_from": None, "date_to": None}
        if mode_id == "m_since":
            if not since_txt:
                raise ValueError("Заполните дату для --since (YYYY-MM-DD)")
            kwargs["since"] = parse_date(since_txt)
        elif mode_id == "m_range":
            if not from_txt or not to_txt:
                raise ValueError("Заполните обе границы диапазона (--from и --to)")
            kwargs["date_from"] = parse_date(from_txt)
            kwargs["date_to"] = end_of_day(parse_date(to_txt))
        elif mode_id == "m_all":
            kwargs["all_history"] = True
        # incremental — all None

        mode = build_sync_mode(**kwargs)

        media_sel = self.query_one("#media", SelectionList).selected
        no_media = self.query_one("#no_media", Checkbox).value
        media_filter = parse_media_filter(",".join(media_sel) if media_sel else "", no_media=no_media)

        channel_val = self.query_one("#channel", Select).value
        if channel_val == "__all__":
            refs = load_from_txt()
            if not refs:
                raise ValueError("channels.txt пуст. Сначала добавьте каналы (p).")
        else:
            normalized = normalize_channel_ref(str(channel_val))
            if normalized is None:
                raise ValueError(f"Некорректная ссылка на канал: {channel_val}")
            refs = [normalized]

        return SyncParams(
            mode=mode,
            media_filter=media_filter,
            refs=refs,
            force=self.query_one("#force", Checkbox).value,
            dry_run=self.query_one("#dry_run", Checkbox).value,
        )
