# Build & Packaging

Hasil akhir:

| Platform | Output | Script |
|---|---|---|
| Windows 10/11 x64 | `dist\YTClipper\` (portable, onedir) dan `dist\installer\YTClipper-Setup-<versi>.exe` | `scripts\build_windows.ps1` |
| macOS 11+ | `dist/YT Clipper.app` dan `dist/YTClipper-<versi>-macos-<arch>.dmg` | `scripts/build_macos.sh` |

Versi aplikasi diambil dari `app/__init__.py` (`__version__`) dan dipakai di exe, installer, dan Info.plist.
Naikkan angka itu sebelum membuat rilis baru.

---

## Windows

### Yang perlu diinstal (sekali saja)

| Alat | Untuk apa | Cara install |
|---|---|---|
| Python 3.12 (64-bit) | menjalankan & membundel aplikasi | https://www.python.org/downloads/ (centang *py launcher*), cek: `py -3.12 --version` |
| Inno Setup 6 | membuat installer `.exe` | https://jrsoftware.org/isdl.php atau `winget install JRSoftware.InnoSetup` |
| Koneksi internet | mengunduh yt-dlp, ffmpeg, deno, dan paket pip | — |

PyInstaller dan pytest dipasang otomatis ke `.venv` dari `requirements-build.txt`.
Git **tidak** wajib untuk build.

### Build lengkap

```bat
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

Langkah yang dijalankan berurutan (berhenti di langkah pertama yang gagal):

1. Membuat `.venv` (kalau belum ada) lalu `pip install -r requirements.txt -r requirements-build.txt`
2. `python scripts\fetch_binaries.py` → versi terbaru yt-dlp, ffmpeg + ffprobe (gyan.dev), deno ke `bin\`
3. `pytest` (seluruh test harus lulus)
4. PyInstaller dengan `packaging\yt-clipper.spec` → `dist\YTClipper\YTClipper.exe`
5. Inno Setup (`ISCC.exe /DAppVersion=<versi> packaging\installer.iss`) → `dist\installer\YTClipper-Setup-<versi>.exe`

Opsi:

| Opsi | Efek |
|---|---|
| `-SkipFetch` | Pakai binary yang sudah ada di `bin\` (tetap mengunduh kalau ada yang hilang) |
| `-SkipTests` | Lewati pytest |
| `-SkipInstaller` | Berhenti setelah PyInstaller (tidak butuh Inno Setup) |

Build ulang cepat tanpa unduh & test: `scripts\build_windows.ps1 -SkipFetch -SkipTests`.

### Isi installer

- Install ke `C:\Program Files\YT Clipper` (butuh hak admin / UAC).
- Shortcut di Start Menu; shortcut Desktop opsional (dicentang di wizard).
- Mengecek **Microsoft Edge WebView2 Runtime**. Kalau belum ada, bootstrapper resmi Microsoft
  diunduh dan dipasang otomatis (juga saat `/SILENT`). Windows 11 dan sebagian besar Windows 10
  sudah memilikinya.
- Menolak install/uninstall selama YT Clipper masih berjalan (`AppMutex`).
- Upgrade: jalankan installer versi baru di atasnya; folder `_internal` lama dibersihkan.
- Uninstaller (Settings → Apps, atau Start Menu) menghapus folder program dan **menanyakan** apakah
  data user (`%LOCALAPPDATA%\YTClipper`: cache, log, settings) ikut dihapus. Klip di folder output
  tidak pernah disentuh.
- Install tanpa interaksi: `YTClipper-Setup-<versi>.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART`
  (tambahkan `/TASKS="desktopicon"` untuk shortcut Desktop).

**Bahasa installer**: Inno Setup tidak membundel bahasa Indonesia. Kalau ingin wizard berbahasa
Indonesia, unduh `Indonesian.isl` dari https://jrsoftware.org/files/istrans/ dan simpan sebagai
`packaging\Indonesian.isl`. Script akan memakainya otomatis (dan pesan khusus berbahasa Indonesia ikut aktif).

### Catatan Windows

- **Ukuran**: ±350 MB terpasang, sebagian besar ffmpeg/ffprobe/deno. Installer terkompresi LZMA2.
  Saat pertama jalan, binary disalin ke `%LOCALAPPDATA%\YTClipper\bin` supaya `yt-dlp -U` bisa
  menulis (Program Files read-only untuk user biasa).
- **Antivirus / SmartScreen**: exe tanpa tanda tangan digital akan memunculkan peringatan
  "Windows protected your PC" (klik *More info → Run anyway*). Untuk distribusi publik, tanda tangani
  `YTClipper.exe` dan installer dengan sertifikat code signing (`signtool sign /fd sha256 /tr <timestamp-url> ...`).
  UPX sengaja dimatikan karena sering memicu false positive.
- **Tes cepat hasil build** tanpa menginstal: jalankan `dist\YTClipper\YTClipper.exe`.
  Log ada di `%LOCALAPPDATA%\YTClipper\logs\yt-clipper.log` (baris pertama berisi `frozen=True`).

---

## macOS

> Script dan spec sudah disiapkan, tapi **belum diuji di Mac** (pengembangan dilakukan di Windows).
> Jalankan di Mac dan laporkan kalau ada langkah yang gagal.

### Yang perlu diinstal

| Alat | Cara install |
|---|---|
| Xcode Command Line Tools (`codesign`, `iconutil`, `hdiutil`, `notarytool`) | `xcode-select --install` |
| Python 3.12 | https://www.python.org/downloads/macos/ atau `brew install python@3.12` |

### Build

```bash
chmod +x scripts/build_macos.sh
./scripts/build_macos.sh
```

Langkahnya: venv → `fetch_binaries.py` → pytest → icon `.icns` (dari `scripts/make_icon.py`)
→ PyInstaller (`YT Clipper.app`) → codesign → DMG (dengan shortcut ke `/Applications`) → notarisasi (opsional).

**Arsitektur**: binary yang diunduh mengikuti mesin build. Build di Apple Silicon menghasilkan
app arm64, di Intel menghasilkan x86_64. Untuk mendukung keduanya, buat dua DMG terpisah
(universal2 tidak praktis karena ffmpeg/deno dari sumber berbeda per arsitektur).

### Codesign, notarisasi, dan Gatekeeper

Tanpa tanda tangan Developer ID, macOS akan menolak membuka app yang diunduh dari internet
("“YT Clipper” cannot be opened because the developer cannot be verified"). Pilihan:

1. **Distribusi pribadi / tes** (tanpa akun Apple Developer): script memberi tanda tangan *ad-hoc*.
   Penerima harus membuka lewat klik kanan → **Open** → **Open**, atau:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/YT Clipper.app"
   ```
   Di macOS 15+, izinkan lewat **System Settings → Privacy & Security → Open Anyway**.

