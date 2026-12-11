"""Potong file cache jadi beberapa klip dengan ffmpeg.

Mode:
- "fast"     : stream copy (-c copy). Cepat, tapi awal klip mundur ke keyframe terdekat.
              Kontainer output mengikuti sumber (mp4/mov/mkv/webm; lainnya jadi mkv).
- "accurate" : re-encode libx264 CRF 18 preset veryfast + AAC 192k ke mp4. Frame-accurate.
Audio saja: m4a (copy kalau sumbernya AAC, selain itu encode AAC) atau mp3 (selalu encode libmp3lame 192k).
Vertikal 9:16 (Shorts/Reels/TikTok): selalu re-encode ke 1080x1920, "crop" (posisi horizontal
bisa diatur) atau "blur" (video utuh di tengah, latar = video yang di-blur).
Gabung (merge=True): tiap segmen dipotong ke file sementara dengan pengaturan yang sama, lalu
disambung (concat demuxer, tanpa encode ulang) jadi satu file "<judul> - Gabungan".
Sumber bisa file cache (hasil download) atau file lokal yang dipilih user.
"""

from __future__ import annotations

import datetime
import logging
import math
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from collections import deque
from pathlib import Path
from typing import Callable

from app import binaries
from app.errors import friendly_ffmpeg_error

log = logging.getLogger(__name__)

MAX_TITLE = 80
MAX_SEGMENT_NAME = 60
_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_PROGRESS_LINE = re.compile(r"^[a-z0-9_]+=\S*$")

KIND_BY_SUFFIX = {".mp4": "video", ".m4a": "audio"}


class CutError(RuntimeError):
    """Pesan sudah siap ditampilkan ke user."""


# ---------------------------------------------------------------- nama file

def sanitize_filename(name: str, max_len: int = 120, fallback: str = "klip") -> str:
    s = unicodedata.normalize("NFC", name or "")
    s = _INVALID_CHARS.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip().strip(".").strip()
    if len(s) > max_len:
        s = s[:max_len].rstrip(" .")
    if not s:
        s = fallback
    if s.split(".")[0].strip().upper() in _RESERVED:
        s = f"_{s}"
    return s


DEFAULT_TEMPLATE = "{judul} - {segmen}"
TEMPLATE_TOKENS = ("judul", "segmen", "no", "start", "end", "tanggal")
MAX_TEMPLATE = 120
_TOKEN_RE = re.compile(r"\{([^{}]*)\}")
_EDGE_SEPARATORS = " -_.,|"


def validate_template(template) -> str:
    """Return pesan error (bahasa Indonesia) atau "" kalau template valid."""
    if not isinstance(template, str) or not template.strip():
        return "Template nama file tidak boleh kosong."
    if len(template) > MAX_TEMPLATE:
        return f"Template nama file maksimal {MAX_TEMPLATE} karakter."
    unknown = [t for t in _TOKEN_RE.findall(template) if t not in TEMPLATE_TOKENS]
    if unknown:
        return f"Kode tidak dikenal: {{{unknown[0]}}}. Yang bisa dipakai: " + \
            ", ".join(f"{{{t}}}" for t in TEMPLATE_TOKENS)
    if template.count("{") != template.count("}"):
        return "Kurung kurawal { } pada template tidak berpasangan."
    if "{segmen}" not in template and "{no}" not in template:
        return "Template harus memuat {segmen} atau {no}, supaya tiap klip punya nama berbeda."
    return ""


