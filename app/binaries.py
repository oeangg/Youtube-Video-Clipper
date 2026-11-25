"""Satu-satunya tempat untuk mencari & menjalankan binary eksternal.

Alur:
- Sumber binary: `bin/` di root project (dev) atau `<bundle>/bin` (PyInstaller).
- Saat pertama dipakai, binary disalin ke `<app data>/bin` yang writable supaya
  `yt-dlp -U` bisa menimpa dirinya sendiri.
- `manifest.json` mencatat ukuran+mtime file sumber saat disalin. Binary hanya
  disalin ulang kalau file sumbernya berubah (mis. app di-update), jadi yt-dlp
  yang sudah di-update user tidak ditimpa balik setiap kali app dibuka.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import logs, paths

log = logging.getLogger(__name__)

BINARIES: tuple[str, ...] = ("yt-dlp", "ffmpeg", "ffprobe", "deno")
IS_WINDOWS = sys.platform == "win32"
MANIFEST_NAME = "manifest.json"

_install_lock = threading.Lock()
_update_lock = threading.Lock()
_installed = False


class BinaryMissingError(RuntimeError):
    def __init__(self, names: list[str]):
        self.names = list(names)
        super().__init__(missing_message(self.names))


# ---------------------------------------------------------------- lokasi

def exe_name(name: str) -> str:
    return name + (".exe" if IS_WINDOWS else "")


def source_dir() -> Path:
    return paths.resource_dir() / "bin"


def runtime_dir() -> Path:
    d = paths.app_data_dir() / "bin"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _signature(p: Path) -> list[int]:
    st = p.stat()
    return [st.st_size, int(st.st_mtime)]


def _load_manifest(d: Path) -> dict:
    try:
        return json.loads((d / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_manifest(d: Path, data: dict) -> None:
    try:
        (d / MANIFEST_NAME).write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        log.exception("Gagal menulis manifest binary")


def _make_executable(p: Path) -> None:
    if not IS_WINDOWS:
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def ensure_installed(force: bool = False) -> list[str]:
    """Salin binary dari sumber ke app data bila perlu. Return nama yang disalin."""
    global _installed
    with _install_lock:
        if _installed and not force:
            return []
        src, dst = source_dir(), runtime_dir()
        manifest = _load_manifest(dst)
        copied: list[str] = []
        for name in BINARIES:
            s, d = src / exe_name(name), dst / exe_name(name)
            if not s.is_file():
                continue
            sig = _signature(s)
            if d.is_file() and manifest.get(name) == sig:
                continue
            tmp = d.parent / (d.name + ".tmp")
            try:
                shutil.copy2(s, tmp)
                os.replace(tmp, d)
                _make_executable(d)
            except OSError:
                log.exception("Gagal menyalin %s ke %s", s, d)
                tmp.unlink(missing_ok=True)
                continue
            manifest[name] = sig
            copied.append(name)
            log.info("Binary %s disalin ke %s", name, d)
        if copied:
            _save_manifest(dst, manifest)
        _installed = True
        return copied


def find(name: str) -> Path | None:
    """Path binary (prioritas app data, fallback ke sumber), atau None."""
    if name not in BINARIES:
        raise ValueError(f"Binary tidak dikenal: {name}")
    ensure_installed()
    for d in (runtime_dir(), source_dir()):
        p = d / exe_name(name)
        if p.is_file():
            return p
    return None


def get_path(name: str) -> Path:
    p = find(name)
    if p is None:
        raise BinaryMissingError([name])
    return p


def ytdlp_path() -> Path:
    return get_path("yt-dlp")


def ffmpeg_path() -> Path:
    return get_path("ffmpeg")


def ffprobe_path() -> Path:
    return get_path("ffprobe")


def deno_path() -> Path:
    return get_path("deno")


def missing_message(names: list[str]) -> str:
    joined = ", ".join(names)
    if paths.is_frozen():
        return (f"Komponen aplikasi tidak ditemukan: {joined}. "
                "Instalasi mungkin rusak — silakan install ulang YT Clipper.")
    return (f"Binary tidak ditemukan: {joined}. "
            "Jalankan `python scripts/fetch_binaries.py` untuk mengunduhnya ke folder bin/.")


# ---------------------------------------------------------------- subprocess

def subprocess_flags() -> dict:
    """Kwargs supaya subprocess tidak memunculkan jendela console di Windows."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def popen_kwargs() -> dict:
    """Kwargs Popen untuk proses yang mungkin perlu dihentikan beserta anak-prosesnya."""
    if IS_WINDOWS:
        return subprocess_flags()
    return {"start_new_session": True}  # supaya bisa killpg


