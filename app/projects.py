"""Simpan daftar segmen per video/file di folder app data, supaya tidak hilang saat app ditutup.

    <app data>/projects/<key>.json
    key = ID video YouTube (11 karakter) atau ID file lokal ("local-<12 hex>", lihat localmedia.local_id)

Ditulis atomik. Daftar kosong = file dihapus.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
from pathlib import Path

from app import paths

log = logging.getLogger(__name__)

VERSION = 1
MAX_SEGMENTS = 500
MAX_NAME = 80
_KEY_RE = re.compile(r"^(?:[A-Za-z0-9_-]{11}|local-[0-9a-f]{12})$")
_lock = threading.Lock()


class ProjectError(ValueError):
    """Pesan sudah siap ditampilkan ke user."""


def projects_dir() -> Path:
    d = paths.app_data_dir() / "projects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def project_file(key: str) -> Path:
    if not isinstance(key, str) or not _KEY_RE.match(key):
        raise ProjectError("ID video tidak valid.")
    return projects_dir() / f"{key}.json"


def clean_segments(raw) -> list[dict]:
    """Ambil segmen yang valid saja: {name, start, end} dengan 0 <= start < end."""
    if not isinstance(raw, list):
        raise ProjectError("Data segmen tidak valid.")
    out = []
    for s in raw[:MAX_SEGMENTS]:
        if not isinstance(s, dict):
            continue
        try:
            start, end = float(s["start"]), float(s["end"])
        except (KeyError, TypeError, ValueError):
            continue
        name = str(s.get("name") or "").strip()[:MAX_NAME]
        if not name or not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end <= start:
            continue
        out.append({"name": name, "start": round(start, 3), "end": round(end, 3)})
    return out


def load(key: str) -> list[dict]:
    f = project_file(key)
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        log.exception("File segmen rusak, diabaikan: %s", f)
        return []
    if not isinstance(data, dict):
        return []
    try:
        return clean_segments(data.get("segments"))
    except ProjectError:
        return []


def save(key: str, segments, title: str = "") -> int:
    """Simpan segmen; return jumlah yang disimpan. Daftar kosong menghapus file."""
    f = project_file(key)
    clean = clean_segments(segments)
    with _lock:
        if not clean:
            f.unlink(missing_ok=True)
            return 0
        payload = {"version": VERSION, "key": key, "title": str(title or "")[:300],
                   "updatedAt": int(time.time()), "segments": clean}
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)
    return len(clean)
