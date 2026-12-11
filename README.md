# YT Clipper

Aplikasi desktop untuk **mengambil video YouTube lalu memotongnya jadi beberapa klip**, termasuk
klip vertikal 9:16 untuk Shorts, Reels, dan TikTok. Video atau audio yang sudah ada di komputer juga
bisa langsung dipotong tanpa download.

Semua proses berjalan di komputer Anda sendiri (yt-dlp + ffmpeg), tanpa server dan tanpa akun.

> Target utama Windows 10/11 (64-bit). Versi macOS sudah disiapkan tapi belum diuji.

---

## Fitur

**Sumber video**
- Tempel link YouTube untuk melihat judul, durasi, thumbnail, dan channel.
- Pilih kualitas **720p, 1080p, 1440p (2K), 2160p (4K)** (opsi 2K/4K hanya muncul kalau videonya
  memang punya resolusi itu), atau **audio saja** (M4A/MP3).
- **Buka file lokal** (MP4, MKV, MOV, WEBM, AVI, MP3, WAV, …) lewat tombol **Buka File…** atau
  dengan **menyeret file** ke jendela aplikasi.

**Editor**
- Player dengan timeline. Segmen bisa dibuat dari posisi playhead (tombol <kbd>I</kbd> / <kbd>O</kbd>),
  diseret di timeline, atau diketik manual (`hh:mm:ss.mmm`).
- Rename, hapus, dan preview tiap segmen.
- **Impor timestamp**: tempel daftar seperti `02:39 Gol` atau `12:05-12:30 Kartu merah`, atau ambil
  dari chapter YouTube, lalu segmen dibuat otomatis.
- Segmen **tersimpan otomatis** dan muncul lagi saat video yang sama dibuka.

**Output**
- Mode potong **Cepat** (tanpa encode ulang, instan) atau **Akurat** (encode ulang, pas di frame).
- **Vertikal 9:16** (1080×1920): crop dengan posisi yang bisa digeser di player, atau video utuh
  dengan latar blur.
- **Gabung jadi 1 file**, misalnya untuk kompilasi highlight.
- **Template nama file**, misalnya `{no}. {judul} - {segmen}`.
- Progress bar dan tombol batal untuk download maupun proses potong.

---

## Menjalankan aplikasi

Ada tiga cara. Pilih salah satu:

