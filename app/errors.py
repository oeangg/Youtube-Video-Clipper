"""Terjemahkan error yt-dlp / ffmpeg jadi pesan bahasa Indonesia yang mudah dipahami.

Log lengkap selalu ditulis ke file log oleh pemanggil; di sini hanya memilih pesan untuk user.
"""

from __future__ import annotations

from app import logs

MSG_NETWORK = "Tidak bisa terhubung ke YouTube. Periksa koneksi internet lalu coba lagi."
MSG_DISK_FULL = "Ruang disk penuh. Kosongkan sebagian ruang (atau bersihkan cache lewat menu Bantuan) lalu coba lagi."
MSG_UPDATE = ("yt-dlp perlu diupdate supaya bisa membaca YouTube lagi. "
              "Klik \"Update yt-dlp\" di bagian bawah jendela, lalu coba lagi.")
MSG_DENO = ("Deno (komponen untuk membaca YouTube) tidak ditemukan atau gagal dijalankan. "
            "Periksa status binary di bagian bawah jendela.")
MSG_FILENAME = ("Nama file atau lokasi folder output tidak valid / terlalu panjang. "
                "Pilih folder output dengan path yang lebih pendek, atau ganti nama segmen.")

_DISK_KEYS = ("no space left", "errno 28", "disk full", "not enough space", "there is not enough space")
_FILENAME_KEYS = ("filename too long", "file name too long", "path too long", "errno 36",
                  "[errno 22] invalid argument", "the filename, directory name, or volume label syntax is incorrect")

# (kata kunci — huruf kecil, pesan untuk user). Urutan penting: yang spesifik dulu.
_YTDLP_RULES: list[tuple[tuple[str, ...], str]] = [
    (("private video", "video is private"),
     "Video ini private, jadi tidak bisa diakses."),
    (("confirm your age", "age-restricted", "age restricted", "inappropriate for some users"),
     "Video ini dibatasi usia (age-restricted) dan butuh login YouTube, jadi belum bisa diambil."),
    (("members-only", "join this channel", "available to this channel's members"),
     "Video ini khusus member channel, jadi tidak bisa diambil."),
    (("not a bot",),
     "YouTube meminta verifikasi (\"bukan bot\"). Coba lagi beberapa saat lagi atau update yt-dlp."),
    (("in your country", "geo restrict", "geo-restrict"),
     "Video ini tidak tersedia di negara Anda."),
    (("premieres in", "live event will begin", "is_upcoming", "this live event"),
     "Video ini belum tayang (premiere/live terjadwal). Coba lagi setelah tayang."),
    (_DISK_KEYS, MSG_DISK_FULL),
    (_FILENAME_KEYS, MSG_FILENAME),
    (("ffmpeg not found", "ffprobe and ffmpeg not found", "ffmpeg is not installed"),
     "ffmpeg tidak ditemukan, jadi video dan audio tidak bisa digabung. Periksa status binary di bawah."),
    (("getaddrinfo failed", "failed to resolve", "name resolution", "errno 11001", "errno 11004",
      "nodename nor servname", "no address associated", "network is unreachable",
      "no route to host", "connection refused", "connection reset", "connection aborted",
      "actively refused", "unable to connect to proxy", "winerror 10060", "winerror 10065",
      "timed out", "urlopen error", "unable to connect", "remotedisconnected",
      "unable to download api page", "unable to download webpage", "ssl:"),
     MSG_NETWORK),
    (("http error 403", "403: forbidden"),
     "YouTube menolak unduhan (HTTP 403). Klik \"Update yt-dlp\" lalu coba lagi."),
    (("http error 429", "too many requests"),
     "YouTube sedang membatasi permintaan dari jaringan Anda. Coba lagi beberapa menit lagi."),
    (("video unavailable", "video is unavailable", "has been removed", "no longer available",
      "account associated with this video has been terminated", "this video is not available",
      "does not exist"),
     "Video tidak tersedia — mungkin sudah dihapus atau linknya salah."),
    (("unsupported url",),
     "Link ini tidak didukung. Pastikan link mengarah ke satu video YouTube."),
    (("javascript runtime", "js runtime", "jsc:deno", "deno"),
     MSG_DENO),
    # Gejala umum ekstraktor YouTube yang sudah usang.
    (("nsig extraction failed", "signature extraction failed", "unable to extract",
      "requested format is not available", "n challenge", "is outdated", "yt-dlp -u",
      "please report this issue", "latest version"),
     MSG_UPDATE),
]

_JS_RUNTIME_KEYS = ("javascript runtime", "js runtime", "jsc:deno", "jsc]")
_FAIL_KEYS = ("fail", "error", "unable", "could not", "not found")

_FFMPEG_RULES: list[tuple[tuple[str, ...], str]] = [
    (_DISK_KEYS, MSG_DISK_FULL),
    (("permission denied", "access is denied", "operation not permitted"),
     "Tidak bisa menulis ke folder output (akses ditolak). Pilih folder lain."),
    (_FILENAME_KEYS + ("invalid argument",), MSG_FILENAME),
    (("already exists",),
     "File dengan nama yang sama sudah ada di folder output. Coba potong lagi."),
    (("no such file or directory",),
     "File sumber atau folder output tidak ditemukan. Coba download ulang atau pilih folder lain."),
    (("unknown encoder", "encoder not found"),
     "Encoder yang dibutuhkan tidak ada di ffmpeg ini. Coba mode \"Cepat\" atau ganti ffmpeg."),
    (("invalid data found", "moov atom not found"),
     "File sumber rusak. Bersihkan cache lalu download ulang video ini."),
]


def _match(rules, text: str) -> str | None:
    low = text.lower()
    for keys, message in rules:
        if any(k in low for k in keys):
            return message
    return None


def friendly_ffmpeg_error(output: str) -> str:
    return (_match(_FFMPEG_RULES, output or "")
            or f"Gagal memotong segmen ini. Detail lengkap ada di file log: {logs.log_file()}")


def friendly_ytdlp_error(output: str, action: str = "mengambil info video") -> str:
    """Pilih pesan dari baris ERROR: (output biasa yt-dlp, mis. '[jsc:deno] Solving…', diabaikan)."""
    lines = (output or "").splitlines()
    errors = "\n".join(line for line in lines if line.startswith("ERROR:")) or (output or "")
    message = _match(_YTDLP_RULES, errors)
    if message:
        return message
    warnings = "\n".join(line for line in lines if line.startswith("WARNING:")).lower()
    if any(k in warnings for k in _JS_RUNTIME_KEYS) and any(k in warnings for k in _FAIL_KEYS):
        return MSG_DENO
    return f"Gagal {action}. Detail lengkap ada di file log: {logs.log_file()}"
