# YT Clipper

Aplikasi desktop untuk download video YouTube dan memotongnya jadi beberapa klip.
Lihat `CLAUDE.md` untuk spesifikasi dan aturan arsitektur.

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

## Binary

`bin/` tidak di-commit. `scripts/fetch_binaries.py` mengunduh versi terbaru untuk OS saat ini
(`--only yt-dlp,ffmpeg,deno` untuk sebagian). Saat app jalan, binary disalin ke folder app data
(`%LOCALAPPDATA%\YTClipper\bin` di Windows) supaya tombol **Update yt-dlp** bisa menimpa file.
Log ada di `%LOCALAPPDATA%\YTClipper\logs\yt-clipper.log`.

## Test

```bat
pip install pytest
python -m pytest
```
