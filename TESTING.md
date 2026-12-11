# Testing YT Clipper

Dua lapis pengujian:

1. **Unit test otomatis** (cepat, tanpa internet) — jalankan sebelum setiap commit.
2. **Checklist tes manual** di bawah — jalankan sebelum rilis / setelah perubahan besar.

---

## 1. Unit test otomatis

```bat
.venv\Scripts\python -m pytest            :: semua test Python + JS
.venv\Scripts\python -m pytest -v         :: tampilkan nama tiap test
.venv\Scripts\python -m pytest tests\test_cutter.py -v   :: satu file saja
node --test tests\js\logic.test.cjs       :: test JS saja (butuh Node.js)
```

| File | Yang diuji |
|---|---|
| `test_api.py` | Bridge `ping()`, lokasi `ui/index.html` |
| `test_binaries.py` | Salin binary ke app data, manifest (yt-dlp yang sudah di-update tidak ditimpa), parsing versi, pesan binary hilang |
| `test_youtube.py` | Validasi URL (watch, youtu.be, shorts, live, embed, playlist, link asing), parsing JSON `yt-dlp -J` dari fixture, daftar kualitas, pesan error yt-dlp |
| `test_downloader.py` | Command yt-dlp, parsing progress, tahap video/audio/merge, cache, cancel menghapus file parsial (pakai yt-dlp palsu) |
| `test_media_server.py` | HTTP Range (206/416/HEAD), token acak, tolak file di luar cache |
| `test_cutter.py` | Sanitasi nama file, penomoran `(1)`, command ffmpeg, progress, potong sungguhan (akurat/cepat/m4a/mp3), error per segmen, cancel |
| `test_api_cut.py` | Validasi `start_cut`, settings, `open_folder` tidak pernah menjalankan file |
| `test_merge.py` | Gabung segmen: urut waktu, akurat/cepat/vertikal/audio, segmen gagal = error tanpa file sisa, batal membersihkan folder sementara |
| `test_vertical.py` | Format vertikal 9:16: filter crop/blur, validasi setting & API, encode sungguhan dari sumber lebar & tegak → 1080×1920 |
| `test_projects.py` | Simpan/pulihkan segmen per video: roundtrip, key tidak valid (path traversal) ditolak, segmen rusak dibuang, file rusak diabaikan |
| `test_localmedia.py` | **Buka File…**: parsing ffprobe, file yang tidak dipilih lewat dialog ditolak, kontainer output (mkv/webm/mov), audio non-AAC di-encode, potong MKV & MP3 sungguhan, bersihkan cache tidak menutup file lokal |
| `test_polish.py` | Registry proses & `kill_all`, kill anak-cucu proses, pesan error baru, batas panjang path, bersihkan cache, Tentang, log error UI |
| `test_js.py` → `tests/js/logic.test.cjs` | Format/parse waktu `hh:mm:ss.mmm`, validasi segmen, overlap, lane timeline, drag, restore/toJSON |
| `test_js.py` → `tests/js/timestamps.test.cjs` | Parser impor timestamp: format baris, rentang, mode chapter/momen, error per baris, chapter YouTube |

Catatan:
- Test potong sungguhan butuh `bin\ffmpeg.exe` & `bin\ffprobe.exe`; kalau belum ada, test itu di-*skip* (bukan gagal).
- Test JS di-*skip* kalau Node.js tidak terpasang.
- Tidak ada test yang butuh internet atau menyentuh data asli di `%LOCALAPPDATA%\YTClipper` (semua memakai folder temp).

---

## 2. Checklist tes manual

### Persiapan

