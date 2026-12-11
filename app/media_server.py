"""HTTP server lokal (127.0.0.1, port acak) untuk menyajikan file cache / file lokal ke <video>.

- Hanya file yang sudah di-`register()` yang bisa diakses, lewat URL berisi token acak:
  http://127.0.0.1:<port>/media/<token>/<nama-file>
- Mendukung HTTP Range request (satu range) supaya seek di <video> berjalan, plus HEAD.
"""

from __future__ import annotations

import logging
import mimetypes
import re
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

log = logging.getLogger(__name__)

CHUNK = 256 * 1024
INVALID = "invalid"

_MIME = {
    ".mp4": "video/mp4",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".opus": "audio/ogg",
    ".ogg": "audio/ogg",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}

_RANGE_RE = re.compile(r"^(\d*)-(\d*)$")


def content_type(path: Path) -> str:
    return _MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def parse_range(header: str | None, size: int):
    """Return (start, end) inklusif, None (kirim file penuh), atau INVALID (416)."""
    if not header:
        return None
    header = header.strip()
    if not header.lower().startswith("bytes="):
        return None
    spec = header[6:].strip()
    if "," in spec:  # multi-range tidak didukung -> kirim penuh (diizinkan RFC 7233)
        return None
    m = _RANGE_RE.match(spec)
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return None
    first, last = m.group(1), m.group(2)
    if size <= 0:
        return INVALID
    if first == "":
        suffix = int(last)
        if suffix == 0:
            return INVALID
        return max(0, size - suffix), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        return INVALID
    return start, end


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "YTClipperMedia/1.0"

    def log_message(self, fmt, *args):  # noqa: N802 - API BaseHTTPRequestHandler
        log.debug("media %s - %s", self.address_string(), fmt % args)

    def do_GET(self):  # noqa: N802
        self._serve(head=False)

    def do_HEAD(self):  # noqa: N802
        self._serve(head=True)

    def _plain(self, status: HTTPStatus, extra: dict | None = None) -> None:
        body = f"{status.value} {status.phrase}".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve(self, head: bool) -> None:
        parts = urlsplit(self.path).path.split("/")
        if len(parts) < 3 or parts[1] != "media":
            return self._plain(HTTPStatus.NOT_FOUND)
        path = self.server.media.lookup(parts[2])  # type: ignore[attr-defined]
        if path is None or not path.is_file():
            return self._plain(HTTPStatus.NOT_FOUND)

        size = path.stat().st_size
        rng = parse_range(self.headers.get("Range"), size)
        if rng == INVALID:
            return self._plain(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE,
                               {"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"})
        if rng is None:
            start, end, status = 0, size - 1, HTTPStatus.OK
        else:
            start, end = rng
            status = HTTPStatus.PARTIAL_CONTENT
        length = max(0, end - start + 1)

        self.send_response(status)
        self.send_header("Content-Type", content_type(path))
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head or length == 0:
            return
        try:
            with open(path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            # Wajar: browser memutus koneksi saat user seek.
            self.close_connection = True


class MediaServer:
    def __init__(self) -> None:
        self._files: dict[str, Path] = {}
        self._tokens: dict[Path, str] = {}
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._httpd is not None:
            return
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        httpd.daemon_threads = True
        httpd.media = self  # type: ignore[attr-defined]
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, name="media-server", daemon=True)
        self._thread.start()
        log.info("Media server jalan di %s", self.base_url)

    def stop(self) -> None:
        if self._httpd is None:
            return
        self._httpd.shutdown()
        self._httpd.server_close()
        self._httpd = None

    @property
    def port(self) -> int:
        if self._httpd is None:
            raise RuntimeError("Media server belum jalan")
        return self._httpd.server_address[1]

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def register(self, path: Path) -> str:
        path = Path(path).resolve()
        with self._lock:
            token = self._tokens.get(path)
            if token is None:
                token = secrets.token_urlsafe(16)
                self._tokens[path] = token
                self._files[token] = path
        return f"{self.base_url}/media/{token}/{quote(path.name)}"

    def forget_all(self) -> None:
        """Cabut semua URL yang pernah dibuat (mis. sebelum cache dihapus)."""
        with self._lock:
            self._files.clear()
            self._tokens.clear()

    def forget_under(self, root: Path) -> None:
        """Cabut URL untuk file di dalam folder `root` saja (file lokal user tetap bisa diputar)."""
        root = Path(root).resolve()
        with self._lock:
            for path in [p for p in self._tokens if p.is_relative_to(root)]:
                self._files.pop(self._tokens.pop(path), None)

    def lookup(self, token: str) -> Path | None:
        with self._lock:
            return self._files.get(token)
