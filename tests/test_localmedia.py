"""Fitur 'Buka File…': potong video/audio lokal tanpa download."""

import json
import subprocess
import threading
from pathlib import Path

import pytest

from app import binaries, cutter, downloader, localmedia
from app.api import Api

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = ROOT / "bin" / binaries.exe_name("ffmpeg")
FFPROBE = ROOT / "bin" / binaries.exe_name("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG.is_file() and FFPROBE.is_file()),
                                  reason="ffmpeg/ffprobe belum ada di bin/")


# ------------------------------------------------------------ parse_probe

def test_parse_probe_video():
    info = localmedia.parse_probe({
        "format": {"duration": "12.3456"},
        "streams": [{"codec_type": "video", "codec_name": "hevc", "width": 1920, "height": 1080},
                    {"codec_type": "audio", "codec_name": "opus"}],
    })
    assert info == {"kind": "video", "duration": 12.346, "vcodec": "hevc", "acodec": "opus",
                    "width": 1920, "height": 1080}


def test_parse_probe_audio_with_cover_art_is_audio():
    info = localmedia.parse_probe({
        "format": {"duration": "200.0"},
        "streams": [{"codec_type": "audio", "codec_name": "mp3"},
                    {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}}],
    })
    assert info["kind"] == "audio" and info["acodec"] == "mp3" and info["vcodec"] is None


def test_parse_probe_duration_fallback_to_stream():
    info = localmedia.parse_probe({"format": {}, "streams": [
        {"codec_type": "audio", "codec_name": "aac", "duration": "5.5"}]})
    assert info["duration"] == 5.5


@pytest.mark.parametrize("data, msg", [
    ({"format": {"duration": "3"}, "streams": [{"codec_type": "subtitle"}]}, "tidak berisi"),
    ({"format": {"duration": "N/A"}, "streams": [{"codec_type": "audio"}]}, "Durasi"),
    ({}, "tidak berisi"),
])
def test_parse_probe_rejects(data, msg):
    with pytest.raises(localmedia.LocalMediaError, match=msg):
        localmedia.parse_probe(data)


def test_dialog_filters_format():
    from webview.util import parse_file_type
    filters = localmedia.dialog_filters()
    for f in filters:
        parse_file_type(f)  # validator asli pywebview; raise ValueError kalau formatnya ditolak
    assert filters[0].startswith("Video dan audio (*.mp4;") and filters[0].endswith(")")
    assert "*.mkv" in filters[1] and "*.mp3" in filters[2] and filters[-1] == "Semua file (*.*)"


def test_local_id_stable_and_case_insensitive(tmp_path):
    a = localmedia.local_id(tmp_path / "Video.MP4")
    assert a == localmedia.local_id(tmp_path / "video.mp4") and a.startswith("local-")


# ------------------------------------------------------------ cutter: sumber bukan mp4

@pytest.mark.parametrize("kind, mode, suffix, expected", [
    ("video", "fast", ".mp4", "mp4"),
    ("video", "fast", ".MKV", "mkv"),
    ("video", "fast", ".webm", "webm"),
    ("video", "fast", ".mov", "mov"),
    ("video", "fast", ".avi", "mkv"),
    ("video", "accurate", ".avi", "mp4"),
    ("audio", "fast", ".flac", "m4a"),
])
def test_output_ext(kind, mode, suffix, expected):
    assert cutter.output_ext(kind, "m4a", mode, suffix) == expected


def test_build_command_non_mp4(tmp_path):
    src = tmp_path / "s.mkv"
    mkv = cutter.build_command("ffmpeg", src, tmp_path / "o.mkv", 0, 1, "video", "fast")
    assert "-movflags" not in mkv and mkv[mkv.index("-c") + 1] == "copy"
    # audio bukan AAC: m4a harus di-encode walau mode cepat
    enc = cutter.build_command("ffmpeg", src, tmp_path / "o.m4a", 0, 1, "audio", "fast", "m4a", audio_copy=False)
    assert enc[enc.index("-c:a") + 1] == "aac" and "-movflags" in enc


# ------------------------------------------------------------ API

class FakeWindow:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def create_file_dialog(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.result


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path / "data"))
    a = Api()
    yield a
    a._shutdown()


FAKE_INFO = {"kind": "video", "duration": 10.0, "vcodec": "h264", "acodec": "mp3", "width": 2, "height": 2}


@pytest.fixture
def local_file(tmp_path, monkeypatch):
    f = tmp_path / "Rekaman Saya.mkv"
    f.write_bytes(b"x")
    monkeypatch.setattr(localmedia, "probe", lambda p: {**FAKE_INFO, "path": str(p), "ext": "mkv"})
    return f


