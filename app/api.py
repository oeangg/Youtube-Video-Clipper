"""API yang di-expose ke JavaScript lewat pywebview (window.pywebview.api)."""

from __future__ import annotations

import platform
import time

from app import __version__


class Api:
    """Semua method publik di class ini bisa dipanggil dari JS.

    Catatan: atribut yang diawali underscore tidak di-expose oleh pywebview.
    """

    def __init__(self) -> None:
        self._window = None

    def _attach_window(self, window) -> None:
        self._window = window

    def ping(self) -> dict:
        """Tes bridge JS <-> Python."""
        return {
            "ok": True,
            "message": "pong",
            "version": __version__,
            "python": platform.python_version(),
            "platform": platform.system(),
            "time": time.time(),
        }
