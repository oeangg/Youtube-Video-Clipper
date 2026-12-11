"""Validasi URL YouTube, ambil info video via `yt-dlp -J`, dan parsing hasilnya."""

from __future__ import annotations

import json
import logging
import re
import subprocess
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from app import binaries
from app.errors import friendly_ytdlp_error

log = logging.getLogger(__name__)

INFO_TIMEOUT = 120  # detik

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
}
_SHORT_HOSTS = {"youtu.be", "www.youtu.be"}
_PATH_PREFIXES = {"shorts", "live", "embed", "v", "e"}

MSG_EMPTY = "Link masih kosong. Tempel link video YouTube dulu."
MSG_PLAYLIST = "Link ini adalah playlist. Tempel link satu video saja."
MSG_INVALID = ("Link tidak valid. Gunakan link video YouTube, misalnya "
               "https://www.youtube.com/watch?v=…, https://youtu.be/…, atau https://www.youtube.com/shorts/…")

VIDEO_TARGETS = (720, 1080)
# Ditampilkan hanya kalau videonya memang punya resolusi ini (VP9, file besar).
HIGH_TARGETS = ((1440, "1440p (2K)"), (2160, "2160p (4K)"))
DEFAULT_MAX = 1080  # kualitas default tidak melebihi ini
MP3_BITRATE = 192_000  # bit/s, untuk estimasi ukuran


class InvalidUrlError(ValueError):
    pass


class InfoError(RuntimeError):
    """Error yang pesannya sudah siap ditampilkan ke user."""


# ---------------------------------------------------------------- URL

def extract_video_id(url: str) -> str | None:
    s = (url or "").strip()
    if not s:
        return None
    if "://" not in s:
        s = "https://" + s
    try:
        parts = urlsplit(s)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    host = (parts.hostname or "").lower()
    segs = [seg for seg in parts.path.split("/") if seg]

    cand: str | None = None
    if host in _SHORT_HOSTS:
        cand = segs[0] if segs else None
    elif host in _YT_HOSTS:
        if segs[:1] == ["watch"]:
            cand = (parse_qs(parts.query).get("v") or [None])[0]
        elif len(segs) >= 2 and segs[0] in _PATH_PREFIXES:
            cand = segs[1]
    return cand if cand and _VIDEO_ID.match(cand) else None


def normalize_url(url: str) -> str:
    """Return URL kanonik https://www.youtube.com/watch?v=ID, atau raise InvalidUrlError."""
    if not (url or "").strip():
        raise InvalidUrlError(MSG_EMPTY)
    vid = extract_video_id(url)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    s = url.strip()
    query = urlsplit(s if "://" in s else "https://" + s).query
    if "list" in parse_qs(query):
        raise InvalidUrlError(MSG_PLAYLIST)
    raise InvalidUrlError(MSG_INVALID)


# ---------------------------------------------------------------- parsing

def format_duration(seconds: float | None) -> str:
    if not seconds or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _has(codec) -> bool:
    return codec not in (None, "none")


def _resolution(fmt: dict) -> int | None:
    """Resolusi 'p' = sisi terpendek (supaya video vertikal/Shorts 1080x1920 dihitung 1080p)."""
    w, h = fmt.get("width"), fmt.get("height")
    if w and h:
        return min(int(w), int(h))
    return int(h) if h else None


def _is_video(fmt: dict) -> bool:
    return (fmt.get("vcodec") != "none" and _resolution(fmt) is not None
            and fmt.get("ext") != "mhtml")


def _is_audio(fmt: dict) -> bool:
    return _has(fmt.get("acodec")) and fmt.get("vcodec") == "none"


def _size(fmt: dict | None) -> int | None:
    if not fmt:
        return None
    v = fmt.get("filesize") or fmt.get("filesize_approx")
    return int(v) if v else None


