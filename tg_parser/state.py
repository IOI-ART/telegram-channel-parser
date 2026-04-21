from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator

from .utils import STATE_FILE, CONFIG_DIR, utc_now_iso

STATE_VERSION = 1


@dataclass
class ChannelState:
    ref: str                      # key in state.json (normalized @username or str(id))
    title: str = ""
    slug: str = ""
    id: int | None = None
    added_at: str = ""
    last_synced_at: str | None = None
    last_message_id: int = 0      # maximum id of downloaded message
    first_message_id: int | None = None  # minimum id of downloaded message
    total_saved: int = 0


class State:
    def __init__(self, path: Path = STATE_FILE):
        self.path = path
        self.version = STATE_VERSION
        self.channels: dict[str, ChannelState] = {}

    @classmethod
    def load(cls, path: Path = STATE_FILE) -> "State":
        inst = cls(path)
        if not path.exists():
            return inst
        raw = json.loads(path.read_text(encoding="utf-8"))
        inst.version = raw.get("version", STATE_VERSION)
        for ref, data in (raw.get("channels") or {}).items():
            inst.channels[ref] = ChannelState(ref=ref, **{
                k: v for k, v in data.items() if k in ChannelState.__dataclass_fields__
            })
        return inst

    def save(self) -> None:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": self.version,
            "channels": {
                ref: {k: v for k, v in asdict(ch).items() if k != "ref"}
                for ref, ch in self.channels.items()
            },
        }
        # Atomic write: write to a temp file in the same directory and rename.
        fd, tmp_path = tempfile.mkstemp(
            prefix=".state-", suffix=".json", dir=self.path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self.path)
        except Exception:
            Path(tmp_path).unlink(missing_ok=True)
            raise

    def upsert(self, ref: str, **fields) -> ChannelState:
        ch = self.channels.get(ref)
        if ch is None:
            ch = ChannelState(ref=ref, added_at=utc_now_iso())
            self.channels[ref] = ch
        for k, v in fields.items():
            if hasattr(ch, k) and v is not None:
                setattr(ch, k, v)
        return ch

    def __iter__(self) -> Iterator[ChannelState]:
        return iter(self.channels.values())

    def __contains__(self, ref: str) -> bool:
        return ref in self.channels
