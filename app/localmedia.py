"""File video/audio lokal milik user (tanpa download dari YouTube).

File dipilih lewat dialog, lalu dibaca dengan ffprobe untuk tahu durasi, jenis (video/audio)
dan codec-nya. Hanya file yang sudah dipilih user lewat dialog yang boleh dipakai sebagai
sumber preview/potong (lihat Api._local_files).
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path

from app import binaries

log = logging.getLogger(__name__)

VIDEO_EXTS = ("mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "flv", "ts", "mts", "m2ts", "3gp", "mpg", "mpeg")
AUDIO_EXTS = ("mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "wma")
PROBE_TIMEOUT = 60


class LocalMediaError(RuntimeError):
    """Pesan sudah siap ditampilkan ke user."""


def dialog_filters() -> tuple[str, ...]:
    """Filter untuk dialog pilih file pywebview: 'Deskripsi (*.a;*.b)'.

    Deskripsi hanya boleh huruf/angka/spasi (divalidasi webview.util.parse_file_type).
    """
    def pattern(exts):
        return ";".join(f"*.{e}" for e in exts)
    return (
        f"Video dan audio ({pattern(VIDEO_EXTS + AUDIO_EXTS)})",
        f"Video ({pattern(VIDEO_EXTS)})",
        f"Audio ({pattern(AUDIO_EXTS)})",
        "Semua file (*.*)",
    )


def local_id(path: Path) -> str:
    """ID stabil untuk menyimpan segmen per file di UI."""
    digest = hashlib.sha1(str(path).lower().encode("utf-8")).hexdigest()[:12]
    return f"local-{digest}"


def parse_probe(data: dict) -> dict:
    """Ringkas JSON `ffprobe -show_format -show_streams`. Raise LocalMediaError kalau tidak bisa dipakai."""
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None and audio is None:
        raise LocalMediaError("File ini tidak berisi video atau audio yang bisa dipotong.")

    duration = None
    for raw in (fmt.get("duration"), (video or {}).get("duration"), (audio or {}).get("duration")):
        try:
            duration = float(raw)
        except (TypeError, ValueError):
            continue
        if duration > 0:
            break
        duration = None
    if not duration:
        raise LocalMediaError("Durasi file tidak bisa dibaca, jadi file ini tidak bisa dipotong.")

    return {
        "kind": "video" if video is not None else "audio",
        "duration": round(duration, 3),
        "vcodec": (video or {}).get("codec_name"),
        "acodec": (audio or {}).get("codec_name"),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
    }


def probe(path: Path) -> dict:
    """Baca info file lokal lewat ffprobe (blocking)."""
    if not path.is_file():
        raise LocalMediaError("File tidak ditemukan.")
    cmd = [binaries.ffprobe_path(), "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    try:
        res = binaries.run_capture(cmd, timeout=PROBE_TIMEOUT)
    except subprocess.TimeoutExpired:
        log.error("ffprobe timeout untuk %s", path)
        raise LocalMediaError("Waktu habis saat membaca file. Coba salin file ke disk lokal dulu.") from None
    if res.returncode != 0:
        log.error("ffprobe gagal (rc=%s) untuk %s:\n%s", res.returncode, path, res.stderr)
        raise LocalMediaError("File ini tidak dikenali sebagai video/audio, atau filenya rusak.")
    try:
        data = json.loads(res.stdout)
    except ValueError:
        log.error("Output ffprobe bukan JSON untuk %s:\n%s", path, res.stdout[:2000])
        raise LocalMediaError("File ini tidak dikenali sebagai video/audio, atau filenya rusak.") from None
    info = parse_probe(data)
    stat = path.stat()
    info.update({
        "path": str(path),
        "id": local_id(path),
        "title": path.stem,
        "fileName": path.name,
        "ext": path.suffix.lower().lstrip("."),
        "sizeBytes": stat.st_size,
    })
    log.info("File lokal: %s (%s, %.3f dtk, v=%s a=%s)", path, info["kind"], info["duration"],
             info["vcodec"], info["acodec"])
    return info