- [ ] `bin\` berisi yt-dlp, ffmpeg, ffprobe, deno (`python scripts\fetch_binaries.py`)
- [ ] Jalankan dari source: `scripts\run.bat` — **atau** versi build: `dist\YTClipper\YTClipper.exe` / hasil installer
- [ ] Siapkan folder output kosong untuk tes, mis. `D:\uji-klip`
- [ ] Buka log kapan saja lewat **Bantuan → Buka log** untuk memeriksa detail error

Link uji:

| Kode | Link | Ciri |
|---|---|---|
| **BBB** | `https://youtu.be/aqz-KE-bpKQ` | 10:35, tersedia sampai 4K, H.264 1080p60 |
| **ZOO** | `https://youtu.be/jNQXAC9IVRw` | 0:19, maksimal 240p, kecil & cepat |
| **SHORT** | link `youtube.com/shorts/...` apa saja | video vertikal |
| **HILANG** | `https://www.youtube.com/watch?v=aaaaaaaaaaa` | video tidak ada |

Kolom "Hasil yang diharapkan" adalah patokan lulus. Centang kalau sesuai; catat versi & isi log kalau tidak.

---

### A. Startup & binary

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| A1 | Buka aplikasi | Jendela 1200×800 "YT Clipper", tema gelap, tidak ada jendela console |
| A2 | Lihat pojok kanan atas | Titik hijau "Terhubung · v0.1.0" |
| A3 | Lihat footer | Versi yt-dlp, ffmpeg, ffprobe, deno dengan titik hijau; tombol "Cache: …" menampilkan ukuran |
| A4 | Klik **Update yt-dlp** | Tombol jadi "Mengupdate…", lalu pesan hijau "sudah versi terbaru" atau "berhasil diupdate: X → Y" |
| A5 | **Gagal:** matikan internet, klik **Update yt-dlp** | Pesan merah "Tidak bisa terhubung ke server update…" ; app tetap jalan |
| A6 | **Gagal:** tutup app, rename `deno.exe` di `bin\` **dan** di `%LOCALAPPDATA%\YTClipper\bin\`, buka app | Banner merah "Binary tidak ditemukan: deno…", titik deno merah. Kembalikan nama file → **Periksa lagi** → banner hilang |
| A7 | **Gagal:** (hanya versi build) uji di PC tanpa WebView2 Runtime | Kotak pesan "membutuhkan Microsoft Edge WebView2 Runtime…" dengan tawaran membuka halaman download, bukan crash diam-diam |

### B. Ambil info video

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| B1 | Tempel **BBB** ke kolom kosong | Info langsung diambil tanpa klik; tombol jadi spinner "Mengambil…", thumbnail berkedip |
| B2 | Tunggu | Thumbnail + durasi 10:35, judul "Big Buck Bunny…", channel "Blender"; 4 pilihan kualitas dengan perkiraan ukuran; 1080p terpilih |
| B3 | Ketik link lalu tekan **Enter** | Sama dengan klik **Ambil Info** |
| B4 | Variasi link BBB: `youtube.com/watch?v=…&t=42s`, `m.youtube.com/…`, `youtu.be/…?si=…`, tanpa `https://` | Semuanya diterima |
| B5 | Link **SHORT** | Info tampil; video vertikal 1080×1920 tetap dianggap 1080p |
| B6 | Link **ZOO** | 1080p redup "Tidak tersedia (maks 240p)", 720p bercatatan "Maks 240p, akan pakai 240p" |
| B7 | **Gagal:** kolom kosong → Ambil Info | "Link masih kosong…" |
| B8 | **Gagal:** `https://vimeo.com/123` atau teks acak | Seketika "Link tidak valid…" (yt-dlp tidak dijalankan) |
| B9 | **Gagal:** link playlist `https://www.youtube.com/playlist?list=PL…` | "Link ini adalah playlist. Tempel link satu video saja." |
| B10 | **Gagal:** link **HILANG** | "Video tidak tersedia — mungkin sudah dihapus atau linknya salah." |
| B11 | **Gagal:** video private / age-restricted / khusus member (kalau punya contohnya) | Pesan khusus: private / dibatasi usia / khusus member |
| B12 | **Gagal:** matikan internet → Ambil Info BBB | "Tidak bisa terhubung ke YouTube. Periksa koneksi internet…" |
| B13 | Klik Ambil Info untuk BBB lalu segera ganti ke ZOO | Yang tampil hanya info ZOO (request lama dibatalkan) |

