"""Download video/audio YouTube ke folder cache app data via yt-dlp.

Struktur cache:
    <app data>/cache/<video_id>/720p.mp4
    <app data>/cache/<video_id>/1080p.mp4
    <app data>/cache/<video_id>/audio.m4a     (dipakai untuk kualitas m4a & mp3)
    <app data>/cache/<video_id>/.tmp-<nama>/  (folder kerja; dihapus setelah selesai/batal)

File hanya dipindah ke nama final setelah yt-dlp sukses, jadi file yang ada di
nama final selalu lengkap dan aman dipakai ulang.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Callable

from app import binaries, paths
from app.errors import friendly_ytdlp_error

log = logging.getLogger(__name__)

QUALITIES: dict[str, dict] = {
    "720": {"kind": "video", "height": 720, "file": "720p.mp4"},
    "1080": {"kind": "video", "height": 1080, "file": "1080p.mp4"},
    "1440": {"kind": "video", "height": 1440, "file": "1440p.mp4"},
    "2160": {"kind": "video", "height": 2160, "file": "2160p.mp4"},
    "m4a": {"kind": "audio", "file": "audio.m4a"},
    # MP3 dibuat saat ekspor klip; sumber di cache tetap m4a supaya bisa di-preview.
    "mp3": {"kind": "audio", "file": "audio.m4a"},
}

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")

PROGRESS_PREFIX = "YTC|"
_PROGRESS_FIELDS = (
    "progress.status", "progress.downloaded_bytes", "progress.total_bytes",
    "progress.total_bytes_estimate", "progress.speed", "progress.eta",
    "progress.fragment_index", "progress.fragment_count", "info.vcodec", "info.acodec",
)
PROGRESS_TEMPLATE = "download:" + PROGRESS_PREFIX + "|".join(f"%({f})s" for f in _PROGRESS_FIELDS)

STAGE_LABELS = {
    "prepare": "Menyiapkan…",
    "video": "Mengunduh video",
    "audio": "Mengunduh audio",
    "merge": "Menggabungkan video & audio",
    "process": "Memproses file",
}
# (awal, porsi) dari progress keseluruhan per tahap
_WEIGHTS = {
    "video": {"prepare": (0, 0), "video": (0, 80), "audio": (80, 15), "merge": (95, 5), "process": (95, 5)},
    "audio": {"prepare": (0, 0), "audio": (0, 95), "merge": (95, 5), "process": (95, 5)},
}


class DownloadError(RuntimeError):
    """Pesan sudah siap ditampilkan ke user."""


# ---------------------------------------------------------------- cache

def cache_root() -> Path:
    d = paths.app_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def video_cache_dir(video_id: str) -> Path:
    if not _VIDEO_ID.match(video_id or ""):
        raise ValueError(f"ID video tidak valid: {video_id!r}")
    return cache_root() / video_id


def cache_file(video_id: str, quality: str) -> Path:
    return video_cache_dir(video_id) / QUALITIES[quality]["file"]


def cached_file(video_id: str, quality: str) -> Path | None:
    p = cache_file(video_id, quality)
    return p if p.is_file() and p.stat().st_size > 0 else None


def rmtree_retry(path: Path, attempts: int = 15, delay: float = 0.2) -> bool:
    """Hapus folder; di Windows file kadang masih terkunci sesaat setelah proses dibunuh."""
    for _ in range(attempts):
        if not path.exists():
            return True
        try:
            shutil.rmtree(path)
            return True
        except OSError:
            time.sleep(delay)
    log.warning("Gagal menghapus folder sementara: %s", path)
    return False


def _size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def cache_info() -> dict:
    root = cache_root()
    videos = [p for p in root.iterdir() if p.is_dir()]
    return {"bytes": _size_of(root), "videos": len(videos), "path": str(root)}


def clear_cache() -> dict:
    """Hapus seluruh isi cache. File yang sedang dipakai dilewati dan dilaporkan."""
    freed, failed = 0, []
    for child in cache_root().iterdir():
        size = _size_of(child)
        if child.is_dir():
            ok = rmtree_retry(child, attempts=10)
        else:
            try:
                child.unlink()
                ok = True
            except OSError:
                ok = False
        if ok:
            freed += size
        else:
            failed.append(child.name)
    log.info("Cache dibersihkan: %d byte dibebaskan, gagal: %s", freed, failed)
    return {"freedBytes": freed, "failed": failed}


# ---------------------------------------------------------------- command

def format_args(quality: str) -> list[str]:
    spec = QUALITIES[quality]
    if spec["kind"] == "audio":
        return ["-f", "ba[ext=m4a]/ba[acodec^=mp4a]/ba", "-S", "channels:2",
                "-x", "--audio-format", "m4a"]
    h = spec["height"]
    if h > 1080:
        # YouTube hanya punya H.264 sampai 1080p; di atasnya VP9/AV1. Utamakan VP9 (bisa diputar
        # WebView2 & lebih ringan di-decode dari AV1), disimpan dalam MP4 bersama AAC.
        return [
            "-f", "bv+ba[ext=m4a]/bv+ba/b",
            "-S", f"res:{h},vcodec:vp9,fps,channels:2",
            "--merge-output-format", "mp4",
            "--remux-video", "mp4",
        ]
    return [
        # Utamakan H.264 (video-only) + AAC, supaya bisa diputar di <video>; lalu fallback.
        "-f", "bv[vcodec^=avc1]+ba[ext=m4a]/bv[vcodec^=avc1]+ba/bv+ba[ext=m4a]/bv+ba/b",
        # res = sisi terpendek; ambil yang terbesar <= h (fallback otomatis ke bawahnya).
        # channels:2 = utamakan audio stereo (bukan 5.1).
        "-S", f"res:{h},fps,channels:2",
        "--merge-output-format", "mp4",
        "--remux-video", "mp4",
    ]


def build_command(url: str, quality: str, work_dir: Path) -> list[str]:
    return binaries.ytdlp_cmd(
        *format_args(quality),
        "--ffmpeg-location", str(binaries.ffmpeg_path().parent),
        "--no-playlist", "--ignore-config", "--no-mtime",
        "--newline", "--progress-template", PROGRESS_TEMPLATE,
        "--encoding", "utf-8",
        "-o", str(work_dir / "media.%(ext)s"),
        "--", url,
    )


# ---------------------------------------------------------------- progress

def _num(s: str) -> float | None:
    if s in ("", "NA", "None", "none"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_progress_line(line: str) -> dict | None:
    if not line.startswith(PROGRESS_PREFIX):
        return None
    parts = line[len(PROGRESS_PREFIX):].split("|")
    if len(parts) != len(_PROGRESS_FIELDS):
        return None
    status, done, total, total_est, speed, eta, frag_i, frag_n, vcodec, acodec = parts
    done_n = _num(done)
    total_n = _num(total) or _num(total_est)
    percent = None
    if status == "finished":
        percent = 100.0
    elif done_n is not None and total_n:
        percent = min(100.0, done_n * 100 / total_n)
    elif _num(frag_i) is not None and _num(frag_n):
        percent = min(100.0, _num(frag_i) * 100 / _num(frag_n))
    return {
        "status": status,
        "percent": percent,
        "downloadedBytes": int(done_n) if done_n is not None else None,
        "totalBytes": int(total_n) if total_n else None,
        "speed": _num(speed),
        "eta": _num(eta),
        "vcodec": vcodec,
        "acodec": acodec,
    }


class ProgressTracker:
    """Ubah baris output yt-dlp jadi update progress (tahap + persen keseluruhan)."""

    def __init__(self, kind: str):
        self.kind = kind
        self.stage = "prepare"
        self.overall = 0.0

    def _update(self, stage: str, percent: float | None, **extra) -> dict:
        self.stage = stage
        start, span = _WEIGHTS[self.kind].get(stage, (95, 5))
        if percent is not None:
            self.overall = max(self.overall, start + span * percent / 100)
        else:
            self.overall = max(self.overall, start)
        return {"stage": stage, "stageLabel": STAGE_LABELS[stage], "percent": percent,
                "overall": round(self.overall, 1), **extra}

    def feed(self, line: str) -> dict | None:
        p = parse_progress_line(line)
        if p is not None:
            if self.kind == "audio" or p["vcodec"] == "none":
                stage = "audio"
            else:
                stage = "video"
            return self._update(stage, p["percent"], speed=p["speed"], eta=p["eta"],
                                downloadedBytes=p["downloadedBytes"], totalBytes=p["totalBytes"])
        if line.startswith("[Merger]"):
            return self._update("merge", None)
        if line.startswith(("[ExtractAudio]", "[VideoRemuxer]", "[Fixup", "[VideoConvertor]")):
            if self.stage != "merge" or self.kind == "audio":
                return self._update("process", None)
        return None


# ---------------------------------------------------------------- job

EmitFn = Callable[..., None]


class DownloadJob:
    EMIT_INTERVAL = 0.15  # detik; batasi jumlah event ke UI

    def __init__(self, url: str, video_id: str, quality: str, emit: EmitFn):
        if quality not in QUALITIES:
            raise ValueError(f"Kualitas tidak dikenal: {quality}")
        self.id = uuid.uuid4().hex[:10]
        self.url = url
        self.video_id = video_id
        self.quality = quality
        self.kind = QUALITIES[quality]["kind"]
        self.final_path = cache_file(video_id, quality)
        self.work_dir = self.final_path.parent / f".tmp-{self.final_path.stem}"
        self._emit_raw = emit
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._cancelled = threading.Event()
        self._done = threading.Event()

    # -- kontrol

    @property
    def running(self) -> bool:
        return not self._done.is_set()

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            binaries.kill_tree(proc)

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    # -- jalan

    def _emit(self, **data) -> None:
        self._emit_raw(jobId=self.id, quality=self.quality, **data)

    def run(self) -> None:
        final: dict
        try:
            path = self._run()
            if path is None:
                final = {"status": "cancelled", "message": "Download dibatalkan."}
            else:
                final = {"status": "done", "path": str(path), "sizeBytes": path.stat().st_size,
                         "overall": 100, "stage": "done", "stageLabel": "Selesai"}
        except (DownloadError, binaries.BinaryMissingError) as e:
            final = {"status": "error", "message": str(e)}
        except Exception:  # noqa: BLE001
            log.exception("Download gagal: %s %s", self.url, self.quality)
            final = {"status": "error",
                     "message": "Terjadi kesalahan tak terduga saat download. Detail ada di file log."}
        # Bersihkan & tandai selesai SEBELUM memberi tahu UI, supaya UI bisa langsung
        # memulai download baru tanpa ditolak / menemukan file parsial.
        if final["status"] != "done":
            rmtree_retry(self.work_dir)
        self._done.set()
        self._emit(**final)

    def _run(self) -> Path | None:
        self._emit(status="progress", stage="prepare", stageLabel=STAGE_LABELS["prepare"],
                   percent=None, overall=0)
        rmtree_retry(self.work_dir)  # sisa download lama yang terputus
        self.work_dir.mkdir(parents=True, exist_ok=True)
        cmd = build_command(self.url, self.quality, self.work_dir)
        log.info("Download mulai [%s] %s kualitas=%s", self.id, self.url, self.quality)

        if self._cancelled.is_set():
            return None
        proc = binaries.popen(cmd, stderr=subprocess.STDOUT)
        with self._lock:
            self._proc = proc
        if self._cancelled.is_set():
            binaries.kill_tree(proc)

        tracker = ProgressTracker(self.kind)
        tail: deque[str] = deque(maxlen=300)
        last_emit, last_stage = 0.0, None
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if not line:
                continue
            update = tracker.feed(line)
            if update is None or not line.startswith(PROGRESS_PREFIX):
                tail.append(line)
                log.info("[yt-dlp %s] %s", self.id, line)
            if update is None:
                continue
            now = time.monotonic()
            if (update["stage"] != last_stage or now - last_emit >= self.EMIT_INTERVAL
                    or update.get("percent") == 100.0):
                self._emit(status="progress", **update)
                last_emit, last_stage = now, update["stage"]
        rc = proc.wait()
        with self._lock:
            self._proc = None

        if self._cancelled.is_set():
            log.info("Download dibatalkan [%s]", self.id)
            return None
        if rc != 0:
            output = "\n".join(tail)
            log.error("yt-dlp download gagal [%s] rc=%s", self.id, rc)
            raise DownloadError(friendly_ytdlp_error(output, action="mengunduh video"))

        produced = self._find_output()
        if produced is None:
            log.error("File hasil tidak ditemukan di %s: %s", self.work_dir,
                      [p.name for p in self.work_dir.iterdir()])
            raise DownloadError("Download selesai tapi file hasilnya tidak ditemukan. Detail ada di file log.")
        os.replace(produced, self.final_path)
        rmtree_retry(self.work_dir)
        log.info("Download selesai [%s] -> %s", self.id, self.final_path)
        return self.final_path

    def _find_output(self) -> Path | None:
        want = self.final_path.suffix
        preferred = self.work_dir / f"media{want}"
        if preferred.is_file():
            return preferred
        cands = [p for p in self.work_dir.iterdir()
                 if p.is_file() and p.suffix == want and ".part" not in p.name]
        return max(cands, key=lambda p: p.stat().st_size, default=None)
