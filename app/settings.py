"""Settings user (JSON di folder app data). Ditulis atomik supaya tidak korup kalau app ditutup paksa."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path

from app import paths

log = logging.getLogger(__name__)

FILE_NAME = "settings.json"

CUT_MODES = ("fast", "accurate")
AUDIO_FORMATS = ("m4a", "mp3")
ASPECTS = ("original", "vertical")
VERTICAL_FITS = ("crop", "blur")
OUTPUT_MODES = ("separate", "merge")

_lock = threading.Lock()


def settings_file() -> Path:
    return paths.app_data_dir() / FILE_NAME


def default_output_dir() -> str:
    home = Path.home()
    base = home / ("Movies" if sys.platform == "darwin" else "Videos")
    if not base.is_dir():
        base = home
    return str(base / "YT Clipper")


def defaults() -> dict:
    return {"outputDir": default_output_dir(), "cutMode": "fast", "audioFormat": "m4a",
            "aspect": "original", "verticalFit": "crop", "cropX": 0.5, "outputMode": "separate",
            "nameTemplate": "{judul} - {segmen}"}


def _validate(key: str, value) -> bool:
    if key == "outputDir":
        return isinstance(value, str) and bool(value.strip()) and Path(value).is_absolute()
    if key == "cutMode":
        return value in CUT_MODES
    if key == "audioFormat":
        return value in AUDIO_FORMATS
    if key == "aspect":
        return value in ASPECTS
    if key == "verticalFit":
        return value in VERTICAL_FITS
    if key == "nameTemplate":
        from app.cutter import validate_template  # hindari import melingkar saat modul dimuat
        return not validate_template(value)
    if key == "outputMode":
        return value in OUTPUT_MODES
    if key == "cropX":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1
    return False


def load() -> dict:
    data = defaults()
    try:
        raw = json.loads(settings_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return data
    except (OSError, ValueError):
        log.exception("settings.json rusak; memakai default")
        return data
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in data and _validate(key, value):
                data[key] = value
    return data


def update(**changes) -> dict:
    """Simpan perubahan yang valid. Raise ValueError kalau ada nilai tidak valid."""
    for key, value in changes.items():
        if key not in defaults() or not _validate(key, value):
            raise ValueError(f"Setting tidak valid: {key}={value!r}")
    with _lock:
        data = load()
        data.update(changes)
        target = settings_file()
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    return data
