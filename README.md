# YT Clipper

Aplikasi desktop untuk download video YouTube dan memotongnya jadi beberapa klip.
Lihat `CLAUDE.md` untuk spesifikasi dan aturan arsitektur.

## Menjalankan di Windows (development)

Butuh Python 3.12 (cek dengan `py -0`).

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

Atau cukup double-click / jalankan `scripts\run.bat` (otomatis membuat `.venv` saat pertama kali).

Tambahkan `--debug` (`python -m app.main --debug`) untuk membuka DevTools.

## Test

```bat
pip install pytest
python -m pytest
```
