"""API yang di-expose ke JavaScript lewat pywebview (window.pywebview.api).

pywebview menjalankan setiap panggilan method di thread terpisah. Untuk pekerjaan
berat (yt-dlp), method langsung return lalu hasilnya dikirim sebagai event lewat
`window.evaluate_js` (lihat app/events.py).
"""

from __future__ import annotations

import logging
import platform
import subprocess
import threading
import time

from app import __version__, binaries, youtube
from app.events import EventEmitter

log = logging.getLogger(__name__)

MSG_UNEXPECTED = "Terjadi kesalahan tak terduga. Detail ada di file log."


class Api:
    """Semua method publik di class ini bisa dipanggil dari JS.

    Catatan: atribut yang diawali underscore tidak di-expose oleh pywebview.
    """

    def __init__(self) -> None:
        self._window = None
        self._events = EventEmitter()
        self._info_lock = threading.Lock()
        self._info_seq = 0
        self._info_proc: subprocess.Popen | None = None

    def _attach_window(self, window) -> None:
        self._window = window
        self._events.attach(window)

    # ------------------------------------------------------------ umum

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

    # ------------------------------------------------------------ binary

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

    # ------------------------------------------------------------ info video

    def get_info(self, url: str) -> dict:
        """Validasi URL lalu ambil info di worker thread.

        Return langsung {"ok", "requestId"} atau {"ok": False, "message"}.
        Hasil akhir dikirim sebagai event {"type": "info", "requestId", "ok", "data" | "message"}.
        Request baru otomatis membatalkan request sebelumnya.
        """
        try:
            norm = youtube.normalize_url(url)
        except youtube.InvalidUrlError as e:
            return {"ok": False, "message": str(e)}

        with self._info_lock:
            self._info_seq += 1
            req = self._info_seq
            self._kill_info_proc_locked()

        threading.Thread(target=self._info_worker, args=(req, norm),
                         name=f"info-{req}", daemon=True).start()
        return {"ok": True, "requestId": req, "url": norm}

    def cancel_info(self) -> dict:
        with self._info_lock:
            self._info_seq += 1
            self._kill_info_proc_locked()
        return {"ok": True}

    def _kill_info_proc_locked(self) -> None:
        proc, self._info_proc = self._info_proc, None
        if proc is not None and proc.poll() is None:
            proc.kill()

    def _info_worker(self, req: int, url: str) -> None:
        def register(proc: subprocess.Popen) -> bool:
            with self._info_lock:
                if req != self._info_seq:
                    return False
                self._info_proc = proc
                return True

        try:
            payload = {"ok": True, "data": youtube.fetch_info(url, on_start=register)}
        except (youtube.InfoError, binaries.BinaryMissingError) as e:
            payload = {"ok": False, "message": str(e)}
        except Exception:  # noqa: BLE001
            log.exception("get_info gagal untuk %s", url)
            payload = {"ok": False, "message": MSG_UNEXPECTED}

        with self._info_lock:
            if req != self._info_seq:
                return  # sudah digantikan request lain / dibatalkan
            self._info_proc = None
        self._events.emit("info", requestId=req, **payload)
