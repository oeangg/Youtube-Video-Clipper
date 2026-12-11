# YT Clipper

Aplikasi desktop untuk download video YouTube dan memotongnya jadi beberapa klip.
Video/audio yang sudah ada di komputer juga bisa langsung dipotong lewat tombol **Buka File…**
atau dengan menyeret file ke jendela (tanpa download). Lihat `CLAUDE.md` untuk spesifikasi dan aturan arsitektur.

## Menjalankan di Windows (development)

Butuh Python 3.12 (cek dengan `py -0`).

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python scripts\fetch_binaries.py   # download yt-dlp, ffmpeg, ffprobe, deno ke bin\
python -m app.main
```

Atau cukup double-click / jalankan `scripts\run.bat` (otomatis membuat `.venv` saat pertama kali).

Tambahkan `--debug` (`python -m app.main --debug`) untuk membuka DevTools.

Untuk membuat installer Windows (`.exe`) atau `.app`/`.dmg` macOS, lihat **[BUILD.md](BUILD.md)**.
Checklist tes manual & cara menjalankan unit test: **[TESTING.md](TESTING.md)**.

## Binary

`bin/` tidak di-commit. `scripts/fetch_binaries.py` mengunduh versi terbaru untuk OS saat ini
(`--only yt-dlp,ffmpeg,deno` untuk sebagian). Saat app jalan, binary disalin ke folder app data
(`%LOCALAPPDATA%\YTClipper\bin` di Windows) supaya tombol **Update yt-dlp** bisa menimpa file.
Log ada di `%LOCALAPPDATA%\YTClipper\logs\yt-clipper.log`.

## Data aplikasi

Semua ada di `%LOCALAPPDATA%\YTClipper` (macOS: `~/Library/Application Support/YTClipper`):

| Isi | Lokasi |
|---|---|
| Log (rotasi 2 MB × 4) | `logs\yt-clipper.log` — menu **Bantuan → Buka log** |
| Pengaturan | `settings.json` (folder output, mode potong, format audio) |
| Segmen tersimpan | `projects\<video_id>.json` — disimpan otomatis, dipulihkan saat video/file yang sama dibuka lagi (tidak ikut terhapus saat bersihkan cache) |
| Cache unduhan | `cache\<video_id>\` — hapus lewat tombol **Cache: …** di footer atau menu Bantuan |
| Binary yang dipakai | `bin\` (disalin dari `bin\` project / bundle saat pertama jalan) |

Semua proses eksternal (yt-dlp, ffmpeg, deno) dihentikan saat jendela ditutup. Di Windows
aplikasi juga memakai Job Object, jadi proses anak ikut mati walau aplikasi crash/dimatikan paksa.

## Test

```bat
pip install pytest
python -m pytest
```