def test_open_local_file_cancelled(api):
    api._window = FakeWindow(None)
    assert api.open_local_file() == {"ok": True, "cancelled": True}


def test_open_local_file_registers_and_allows_cut(api, local_file, monkeypatch):
    api._window = FakeWindow((str(local_file),))
    res = api.open_local_file()
    assert res["ok"] and not res["cancelled"] and res["file"]["kind"] == "video"
    kwargs = api._window.calls[0][1]
    assert kwargs["allow_multiple"] is False and kwargs["file_types"] == localmedia.dialog_filters()

    created = []

    class FakeJob:
        def __init__(self, *args, **kwargs):
            created.append((args, kwargs))
            self.id, self.running = "job1", False

        def run(self):
            pass

    monkeypatch.setattr(cutter, "CutJob", FakeJob)
    res = api.start_cut({"source": str(local_file), "title": "Rekaman Saya",
                         "segments": [{"name": "A", "start": 0, "end": 1}], "mode": "fast"})
    assert res["ok"], res
    args, kwargs = created[0]
    assert args[0] == local_file.resolve() and kwargs["kind"] == "video" and kwargs["acodec"] == "mp3"


def test_unregistered_local_file_rejected(api, tmp_path):
    f = tmp_path / "tidak-dipilih.mp4"
    f.write_bytes(b"x")
    assert api.start_cut({"source": str(f), "segments": [{"start": 0, "end": 1}], "mode": "fast"})["ok"] is False
    assert api.get_media_url(str(f))["ok"] is False


def test_open_local_file_probe_error(api, tmp_path, monkeypatch):
    def bad(p):
        raise localmedia.LocalMediaError("File ini tidak dikenali")
    monkeypatch.setattr(localmedia, "probe", bad)
    api._window = FakeWindow([str(tmp_path / "x.txt")])
    res = api.open_local_file()
    assert res == {"ok": False, "message": "File ini tidak dikenali"}
    assert api._local_files == {}


def test_clear_cache_keeps_local_preview(api, local_file):
    api._window = FakeWindow([str(local_file)])
    api.open_local_file()
    cached = downloader.video_cache_dir("aqz-KE-bpKQ")
    cached.mkdir(parents=True)
    (cached / "720p.mp4").write_bytes(b"x")
    local_url = api.get_media_url(str(local_file))["url"]
    cache_url = api.get_media_url(str(cached / "720p.mp4"))["url"]

    assert api.clear_cache()["ok"]
    media = api._media
    token = lambda url: url.split("/media/")[1].split("/")[0]  # noqa: E731
    assert media.lookup(token(local_url)) == local_file.resolve()
    assert media.lookup(token(cache_url)) is None


# ------------------------------------------------------------ ffmpeg sungguhan

def ffprobe_summary(path):
    res = subprocess.run([str(FFPROBE), "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,codec_name", "-of", "json", str(path)],
                         capture_output=True, text=True, **binaries.subprocess_flags())
    data = json.loads(res.stdout)
    return float(data["format"]["duration"]), sorted(s["codec_name"] for s in data["streams"])


@pytest.fixture(scope="module")
def local_samples(tmp_path_factory):
    if not FFMPEG.is_file():
        pytest.skip("ffmpeg belum ada di bin/")
    d = tmp_path_factory.mktemp("lokal")
    mkv = d / "Rekaman Layar.mkv"   # h264 + mp3 (bukan AAC) di kontainer mkv
    mp3 = d / "Podcast.mp3"
    flags = binaries.subprocess_flags()
    subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=6", "-c:v", "libx264", "-g", "50",
                    "-pix_fmt", "yuv420p", "-c:a", "libmp3lame", "-shortest", str(mkv)], check=True, **flags)
    subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "sine=frequency=500:duration=8",
                    "-c:a", "libmp3lame", str(mp3)], check=True, **flags)
    return mkv, mp3


@pytest.fixture
def use_bin(monkeypatch):
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: FFMPEG)
    monkeypatch.setattr(binaries, "ffprobe_path", lambda: FFPROBE)


def cut(source, info, segments, out_dir, mode, audio_format="m4a"):
    events = []
    job = cutter.CutJob(source, info["title"], cutter.validate_segments(segments), out_dir, mode, audio_format,
                        emit=lambda **d: events.append(d), kind=info["kind"], acodec=info["acodec"])
    t = threading.Thread(target=job.run)
    t.start()
    t.join(120)
    assert events[-1]["status"] == "done", events[-1]
    return events[-1]["results"]


