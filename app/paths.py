"""Lokasi folder: resource bawaan app dan folder app data user yang writable."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "YTClipper"


def is_frozen() -> bool:
    """True kalau berjalan dari hasil build PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Root project saat development, atau folder bundle PyInstaller (_MEIPASS)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def app_data_dir() -> Path:
    """Folder data user yang writable (settings, log, binary, cache).

    Bisa di-override lewat env YTCLIPPER_DATA_DIR (dipakai test).
    """
    override = os.environ.get("YTCLIPPER_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        base = Path(root) / APP_NAME
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        base = Path(root) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def logs_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d