### B2. Kualitas 1440p / 4K

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| K1 | Ambil info video 4K (mis. Big Buck Bunny `aqz-KE-bpKQ`) | Muncul juga **1440p (2K)** dan **2160p (4K)** dengan catatan "VP9 · file besar…"; default tetap 1080p |
| K2 | Video yang maksimal 1080p | Opsi 1440p/4K tidak muncul |
| K3 | Download 1440p | File `1440p.mp4` (VP9) di cache; preview jalan, seek lancar |
| K4 | Potong mode Cepat & Akurat dari 1440p | Cepat: hasil VP9 resolusi asli; Akurat: H.264 (lebih lama) |

### C. Download

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| C1 | BBB, pilih **720p**, **Download** | Progress: "Mengunduh video" → "Mengunduh audio" → "Menggabungkan…" dengan %, MB/s, sisa waktu |
| C2 | Tunggu selesai | Kotak hijau "File siap" + path `…\cache\aqz-KE-bpKQ\720p.mp4`; video muncul di player; ukuran cache di footer bertambah |
| C3 | Klik **Download** lagi (kualitas sama) | Langsung "Sudah ada di cache", tanpa download ulang |
| C4 | Klik **Download** 5× cepat berturut-turut (kualitas belum di-cache) | Hanya satu download yang berjalan |
| C5 | Pilih **1080p** → Download → setelah beberapa detik klik **Batal** | "Download dibatalkan"; di folder cache tidak ada sisa `.tmp-1080p` |
| C6 | Setelah C5, langsung Download lagi | Langsung jalan (tidak ditolak "masih ada download") |
| C7 | **Audio saja (M4A)** → Download | Player menampilkan thumbnail sebagai poster, audio bisa diputar |
| C8 | Selama download berjalan: cek tombol **Potong**, **Update yt-dlp**, **Cache** | Semua terkunci |
| C9 | **Gagal:** putus internet di tengah download | Pesan "Tidak bisa terhubung…" (atau sejenis); tidak ada file setengah jadi di cache |
| C10 | **Gagal:** (opsional) disk hampir penuh | "Ruang disk penuh…" |

### D. Player

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| D1 | Tombol ▶ / **Spasi** | Play/pause; ikon berganti |
| D2 | **→ / ←** | Maju/mundur 1 detik; waktu `00:00:00.000` ikut berubah |
| D3 | **Shift+→ / Shift+←** | Maju/mundur 0,1 detik |
| D4 | Tombol −1s / +1s, kecepatan 0.25×–2×, mute | Berfungsi |
| D5 | Klik/seret di timeline | Playhead & video loncat ke posisi itu (seek lancar, termasuk ke akhir video) |
| D6 | Klik di kolom nama segmen lalu tekan Spasi/panah | Mengetik biasa, **tidak** memicu play/seek |
| D7 | Klik sebuah radio kualitas lalu tekan → | Seek video, bukan pindah pilihan kualitas |

