"""API yang di-expose ke JavaScript lewat pywebview (window.pywebview.api).

pywebview menjalankan setiap panggilan method di thread terpisah, jadi method
yang lambat (subprocess) tidak membuat UI freeze.
"""

from __future__ import annotations

import logging
import platform
import time

from app import __version__, binaries

log = logging.getLogger(__name__)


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

    def get_binary_status(self) -> dict:
        try:
            return {"ok": True, **binaries.status()}
        except Exception:  # noqa: BLE001
            log.exception("get_binary_status gagal")
            return {"ok": False, "message": "Gagal memeriksa binary. Lihat file log untuk detail."}

    def update_ytdlp(self) -> dict:
        try:
            return binaries.update_ytdlp()
        except Exception:  # noqa: BLE001
            log.exception("update_ytdlp gagal")
            return {"ok": False, "message": "Update yt-dlp gagal. Lihat file log untuk detail."}
