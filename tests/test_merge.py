"""Gabungkan semua segmen jadi satu file."""

import json
import subprocess
import threading
from pathlib import Path

import pytest

from app import binaries, cutter

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = ROOT / "bin" / binaries.exe_name("ffmpeg")
FFPROBE = ROOT / "bin" / binaries.exe_name("ffprobe")
pytestmark = pytest.mark.skipif(not (FFMPEG.is_file() and FFPROBE.is_file()),
                                reason="ffmpeg/ffprobe belum ada di bin/")


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    d = tmp_path_factory.mktemp("gabung")
    video, audio = d / "720p.mp4", d / "audio.m4a"
    flags = binaries.subprocess_flags()
    subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=12",
                    "-f", "lavfi", "-i", "sine=duration=12", "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(video)], check=True, **flags)
    subprocess.run([str(FFMPEG), "-v", "error", "-i", str(video), "-vn", "-c:a", "copy", str(audio)],
                   check=True, **flags)
    return video, audio


@pytest.fixture(autouse=True)
def use_bin(monkeypatch):
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: FFMPEG)


def probe(path):
    res = subprocess.run([str(FFPROBE), "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
                         capture_output=True, text=True, **binaries.subprocess_flags())
    data = json.loads(res.stdout)
    return float(data["format"]["duration"]), data["streams"]


def run(source, segs, out, mode="accurate", **kw):
    events = []
    job = cutter.CutJob(source, "Kompilasi", cutter.validate_segments(segs), out, mode, "m4a",
                        emit=lambda **d: events.append(d), merge=True, **kw)
    t = threading.Thread(target=job.run)
    t.start()
    return job, events, t


SEGS = [{"name": "Gol 2", "start": 7, "end": 9}, {"name": "Gol 1", "start": 1, "end": 3.5}]


def test_merge_accurate(sources, tmp_path):
    job, events, t = run(sources[0], SEGS, tmp_path)
    t.join(120)
    final = events[-1]
    assert final["status"] == "done" and final["merge"] is True, final
    [res] = final["results"]
    assert res["file"] == "Kompilasi - Gabungan.mp4" and res["parts"] == 2
    dur, streams = probe(res["path"])
    assert abs(dur - 4.5) < 0.2 and {s["codec_type"] for s in streams} == {"video", "audio"}
    # urut waktu: Gol 1 dulu
    names = [e["segmentName"] for e in events if e.get("status") == "progress" and e.get("segmentPercent") == 0]
    assert names == ["Gol 1", "Gol 2"]
    assert any(e.get("stage") == "merge" for e in events)
    overall = [e["overall"] for e in events if e.get("overall") is not None]
    assert overall == sorted(overall) and overall[-1] == 100
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Kompilasi - Gabungan.mp4"]  # folder sementara hilang
    assert not any(e.get("status") == "segment_done" for e in events)


def test_merge_fast_and_vertical(sources, tmp_path):
    _, events, t = run(sources[0], SEGS, tmp_path, mode="fast")
    t.join(120)
    dur, _ = probe(events[-1]["results"][0]["path"])
    assert 3.5 < dur < 7  # stream copy: mulai dari keyframe

    _, events, t = run(sources[0], SEGS, tmp_path, vertical={"fit": "blur", "x": 0.5})
    t.join(180)
    res = events[-1]["results"][0]
    assert res["file"] == "Kompilasi - Gabungan 9x16.mp4"
    dur, streams = probe(res["path"])
    v = next(s for s in streams if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920) and abs(dur - 4.5) < 0.2


def test_merge_audio(sources, tmp_path):
    _, events, t = run(sources[1], SEGS, tmp_path)
    t.join(60)
    res = events[-1]["results"][0]
    assert res["file"] == "Kompilasi - Gabungan.m4a"
    dur, _ = probe(res["path"])
    assert abs(dur - 4.5) < 0.2


def test_merge_segment_failure_is_error(sources, tmp_path, monkeypatch):
    real = cutter.build_command

    def broken_second(ffmpeg, src, out, start, *a, **k):
        cmd = real(ffmpeg, src, out, start, *a, **k)
        if start == 7:
            cmd[cmd.index("-i") + 1] = str(tmp_path / "tidak-ada.mp4")
        return cmd

    monkeypatch.setattr(cutter, "build_command", broken_second)
    _, events, t = run(sources[0], SEGS, tmp_path / "out")
    t.join(120)
    final = events[-1]
    assert final["status"] == "error" and "Gol 2" in final["message"]
    assert list((tmp_path / "out").iterdir()) == []


def test_merge_cancel_cleans_up(sources, tmp_path):
    long = [{"name": f"S{i}", "start": i, "end": i + 1} for i in range(10)]
    job, events, t = run(sources[0], long, tmp_path, vertical={"fit": "blur", "x": 0.5})
    while not any(e.get("status") == "progress" for e in events):
        t.join(0.05)
    job.cancel()
    t.join(60)
    assert events[-1]["status"] == "cancelled"
    assert list(tmp_path.iterdir()) == []