### E. Timeline & segmen

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| E1 | Di 0:10 tekan **I**, di 0:20 tekan **O** | Segmen "Klip 1" 00:00:10.000–00:00:20.000 muncul di timeline & daftar |
| E2 | **Esc**, pindah ke 1:00, klik **+ Segmen** | "Klip 2" 1:00–1:10 terpilih |
| E3 | Seret tepi kiri/kanan segmen | Start/end berubah; saat video di-pause, frame ikut menampilkan tepi yang diseret |
| E4 | Seret badan segmen | Segmen bergeser utuh |
| E5 | Seret tepi melewati awal/akhir video | Tertahan di 0 / durasi video |
| E6 | Ketik start `1:05.5` lalu Enter | Jadi `00:01:05.500`; durasi ikut berubah |
| E7 | Ganti nama jadi `Intro: "Bagian 1"?` | Tersimpan apa adanya di daftar |
| E8 | Tombol ▶ di baris segmen | Video diputar dari start dan berhenti tepat di end; tombol jadi ■ selama main |
| E9 | Klik baris segmen | Segmen terpilih & playhead loncat ke start |
| E10 | Hapus segmen | Hilang dari timeline & daftar |
| E11 | Buat dua segmen yang tumpang tindih | Keduanya ⚠ "Tumpang tindih dengan …", bar bergaris di baris berbeda, banner kuning — **tetap boleh** |
| E12 | **Gagal:** ketik end > durasi video | "✕ End melebihi durasi video…", nilai lama kembali |
| E13 | **Gagal:** ketik start ≥ end | "✕ Start harus lebih kecil dari End." |
| E14 | **Gagal:** ketik `abc` / `1:75` | "✕ Format waktu tidak valid…" |
| E15 | **Gagal:** kosongkan nama | "Nama segmen tidak boleh kosong." |
| E16 | Esc saat mengedit kolom | Nilai kembali seperti semula |
| E17 | Pindah dari 720p ke 1080p (video sama) | Segmen tetap ada |

### E2. Tata letak (tanpa scroll halaman)

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| T1 | Jendela ukuran default (1200×800), video terbuka, 4 segmen | Player, timeline, dan minimal 3 baris segmen terlihat tanpa scroll halaman |
| T2 | Buat 10+ segmen | Hanya daftar segmen yang di-scroll; player & timeline tetap di tempat; judul kolom (Nama/Start/End) tetap terlihat |
| T3 | Perkecil jendela ke ukuran minimum (960×640) | Semua tetap terlihat; hint pintasan disembunyikan; sidebar kanan bisa di-scroll sendiri |
| T4 | Maksimalkan jendela | Player ikut membesar |
| T5 | Ambil info video | Kartu **Sumber YouTube** di kanan atas dengan pilihan kualitas 2×2 dan tombol Download |
| T6 | Setelah download selesai | Kartu sumber terlipat jadi satu baris; **Ubah kualitas ▾** membukanya lagi |
| T7 | Klik **Log aktivitas** di kartu Progress | Log terbuka/tertutup |

### E4. Impor timestamp

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| I1 | Buka video → **Impor…** → tempel `0:00 Intro` / `02:39 Gol` / `12:05-12:30 Kartu merah` | Preview "3 segmen akan ditambahkan." |
| I2 | **Tambahkan segmen** (mode "sampai timestamp berikutnya") | Intro 0:00–2:39, Gol 2:39–12:05 (atau sampai akhir), Kartu merah persis 12:05–12:30 |
| I3 | Mode **momen**, 10 dtk sebelum – 5 dtk sesudah | `02:39 Gol` jadi 2:29–2:44 |
| I4 | Teks campur kalimat biasa, nomor, bullet, `[00:45]` | Hanya baris bertimestamp yang dipakai; nama bersih |
| I5 | Timestamp yang lewat durasi | Ditampilkan "Baris N dilewati: …" |
| I6 | Video YouTube yang punya chapter | Tombol **Isi dari chapter YouTube (N)** mengisi teks dengan rentang chapter |

### E3. Segmen tersimpan

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| P1 | Buka video, buat 3 segmen, rename satu, tutup app | — |
| P2 | Buka app lagi, buka video/file yang sama | Toast "3 segmen dari sesi sebelumnya dipulihkan."; nama & waktu sama persis |
| P3 | Tambah segmen baru | Nama lanjut dari nomor terbesar (mis. "Klip 4") |
| P4 | Hapus semua segmen, tutup & buka lagi | Tidak ada segmen yang dipulihkan |
| P5 | **Bersihkan cache** lalu download video yang sama lagi | Segmen tetap dipulihkan |

