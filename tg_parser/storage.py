from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from .utils import DATA_DIR

log = logging.getLogger(__name__)


def channel_dir(slug: str) -> Path:
    d = DATA_DIR / slug
    d.mkdir(parents=True, exist_ok=True)
    return d


def post_path(slug: str, date: datetime, msg_id: int) -> Path:
    day = date.strftime("%Y-%m-%d")
    d = channel_dir(slug) / day
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{msg_id}.json"


def media_dir(slug: str, date: datetime) -> Path:
    day = date.strftime("%Y-%m-%d")
    d = channel_dir(slug) / day / "media"
    d.mkdir(parents=True, exist_ok=True)
    return d


def post_exists(slug: str, date: datetime, msg_id: int) -> bool:
    return post_path(slug, date, msg_id).exists()


def save_post(
    slug: str,
    date: datetime,
    msg_id: int,
    payload: dict,
    *,
    force: bool = False,
) -> bool:
    """Write JSON post. Returns True if the file was created/overwritten."""
    import os
    path = post_path(slug, date, msg_id)
    if path.exists() and not force:
        return False
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    os.replace(tmp_path, path)
    return True
