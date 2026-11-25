# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec untuk YT Clipper (onedir, tanpa console).

Build (dari root project):
    pyinstaller --noconfirm --clean packaging/yt-clipper.spec --distpath dist --workpath build/pyinstaller

Hasil:
    Windows: dist/YTClipper/YTClipper.exe  (+ dist/YTClipper/_internal/{ui,bin,...})
    macOS  : dist/YT Clipper.app

Env opsional (macOS): CODESIGN_IDENTITY="Developer ID Application: Nama (TEAMID)"
"""

import os
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - SPECPATH disediakan PyInstaller
APP_NAME = "YT Clipper"
EXE_NAME = "YTClipper"
BUNDLE_ID = "com.ytclipper.desktop"
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

VERSION = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (ROOT / "app" / "__init__.py").read_text(encoding="utf-8")).group(1)

# ---------------------------------------------------------------- binary eksternal
BIN_NAMES = ["yt-dlp", "ffmpeg", "ffprobe", "deno"]
bin_files = [ROOT / "bin" / (n + (".exe" if IS_WIN else "")) for n in BIN_NAMES]
missing = [f.name for f in bin_files if not f.is_file()]
if missing:
    raise SystemExit(f"Binary belum ada di bin/: {', '.join(missing)}. "
                     "Jalankan dulu: python scripts/fetch_binaries.py")

datas = [(str(ROOT / "ui"), "ui")]
binaries = []
if IS_MAC:
    # Di macOS taruh sebagai binary (Contents/Frameworks/bin) supaya bisa di-codesign & dinotarisasi.
    binaries += [(str(f), "bin") for f in bin_files]
else:
    # Di Windows salin apa adanya (tanpa analisis dependensi; semuanya build statis).
    datas += [(str(f), "bin") for f in bin_files]

# ---------------------------------------------------------------- icon & version info
icon = None
if IS_WIN:
    icon = str(ROOT / "assets" / "icon.ico")
elif IS_MAC:
    icns = ROOT / "build" / "icon.icns"  # dibuat oleh scripts/build_macos.sh
    icon = str(icns) if icns.is_file() else None

version_info = None
if IS_WIN:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                     StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple(int(x) for x in (re.findall(r"\d+", VERSION) + ["0"] * 4)[:4])
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums, mask=0x3F, flags=0x0, OS=0x40004,
                          fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "YT Clipper"),
                StringStruct("FileDescription", "YT Clipper - download & potong video YouTube"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", EXE_NAME),
                StringStruct("OriginalFilename", f"{EXE_NAME}.exe"),
                StringStruct("ProductName", APP_NAME),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )

# ---------------------------------------------------------------- build
a = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    excludes=["tkinter", "pytest", "_pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=EXE_NAME,
    console=False,
    disable_windowed_traceback=False,
    icon=icon,
    version=version_info,
    upx=False,  # UPX sering memicu false positive antivirus
    codesign_identity=os.environ.get("CODESIGN_IDENTITY") if IS_MAC else None,
    entitlements_file=str(ROOT / "packaging" / "entitlements.plist") if IS_MAC else None,
)

coll = COLLECT(exe, a.binaries, a.datas, name=EXE_NAME, upx=False)  # noqa: F821

if IS_MAC:
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{APP_NAME}.app",
        icon=icon,
        bundle_identifier=BUNDLE_ID,
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            # Preview video lewat http://127.0.0.1:<port>
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        },
    )