def _best_audio(audios: list[dict], prefer_ext: str | None = None) -> dict | None:
    pool = [a for a in audios if a.get("ext") == prefer_ext] if prefer_ext else []
    pool = pool or audios
    return max(pool, key=lambda a: (a.get("abr") or a.get("tbr") or 0), default=None)


def _estimate_video_size(cands: list[dict], duration: float) -> int | None:
    """Perkiraan ukuran stream video: pilih format berukuran diketahui (utamakan H.264)."""
    sized = [f for f in cands if _size(f)]
    if sized:
        avc = [f for f in sized if str(f.get("vcodec") or "").startswith("avc1")]
        best = max(avc or sized, key=lambda f: (f.get("fps") or 0, f.get("tbr") or 0))
        return _size(best)
    tbr = max((f.get("tbr") or 0 for f in cands), default=0)
    return int(tbr * 1000 / 8 * duration) if tbr and duration else None


def _best_thumbnail(data: dict) -> str | None:
    if data.get("thumbnail"):
        return data["thumbnail"]
    thumbs = [t for t in data.get("thumbnails") or [] if t.get("url")]
    if not thumbs:
        return None
    best = max(thumbs, key=lambda t: (t.get("preference") or 0, t.get("width") or 0))
    return best["url"]


def build_qualities(data: dict) -> tuple[list[dict], int | None]:
    formats = data.get("formats") or []
    videos = [f for f in formats if _is_video(f)]
    audios = [f for f in formats if _is_audio(f)]
    duration = data.get("duration") or 0
    max_res = max((_resolution(f) for f in videos), default=None)
    m4a_audio = _best_audio(audios, "m4a")
    audio_size = _size(m4a_audio)

    qualities: list[dict] = []
    for target in VIDEO_TARGETS:
        under = [f for f in videos if _resolution(f) <= target]
        actual = max((_resolution(f) for f in under), default=None)
        available = max_res is not None and max_res >= target
        q = {"id": str(target), "kind": "video", "label": f"{target}p",
             "available": available, "enabled": True, "height": actual,
             "note": None, "sizeBytes": None}
        if max_res is None:
            q.update(enabled=False, note="Tidak ada stream video")
        elif not available and target == 1080:
            q.update(enabled=False, note=f"Tidak tersedia (maks {max_res}p)")
        elif actual is not None and actual < target:
            q["note"] = f"Maks {actual}p, akan pakai {actual}p"
        if actual is not None:
            vs = _estimate_video_size([f for f in under if _resolution(f) == actual], duration)
            if vs:
                q["sizeBytes"] = vs + (audio_size or 0)
        qualities.append(q)

    for target, label in HIGH_TARGETS:
        if max_res is None or max_res < target:
            continue
        cands = [f for f in videos if _resolution(f) == target]
        vs = _estimate_video_size(cands, duration)
        qualities.append({"id": str(target), "kind": "video", "label": label,
                          "available": True, "enabled": True, "height": target,
                          "note": "VP9 · file besar, potong Akurat lebih lama",
                          "sizeBytes": vs + (audio_size or 0) if vs else None})

    has_audio = bool(audios)
    for fid, label, size in (
        ("m4a", "Audio saja (M4A)", audio_size),
        ("mp3", "Audio saja (MP3)", int(duration * MP3_BITRATE / 8) if duration else None),
    ):
        qualities.append({"id": fid, "kind": "audio", "label": label,
                          "available": has_audio, "enabled": has_audio,
                          "height": None, "note": None if has_audio else "Tidak ada stream audio",
                          "sizeBytes": size if has_audio else None})
    return qualities, max_res


