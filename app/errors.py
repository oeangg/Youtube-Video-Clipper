"""Terjemahkan error yt-dlp / ffmpeg jadi pesan bahasa Indonesia yang mudah dipahami."""

from __future__ import annotations

from app import logs

# (kata kunci di stderr — huruf kecil, pesan untuk user). Urutan penting: yang spesifik dulu.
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
    (("getaddrinfo failed", "failed to resolve", "name resolution", "errno 11001", "errno 11004",
      "nodename nor servname", "no address associated", "network is unreachable",
      "no route to host", "connection refused", "connection reset", "connection aborted",
      "actively refused", "unable to connect to proxy", "winerror 10060", "winerror 10065",
      "timed out", "urlopen error", "unable to connect", "remotedisconnected",
      "unable to download api page", "unable to download webpage", "ssl:"),
     "Tidak bisa terhubung ke YouTube. Periksa koneksi internet lalu coba lagi."),
    (("no space left", "errno 28", "disk full", "not enough space"),
     "Ruang disk penuh. Kosongkan sebagian ruang lalu coba lagi."),
    (("ffmpeg not found", "ffprobe and ffmpeg not found", "ffmpeg is not installed"),
     "ffmpeg tidak ditemukan, jadi video dan audio tidak bisa digabung. Periksa status binary di bawah."),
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
]


_FFMPEG_RULES: list[tuple[tuple[str, ...], str]] = [
    (("no space left", "errno 28", "disk full", "not enough space"),
     "Ruang disk penuh. Kosongkan sebagian ruang lalu coba lagi."),
    (("permission denied", "access is denied", "operation not permitted"),
     "Tidak bisa menulis ke folder output (akses ditolak). Pilih folder lain."),
    (("no such file or directory",),
     "File sumber atau folder output tidak ditemukan. Coba download ulang atau pilih folder lain."),
    (("unknown encoder", "encoder not found"),
     "Encoder yang dibutuhkan tidak ada di ffmpeg ini. Coba mode \"Cepat\" atau ganti ffmpeg."),
    (("invalid data found", "moov atom not found"),
     "File sumber rusak. Hapus cache video ini lalu download ulang."),
]


def friendly_ffmpeg_error(output: str) -> str:
    low = (output or "").lower()
    for keys, message in _FFMPEG_RULES:
        if any(k in low for k in keys):
            return message
    return f"Gagal memotong segmen ini. Detail lengkap ada di file log: {logs.log_file()}"


def friendly_ytdlp_error(output: str, action: str = "mengambil info video") -> str:
    low = (output or "").lower()
    for keys, message in _YTDLP_RULES:
        if any(k in low for k in keys):
            return message
    return f"Gagal {action}. Detail lengkap ada di file log: {logs.log_file()}"