2. **Distribusi publik** (butuh Apple Developer Program, $99/tahun):
   ```bash
   # sekali saja: simpan kredensial notarisasi di keychain
   xcrun notarytool store-credentials ytclipper-notary \
       --apple-id "email@contoh.com" --team-id "TEAMID" --password "<app-specific-password>"

   export CODESIGN_IDENTITY="Developer ID Application: Nama Anda (TEAMID)"
   export NOTARY_PROFILE="ytclipper-notary"
   ./scripts/build_macos.sh
   ```
   Script menandatangani setiap binary di dalam bundle (termasuk yt-dlp, ffmpeg, ffprobe, deno)
   dengan **Hardened Runtime** dan `packaging/entitlements.plist`, lalu app & DMG, mengirim DMG ke
   notarisasi Apple, dan men-*staple* tiketnya.

Hal yang perlu diperhatikan:

- **Entitlements**: deno (V8) butuh `com.apple.security.cs.allow-jit` dan
  `allow-unsigned-executable-memory`; tanpa itu deno crash di bawah Hardened Runtime.
  `disable-library-validation` dibutuhkan karena Python dari PyInstaller memuat pustaka yang
  ditandatangani terpisah.
- **Binary di dalam bundle harus ditandatangani satu per satu** (dari dalam ke luar).
  `codesign --deep` saja tidak cukup untuk notarisasi.
- **yt-dlp self-update**: saat pertama jalan, binary disalin ke
  `~/Library/Application Support/YTClipper/bin`. `yt-dlp -U` menimpa salinan di sana (bukan di dalam
  .app), jadi tanda tangan bundle tetap utuh. File yang diunduh yt-dlp sendiri tidak diberi atribut
  karantina, sehingga tetap bisa dijalankan.
- **Preview video** memakai `http://127.0.0.1:<port>`; Info.plist sudah berisi
  `NSAllowsLocalNetworking` supaya App Transport Security mengizinkannya.

---

## Struktur file packaging

```
assets/icon.ico, icon.png       icon aplikasi (dibuat ulang dengan: python scripts/make_icon.py)
packaging/yt-clipper.spec       PyInstaller (onedir, tanpa console, ui/ + bin/, icon, version info)
packaging/installer.iss         Inno Setup 6
packaging/entitlements.plist    entitlements Hardened Runtime macOS
requirements-build.txt          pyinstaller, pytest
scripts/build_windows.ps1       pipeline Windows
scripts/build_macos.sh          pipeline macOS
```

Folder `build/` dan `dist/` adalah hasil build dan tidak di-commit.