### F. Output & potong

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| F1 | Kartu Output saat pertama kali | Folder default `…\Videos\YT Clipper` |
| F2 | **Pilih…** → pilih `D:\uji-klip` | Path tampil; tutup & buka app → path masih sama |
| F3 | **Pilih…** lalu batal di dialog | Tidak ada perubahan |
| F4 | Tanpa media / tanpa segmen | Tombol potong mati dengan petunjuk "Download video dulu" / "Buat minimal satu segmen" |
| F5 | 2 segmen BBB, mode **Akurat** → **Potong 2 Segmen** | Progress "Memotong 1/2: …" dengan % segmen & kecepatan; selesai "2 klip tersimpan" |
| F6 | Buka hasil F5 | Nama `Big Buck Bunny … - <nama segmen>.mp4`; durasi pas dengan segmen; bisa diputar di player lain |
| F7 | Potong lagi tanpa perubahan | File baru bernama `… (1).mp4`, file lama tidak tertimpa |
| F8 | Mode **Cepat** | Jauh lebih cepat; awal klip boleh sedikit lebih awal (keyframe) — sesuai hint di UI |
| F9 | Nama segmen `Intro: "Bagian 1"?` | Nama file `… - Intro Bagian 1.mp4` (karakter terlarang dibuang) |
| F10 | Download **Audio saja (MP3)** → potong | Opsi "Format audio" muncul dengan MP3 terpilih; hasil `.mp3` |
| F11 | Audio **M4A**, mode Cepat & Akurat | Hasil `.m4a`, keduanya bisa diputar |
| F12 | Klik salah satu hasil | Explorer terbuka dengan file itu terpilih (file **tidak** dijalankan) |
| F13 | **Buka folder** | Explorer membuka folder output |
| F14 | Segmen panjang (±2 menit), Akurat → **Batal** di tengah | "Dibatalkan — N klip sudah tersimpan"; tidak ada file setengah jadi; klip yang sudah selesai tetap ada |
| F15 | Ubah mode/format, tutup & buka app | Pilihan terakhir diingat |
| F16 | **Gagal:** pilih folder read-only (mis. `C:\Windows`) | "Folder output tidak bisa ditulis… Pilih folder lain." |
| F17 | **Gagal:** folder output dengan path sangat panjang | Nama file dipendekkan otomatis, atau pesan "Path folder output terlalu panjang…" |
| F18 | **Gagal:** hapus/rename folder output saat app terbuka lalu potong | Folder dibuat ulang otomatis, atau pesan jelas kalau tidak bisa |

### F00. Template nama file

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| N1 | Kartu Output → **Nama file** default | `{judul} - {segmen}`, contoh nama tampil di bawahnya |
| N2 | Klik chip `no`, ketik `. ` di depan → `{no}. {judul} - {segmen}` | Contoh berubah langsung: `02. … - Gol Menalo.mp4` |
| N3 | Potong 2 segmen | File `01. <judul> - Klip 1.mp4`, `02. …` |
| N4 | Ketik `{judul}` saja lalu klik di luar | Pesan merah "harus memuat {segmen} atau {no}"; template dikembalikan |
| N5 | Ketik kode salah `{nama}` | Pesan "Kode tidak dikenal" |
| N6 | Tutup & buka app | Template terakhir diingat |
| N7 | Jendela 1200×800 dengan semua opsi Output terbuka | Tombol **Potong** tetap terlihat di bawah sidebar |

### F0. Gabung jadi 1 file

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| G1 | Buat 3 segmen (urutan acak), Hasil → **Gabung jadi 1** | Tombol jadi "Potong & Gabung 3 Segmen" |
| G2 | Potong (mode Akurat) | Progress per segmen lalu "Menggabungkan 3 klip…"; hasil satu file `<judul> - Gabungan.mp4`, isinya urut waktu, durasi = total segmen |
| G3 | Ulangi dengan mode Cepat, Vertikal 9:16, dan sumber audio | Masing-masing menghasilkan satu file yang bisa diputar mulus |
| G4 | Batal di tengah proses | "Dibatalkan — file gabungan tidak dibuat"; tidak ada folder `.ytclipper-gabung-…` tersisa di folder output |