def name_time(sec: float) -> str:
    """Waktu yang aman untuk nama file: 02m39s / 1h02m03s (tanpa titik dua)."""
    total = max(0, int(round(sec)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m:02d}m{s:02d}s"


def output_stem(title: str, segment_name: str, suffix: str = "", template: str = DEFAULT_TEMPLATE,
                index: int | None = None, start: float = 0.0, end: float = 0.0,
                today: datetime.date | None = None) -> str:
    """Nama file (tanpa ekstensi) dari template. index = nomor segmen (mulai 1) atau None."""
    if validate_template(template):
        template = DEFAULT_TEMPLATE
    values = {
        "judul": sanitize_filename(title or "", MAX_TITLE, fallback=""),
        "segmen": sanitize_filename(segment_name, MAX_SEGMENT_NAME),
        "no": f"{index:02d}" if index is not None else "",
        "start": name_time(start),
        "end": name_time(end),
        "tanggal": (today or datetime.date.today()).isoformat(),
    }
    stem = _TOKEN_RE.sub(lambda m: values.get(m.group(1), ""), template)
    stem = sanitize_filename(stem, MAX_TITLE + MAX_SEGMENT_NAME + 60).strip(_EDGE_SEPARATORS)
    stem = stem or values["segmen"]
    return f"{stem} {suffix}" if suffix else stem


MAX_PATH_WINDOWS = 240  # di bawah MAX_PATH (260) supaya aman untuk ffmpeg & Explorer
MAX_FILENAME = 255
_SUFFIX_RESERVE = 6  # ruang untuk " (99)"


def fit_stem(directory: Path, stem: str, ext: str) -> str:
    """Potong stem supaya nama file & path lengkap tidak melebihi batas OS."""
    limit = MAX_FILENAME - len(ext) - 1 - _SUFFIX_RESERVE
    if sys.platform == "win32":
        limit = min(limit, MAX_PATH_WINDOWS - len(str(directory)) - 1 - len(ext) - 1 - _SUFFIX_RESERVE)
    if limit < 8:
        raise CutError("Path folder output terlalu panjang. Pilih folder dengan path yang lebih pendek.")
    return stem if len(stem) <= limit else stem[:limit].rstrip(" .-") or "klip"


def unique_path(directory: Path, stem: str, ext: str, taken: set[str] | None = None) -> Path:
    """'<stem>.<ext>', lalu '<stem> (1).<ext>', '<stem> (2).<ext>', ... yang belum ada."""
    taken = taken if taken is not None else set()
    n = 0
    while True:
        name = f"{stem}.{ext}" if n == 0 else f"{stem} ({n}).{ext}"
        candidate = directory / name
        if name.lower() not in taken and not candidate.exists():
            taken.add(name.lower())
            return candidate
        n += 1


# Kontainer yang aman untuk stream copy dari sumber dengan ekstensi yang sama.
_COPY_CONTAINERS = {".mp4": "mp4", ".m4v": "mp4", ".mov": "mov", ".mkv": "mkv", ".webm": "webm"}
_MOV_FAMILY = {".mp4", ".m4v", ".mov", ".m4a"}


VERTICAL_W, VERTICAL_H = 1080, 1920


def vertical_filter(fit: str, x: float) -> str:
    """Filtergraph ffmpeg: [0:v] -> [v] berukuran 1080x1920."""
    W, H = VERTICAL_W, VERTICAL_H
    if fit == "blur":
        # Latar di-blur pada resolusi kecil (jauh lebih cepat), lalu diperbesar lagi.
        return (f"[0:v]split=2[bg][fg];"
                f"[bg]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},"
                f"boxblur=10:2,scale={W}:{H}[bgb];"
                f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]")
    x = min(1.0, max(0.0, float(x)))
    # Sumber lebih lebar dari 9:16: ambil potongan selebar ih*9/16 di posisi x.
    # Sumber lebih sempit (sudah vertikal): ambil penuh lebarnya, potong atas-bawah di tengah.
    w = r"trunc(if(gt(iw/ih\,9/16)\,ih*9/16\,iw)/2)*2"
    h = r"trunc(if(gt(iw/ih\,9/16)\,ih\,iw*16/9)/2)*2"
    return (f"[0:v]crop=w={w}:h={h}:x=(iw-ow)*{x:.4f}:y=(ih-oh)/2,"
            f"scale={W}:{H},setsar=1,format=yuv420p[v]")


def output_ext(kind: str, audio_format: str, mode: str = "accurate", source_suffix: str = ".mp4",
               vertical: dict | None = None) -> str:
    if kind != "video":
        return audio_format
    if vertical:
        return "mp4"
    if mode == "fast":
        # Stream copy: pakai kontainer sumber; mkv menerima hampir semua codec.
        return _COPY_CONTAINERS.get(source_suffix.lower(), "mkv")
    return "mp4"


# ---------------------------------------------------------------- ffmpeg

def build_command(ffmpeg: Path | str, src: Path, out: Path, start: float, end: float,
                  kind: str, mode: str, audio_format: str = "m4a", audio_copy: bool = True,
                  vertical: dict | None = None) -> list[str]:
    """audio_copy=False: audio sumber bukan AAC, jadi m4a harus di-encode walau mode cepat.
    vertical={"fit": "crop"|"blur", "x": 0..1}: output 9:16 (selalu re-encode)."""
    faststart = ["-movflags", "+faststart"] if Path(out).suffix.lower() in _MOV_FAMILY else []
    cmd = [str(ffmpeg), "-hide_banner", "-nostdin", "-n", "-loglevel", "error",
           "-nostats", "-progress", "pipe:1",
           "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{end - start:.3f}"]
    if kind == "video" and vertical:
        cmd += ["-filter_complex", vertical_filter(vertical.get("fit", "crop"), vertical.get("x", 0.5)),
                "-map", "[v]", "-map", "0:a:0?",
                "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
                "-c:a", "aac", "-b:a", "192k", *faststart]
    elif kind == "video":
        cmd += ["-map", "0:v:0?", "-map", "0:a:0?"]
        if mode == "fast":
            cmd += ["-c", "copy", "-avoid_negative_ts", "make_zero"]
        else:
            cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k"]
        cmd += faststart
    else:
        cmd += ["-map", "0:a:0", "-vn"]
        if audio_format == "mp3":
            cmd += ["-c:a", "libmp3lame", "-b:a", "192k", "-id3v2_version", "3"]
        elif mode == "fast" and audio_copy:
            cmd += ["-c:a", "copy", *faststart]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k", *faststart]
    cmd.append(str(out))
    return cmd


def _parse_clock(v: str) -> float | None:
    m = re.match(r"^(\d+):(\d+):(\d+(?:\.\d+)?)$", v)
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


class ProgressParser:
    """Parser output `-progress pipe:1` ffmpeg (blok key=value yang diakhiri `progress=`)."""

    def __init__(self) -> None:
        self._cur: dict[str, str] = {}

    @staticmethod
    def is_progress_line(line: str) -> bool:
        return bool(_PROGRESS_LINE.match(line))

    def feed(self, line: str) -> dict | None:
        if not self.is_progress_line(line):
            return None
        key, value = line.split("=", 1)
        self._cur[key] = value
        if key != "progress":
            return None
        block, self._cur = self._cur, {}
        t = None
        us = block.get("out_time_us")
        if us and us.lstrip("-").isdigit():
            t = max(0.0, int(us) / 1_000_000)
        elif block.get("out_time"):
            t = _parse_clock(block["out_time"])
        speed = None
        sp = block.get("speed", "").rstrip("x")
        try:
            speed = float(sp)
        except ValueError:
            pass
        return {"time": t, "speed": speed, "end": value == "end"}


# ---------------------------------------------------------------- job

EmitFn = Callable[..., None]


def _unlink_retry(p: Path, attempts: int = 15) -> None:
    for _ in range(attempts):
        try:
            p.unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(0.2)
    log.warning("Gagal menghapus file parsial: %s", p)


def ensure_writable_dir(directory: Path) -> None:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".ytclipper-{uuid.uuid4().hex[:6]}.tmp"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as e:
        log.error("Folder output tidak bisa ditulis: %s (%s)", directory, e)
        raise CutError(f"Folder output tidak bisa ditulis: {directory}. Pilih folder lain.") from e


class CutJob:
    EMIT_INTERVAL = 0.15

    def __init__(self, source: Path, title: str, segments: list[dict], output_dir: Path,
                 mode: str, audio_format: str, emit: EmitFn, kind: str | None = None,
                 acodec: str | None = None, vertical: dict | None = None, merge: bool = False,
                 name_template: str = DEFAULT_TEMPLATE):
        """kind/acodec: dari ffprobe untuk file lokal; untuk file cache ditebak dari ekstensi."""
        self.id = uuid.uuid4().hex[:10]
        self.source = source
        self.kind = kind or KIND_BY_SUFFIX.get(source.suffix.lower(), "video")
        # File cache selalu AAC; file lokal hanya di-copy ke m4a kalau audionya memang AAC.
        self.audio_copy = acodec is None or acodec == "aac"
        self.vertical = vertical if self.kind == "video" else None
        self.merge = merge
        self.name_template = name_template
        if merge:  # kompilasi: urut waktu
            segments = sorted(segments, key=lambda s: (s["start"], s["end"]))
        self.title = title
        self.segments = segments
        self.output_dir = output_dir
        self.mode = mode
        self.audio_format = audio_format
        self._emit_raw = emit
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._cancelled = threading.Event()
        self._done = threading.Event()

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

    def _emit(self, **data) -> None:
        # Mode gabung: potong segmen = 0–95%, menyambung = 95–100%.
        if self.merge and data.get("status") == "progress" and data.get("stage") != "merge" \
                and data.get("overall") is not None:
            data["overall"] = round(data["overall"] * 0.95, 1)
        self._emit_raw(jobId=self.id, count=len(self.segments), merge=self.merge, **data)

    def run(self) -> None:
        results: list[dict] = []
        final: dict
        try:
            ffmpeg = binaries.ffmpeg_path()
            ensure_writable_dir(self.output_dir)
            durations = [s["end"] - s["start"] for s in self.segments]
            total = sum(durations) or 1.0
            done_dur = 0.0
            taken: set[str] = set()
            ext = output_ext(self.kind, self.audio_format, self.mode, self.source.suffix, self.vertical)
            suffix = "9x16" if self.vertical else ""
            log.info("Potong mulai [%s] %d segmen, mode=%s, kind=%s, ext=%s, vertikal=%s, gabung=%s -> %s",
                     self.id, len(self.segments), self.mode, self.kind, ext, self.vertical, self.merge,
                     self.output_dir)

            if self.merge:
                final = self._run_merge(ffmpeg, ext, suffix, durations, total)
                results = final.get("results", [])
                self._done.set()
                log.info("Potong selesai [%s]: %s (gabung)", self.id, final["status"])
                self._emit(outputDir=str(self.output_dir), **final)
                return

            for i, seg in enumerate(self.segments):
                if self._cancelled.is_set():
                    break
                stem = fit_stem(self.output_dir, output_stem(
                    self.title, seg["name"], suffix, self.name_template, i + 1, seg["start"], seg["end"]), ext)
                out = unique_path(self.output_dir, stem, ext, taken)
                self._emit(status="progress", index=i, segmentName=seg["name"], segmentPercent=0,
                           overall=round(done_dur / total * 100, 1), speed=None)
                res = self._cut_one(ffmpeg, i, seg, out, done_dur, total)
                if res.get("cancelled"):
                    break
                results.append(res)
                self._emit(status="segment_done", index=i, result=res,
                           overall=round((done_dur + durations[i]) / total * 100, 1))
                done_dur += durations[i]

            if self._cancelled.is_set():
                final = {"status": "cancelled", "results": results}
            else:
                final = {"status": "done", "results": results, "overall": 100}
        except (CutError, binaries.BinaryMissingError) as e:
            final = {"status": "error", "message": str(e), "results": results}
        except Exception:  # noqa: BLE001
            log.exception("Potong gagal [%s]", self.id)
            final = {"status": "error", "results": results,
                     "message": "Terjadi kesalahan tak terduga saat memotong. Detail ada di file log."}
        self._done.set()
        log.info("Potong selesai [%s]: %s, %d hasil", self.id, final["status"], len(results))
        self._emit(outputDir=str(self.output_dir), **final)

    def _run_merge(self, ffmpeg: Path, ext: str, suffix: str, durations: list[float], total: float) -> dict:
        work = self.output_dir / f".ytclipper-gabung-{self.id}"
        try:
            work.mkdir(parents=True, exist_ok=True)
            parts: list[Path] = []
            done_dur = 0.0
            for i, seg in enumerate(self.segments):
                if self._cancelled.is_set():
                    return {"status": "cancelled", "results": []}
                part = work / f"part{i:03d}.{ext}"
                self._emit(status="progress", index=i, segmentName=seg["name"], segmentPercent=0,
                           overall=round(done_dur / total * 100, 1), speed=None)
                res = self._cut_one(ffmpeg, i, seg, part, done_dur, total)
                if res.get("cancelled"):
                    return {"status": "cancelled", "results": []}
                if not res["ok"]:
                    return {"status": "error", "results": [],
                            "message": f"Segmen \"{seg['name']}\" gagal dipotong, jadi tidak bisa digabung. "
                                       f"{res['message']}"}
                parts.append(part)
                done_dur += durations[i]

            self._emit(status="progress", stage="merge", index=len(parts) - 1, segmentName="Gabungan",
                       segmentPercent=None, overall=95, speed=None)
            stem = fit_stem(self.output_dir, output_stem(
                self.title, "Gabungan", suffix, self.name_template, None,
                self.segments[0]["start"], self.segments[-1]["end"]), ext)
            out = unique_path(self.output_dir, stem, ext)
            res = self._concat(ffmpeg, work, parts, out)
            if res.get("cancelled"):
                return {"status": "cancelled", "results": []}
            if not res["ok"]:
                return {"status": "error", "results": [], "message": res["message"]}
            res["parts"] = len(parts)
            return {"status": "done", "results": [res], "overall": 100}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _concat(self, ffmpeg: Path, work: Path, parts: list[Path], out: Path) -> dict:
        listing = work / "daftar.txt"
        # Nama relatif (dibaca relatif terhadap folder daftar.txt) supaya tidak ada masalah kutip/path.
        listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
        cmd = [str(ffmpeg), "-hide_banner", "-nostdin", "-n", "-loglevel", "error",
               "-f", "concat", "-safe", "0", "-i", str(listing), "-map", "0", "-c", "copy"]
        if out.suffix.lower() in _MOV_FAMILY:
            cmd += ["-movflags", "+faststart"]
        cmd.append(str(out))
        log.info("[%s] gabung %d bagian -> %s", self.id, len(parts), out.name)
        proc = binaries.popen(cmd, stderr=subprocess.STDOUT)
        with self._lock:
            self._proc = proc
        if self._cancelled.is_set():
            binaries.kill_tree(proc)
        output = (proc.communicate()[0] or b"").decode("utf-8", errors="replace")
        with self._lock:
            self._proc = None
        if self._cancelled.is_set():
            _unlink_retry(out)
            return {"cancelled": True}
        if proc.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
            log.error("[%s] ffmpeg concat gagal (rc=%s):\n%s", self.id, proc.returncode, output)
            _unlink_retry(out)
            return {"ok": False, "name": "Gabungan", "message": friendly_ffmpeg_error(output)}
        return {"ok": True, "name": "Gabungan", "file": out.name, "path": str(out),
                "sizeBytes": out.stat().st_size}

    def _cut_one(self, ffmpeg: Path, index: int, seg: dict, out: Path,
                 done_before: float, total: float) -> dict:
        dur = seg["end"] - seg["start"]
        cmd = build_command(ffmpeg, self.source, out, seg["start"], seg["end"],
                            self.kind, self.mode, self.audio_format, self.audio_copy, self.vertical)
        log.info("[%s] segmen %d '%s' %.3f-%.3f -> %s", self.id, index + 1, seg["name"],
                 seg["start"], seg["end"], out.name)
        log.debug("cmd: %s", cmd)
        proc = binaries.popen(cmd, stderr=subprocess.STDOUT)
        with self._lock:
            self._proc = proc
        if self._cancelled.is_set():
            binaries.kill_tree(proc)

        parser = ProgressParser()
        tail: deque[str] = deque(maxlen=200)
        last_emit = 0.0
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            p = parser.feed(line)
            if p is None:
                if not ProgressParser.is_progress_line(line):
                    tail.append(line)
                continue
            if p["time"] is None:
                continue
            t = min(p["time"], dur)
            now = time.monotonic()
            if now - last_emit >= self.EMIT_INTERVAL or p["end"]:
                last_emit = now
                self._emit(status="progress", index=index, segmentName=seg["name"],
                           segmentPercent=round(t / dur * 100, 1) if dur else 100,
                           overall=round((done_before + t) / total * 100, 1), speed=p["speed"])
        rc = proc.wait()
        with self._lock:
            self._proc = None

        if self._cancelled.is_set():
            _unlink_retry(out)
            return {"cancelled": True}
        if rc != 0 or not out.is_file() or out.stat().st_size == 0:
            output = "\n".join(tail)
            log.error("[%s] ffmpeg gagal (rc=%s) untuk segmen '%s':\n%s", self.id, rc, seg["name"], output)
            _unlink_retry(out)
            return {"ok": False, "name": seg["name"], "message": friendly_ffmpeg_error(output)}
        return {"ok": True, "name": seg["name"], "file": out.name, "path": str(out),
                "sizeBytes": out.stat().st_size}


# ---------------------------------------------------------------- validasi input dari UI

MAX_SEGMENTS = 500


def validate_segments(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise CutError("Belum ada segmen untuk dipotong.")
    if len(raw) > MAX_SEGMENTS:
        raise CutError(f"Terlalu banyak segmen (maksimal {MAX_SEGMENTS}).")
    out = []
    for i, s in enumerate(raw, 1):
        try:
            start, end = float(s["start"]), float(s["end"])
            name = str(s.get("name") or f"Klip {i}")
        except (KeyError, TypeError, ValueError):
            raise CutError(f"Data segmen ke-{i} tidak valid.") from None
        if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end <= start:
            raise CutError(f"Segmen \"{name}\": start harus lebih kecil dari end.")
        out.append({"name": name, "start": start, "end": end})
    return out