@needs_ffmpeg
def test_probe_real_files(local_samples, use_bin):
    mkv, mp3 = local_samples
    v = localmedia.probe(mkv)
    assert v["kind"] == "video" and v["vcodec"] == "h264" and v["acodec"] == "mp3"
    assert abs(v["duration"] - 6) < 0.2 and v["title"] == "Rekaman Layar" and v["ext"] == "mkv"
    a = localmedia.probe(mp3)
    assert a["kind"] == "audio" and a["acodec"] == "mp3" and abs(a["duration"] - 8) < 0.2

    junk = mkv.parent / "bukan-video.mp4"
    junk.write_text("halo")
    with pytest.raises(localmedia.LocalMediaError):
        localmedia.probe(junk)


@needs_ffmpeg
def test_cut_local_mkv_fast_and_accurate(local_samples, tmp_path, use_bin):
    mkv, _ = local_samples
    info = localmedia.probe(mkv)
    [fast] = cut(mkv, info, [{"name": "Cepat", "start": 1, "end": 4}], tmp_path, "fast")
    assert fast["ok"] and fast["file"] == "Rekaman Layar - Cepat.mkv"
    d, codecs = ffprobe_summary(fast["path"])
    assert 2.5 < d < 5.5 and codecs == ["h264", "mp3"]  # stream copy, format asli

    [acc] = cut(mkv, info, [{"name": "Akurat", "start": 1.5, "end": 3.5}], tmp_path, "accurate")
    assert acc["ok"] and acc["file"] == "Rekaman Layar - Akurat.mp4"
    d, codecs = ffprobe_summary(acc["path"])
    assert abs(d - 2) < 0.1 and codecs == ["aac", "h264"]


@needs_ffmpeg
def test_cut_local_mp3_to_m4a_and_mp3(local_samples, tmp_path, use_bin):
    _, mp3 = local_samples
    info = localmedia.probe(mp3)
    for fmt, codec in (("m4a", "aac"), ("mp3", "mp3")):
        [res] = cut(mp3, info, [{"name": "Bagian", "start": 2, "end": 5}], tmp_path, "fast", fmt)
        assert res["ok"] and res["file"] == f"Podcast - Bagian.{fmt}"
        d, codecs = ffprobe_summary(res["path"])
        assert abs(d - 3) < 0.15 and codecs == [codec]


# ------------------------------------------------------------ drag & drop

def drop_event(*paths, names=None):
    files = [{"name": Path(p).name, "pywebviewFullPath": str(p)} for p in paths]
    files += [{"name": n} for n in (names or [])]  # file tanpa path (mis. dari browser lain)
    return {"type": "drop", "dataTransfer": {"files": files}}


@pytest.fixture
def emitted(api, monkeypatch):
    out = []
    monkeypatch.setattr(api._events, "emit", lambda type_, **d: out.append((type_, d)))
    return out


def test_drop_opens_first_file(api, local_file, emitted, tmp_path):
    other = tmp_path / "kedua.mp4"
    other.write_bytes(b"x")
    api._on_drop(drop_event(local_file, other))
    [(kind, data)] = emitted
    assert kind == "localfile" and data["ok"] and data["dropped"]
    assert data["file"]["path"] == str(local_file.resolve()) and data["note"] == "Hanya file pertama yang dibuka."
    assert api.get_media_url(str(local_file))["ok"]  # sekarang boleh dipakai sebagai sumber


def test_drop_without_path(api, emitted):
    api._on_drop(drop_event(names=["dari-browser.mp4"]))
    api._on_drop({})
    assert all(k == "localfile" and not d["ok"] and "Buka File" in d["message"] for k, d in emitted)


def test_drop_while_busy(api, local_file, emitted, monkeypatch):
    monkeypatch.setattr(api, "_busy_message", lambda: "Download sedang berjalan.")
    api._on_drop(drop_event(local_file))
    [(_, data)] = emitted
    assert not data["ok"] and data["message"].startswith("Download sedang berjalan.")
    assert api._local_files == {}


def test_drop_bad_file(api, tmp_path, emitted, monkeypatch):
    def bad(p):
        raise localmedia.LocalMediaError("File ini tidak dikenali sebagai video/audio, atau filenya rusak.")
    monkeypatch.setattr(localmedia, "probe", bad)
    api._on_drop(drop_event(tmp_path / "catatan.txt"))
    [(_, data)] = emitted
    assert not data["ok"] and "tidak dikenali" in data["message"]
