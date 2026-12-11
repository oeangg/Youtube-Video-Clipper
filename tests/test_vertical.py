"""Format vertikal 9:16 (Shorts/Reels/TikTok)."""

import json
import subprocess
import threading
from pathlib import Path

import pytest

from app import binaries, cutter, downloader, settings
from app.api import Api

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = ROOT / "bin" / binaries.exe_name("ffmpeg")
FFPROBE = ROOT / "bin" / binaries.exe_name("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG.is_file() and FFPROBE.is_file()),
                                  reason="ffmpeg/ffprobe belum ada di bin/")


def test_build_command_vertical_forces_reencode(tmp_path):
    src, out = tmp_path / "s.mp4", tmp_path / "o.mp4"
    cmd = cutter.build_command("ffmpeg", src, out, 0, 2, "video", "fast", vertical={"fit": "crop", "x": 0.25})
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "crop=" in graph and "(iw-ow)*0.2500" in graph and "scale=1080:1920" in graph
    assert cmd[cmd.index("-c:v") + 1] == "libx264" and "copy" not in cmd
    assert cmd[cmd.index("-map") + 1] == "[v]"

    blur = cutter.build_command("ffmpeg", src, out, 0, 2, "video", "accurate", vertical={"fit": "blur"})
    assert "boxblur" in blur[blur.index("-filter_complex") + 1]


def test_vertical_x_clamped():
    assert "*1.0000" in cutter.vertical_filter("crop", 7)
    assert "*0.0000" in cutter.vertical_filter("crop", -1)


def test_output_ext_vertical_is_mp4():
    assert cutter.output_ext("video", "m4a", "fast", ".mkv", {"fit": "crop"}) == "mp4"
    assert cutter.output_ext("audio", "mp3", "fast", ".m4a", {"fit": "crop"}) == "mp3"


def test_output_stem_suffix():
    assert cutter.output_stem("Judul", "Gol", "9x16") == "Judul - Gol 9x16"


def test_settings_vertical(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path))
    s = settings.load()
    assert s["aspect"] == "original" and s["verticalFit"] == "crop" and s["cropX"] == 0.5
    settings.update(aspect="vertical", verticalFit="blur", cropX=0.2)
    assert settings.load()["cropX"] == 0.2
    for bad in ({"aspect": "kotak"}, {"verticalFit": "stretch"}, {"cropX": 1.5}, {"cropX": True}, {"cropX": "0.5"}):
        with pytest.raises(ValueError):
            settings.update(**bad)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path / "data"))
    a = Api()
    yield a
    a._shutdown()


def test_api_vertical_validation_and_passthrough(api, monkeypatch):
    d = downloader.video_cache_dir("aqz-KE-bpKQ")
    d.mkdir(parents=True)
    src = d / "720p.mp4"
    src.write_bytes(b"x")
    base = {"source": str(src), "segments": [{"name": "A", "start": 0, "end": 1}], "mode": "fast"}
    for bad in ({"fit": "stretch"}, {"fit": "crop", "x": 2}, {"x": 0.5}, "crop"):
        res = api.start_cut({**base, "vertical": bad})
        assert res["ok"] is False and "vertikal" in res["message"], bad

    created = []

    class FakeJob:
        def __init__(self, *a, **k):
            created.append(k)
            self.id, self.running = "j", False

        def run(self):
            pass

    monkeypatch.setattr(cutter, "CutJob", FakeJob)
    assert api.start_cut({**base, "vertical": {"fit": "crop", "x": 0.3}})["ok"]
    assert created[-1]["vertical"] == {"fit": "crop", "x": 0.3}
    assert api.start_cut({**base, "vertical": None})["ok"]
    assert created[-1]["vertical"] is None
    assert api.set_settings({"aspect": "vertical", "cropX": 0.7})["settings"]["cropX"] == 0.7


def probe_video(path):
    res = subprocess.run([str(FFPROBE), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,codec_name:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, **binaries.subprocess_flags())
    data = json.loads(res.stdout)
    st = data["streams"][0]
    return st["width"], st["height"], st["codec_name"], float(data["format"]["duration"])


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    if not FFMPEG.is_file():
        pytest.skip("ffmpeg belum ada di bin/")
    d = tmp_path_factory.mktemp("vert")
    wide, tall = d / "lebar.mp4", d / "tegak.mp4"
    for path, size in ((wide, "640x360"), (tall, "360x640")):
        subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=25:duration=4",
                        "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(path)], check=True, **binaries.subprocess_flags())
    return wide, tall


@needs_ffmpeg
@pytest.mark.parametrize("fit", ["crop", "blur"])
@pytest.mark.parametrize("which", [0, 1])
def test_vertical_real_encode(sources, tmp_path, monkeypatch, fit, which):
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: FFMPEG)
    src = sources[which]
    events = []
    job = cutter.CutJob(src, "Uji", cutter.validate_segments([{"name": "Gol", "start": 0.5, "end": 2.5}]),
                        tmp_path, "fast", "m4a", emit=lambda **d: events.append(d),
                        vertical={"fit": fit, "x": 0.8})
    t = threading.Thread(target=job.run)
    t.start()
    t.join(120)
    final = events[-1]
    assert final["status"] == "done", final
    res = final["results"][0]
    assert res["ok"], res
    assert res["file"] == "Uji - Gol 9x16.mp4"
    w, h, codec, dur = probe_video(res["path"])
    assert (w, h, codec) == (1080, 1920, "h264") and abs(dur - 2) < 0.15
