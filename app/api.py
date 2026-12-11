"""API yang di-expose ke JavaScript lewat pywebview (window.pywebview.api).

pywebview menjalankan setiap panggilan method di thread terpisah. Untuk pekerjaan
berat (yt-dlp), method langsung return lalu hasilnya dikirim sebagai event lewat
`window.evaluate_js` (lihat app/events.py).
"""

from __future__ import annotations

import importlib.metadata
import logging
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

import webview

from app import __copyright__, __version__, binaries, cutter, downloader, localmedia, logs, paths, projects, settings, youtube
from app.media_server import MediaServer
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
        self._dl_lock = threading.Lock()
        self._dl_job: downloader.DownloadJob | None = None
        self._media: MediaServer | None = None
        self._media_lock = threading.Lock()
        self._cut_lock = threading.Lock()
        self._cut_job: cutter.CutJob | None = None
        self._client_errors = 0
        # File lokal yang sudah dipilih user lewat dialog: path (resolved) -> info ffprobe.
        self._local_files: dict[str, dict] = {}
        self._local_lock = threading.Lock()

    def _attach_window(self, window) -> None:
        self._window = window
        self._events.attach(window)
        self._drop_registered = False
        window.events.loaded += self._register_drop

    def _register_drop(self) -> None:
        """Drag & drop file ke jendela. Path lengkap hanya tersedia lewat event DOM pywebview
        (JS tidak boleh tahu path file), jadi drop ditangani di Python."""
        if self._drop_registered or self._window is None:
            return
        try:
            from webview.dom import DOMEventHandler
            self._window.dom.document.events.drop += DOMEventHandler(
                self._on_drop, prevent_default=True)
            self._drop_registered = True
        except Exception:  # noqa: BLE001
            log.exception("Drag & drop tidak bisa diaktifkan")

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
        if self._busy_message():
            return {"ok": False, "message": "Tunggu download/potong selesai dulu sebelum update yt-dlp."}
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

    def _kill_info_proc_locked(self) -> None:
        proc, self._info_proc = self._info_proc, None
        if proc is not None:
            binaries.kill_tree(proc)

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

    # ------------------------------------------------------------ download

    def start_download(self, url: str, quality: str) -> dict:
        """Mulai download ke cache. Return langsung:
        - {"ok": True, "cached": True, "path"} kalau file sudah ada di cache, atau
        - {"ok": True, "cached": False, "jobId"} lalu progress dikirim sebagai event
          {"type": "download", "jobId", "status": progress|done|error|cancelled, ...}.
        """
        try:
            norm = youtube.normalize_url(url)
        except youtube.InvalidUrlError as e:
            return {"ok": False, "message": str(e)}
        if quality not in downloader.QUALITIES:
            return {"ok": False, "message": "Pilih kualitas yang valid."}
        video_id = youtube.extract_video_id(norm)

        with self._dl_lock:
            if self._dl_job is not None and self._dl_job.running:
                return {"ok": False, "message": "Masih ada download yang berjalan. Tunggu selesai atau klik Batal."}

            cached = downloader.cached_file(video_id, quality)
            if cached is not None:
                log.info("Pakai cache: %s", cached)
                return {"ok": True, "cached": True, "path": str(cached),
                        "sizeBytes": cached.stat().st_size, "quality": quality}

            try:
                binaries.ytdlp_path(), binaries.deno_path(), binaries.ffmpeg_path()
            except binaries.BinaryMissingError as e:
                return {"ok": False, "message": str(e)}

            job = downloader.DownloadJob(norm, video_id, quality,
                                         emit=lambda **d: self._events.emit("download", **d))
            self._dl_job = job
        threading.Thread(target=job.run, name=f"download-{job.id}", daemon=True).start()
        return {"ok": True, "cached": False, "jobId": job.id, "quality": quality}

    def cancel_download(self) -> dict:
        with self._dl_lock:
            job = self._dl_job
        if job is None or not job.running:
            return {"ok": False, "message": "Tidak ada download yang berjalan."}
        threading.Thread(target=job.cancel, name="download-cancel", daemon=True).start()
        return {"ok": True}

    # ------------------------------------------------------------ preview

    def _media_server(self) -> MediaServer:
        with self._media_lock:
            if self._media is None:
                server = MediaServer()
                server.start()
                self._media = server
            return self._media

    def get_media_url(self, path: str) -> dict:
        """URL http://127.0.0.1 untuk file cache atau file lokal yang sudah dibuka (dipakai <video>)."""
        p, _ = self._source_file(path)
        if p is None:
            return {"ok": False, "message": "File media tidak ditemukan. Download ulang atau buka lagi filenya."}
        try:
            return {"ok": True, "url": self._media_server().register(p)}
        except OSError:
            log.exception("Media server gagal")
            return {"ok": False, "message": "Server preview lokal gagal dijalankan. Detail ada di file log."}

    # ------------------------------------------------------------ file lokal

    def open_local_file(self) -> dict:
        """Dialog pilih file video/audio dari komputer, lalu baca info-nya dengan ffprobe.

        Return {"ok", "cancelled"} atau {"ok", "cancelled": False, "file": {...info}}.
        """
        if self._window is None:
            return {"ok": False, "message": "Jendela belum siap."}
        try:
            picked = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                                     file_types=localmedia.dialog_filters())
        except Exception:  # noqa: BLE001
            log.exception("Dialog pilih file gagal")
            return {"ok": False, "message": "Dialog pilih file gagal dibuka."}
        if not picked:
            return {"ok": True, "cancelled": True}
        chosen = picked[0] if isinstance(picked, (list, tuple)) else picked
        return self._register_local_file(chosen)

    def _on_drop(self, event: dict) -> None:
        files = ((event or {}).get("dataTransfer") or {}).get("files") or []
        paths = [f["pywebviewFullPath"] for f in files if isinstance(f, dict) and f.get("pywebviewFullPath")]
        if not paths:
            self._events.emit("localfile", ok=False, dropped=True,
                              message="File tidak bisa dibuka lewat drag & drop. Pakai tombol Buka File….")
            return
        busy = self._busy_message()
        if busy:
            self._events.emit("localfile", ok=False, dropped=True,
                              message=f"{busy} Tunggu selesai dulu sebelum membuka file lain.")
            return
        res = self._register_local_file(paths[0])
        if len(paths) > 1 and res.get("ok"):
            res["note"] = "Hanya file pertama yang dibuka."
        self._events.emit("localfile", dropped=True, **res)

    def _register_local_file(self, path) -> dict:
        try:
            p = Path(path).resolve()
            info = localmedia.probe(p)
        except (localmedia.LocalMediaError, binaries.BinaryMissingError) as e:
            return {"ok": False, "message": str(e)}
        except OSError:
            log.exception("Gagal membaca file lokal %s", path)
            return {"ok": False, "message": "File tidak bisa dibaca. Pastikan file tidak sedang dipakai aplikasi lain."}
        except Exception:  # noqa: BLE001
            log.exception("Gagal membuka file lokal %s", path)
            return {"ok": False, "message": MSG_UNEXPECTED}
        with self._local_lock:
            self._local_files[str(p)] = info
        return {"ok": True, "cancelled": False, "file": info}

    def _source_file(self, path) -> tuple[Path | None, dict | None]:
        """(path, info file lokal | None) untuk sumber yang boleh dipakai, atau (None, None).

        Boleh: file di folder cache, atau file lokal yang sudah dipilih user lewat dialog.
        """
        p = self._cache_file(path)
        if p is not None:
            return p, None
        try:
            p = Path(path).resolve()
        except (OSError, TypeError, ValueError):
            return None, None
        with self._local_lock:
            info = self._local_files.get(str(p))
        if info is None or not p.is_file():
            return None, None
        return p, info

    # ------------------------------------------------------------ segmen tersimpan

    def get_segments(self, key: str) -> dict:
        """Segmen yang pernah disimpan untuk video/file ini (kosong kalau belum ada)."""
        try:
            return {"ok": True, "segments": projects.load(key)}
        except projects.ProjectError as e:
            return {"ok": False, "message": str(e)}

    def save_segments(self, key: str, segments, title: str = "") -> dict:
        try:
            return {"ok": True, "count": projects.save(key, segments, title)}
        except projects.ProjectError as e:
            return {"ok": False, "message": str(e)}
        except OSError:
            log.exception("Gagal menyimpan segmen %s", key)
            return {"ok": False, "message": "Gagal menyimpan segmen. Detail ada di file log."}

    # ------------------------------------------------------------ settings & output

    def get_settings(self) -> dict:
        return {"ok": True, "settings": settings.load()}

    def set_settings(self, changes: dict) -> dict:
        allowed = {k: v for k, v in (changes or {}).items()
                   if k in ("cutMode", "audioFormat", "aspect", "verticalFit", "cropX", "outputMode",
                            "nameTemplate")}
        if "nameTemplate" in allowed:
            err = cutter.validate_template(allowed["nameTemplate"])
            if err:
                return {"ok": False, "message": err}
        try:
            return {"ok": True, "settings": settings.update(**allowed)}
        except ValueError:
            return {"ok": False, "message": "Pengaturan tidak valid."}
        except OSError:
            log.exception("Gagal menyimpan settings")
            return {"ok": False, "message": "Gagal menyimpan pengaturan. Detail ada di file log."}

    def preview_name(self, template: str, title: str = "") -> dict:
        """Contoh nama file dari template (dipakai UI saat user mengetik)."""
        err = cutter.validate_template(template)
        if err:
            return {"ok": False, "message": err}
        stem = cutter.output_stem(title or "Judul Video", "Gol Menalo", "", template, 2, 159.25, 174.85)
        return {"ok": True, "example": f"{stem}.mp4"}

    def choose_output_dir(self) -> dict:
        """Buka dialog pilih folder; simpan pilihan ke settings."""
        if self._window is None:
            return {"ok": False, "message": "Jendela belum siap."}
        current = settings.load()["outputDir"]
        start_dir = current if Path(current).is_dir() else str(Path.home())
        try:
            picked = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start_dir)
        except Exception:  # noqa: BLE001
            log.exception("Dialog folder gagal")
            return {"ok": False, "message": "Dialog pilih folder gagal dibuka."}
        if not picked:
            return {"ok": True, "cancelled": True, "settings": settings.load()}
        folder = picked[0] if isinstance(picked, (list, tuple)) else picked
        try:
            cutter.ensure_writable_dir(Path(folder))
            return {"ok": True, "cancelled": False, "settings": settings.update(outputDir=str(Path(folder)))}
        except cutter.CutError as e:
            return {"ok": False, "message": str(e)}

    def open_folder(self, path: str | None = None) -> dict:
        """Buka folder di file manager. Kalau path adalah file, folder-nya dibuka dengan file itu terpilih.

        Tidak pernah 'menjalankan' file: file hanya ditunjuk lewat explorer /select.
        """
        target = Path(path) if path else Path(settings.load()["outputDir"])
        try:
            if target.is_file():
                if sys.platform == "win32":
                    explorer = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "explorer.exe"
                    binaries.open_detached([explorer, "/select,", target])
                    return {"ok": True}
                if sys.platform == "darwin":
                    binaries.open_detached(["open", "-R", target])
                    return {"ok": True}
                target = target.parent
            if not target.is_dir():
                return {"ok": False, "message": "Folder tidak ditemukan."}
            if sys.platform == "win32":
                os.startfile(str(target))  # noqa: S606 - hanya folder
            elif sys.platform == "darwin":
                binaries.open_detached(["open", target])
            else:
                binaries.open_detached(["xdg-open", target])
            return {"ok": True}
        except OSError:
            log.exception("Gagal membuka folder %s", target)
            return {"ok": False, "message": "Gagal membuka folder."}

    # ------------------------------------------------------------ potong

    def start_cut(self, params: dict) -> dict:
        """params: {source, title, segments: [{name, start, end}], mode, audioFormat,
        vertical?: {fit: crop|blur, x: 0..1}, merge?: bool}.

        Progress dikirim sebagai event
        {"type": "cut", "jobId", "status": progress|segment_done|done|cancelled|error, ...}.
        """
        params = params or {}
        source, local = self._source_file(params.get("source"))
        if source is None:
            return {"ok": False, "message": "File sumber tidak ditemukan. Download ulang atau buka lagi filenya."}
        mode = params.get("mode")
        audio_format = params.get("audioFormat") or "m4a"
        if mode not in settings.CUT_MODES or audio_format not in settings.AUDIO_FORMATS:
            return {"ok": False, "message": "Mode potong tidak valid."}
        try:
            segments = cutter.validate_segments(params.get("segments"))
        except cutter.CutError as e:
            return {"ok": False, "message": str(e)}
        vertical = params.get("vertical")
        if vertical:
            try:
                vertical = {"fit": vertical["fit"], "x": float(vertical.get("x", 0.5))}
            except (KeyError, TypeError, ValueError):
                vertical = None
            if vertical is None or vertical["fit"] not in settings.VERTICAL_FITS or not 0 <= vertical["x"] <= 1:
                return {"ok": False, "message": "Pengaturan format vertikal tidak valid."}

        with self._dl_lock:
            downloading = self._dl_job is not None and self._dl_job.running
        if downloading:
            return {"ok": False, "message": "Tunggu download selesai dulu sebelum memotong."}
        with self._cut_lock:
            if self._cut_job is not None and self._cut_job.running:
                return {"ok": False, "message": "Proses potong masih berjalan."}
            current = settings.load()
            out_dir = Path(current["outputDir"])
            try:
                settings.update(cutMode=mode, audioFormat=audio_format)
            except (ValueError, OSError):
                log.exception("Gagal menyimpan mode potong")
            job = cutter.CutJob(source, str(params.get("title") or ""), segments, out_dir, mode,
                                audio_format, emit=lambda **d: self._events.emit("cut", **d),
                                kind=local["kind"] if local else None,
                                acodec=local["acodec"] if local else None,
                                vertical=vertical or None, merge=bool(params.get("merge")),
                                name_template=current["nameTemplate"])
            self._cut_job = job
        threading.Thread(target=job.run, name=f"cut-{job.id}", daemon=True).start()
        return {"ok": True, "jobId": job.id, "count": len(segments), "outputDir": str(out_dir)}

    def cancel_cut(self) -> dict:
        with self._cut_lock:
            job = self._cut_job
        if job is None or not job.running:
            return {"ok": False, "message": "Tidak ada proses potong yang berjalan."}
        threading.Thread(target=job.cancel, name="cut-cancel", daemon=True).start()
        return {"ok": True}

    @staticmethod
    def _cache_file(path) -> Path | None:
        """Path di dalam folder cache yang benar-benar ada, atau None."""
        try:
            p = Path(path).resolve()
            root = downloader.cache_root().resolve()
        except (OSError, TypeError, ValueError):
            return None
        return p if p.is_relative_to(root) and p.is_file() else None

    def _busy_message(self) -> str | None:
        with self._dl_lock:
            if self._dl_job is not None and self._dl_job.running:
                return "Download sedang berjalan."
        with self._cut_lock:
            if self._cut_job is not None and self._cut_job.running:
                return "Proses potong sedang berjalan."
        return None

    # ------------------------------------------------------------ cache

    def get_cache_info(self) -> dict:
        try:
            return {"ok": True, **downloader.cache_info()}
        except OSError:
            log.exception("Gagal membaca ukuran cache")
            return {"ok": False, "message": "Gagal membaca ukuran cache."}

    def clear_cache(self) -> dict:
        busy = self._busy_message()
        if busy:
            return {"ok": False, "message": f"{busy} Tunggu selesai dulu sebelum membersihkan cache."}
        with self._media_lock:
            if self._media is not None:
                self._media.forget_under(downloader.cache_root())
        try:
            res = downloader.clear_cache()
            info = downloader.cache_info()
        except OSError:
            log.exception("Gagal membersihkan cache")
            return {"ok": False, "message": "Gagal membersihkan cache. Detail ada di file log."}
        message = None
        if res["failed"]:
            message = "Sebagian file cache sedang dipakai sehingga tidak terhapus. Coba lagi sebentar lagi."
        return {"ok": True, "message": message, **res, **info}

    # ------------------------------------------------------------ bantuan

    def get_about(self) -> dict:
        try:
            webview_version = importlib.metadata.version("pywebview")
        except importlib.metadata.PackageNotFoundError:
            webview_version = "?"
        return {
            "ok": True,
            "app": __version__,
            "copyright": __copyright__,
            "python": platform.python_version(),
            "pywebview": webview_version,
            "os": platform.platform(terse=True),
            "dataDir": str(paths.app_data_dir()),
            "logFile": str(logs.log_file()),
        }

    def open_log(self) -> dict:
        path = logs.log_file()
        try:
            path.touch(exist_ok=True)
            if sys.platform == "win32":
                notepad = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "notepad.exe"
                binaries.open_detached([notepad, path])
            elif sys.platform == "darwin":
                binaries.open_detached(["open", "-t", path])
            else:
                binaries.open_detached(["xdg-open", path])
            return {"ok": True, "path": str(path)}
        except OSError:
            log.exception("Gagal membuka log")
            return {"ok": False, "message": f"Gagal membuka log. Lokasinya: {path}"}

    def open_data_folder(self) -> dict:
        return self.open_folder(str(paths.app_data_dir()))

    def log_client_error(self, message: str) -> dict:
        """Error JavaScript dari UI ikut dicatat ke file log (dibatasi supaya tidak membanjiri)."""
        self._client_errors += 1
        if self._client_errors <= 50:
            log.error("[UI] %s", str(message)[:2000])
        return {"ok": True}

    def _shutdown(self) -> None:
        """Dipanggil saat jendela ditutup: hentikan semua proses yang masih jalan."""
        # Jendela sudah/akan di-dispose; jangan kirim event lagi ke WebView.
        self._events.attach(None)
        with self._dl_lock:
            dl_job = self._dl_job
        with self._cut_lock:
            cut_job = self._cut_job
        for job in (dl_job, cut_job):
            if job is not None and job.running:
                job.cancel()
                job.wait(10)
        with self._info_lock:
            self._kill_info_proc_locked()
        with self._media_lock:
            if self._media is not None:
                self._media.stop()
                self._media = None
        binaries.kill_all()  # jaring pengaman: proses apa pun yang masih tersisa