def kill_tree(proc: subprocess.Popen) -> None:
    """Hentikan proses beserta anak-prosesnya (mis. ffmpeg yang dijalankan yt-dlp)."""
    if proc.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            subprocess.run([str(taskkill), "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, timeout=15, **subprocess_flags())
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        log.exception("kill_tree gagal untuk pid %s", proc.pid)
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


# Semua proses eksternal dijalankan lewat popen() supaya tercatat dan bisa dimatikan
# sekaligus saat aplikasi ditutup (kill_all). Selalu berupa list argumen, tanpa shell.
_live: set[subprocess.Popen] = set()
_live_lock = threading.Lock()


def popen(cmd: list, *, stdout=subprocess.PIPE, stderr=subprocess.PIPE) -> subprocess.Popen:
    proc = subprocess.Popen([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=stdout,
                            stderr=stderr, **popen_kwargs())
    with _live_lock:
        _live.difference_update([p for p in _live if p.poll() is not None])
        _live.add(proc)
    return proc


def live_processes() -> list[subprocess.Popen]:
    with _live_lock:
        return [p for p in _live if p.poll() is None]


def kill_all() -> int:
    """Matikan semua proses eksternal yang masih berjalan. Return jumlah yang dimatikan."""
    procs = live_processes()
    for p in procs:
        kill_tree(p)
    if procs:
        log.info("Mematikan %d proses yang masih berjalan", len(procs))
    return len(procs)


def run_capture(cmd: list, timeout: float = 30) -> subprocess.CompletedProcess:
    """Jalankan sampai selesai dan tangkap output (teks UTF-8). Raise TimeoutExpired kalau kelamaan."""
    proc = popen(cmd)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        proc.communicate()
        raise
    return subprocess.CompletedProcess(proc.args, proc.returncode,
                                       out.decode("utf-8", errors="replace"),
                                       err.decode("utf-8", errors="replace"))


_job_handle = None


def enable_kill_on_exit() -> bool:
    """Windows: masukkan proses app ke Job Object dengan KILL_ON_JOB_CLOSE.

    Semua anak proses (yt-dlp, ffmpeg, deno, ...) ikut di job itu, sehingga ikut mati
    otomatis kalau aplikasi keluar dengan cara apa pun (termasuk crash / dimatikan paksa).
    """
    global _job_handle
    if not IS_WINDOWS or _job_handle is not None:
        return _job_handle is not None
    try:
        import ctypes
        from ctypes import wintypes

        class IoCounters(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class BasicLimit(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class ExtendedLimit(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BasicLimit), ("IoInfo", IoCounters),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
        info = ExtendedLimit()
        # KILL_ON_JOB_CLOSE | BREAKAWAY_OK (supaya Notepad untuk membuka log bisa keluar dari job)
        info.BasicLimitInformation.LimitFlags = 0x2000 | 0x0800
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject")
        if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject")
        _job_handle = job  # sengaja tidak pernah ditutup; ditutup OS saat proses keluar
        log.info("Job object aktif: anak proses ikut mati saat aplikasi keluar")
        return True
    except (OSError, AttributeError):
        log.exception("Gagal mengaktifkan job object (lanjut tanpa)")
        return False


def open_detached(cmd: list) -> None:
    """Jalankan program UI (Explorer/Notepad/open) yang boleh tetap hidup setelah app ditutup."""
    flags = 0
    if IS_WINDOWS:
        flags = subprocess.CREATE_BREAKAWAY_FROM_JOB if _job_handle is not None else 0
    subprocess.Popen([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)


def ytdlp_cmd(*args: str) -> list[str]:
    """Command yt-dlp yang selalu menyertakan path deno eksplisit."""
    return [str(ytdlp_path()), "--js-runtimes", f"deno:{deno_path()}", *args]


# ---------------------------------------------------------------- versi

def parse_ytdlp_version(out: str) -> str:
    for line in out.splitlines():
        if line.strip():
            return line.strip()
    return ""


def parse_ffmpeg_version(out: str) -> str:
    m = re.search(r"version\s+(\S+)", out)
    if not m:
        return ""
    token = m.group(1)
    short = re.match(r"n?(\d+(?:\.\d+)+)", token)
    return short.group(1) if short else token[:24]


def parse_deno_version(out: str) -> str:
    m = re.search(r"deno\s+(\d+\.\d+\.\d+\S*)", out)
    return m.group(1) if m else ""


def get_version(name: str) -> str:
    path = get_path(name)
    if name == "yt-dlp":
        # Patuhi aturan --js-runtimes; fallback polos hanya kalau deno hilang.
        cmd = ytdlp_cmd("--version") if find("deno") else [str(path), "--version"]
        parser = parse_ytdlp_version
    elif name in ("ffmpeg", "ffprobe"):
        cmd, parser = [str(path), "-version"], parse_ffmpeg_version
    else:
        cmd, parser = [str(path), "--version"], parse_deno_version
    res = run_capture(cmd, timeout=30)
    version = parser(res.stdout or res.stderr)
    if res.returncode != 0 or not version:
        log.error("Cek versi %s gagal (rc=%s): %s %s", name, res.returncode, res.stdout, res.stderr)
        raise RuntimeError(f"{name} tidak bisa dijalankan")
    return version


def _status_one(name: str) -> dict:
    p = find(name)
    info = {"name": name, "found": p is not None, "path": str(p) if p else None,
            "version": None, "error": None}
    if p is None:
        info["error"] = "Tidak ditemukan"
        return info
    try:
        info["version"] = get_version(name)
    except subprocess.TimeoutExpired:
        info["error"] = "Tidak merespons"
    except Exception:  # noqa: BLE001
        log.exception("Gagal cek versi %s", name)
        info["error"] = "Gagal dijalankan (lihat log)"
    return info


def status() -> dict:
    ensure_installed()
    with ThreadPoolExecutor(max_workers=len(BINARIES)) as ex:
        items = list(ex.map(_status_one, BINARIES))
    miss = [i["name"] for i in items if not i["found"]]
    broken = [i["name"] for i in items if i["found"] and i["error"]]
    message = None
    if miss:
        message = missing_message(miss)
    elif broken:
        message = (f"Binary tidak bisa dijalankan: {', '.join(broken)}. "
                   f"Detail ada di log: {logs.log_file()}")
    return {
        "binaries": {i["name"]: i for i in items},
        "missing": miss,
        "broken": broken,
        "message": message,
        "dev": not paths.is_frozen(),
        "binDir": str(runtime_dir()),
    }


# ---------------------------------------------------------------- update yt-dlp

def friendly_update_error(output: str) -> str:
    low = output.lower()
    if any(k in low for k in ("getaddrinfo", "urlopen error", "timed out", "connection",
                              "name resolution", "unable to download")):
        return "Tidak bisa terhubung ke server update. Periksa koneksi internet lalu coba lagi."
    if "rate limit" in low or "http error 403" in low:
        return "Server GitHub sedang membatasi permintaan. Coba lagi beberapa menit lagi."
    if "permission" in low or "access is denied" in low:
        return "yt-dlp tidak bisa menimpa filenya sendiri (akses ditolak). Tutup proses lain yang memakai yt-dlp lalu coba lagi."
    return f"Update yt-dlp gagal. Detail lengkap ada di file log: {logs.log_file()}"


def update_ytdlp() -> dict:
    if not _update_lock.acquire(blocking=False):
        return {"ok": False, "message": "Update sedang berjalan."}
    try:
        try:
            before = get_version("yt-dlp")
        except BinaryMissingError as e:
            return {"ok": False, "message": str(e)}
        except Exception:  # noqa: BLE001
            before = None

        try:
            res = run_capture(ytdlp_cmd("-U"), timeout=300)
        except BinaryMissingError as e:
            return {"ok": False, "message": str(e)}
        except subprocess.TimeoutExpired:
            log.error("yt-dlp -U timeout")
            return {"ok": False, "message": "Update terlalu lama dan dibatalkan. Coba lagi nanti."}

        output = (res.stdout or "") + (res.stderr or "")
        log.info("yt-dlp -U (rc=%s):\n%s", res.returncode, output)

        try:
            after = get_version("yt-dlp")
        except Exception:  # noqa: BLE001
            after = None

        if after and before and after != before:
            return {"ok": True, "updated": True, "version": after,
                    "message": f"yt-dlp berhasil diupdate: {before} → {after}."}
        if res.returncode in (0, 100) and "up to date" in output.lower():
            return {"ok": True, "updated": False, "version": after or before,
                    "message": f"yt-dlp sudah versi terbaru ({after or before})."}
        if res.returncode in (0, 100) and after:
            return {"ok": True, "updated": False, "version": after,
                    "message": f"Update selesai. Versi yt-dlp: {after}."}
        return {"ok": False, "version": after or before, "message": friendly_update_error(output)}
    finally:
        _update_lock.release()
