import urllib.error
import urllib.request

import pytest

from app import downloader
from app.api import Api
from app.media_server import INVALID, MediaServer, parse_range

DATA = bytes(range(256)) * 40  # 10240 byte


@pytest.fixture
def server(tmp_path):
    f = tmp_path / "klip uji.mp4"
    f.write_bytes(DATA)
    srv = MediaServer()
    srv.start()
    yield srv, srv.register(f)
    srv.stop()


def fetch(url, method="GET", headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


@pytest.mark.parametrize("header, expected", [
    (None, None),
    ("", None),
    ("bytes=0-", (0, 999)),
    ("bytes=0-99", (0, 99)),
    ("bytes=500-", (500, 999)),
    ("bytes=990-2000", (990, 999)),
    ("bytes=-100", (900, 999)),
    ("bytes=-5000", (0, 999)),
    ("bytes=1000-", INVALID),
    ("bytes=50-10", INVALID),
    ("bytes=-0", INVALID),
    ("bytes=0-10,20-30", None),
    ("items=0-10", None),
    ("bytes=abc", None),
])
def test_parse_range(header, expected):
    assert parse_range(header, 1000) == expected


def test_url_shape_and_localhost(server):
    srv, url = server
    assert url.startswith(f"http://127.0.0.1:{srv.port}/media/")
    assert url.endswith("/klip%20uji.mp4")


def test_full_get(server):
    _, url = server
    status, headers, body = fetch(url)
    assert status == 200
    assert body == DATA
    assert headers["Content-Type"] == "video/mp4"
    assert headers["Accept-Ranges"] == "bytes"
    assert headers["Content-Length"] == str(len(DATA))


def test_range_get(server):
    _, url = server
    status, headers, body = fetch(url, headers={"Range": "bytes=100-199"})
    assert status == 206
    assert body == DATA[100:200]
    assert headers["Content-Range"] == f"bytes 100-199/{len(DATA)}"
    assert headers["Content-Length"] == "100"


def test_open_and_suffix_range(server):
    _, url = server
    assert fetch(url, headers={"Range": "bytes=10000-"})[2] == DATA[10000:]
    assert fetch(url, headers={"Range": "bytes=-16"})[2] == DATA[-16:]


def test_range_not_satisfiable(server):
    _, url = server
    status, headers, _ = fetch(url, headers={"Range": f"bytes={len(DATA)}-"})
    assert status == 416
    assert headers["Content-Range"] == f"bytes */{len(DATA)}"


def test_head(server):
    _, url = server
    status, headers, body = fetch(url, method="HEAD")
    assert status == 200 and body == b""
    assert headers["Content-Length"] == str(len(DATA))


def test_unknown_token_and_paths_are_404(server):
    srv, url = server
    base = srv.base_url
    assert fetch(f"{base}/media/tokenpalsu/klip.mp4")[0] == 404
    assert fetch(f"{base}/")[0] == 404
    assert fetch(f"{base}/media/../../etc/passwd")[0] == 404


def test_register_same_file_same_url(server, tmp_path):
    srv, url = server
    assert srv.register(tmp_path / "klip uji.mp4") == url


def test_api_get_media_url_only_inside_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path / "data"))
    api = Api()
    try:
        inside = downloader.video_cache_dir("aqz-KE-bpKQ")
        inside.mkdir(parents=True)
        f = inside / "720p.mp4"
        f.write_bytes(DATA)
        res = api.get_media_url(str(f))
        assert res["ok"]
        assert fetch(res["url"], headers={"Range": "bytes=0-9"})[2] == DATA[:10]

        outside = tmp_path / "rahasia.txt"
        outside.write_text("jangan disajikan")
        assert api.get_media_url(str(outside))["ok"] is False
        assert api.get_media_url(str(inside / ".." / ".." / ".." / "rahasia.txt"))["ok"] is False
        assert api.get_media_url(str(inside / "tidak-ada.mp4"))["ok"] is False
    finally:
        api._shutdown()