### F1. Format vertikal 9:16

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| V1 | Buka video, Format video → **Vertikal 9:16**, **Crop** | Bingkai putih 9:16 muncul di player, luar bingkai gelap; Mode potong dikunci (selalu encode ulang) |
| V2 | Seret bingkai ke kiri/kanan, tutup & buka app | Posisi bingkai diingat |
| V3 | Potong 1 segmen | Hasil `<judul> - <segmen> 9x16.mp4`, 1080×1920, isinya bagian yang ada di bingkai |
| V4 | Pilih **Utuh + latar blur** → potong | Video utuh di tengah, atas-bawah blur; label "9:16 · video utuh + latar blur" di player |
| V5 | Buka video yang sudah vertikal (dari HP) → Crop | Bingkai menutupi seluruh video (tidak bisa digeser); hasil 1080×1920 |
| V6 | Sumber audio saja | Pilihan Format video tidak muncul |

### F2. Buka file lokal (tanpa download)

Siapkan beberapa file di komputer: MP4 dari HP, MKV, MP3, dan satu file yang codec-nya tidak didukung
preview (mis. `.avi` lama, `.wmv`, atau video HEVC/H.265).

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| L1 | Klik **Buka File…** lalu batal di dialog | Tidak ada perubahan |
| L2 | Buka file MP4 | Player memutar video; label "File lokal (MP4) · <nama file>"; progress "File lokal dibuka" + ukuran & codec |
| L3 | Buat 2 segmen → **Potong**, mode Akurat | Hasil `<nama file> - Klip 1.mp4` dst. di folder output; file asli tidak berubah |
| L4 | Buka file MKV, mode **Cepat** | Hint menyebut "Hasil disimpan sebagai .mkv"; hasil `.mkv` bisa diputar |
| L5 | Buka file MP3 → potong sebagai M4A dan MP3 | Opsi "Format audio" muncul; hasil `.m4a` dan `.mp3` bisa diputar |
| L6 | Buka file AVI/WMV/HEVC | Toast "Preview tidak tersedia…"; player menampilkan penjelasan; tombol Play mati; timeline tetap bisa diklik (playhead pindah), **+ Segmen**, I/O, dan ketik waktu manual tetap jalan |
| L7 | Potong file L6 mode Akurat | Hasil `.mp4` (H.264/AAC), durasi pas |
| L8 | Buka file teks yang di-rename jadi `.mp4` | Pesan "File ini tidak dikenali sebagai video/audio, atau filenya rusak." |
| L9 | Saat download/potong berjalan | Tombol **Buka File…** mati |
| L10 | Buka file lokal → **Bersihkan cache** | File lokal tetap terbuka dan bisa diputar |
| L11 | Buka file A, buat segmen, buka file B, lalu buka A lagi | Segmen file A masih ada |
| L12 | **Seret** file video dari Explorer ke jendela | Overlay "Lepaskan untuk membuka file…"; setelah dilepas file terbuka sama seperti lewat **Buka File…** |
| L13 | Seret 2 file sekaligus | File pertama dibuka + toast "Hanya file pertama yang dibuka." |
| L14 | Seret file saat download/potong berjalan | Pesan "… Tunggu selesai dulu"; file tidak dibuka |
| L15 | Seret lalu batalkan (keluar jendela / Esc) | Overlay hilang |

