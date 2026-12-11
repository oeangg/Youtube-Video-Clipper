# YT Clipper — Desktop App

Aplikasi desktop untuk download video YouTube dan memotongnya jadi beberapa klip.

## Tech stack
- Python 3.12, pywebview (UI = HTML/CSS/JS vanilla di folder `ui/`)
- Binary eksternal dipanggil via subprocess: yt-dlp, ffmpeg, ffprobe, deno
- Packaging: PyInstaller (onedir) + Inno Setup (Windows), .app + dmg (macOS)

## Fitur
1. Paste link YouTube → tampilkan judul, durasi, thumbnail, channel
2. Pilih kualitas: 720p, 1080p (fallback ke kualitas tertinggi di bawahnya), 1440p/2160p (hanya kalau tersedia; VP9 karena YouTube tidak punya H.264 di atas 1080p), atau audio saja (m4a/mp3)
3. Download ke folder cache, lalu preview video lokal dengan <video>
4. Timeline dengan beberapa segmen start–end; bisa set dari posisi playhead, edit manual (hh:mm:ss.ms), hapus, rename, preview per segmen
5. Mode potong: "Cepat" (stream copy, tidak frame-accurate) dan "Akurat" (re-encode H.264/AAC)
6. Progress bar untuk download & potong, tombol cancel
7. Folder output bisa dipilih dan diingat (settings JSON di folder app data user)
8. Buka file video/audio lokal (tombol atau drag & drop, tanpa download) lalu potong dengan editor yang sama; file yang tidak bisa di-preview tetap bisa dipotong (mode tanpa preview, durasi dari ffprobe)
9. Segmen disimpan otomatis per video/file (`projects/<key>.json` di app data) dan dipulihkan saat dibuka lagi
10. Format vertikal 9:16 (Shorts/Reels/TikTok): crop (posisi diatur dengan menyeret bingkai di player) atau video utuh + latar blur; selalu re-encode 1080x1920
11. Gabung semua segmen jadi satu file (urut waktu; tiap segmen dipotong ke file sementara lalu disambung dengan concat demuxer tanpa encode ulang)
12. Impor segmen dari daftar timestamp (teks) atau chapter YouTube (`ui/lib/timestamps.js`)
13. Template nama file output: {judul} {segmen} {no} {start} {end} {tanggal} (divalidasi di backend, contoh tampil langsung)

## Aturan arsitektur
- Struktur: `app/` (Python backend), `ui/` (frontend), `bin/` (binary, tidak di-commit), `scripts/`, `tests/`
- Semua binary dicari lewat satu modul `app/binaries.py`. Saat pertama jalan, salin binary ke folder app data yang writable supaya `yt-dlp -U` bisa jalan
- yt-dlp selalu dipanggil dengan path deno yang eksplisit (`--js-runtimes deno:<path>`)
- Proses berat jalan di thread/worker terpisah; UI tidak boleh freeze
- Progress dikirim dari Python ke JS lewat `window.evaluate_js` dengan event JSON
- Preview file lokal disajikan lewat HTTP server lokal (127.0.0.1, port acak) yang mendukung HTTP Range request
- Nama file output disanitasi; jangan pernah menjalankan shell=True
- Error dari yt-dlp/ffmpeg ditampilkan ke user dalam bahasa Indonesia yang mudah dipahami, log lengkap ditulis ke file log
- Target utama Windows 10/11, tetap kompatibel macOS

## Cara kerja
- Kerjakan per step, jangan mengerjakan step berikutnya sebelum diminta
- Setelah tiap step: jalankan aplikasi/test, jelaskan cara saya mengetesnya, lalu commit