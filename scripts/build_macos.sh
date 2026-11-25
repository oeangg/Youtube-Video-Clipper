#!/usr/bin/env bash
# Build YT Clipper untuk macOS: fetch_binaries -> test -> PyInstaller (.app) -> codesign (opsional) -> DMG.
#
#   ./scripts/build_macos.sh                 # build .app + .dmg (tanpa tanda tangan / ad-hoc)
#   SKIP_FETCH=1 SKIP_TESTS=1 ./scripts/build_macos.sh
#
# Tanda tangan + notarisasi (butuh akun Apple Developer):
#   export CODESIGN_IDENTITY="Developer ID Application: Nama Anda (TEAMID)"
#   export NOTARY_PROFILE="ytclipper-notary"   # dibuat sekali: xcrun notarytool store-credentials
#   ./scripts/build_macos.sh
#
# Catatan: build di mesin dengan arsitektur yang sama dengan target (Apple Silicon -> arm64,
# Intel -> x86_64). fetch_binaries.py mengunduh binary sesuai arsitektur mesin build.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
APP_NAME="YT Clipper"
APP="dist/${APP_NAME}.app"
PY=".venv/bin/python"

step() { printf '\n\033[36m==> %s\033[0m\n' "$1"; }

step "Virtualenv & dependensi"
[ -x "$PY" ] || python3.12 -m venv .venv
"$PY" -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-build.txt
VERSION="$("$PY" -c 'import app; print(app.__version__)')"
ARCH="$(uname -m)"
echo "Versi: $VERSION ($ARCH)"

if [ -z "${SKIP_FETCH:-}" ] || [ ! -f bin/yt-dlp ] || [ ! -f bin/ffmpeg ] || [ ! -f bin/ffprobe ] || [ ! -f bin/deno ]; then
  step "Download binary (yt-dlp, ffmpeg, ffprobe, deno)"
  "$PY" scripts/fetch_binaries.py
fi
# Binary hasil unduhan script tidak diberi atribut karantina, tapi bersihkan untuk jaga-jaga.
xattr -dr com.apple.quarantine bin 2>/dev/null || true

if [ -z "${SKIP_TESTS:-}" ]; then
  step "Menjalankan test"
  "$PY" -m pytest -q
fi

step "Icon (.icns)"
mkdir -p build
"$PY" scripts/make_icon.py --mac >/dev/null
ICONSET="build/icon.iconset"
rm -rf "$ICONSET" && mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z "$s" "$s" build/icon_1024.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) build/icon_1024.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o build/icon.icns

step "PyInstaller (.app)"
"$PY" -m PyInstaller --noconfirm --clean packaging/yt-clipper.spec --distpath dist --workpath build/pyinstaller
[ -d "$APP" ] || { echo "PyInstaller tidak menghasilkan $APP" >&2; exit 1; }

if [ -n "${CODESIGN_IDENTITY:-}" ]; then
  step "Codesign (Hardened Runtime)"
  ENT="packaging/entitlements.plist"
  # Tanda tangani dari dalam ke luar: binary eksternal dulu, lalu bundle.
  find "$APP/Contents" -type f \( -perm -u+x -o -name '*.dylib' -o -name '*.so' \) -print0 |
    while IFS= read -r -d '' f; do
      if file "$f" | grep -q 'Mach-O'; then
        codesign --force --timestamp --options runtime --entitlements "$ENT" --sign "$CODESIGN_IDENTITY" "$f"
      fi
    done
  codesign --force --timestamp --options runtime --entitlements "$ENT" --sign "$CODESIGN_IDENTITY" "$APP"
  codesign --verify --deep --strict --verbose=2 "$APP"
else
  step "Lewati codesign (CODESIGN_IDENTITY kosong) - pakai tanda tangan ad-hoc"
  codesign --force --deep --sign - "$APP"
fi

step "DMG"
DMG="dist/YTClipper-${VERSION}-macos-${ARCH}.dmg"
STAGE="build/dmg"
rm -rf "$STAGE" "$DMG" && mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null

if [ -n "${CODESIGN_IDENTITY:-}" ]; then
  codesign --force --timestamp --sign "$CODESIGN_IDENTITY" "$DMG"
  if [ -n "${NOTARY_PROFILE:-}" ]; then
    step "Notarisasi (bisa beberapa menit)"
    xcrun notarytool submit "$DMG" --keychain-profile "$NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
    spctl --assess --type open --context context:primary-signature --verbose "$DMG" || true
  fi
fi

printf '\n\033[32mSelesai.\033[0m\n  App: %s\n  DMG: %s\n' "$APP" "$DMG"
