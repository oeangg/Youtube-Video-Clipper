"""Buat icon aplikasi (assets/icon.ico + assets/icon.png) tanpa dependensi tambahan.

Desain: kotak membulat merah, tombol play putih diapit dua "kurung potong".
Jalankan ulang hanya kalau desain diubah; hasilnya di-commit.
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SS = 4  # supersampling untuk anti-aliasing

TOP = (255, 92, 108)
BOTTOM = (214, 40, 62)
WHITE = (255, 255, 255)


def _inside_rounded(x: float, y: float, r: float) -> bool:
    """Titik (0..1) di dalam kotak membulat dengan radius r."""
    cx = min(max(x, r), 1 - r)
    cy = min(max(y, r), 1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _inside_triangle(x: float, y: float) -> bool:
    # Segitiga play, sedikit digeser ke kanan supaya terlihat seimbang.
    ax, ay, bx, by, cx, cy = 0.40, 0.30, 0.40, 0.70, 0.71, 0.50

    def sign(px, py, qx, qy, rx, ry):
        return (px - rx) * (qy - ry) - (qx - rx) * (py - ry)

    d1, d2, d3 = sign(x, y, ax, ay, bx, by), sign(x, y, bx, by, cx, cy), sign(x, y, cx, cy, ax, ay)
    neg = d1 < 0 or d2 < 0 or d3 < 0
    pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (neg and pos)


def _inside_brackets(x: float, y: float) -> bool:
    t = 0.045  # tebal garis
    top, bot = 0.27, 0.73
    arm = 0.08
    for side in ("l", "r"):
        x0 = 0.20 if side == "l" else 0.80 - t
        if x0 <= x <= x0 + t and top <= y <= bot:
            return True
        ax0, ax1 = (0.20, 0.20 + arm) if side == "l" else (0.80 - arm, 0.80)
        if ax0 <= x <= ax1 and (top <= y <= top + t or bot - t <= y <= bot):
            return True
    return False


def render(size: int) -> bytes:
    """Return data RGBA (baris dari atas ke bawah)."""
    n = size * SS
    radius = 0.22
    rows = bytearray()
    for py in range(size):
        for px in range(size):
            r = g = b = a = 0.0
            for sy in range(SS):
                for sx in range(SS):
                    x = (px * SS + sx + 0.5) / n
                    y = (py * SS + sy + 0.5) / n
                    if not _inside_rounded(x, y, radius):
                        continue
                    if _inside_triangle(x, y) or _inside_brackets(x, y):
                        cr, cg, cb = WHITE
                    else:
                        cr = TOP[0] + (BOTTOM[0] - TOP[0]) * y
                        cg = TOP[1] + (BOTTOM[1] - TOP[1]) * y
                        cb = TOP[2] + (BOTTOM[2] - TOP[2]) * y
                    r += cr
                    g += cg
                    b += cb
                    a += 1
            if a:
                rows += bytes((round(r / a), round(g / a), round(b / a), round(255 * a / (SS * SS))))
            else:
                rows += b"\x00\x00\x00\x00"
    return bytes(rows)


def png_bytes(size: int, rgba: bytes) -> bytes:
    raw = b"".join(b"\x00" + rgba[y * size * 4:(y + 1) * size * 4] for y in range(size))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def dib_bytes(size: int, rgba: bytes) -> bytes:
    """Gambar ICO format BMP 32-bit (BGRA, bawah-ke-atas) + AND mask kosong."""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    rows = []
    for y in range(size - 1, -1, -1):
        row = rgba[y * size * 4:(y + 1) * size * 4]
        rows.append(b"".join(bytes((row[i + 2], row[i + 1], row[i], row[i + 3])) for i in range(0, len(row), 4)))
    mask_row = b"\x00" * (((size + 31) // 32) * 4)
    return header + b"".join(rows) + mask_row * size


def ico_bytes(images: list[tuple[int, bytes]]) -> bytes:
    """ICO standar: BMP untuk ukuran < 256, PNG untuk 256.

    (ICO yang semua isinya PNG memang didukung Windows, tapi resource updater Inno Setup
    gagal membacanya: "Out of memory" saat "Updating icons".)
    """
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, rgba in images:
        data = png_bytes(size, rgba) if size >= 256 else dib_bytes(size, rgba)
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset + len(blobs))
        blobs += data
    return header + entries + blobs


def main() -> int:
    if "--mac" in sys.argv:
        # Sumber .icns untuk build macOS (tidak di-commit).
        out = ROOT / "build" / "icon_1024.png"
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(png_bytes(1024, render(1024)))
        print(f"OK -> {out}")
        return 0
    ASSETS.mkdir(exist_ok=True)
    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        images.append((size, render(size)))
        print(f"  {size}px")
    (ASSETS / "icon.ico").write_bytes(ico_bytes(images))
    (ASSETS / "icon.png").write_bytes(png_bytes(512, render(512)))
    print(f"OK -> {ASSETS / 'icon.ico'}, {ASSETS / 'icon.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