| Cara | Cocok untuk | Perlu install Python? |
|---|---|---|
| [A. Installer](#a-dengan-installer-disarankan) | Pemakai biasa | Tidak |
| [B. Portable (tanpa install)](#b-portable-tanpa-install) | Flashdisk, PC kantor, tanpa hak admin | Tidak |
| [C. Dari source code](#c-dari-source-code) | Developer / mencoba versi terbaru | Ya (3.12) |

### A. Dengan installer (disarankan)

1. Unduh `YTClipper-Setup-<versi>.exe` dari halaman
   [**Releases**](https://github.com/oeangg/Youtube-Video-Clipper/releases).
   Kalau belum ada rilis, buat sendiri (lihat [Membuat installer & versi portable](#membuat-installer--versi-portable)).
2. Jalankan installer, lalu ikuti wizard-nya (butuh izin admin).
   - Aplikasi dipasang di `C:\Program Files\YT Clipper`, dengan shortcut di Start Menu dan Desktop
     (opsional).
   - Kalau komputer belum punya **Microsoft Edge WebView2 Runtime**, installer memasangnya otomatis.
3. Buka **YT Clipper** dari Start Menu.

> **Peringatan "Windows protected your PC"**: aplikasi ini belum ditandatangani sertifikat digital.
> Klik **More info → Run anyway**.

Untuk menghapus aplikasi: **Settings → Apps → YT Clipper → Uninstall**. Uninstaller akan bertanya
apakah data aplikasi (cache, log, pengaturan) ikut dihapus. Klip hasil potong tidak pernah dihapus.

### B. Portable (tanpa install)

1. Unduh `YTClipper-portable-<versi>.zip` dari [Releases](https://github.com/oeangg/Youtube-Video-Clipper/releases)
   (kalau tersedia), atau zip sendiri folder `dist\YTClipper\` hasil build
   (lihat [Membuat installer & versi portable](#membuat-installer--versi-portable)).
2. Ekstrak ke folder mana saja, misalnya `D:\Apps\YTClipper\`.
3. Jalankan **`YTClipper.exe`** di dalam folder itu.

Catatan:
- Seluruh isi folder harus tetap utuh. Jangan memindahkan `YTClipper.exe` sendirian, karena dia
  butuh folder `_internal\` di sebelahnya.
- Versi portable tetap butuh **WebView2 Runtime**. Windows 11 dan hampir semua Windows 10 sudah
  memilikinya. Kalau belum ada, aplikasi menampilkan pesan beserta tombol untuk membuka halaman unduhannya.
- Pengaturan, cache, dan log tetap disimpan di `%LOCALAPPDATA%\YTClipper` (lihat [Data aplikasi](#data-aplikasi)).

### C. Dari source code

Yang dibutuhkan:
- **Python 3.12 (64-bit)** dari [python.org](https://www.python.org/downloads/). Centang *py launcher*
  saat instalasi, lalu cek dengan `py -3.12 --version`.
- Koneksi internet untuk pemakaian pertama.

```bat
git clone https://github.com/oeangg/Youtube-Video-Clipper.git
cd Youtube-Video-Clipper
scripts\run.bat
```

Atau cukup **double-click `scripts\run.bat`**. Saat pertama kali dijalankan, script ini otomatis:
1. membuat virtualenv `.venv` dan memasang dependensi (pywebview);
2. mengunduh **yt-dlp, ffmpeg, ffprobe, dan deno** ke folder `bin\` (sekali saja, sekitar 150–200 MB);
3. membuka aplikasi.

Setelah itu `run.bat` langsung membuka aplikasi. Kalau `.venv` rusak (misalnya folder project
dipindah dari komputer lain), `.venv` dibuat ulang otomatis.

<details>
<summary>Langkah manual (tanpa <code>run.bat</code>)</summary>

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python scripts\fetch_binaries.py      :: unduh yt-dlp, ffmpeg, ffprobe, deno ke bin\
python -m app.main                    :: tambahkan --debug untuk membuka DevTools
```
</details>

---

## Cara menggunakan

### Memotong video YouTube

1. **Tempel link** YouTube di kolom atas. Info video langsung diambil, atau klik **Ambil Info**.
2. Di kartu **Sumber YouTube** (kanan atas), pilih kualitas lalu klik **Download**.
3. Setelah selesai, video muncul di **Player**.
4. Buat segmen:
   - putar atau geser timeline ke awal momen, tekan <kbd>I</kbd>; lalu ke akhir momen, tekan <kbd>O</kbd>;
   - atau klik **+ Segmen**, lalu seret tepi segmen di timeline;
   - atau ketik waktu start/end langsung di daftar segmen.
5. Atur kartu **Output**: folder, nama file, hasil (terpisah/gabung), format (asli/vertikal), dan
   mode potong.
6. Klik **Potong Semua Segmen**. Daftar file hasil muncul di kartu **Progress**. Klik **Buka folder**
   untuk melihat hasilnya di Explorer.

### Memotong video/audio dari komputer

Klik **Buka File…** atau **seret file** ke jendela aplikasi, lalu lanjutkan dari langkah 4 di atas.
File yang codec-nya tidak bisa di-preview (misalnya AVI lama atau HEVC) tetap bisa dipotong. Atur
waktunya lewat timeline atau dengan mengetik manual.

### Impor daftar timestamp

Klik **Impor…** di kartu Timeline, lalu tempel teks (misalnya dari deskripsi atau komentar YouTube):

```
0:00 Kickoff
02:39 Gol Menalo
12:05-12:30 Kartu merah
```

- **sampai timestamp berikutnya**: setiap timestamp menjadi segmen sampai timestamp berikutnya,
  seperti chapter.
- **momen**: misalnya 10 dtk sebelum – 5 dtk sesudah setiap timestamp. Cocok untuk gol atau highlight.
- Untuk video YouTube yang punya chapter, klik **Isi dari chapter YouTube**.

### Klip vertikal untuk Shorts/Reels/TikTok

Di **Output → Format video**, pilih **Vertikal 9:16**:
- **Crop**: bingkai putih muncul di player. Seret ke kiri atau kanan untuk memilih bagian yang diambil.
- **Utuh + latar blur**: video utuh di tengah, bagian atas dan bawah diisi versi blur.

Hasilnya selalu 1080×1920 dengan akhiran ` 9x16` di nama file.

### Pintasan keyboard

| Tombol | Fungsi |
|---|---|
| <kbd>Spasi</kbd> | Play / pause |
| <kbd>←</kbd> / <kbd>→</kbd> | Mundur / maju 1 detik (<kbd>Shift</kbd>: 0,1 detik) |
| <kbd>I</kbd> / <kbd>O</kbd> | Set start / end segmen terpilih ke posisi playhead |
| <kbd>Esc</kbd> | Batal pilih segmen / tutup dialog |

### Mode potong: Cepat vs Akurat

| | Cepat | Akurat |
|---|---|---|
| Kecepatan | Instan (tanpa encode ulang) | Lebih lama (encode H.264/AAC) |
| Ketepatan awal klip | Bisa mundur beberapa detik ke keyframe terdekat | Pas di frame |
| Kualitas | Sama persis dengan sumber | Sangat dekat (CRF 18) |

---

## Masalah umum

| Gejala | Solusi |
|---|---|
| Download gagal / "HTTP 403" / "perlu diupdate" | Klik **Update yt-dlp** di pojok kanan bawah, lalu coba lagi. YouTube sering berubah. |
| Banner merah "binary tidak ditemukan" | Versi source: jalankan `python scripts\fetch_binaries.py`. Versi installer: install ulang. |
| Aplikasi tidak muncul saat `run.bat` dijalankan | Baca pesan di jendela console. Pastikan `py -3.12 --version` berhasil. |
| Video age-restricted / private / members-only | Belum didukung (butuh login YouTube). |
| Disk penuh setelah banyak download | **Bantuan → Bersihkan cache…** (klip hasil potong tidak ikut terhapus). |
| Ingin melihat detail error | **Bantuan → Buka log**. |

---

## Data aplikasi

Semua data ada di `%LOCALAPPDATA%\YTClipper` (macOS: `~/Library/Application Support/YTClipper`).
Buka lewat menu **Bantuan → Buka folder data aplikasi**.

| Isi | Lokasi |
|---|---|
| Pengaturan | `settings.json` (folder output, mode potong, format, template nama, dll.) |
| Segmen tersimpan | `projects\<id>.json`, dipulihkan saat video/file yang sama dibuka lagi |
| Cache unduhan | `cache\<video_id>\`, bisa dihapus lewat tombol **Cache: …** di footer |
| Log (rotasi 2 MB × 4) | `logs\yt-clipper.log` |
| Binary yang dipakai | `bin\` (disalin saat pertama jalan supaya **Update yt-dlp** bisa menimpa file) |

Semua proses latar (yt-dlp, ffmpeg, deno) dihentikan saat jendela ditutup, termasuk saat aplikasi
crash atau dimatikan paksa.

---

## Pengembangan

### Test

```bat
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```

Test potong video memakai `bin\ffmpeg.exe` sungguhan dan di-*skip* kalau binary belum ada. Test JS
butuh Node.js. Checklist tes manual ada di **[TESTING.md](TESTING.md)**.

### Membuat installer & versi portable

```bat
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

Hasilnya:
- `dist\YTClipper\` untuk versi **portable**. Zip folder ini untuk dibagikan.
- `dist\installer\YTClipper-Setup-<versi>.exe` untuk **installer** (butuh [Inno Setup 6](https://jrsoftware.org/isdl.php)).

Detail lengkapnya, termasuk build macOS, codesign, dan opsi build, ada di **[BUILD.md](BUILD.md)**.

### Struktur project

```
app/        backend Python (pywebview API, yt-dlp, ffmpeg, server preview lokal)
ui/         tampilan (HTML/CSS/JS tanpa framework)
scripts/    run.bat, unduh binary, build Windows/macOS
packaging/  PyInstaller spec, Inno Setup, entitlements macOS
tests/      pytest + test JS (Node)
bin/        yt-dlp, ffmpeg, ffprobe, deno (tidak di-commit; diunduh oleh scripts/fetch_binaries.py)
```

Aturan arsitektur dan spesifikasi fitur ada di [CLAUDE.md](CLAUDE.md).

---

## Catatan penggunaan

Gunakan aplikasi ini untuk konten yang Anda miliki atau yang boleh Anda unduh dan olah. Patuhi
Ketentuan Layanan YouTube dan hak cipta pemilik konten, terutama sebelum mengunggah ulang hasil
potongan.

## Kredit

Dibangun di atas [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/),
[Deno](https://deno.com/), dan [pywebview](https://pywebview.flowrl.com/).

---

© 2026 by Oeangg
