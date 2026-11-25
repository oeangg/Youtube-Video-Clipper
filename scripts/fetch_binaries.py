"""Download versi terbaru yt-dlp, ffmpeg + ffprobe, dan deno ke folder bin/.

Pemakaian:
    python scripts/fetch_binaries.py               # semua
    python scripts/fetch_binaries.py --only yt-dlp # hanya sebagian (yt-dlp, ffmpeg, deno)

Arsip yang diunduh diperlakukan sebagai data tak tepercaya: tiap arsip dibuka di
folder temp sendiri dan hanya file yang dibutuhkan yang dibaca (tanpa extractall).
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "bin"
USER_AGENT = "yt-clipper-fetch/1.0"
GH = "https://github.com"


@dataclass
class Item:
    url: str
    # basename di dalam arsip -> nama file tujuan di bin/. Key None = file mentah (bukan arsip).
    files: dict[str | None, str]


def detect_platform() -> tuple[str, str]:
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if sys.platform == "win32":
        return "windows", "x64"  # build x64 juga jalan di Windows ARM (emulasi)
    if sys.platform == "darwin":
        return "macos", arch
    return "linux", arch


def sources(os_name: str, arch: str) -> dict[str, list[Item]]:
    if os_name == "windows":
        return {
            "yt-dlp": [Item(f"{GH}/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
                            {None: "yt-dlp.exe"})],
            "ffmpeg": [Item("https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
                            {"ffmpeg.exe": "ffmpeg.exe", "ffprobe.exe": "ffprobe.exe"})],
            "deno": [Item(f"{GH}/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip",
                          {"deno.exe": "deno.exe"})],
        }
    if os_name == "macos":
        mr_arch = "arm64" if arch == "arm64" else "amd64"
        deno_triple = "aarch64-apple-darwin" if arch == "arm64" else "x86_64-apple-darwin"
        mr = f"https://ffmpeg.martin-riedl.de/redirect/latest/macos/{mr_arch}/release"
        return {
            "yt-dlp": [Item(f"{GH}/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_macos",
                            {None: "yt-dlp"})],
            "ffmpeg": [Item(f"{mr}/ffmpeg.zip", {"ffmpeg": "ffmpeg"}),
                       Item(f"{mr}/ffprobe.zip", {"ffprobe": "ffprobe"})],
            "deno": [Item(f"{GH}/denoland/deno/releases/latest/download/deno-{deno_triple}.zip",
                          {"deno": "deno"})],
        }
    # linux (bukan target utama, tapi berguna untuk dev/CI)
    ytdlp = "yt-dlp_linux_aarch64" if arch == "arm64" else "yt-dlp_linux"
    btbn = "linuxarm64" if arch == "arm64" else "linux64"
    deno_triple = "aarch64-unknown-linux-gnu" if arch == "arm64" else "x86_64-unknown-linux-gnu"
    return {
        "yt-dlp": [Item(f"{GH}/yt-dlp/yt-dlp/releases/latest/download/{ytdlp}", {None: "yt-dlp"})],
        "ffmpeg": [Item(f"{GH}/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-{btbn}-gpl.tar.xz",
                        {"ffmpeg": "ffmpeg", "ffprobe": "ffprobe"})],
        "deno": [Item(f"{GH}/denoland/deno/releases/latest/download/deno-{deno_triple}.zip",
                      {"deno": "deno"})],
    }


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while chunk := resp.read(1024 * 256):
            f.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 // total
                print(f"\r    {done / 1e6:6.1f} / {total / 1e6:.1f} MB  ({pct}%)", end="", flush=True)
            else:
                print(f"\r    {done / 1e6:6.1f} MB", end="", flush=True)
    print()


def extract_selected(archive: Path, wanted: dict[str | None, str], out_dir: Path) -> list[Path]:
    """Ambil file tertentu (berdasarkan basename) dari arsip ke out_dir, tanpa extractall."""
    found: dict[str, Path] = {}
    name = archive.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                base = PurePosixPath(info.filename).name
                if info.is_dir() or base not in wanted or base in found:
                    continue
                target = out_dir / wanted[base]
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                found[base] = target
    elif name.endswith((".tar.xz", ".tar.gz", ".tgz")):
        with tarfile.open(archive) as tf:
            for member in tf.getmembers():
                base = PurePosixPath(member.name).name
                if not member.isfile() or base not in wanted or base in found:
                    continue
                src = tf.extractfile(member)
                if src is None:
                    continue
                target = out_dir / wanted[base]
                with src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                found[base] = target
    else:
        raise ValueError(f"Format arsip tidak dikenal: {archive.name}")

    lost = [k for k in wanted if k not in found]
    if lost:
        raise RuntimeError(f"File {lost} tidak ada di dalam {archive.name}")
    return list(found.values())


def fetch_item(item: Item, work: Path, staging: Path) -> list[Path]:
    filename = PurePosixPath(item.url.split("?")[0]).name or "download"
    dl_dir = Path(tempfile.mkdtemp(prefix="dl-", dir=work))  # folder kosong khusus arsip ini
    archive = dl_dir / filename
    print(f"  ↓ {item.url}")
    download(item.url, archive)
    if None in item.files:
        target = staging / item.files[None]
        shutil.move(str(archive), target)
        return [target]
    return extract_selected(archive, item.files, staging)


def install(files: list[Path]) -> None:
    BIN_DIR.mkdir(exist_ok=True)
    for f in files:
        if sys.platform != "win32":
            f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        dest = BIN_DIR / f.name
        tmp = BIN_DIR / (f.name + ".part")
        shutil.copy2(f, tmp)  # temp bisa beda drive; salin dulu lalu replace atomik
        try:
            os.replace(tmp, dest)  # PermissionError kalau dest sedang dipakai
        finally:
            tmp.unlink(missing_ok=True)
        print(f"  ✓ {dest.relative_to(ROOT)}  ({dest.stat().st_size / 1e6:.1f} MB)")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default="", help="Daftar dipisah koma: yt-dlp,ffmpeg,deno")
    args = parser.parse_args()

    os_name, arch = detect_platform()
    srcs = sources(os_name, arch)
    selected = [s.strip() for s in args.only.split(",") if s.strip()] or list(srcs)
    unknown = [s for s in selected if s not in srcs]
    if unknown:
        print(f"Nama tidak dikenal: {unknown}. Pilihan: {list(srcs)}")
        return 2

    print(f"Platform: {os_name}/{arch}  →  {BIN_DIR}")
    failed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="ytclipper-fetch-") as tmp:
        work = Path(tmp)
        for name in selected:
            print(f"\n[{name}]")
            staging = Path(tempfile.mkdtemp(prefix="stage-", dir=work))
            try:
                files: list[Path] = []
                for item in srcs[name]:
                    files += fetch_item(item, work, staging)
                install(files)
            except PermissionError:
                print("  ✗ File di bin/ sedang dipakai. Tutup YT Clipper lalu jalankan lagi.")
                failed.append(name)
            except Exception as e:  # noqa: BLE001
                print(f"  ✗ Gagal: {e}")
                failed.append(name)

    if failed:
        print(f"\nSelesai dengan error: {', '.join(failed)}")
        return 1
    print("\nSemua binary siap.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