### G. Bantuan, cache, log

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| G1 | **Bantuan → Buka log** | Notepad terbuka berisi log; Notepad tetap terbuka setelah app ditutup |
| G2 | **Bantuan → Buka folder data aplikasi** | Explorer membuka `%LOCALAPPDATA%\YTClipper` |
| G3 | **Bantuan → Tentang** | Versi app, yt-dlp, ffmpeg, ffprobe, deno, Python, pywebview, OS, lokasi data & log; Esc/Tutup menutup dialog |
| G4 | Klik **Cache: …** di footer → **Batal** | Tidak ada yang terhapus |
| G5 | Klik **Cache: …** → **Hapus** | Toast "Cache dibersihkan, X dibebaskan"; footer "Cache: 0 B"; player kosong; folder output **tidak** tersentuh |
| G6 | Setelah G5, download video yang sama lagi | Download ulang berjalan; segmen sebelumnya muncul lagi (selama app belum ditutup) |
| G7 | **Gagal:** saat download/potong berjalan, coba bersihkan cache | Tombol terkunci / pesan "Tunggu … selesai dulu" |
| G8 | Saat dialog terbuka, tekan Spasi/I/O | Tidak memicu player/segmen |

### H. Menutup aplikasi & proses latar

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| H1 | Mulai download BBB 1080p → tutup jendela | App tertutup; di Task Manager tidak tersisa `yt-dlp.exe`, `ffmpeg.exe`, `deno.exe`; tidak ada sisa `.tmp-*` |
| H2 | Mulai potong mode Akurat → tutup jendela | Tidak tersisa `ffmpeg.exe`; file setengah jadi terhapus |
| H3 | Mulai download → matikan `YTClipper.exe` paksa dari Task Manager (*End task*) | Proses anak (`yt-dlp.exe`, `ffmpeg.exe`, `msedgewebview2.exe`) ikut hilang |
| H4 | Buka lagi setelah H3 | App normal; download yang terputus bisa diulang |

### I. Installer Windows

Build dulu: `powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1` (lihat `BUILD.md`).

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| I1 | Jalankan `YTClipper-Setup-<versi>.exe` | UAC muncul; wizard dengan icon YT Clipper |
| I2 | Centang "Create a desktop shortcut" → Install → Launch | Terpasang di `C:\Program Files\YT Clipper`; shortcut Start Menu & Desktop; app terbuka (bukan sebagai admin) |
| I3 | Buka app dari Start Menu, lakukan B1–F5 singkat | Semua berfungsi sama seperti versi source |
| I4 | Properties `YTClipper.exe` → Details | Nama produk & versi terisi |
| I5 | **Gagal:** app masih terbuka → jalankan installer/uninstaller | Peringatan bahwa YT Clipper sedang berjalan |
| I6 | Naikkan `__version__`, build ulang, install di atas versi lama | Upgrade mulus; versi baru di Settings → Apps; settings & cache tetap |
| I7 | Uninstall dari Settings → Apps → jawab **Tidak** | Program, shortcut, entry hilang; `%LOCALAPPDATA%\YTClipper` tetap ada |
| I8 | Install lagi → uninstall → jawab **Ya** | `%LOCALAPPDATA%\YTClipper` ikut terhapus; klip di folder output tetap ada |
| I9 | Install diam-diam: `Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` | Terpasang tanpa wizard |
| I10 | (Opsional) PC tanpa WebView2 | Installer mengunduh & memasang WebView2 otomatis |

### J. macOS (kalau ada Mac)

| # | Langkah | Hasil yang diharapkan |
|---|---|---|
| J1 | `./scripts/build_macos.sh` | Menghasilkan `dist/YT Clipper.app` dan `.dmg` |
| J2 | Buka DMG, seret ke Applications, buka (klik kanan → Open bila belum ditandatangani) | App terbuka |
| J3 | Jalankan bagian B–H singkat | Sama seperti Windows (Explorer → Finder) |

---

## Melaporkan bug

Sertakan:
1. Nomor checklist (mis. **F14**) dan langkah persisnya
2. Versi dari **Bantuan → Tentang**
3. Bagian relevan dari log (**Bantuan → Buka log**, cari baris `ERROR`)
4. Link video yang dipakai