def parse_chapters(data: dict) -> list[dict]:
    """Chapter video (dari deskripsi/creator) -> [{start, end, title}] yang valid."""
    out = []
    for c in data.get("chapters") or []:
        try:
            start, end = float(c["start_time"]), float(c["end_time"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= start < end:
            out.append({"start": round(start, 3), "end": round(end, 3), "title": str(c.get("title") or "")[:200]})
    return out


def parse_info(data: dict) -> dict:
    """Ubah JSON `yt-dlp -J` jadi data ringkas untuk UI. Raise InfoError kalau tidak bisa dipakai."""
    if data.get("_type") == "playlist":
        raise InfoError(MSG_PLAYLIST)
    live_status = data.get("live_status")
    if live_status == "is_upcoming":
        raise InfoError("Video ini belum tayang (premiere/live terjadwal). Coba lagi setelah tayang.")
    if live_status == "is_live" or data.get("is_live"):
        raise InfoError("Siaran langsung (live) yang sedang berjalan belum didukung. Coba lagi setelah live selesai.")

    qualities, max_res = build_qualities(data)
    if not any(q["enabled"] for q in qualities):
        raise InfoError("Tidak ada format video/audio yang bisa diunduh dari video ini.")

    enabled_video = [q for q in qualities if q["kind"] == "video" and q["enabled"]
                     and int(q["id"]) <= DEFAULT_MAX]
    default = enabled_video[-1]["id"] if enabled_video else next(q["id"] for q in qualities if q["enabled"])
    duration = data.get("duration")
    return {
        "id": data.get("id"),
        "url": data.get("webpage_url") or (f"https://www.youtube.com/watch?v={data['id']}" if data.get("id") else None),
        "title": data.get("title") or data.get("fulltitle") or "(tanpa judul)",
        "channel": data.get("channel") or data.get("uploader") or "",
        "channelUrl": data.get("channel_url") or data.get("uploader_url"),
        "duration": float(duration) if duration else None,
        "durationText": format_duration(duration),
        "thumbnail": _best_thumbnail(data),
        "maxHeight": max_res,
        "qualities": qualities,
        "defaultQuality": default,
        "chapters": parse_chapters(data),
    }


# ---------------------------------------------------------------- fetch

def fetch_info(url: str, on_start: Callable[[subprocess.Popen], bool] | None = None) -> dict:
    """Jalankan `yt-dlp -J --no-playlist` (blocking — panggil dari worker thread).

    `on_start(proc)` dipanggil setelah proses jalan; return False kalau request ini sudah
    tidak berlaku (dibatalkan). Dipanggil lagi saat proses gagal, untuk membedakan
    "dibunuh karena dibatalkan" dari error sungguhan.
    """
    cmd = binaries.ytdlp_cmd("-J", "--no-playlist", "--ignore-config", "--no-warnings",
                             "--encoding", "utf-8", url)
    log.info("get_info: %s", url)
    proc = binaries.popen(cmd)
    if on_start is not None and on_start(proc) is False:
        binaries.kill_tree(proc)
        proc.communicate()
        raise InfoError("Dibatalkan.")
    try:
        out, err = proc.communicate(timeout=INFO_TIMEOUT)
    except subprocess.TimeoutExpired:
        binaries.kill_tree(proc)
        proc.communicate()
        log.error("yt-dlp -J timeout untuk %s", url)
        raise InfoError("Waktu habis saat menghubungi YouTube. Periksa koneksi internet lalu coba lagi.")

    stderr = err.decode("utf-8", errors="replace")
    if on_start is not None and proc.returncode != 0 and on_start(proc) is False:
        log.info("get_info dibatalkan: %s", url)
        raise InfoError("Dibatalkan.")
    if proc.returncode != 0:
        log.error("yt-dlp -J gagal (rc=%s) untuk %s:\n%s", proc.returncode, url, stderr)
        raise InfoError(friendly_ytdlp_error(stderr))
    try:
        data = json.loads(out.decode("utf-8", errors="replace"))
    except ValueError:
        log.error("Output yt-dlp bukan JSON valid. stderr:\n%s\nstdout (awal):\n%s",
                  stderr, out[:2000])
        raise InfoError(friendly_ytdlp_error(stderr))
    return parse_info(data)
