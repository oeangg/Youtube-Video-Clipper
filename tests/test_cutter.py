import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

from app import binaries, cutter, settings

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = ROOT / "bin" / binaries.exe_name("ffmpeg")
FFPROBE = ROOT / "bin" / binaries.exe_name("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG.is_file() and FFPROBE.is_file()),
                                  reason="ffmpeg/ffprobe belum ada di bin/")


# ------------------------------------------------------------ nama file

@pytest.mark.parametrize("raw, expected", [
    ("Judul Biasa", "Judul Biasa"),
    ('a<b>c:d"e/f\\g|h?i*j', "a b c d e f g h i j"),
    ("  banyak    spasi  ", "banyak spasi"),
    ("titik di akhir...", "titik di akhir"),
    ("tab\tdan\nbaris", "tab dan baris"),
    ("CON", "_CON"),
    ("nul.txt", "_nul.txt"),
    ("com1", "_com1"),
    ("CONSOLE", "CONSOLE"),
    ("", "klip"),
    ("???", "klip"),
    ("Lagu 🎵 Ceria — ‘Live’", "Lagu 🎵 Ceria — ‘Live’"),
])
def test_sanitize_filename(raw, expected):
    assert cutter.sanitize_filename(raw) == expected


def test_sanitize_truncates():
    s = cutter.sanitize_filename("x" * 300, max_len=50)
    assert len(s) == 50


def test_output_stem():
    assert cutter.output_stem("Video: Keren?", "Klip 1") == "Video Keren - Klip 1"
    assert cutter.output_stem("", "Intro") == "Intro"
    assert len(cutter.output_stem("t" * 500, "n" * 500)) == cutter.MAX_TITLE + 3 + cutter.MAX_SEGMENT_NAME


def test_unique_path(tmp_path):
    taken = set()
    a = cutter.unique_path(tmp_path, "Video - Klip", "mp4", taken)
    assert a.name == "Video - Klip.mp4"
    b = cutter.unique_path(tmp_path, "Video - Klip", "mp4", taken)  # dipesan di batch yang sama
    assert b.name == "Video - Klip (1).mp4"
    (tmp_path / "Lain.mp4").write_bytes(b"x")
    (tmp_path / "Lain (1).mp4").write_bytes(b"x")
    assert cutter.unique_path(tmp_path, "Lain", "mp4").name == "Lain (2).mp4"
    assert cutter.unique_path(tmp_path, "LAIN", "mp4", {"lain.mp4"} | set()).name.startswith("LAIN")


# ------------------------------------------------------------ command & progress

def test_build_command_modes(tmp_path):
    src, out = tmp_path / "s.mp4", tmp_path / "o.mp4"
    fast = cutter.build_command("ffmpeg", src, out, 1.5, 4.25, "video", "fast")
    assert fast[fast.index("-ss") + 1] == "1.500"
    assert fast[fast.index("-t") + 1] == "2.750"
    assert fast.index("-ss") < fast.index("-i")
    assert fast[fast.index("-c") + 1] == "copy"
    assert "-n" in fast and fast[fast.index("-progress") + 1] == "pipe:1"
    assert fast[-1] == str(out)

    acc = cutter.build_command("ffmpeg", src, out, 0, 1, "video", "accurate")
    assert acc[acc.index("-c:v") + 1] == "libx264"
    assert acc[acc.index("-crf") + 1] == "18"
    assert acc[acc.index("-preset") + 1] == "veryfast"
    assert acc[acc.index("-c:a") + 1] == "aac"

    mp3 = cutter.build_command("ffmpeg", src, out, 0, 1, "audio", "fast", "mp3")
    assert mp3[mp3.index("-c:a") + 1] == "libmp3lame" and "-vn" in mp3
    m4a = cutter.build_command("ffmpeg", src, out, 0, 1, "audio", "fast", "m4a")
    assert m4a[m4a.index("-c:a") + 1] == "copy"
    m4a_acc = cutter.build_command("ffmpeg", src, out, 0, 1, "audio", "accurate", "m4a")
    assert m4a_acc[m4a_acc.index("-c:a") + 1] == "aac"


def test_progress_parser():
    p = cutter.ProgressParser()
    lines = ["frame=10", "fps=0.0", "out_time_us=N/A", "speed=N/A", "progress=continue",
             "frame=50", "out_time_us=2500000", "out_time=00:00:02.500000", "speed=3.5x", "progress=continue",
             "out_time_us=4000000", "speed=4.01x", "progress=end"]
    blocks = [b for b in (p.feed(l) for l in lines) if b]
    assert blocks[0] == {"time": None, "speed": None, "end": False}
    assert blocks[1] == {"time": 2.5, "speed": 3.5, "end": False}
    assert blocks[2]["end"] is True and blocks[2]["time"] == 4.0
    assert p.feed("[mp4 @ 0000] Error writing trailer") is None
    assert not cutter.ProgressParser.is_progress_line("Error opening output file x.mp4.")


def test_validate_segments():
    segs = cutter.validate_segments([{"name": "A", "start": "1", "end": 2.5}])
    assert segs == [{"name": "A", "start": 1.0, "end": 2.5}]
    for bad in ([], None, [{"start": 3, "end": 2}], [{"start": -1, "end": 2}], [{"start": "x", "end": 2}],
                [{"start": float("nan"), "end": 2}]):
        with pytest.raises(cutter.CutError):
            cutter.validate_segments(bad)


def test_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path))
    s = settings.load()
    assert s["cutMode"] == "fast" and s["audioFormat"] == "m4a" and Path(s["outputDir"]).is_absolute()
    settings.update(outputDir=str(tmp_path / "out"), cutMode="accurate", audioFormat="mp3")
    loaded = settings.load()
    assert {k: loaded[k] for k in ("outputDir", "cutMode", "audioFormat")} == {
        "outputDir": str(tmp_path / "out"), "cutMode": "accurate", "audioFormat": "mp3"}
    with pytest.raises(ValueError):
        settings.update(cutMode="turbo")
    with pytest.raises(ValueError):
        settings.update(outputDir="relatif/saja")
    (tmp_path / settings.FILE_NAME).write_text("{rusak", encoding="utf-8")
    assert settings.load()["cutMode"] == "fast"


# ------------------------------------------------------------ ffmpeg sungguhan

def probe(path):
    res = subprocess.run([str(FFPROBE), "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,codec_name", "-of", "json", str(path)],
                         capture_output=True, text=True, **binaries.subprocess_flags())
    data = json.loads(res.stdout)
    return float(data["format"]["duration"]), sorted(s["codec_name"] for s in data["streams"])


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    if not FFMPEG.is_file():
        pytest.skip("ffmpeg belum ada di bin/")
    d = tmp_path_factory.mktemp("src")
    video = d / "720p.mp4"
    audio = d / "audio.m4a"
    subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-g", "60",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)],
                   check=True, **binaries.subprocess_flags())
    subprocess.run([str(FFMPEG), "-v", "error", "-i", str(video), "-vn", "-c:a", "copy", str(audio)],
                   check=True, **binaries.subprocess_flags())
    return video, audio


def run_job(source, segments, out_dir, mode, audio_format="m4a", title="Video Uji: A/B"):
    events = []
    job = cutter.CutJob(source, title, cutter.validate_segments(segments), out_dir, mode, audio_format,
                        emit=lambda **d: events.append(d))
    t = threading.Thread(target=job.run)
    t.start()
    return job, events, t


@pytest.fixture
def use_bin_ffmpeg(monkeypatch):
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: FFMPEG)


@needs_ffmpeg
def test_cut_accurate_and_fast(sample, tmp_path, use_bin_ffmpeg):
    video, _ = sample
    segs = [{"name": "Awal", "start": 0.5, "end": 2.5}, {"name": "Awal", "start": 3.0, "end": 5.5}]
    _, events, t = run_job(video, segs, tmp_path / "out", "accurate")
    t.join(120)
    final = events[-1]
    assert final["status"] == "done", final
    assert [r["file"] for r in final["results"]] == ["Video Uji A B - Awal.mp4", "Video Uji A B - Awal (1).mp4"]
    d1, codecs = probe(final["results"][0]["path"])
    assert abs(d1 - 2.0) < 0.1 and codecs == ["aac", "h264"]
    d2, _ = probe(final["results"][1]["path"])
    assert abs(d2 - 2.5) < 0.1
    overall = [e["overall"] for e in events if "overall" in e]
    assert overall == sorted(overall) and overall[-1] == 100
    assert any(e["status"] == "progress" and e["index"] == 1 for e in events)

    # mode cepat: file ada & durasi kira-kira (tidak frame-accurate)
    _, events, t = run_job(video, [{"name": "Cepat", "start": 1.0, "end": 4.0}], tmp_path / "out", "fast")
    t.join(60)
    res = events[-1]["results"][0]
    assert res["ok"]
    d, codecs = probe(res["path"])
    assert 2.5 < d < 5.5 and codecs == ["aac", "h264"]


@needs_ffmpeg
def test_cut_audio_m4a_mp3(sample, tmp_path, use_bin_ffmpeg):
    _, audio = sample
    for fmt, codec in (("m4a", "aac"), ("mp3", "mp3")):
        _, events, t = run_job(audio, [{"name": "Lagu", "start": 1, "end": 3}], tmp_path, "fast", fmt)
        t.join(60)
        res = events[-1]["results"][0]
        assert res["ok"] and res["file"] == f"Video Uji A B - Lagu.{fmt}"
        d, codecs = probe(res["path"])
        assert abs(d - 2) < 0.15 and codecs == [codec]


@needs_ffmpeg
def test_cut_error_continues_next_segment(sample, tmp_path, use_bin_ffmpeg, monkeypatch):
    video, _ = sample
    real = cutter.build_command

    def broken_first(ffmpeg, src, out, start, end, *a):
        cmd = real(ffmpeg, src, out, start, end, *a)
        if start == 0:
            cmd[cmd.index("-c:v") + 1] = "encoder_tidak_ada"
        return cmd

    monkeypatch.setattr(cutter, "build_command", broken_first)
    _, events, t = run_job(video, [{"name": "Rusak", "start": 0, "end": 1}, {"name": "Bagus", "start": 1, "end": 2}],
                           tmp_path, "accurate")
    t.join(60)
    results = events[-1]["results"]
    assert events[-1]["status"] == "done"
    assert results[0]["ok"] is False and "Encoder" in results[0]["message"]
    assert results[1]["ok"] is True
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Video Uji A B - Bagus.mp4"]


@needs_ffmpeg
def test_cancel_removes_partial_keeps_finished(sample, tmp_path, use_bin_ffmpeg, monkeypatch):
    video, _ = sample
    real = cutter.build_command

    def slow_second(ffmpeg, src, out, start, end, *a):
        cmd = real(ffmpeg, src, out, start, end, *a)
        if start > 0:  # segmen ke-2: -re membuat ffmpeg berjalan real-time (lambat)
            cmd.insert(cmd.index("-ss"), "-re")
        return cmd

    monkeypatch.setattr(cutter, "build_command", slow_second)
    job, events, t = run_job(video, [{"name": "Satu", "start": 0, "end": 1}, {"name": "Dua", "start": 1, "end": 6}],
                             tmp_path, "accurate")
    deadline = time.time() + 30
    while not any(e["status"] == "progress" and e.get("index") == 1 for e in events) and time.time() < deadline:
        time.sleep(0.05)
    time.sleep(0.5)
    job.cancel()
    t.join(30)
    assert events[-1]["status"] == "cancelled"
    assert [r["file"] for r in events[-1]["results"]] == ["Video Uji A B - Satu.mp4"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Video Uji A B - Satu.mp4"]
    assert not job.running


def test_unwritable_output_dir(tmp_path, monkeypatch):
    blocker = tmp_path / "file-bukan-folder"
    blocker.write_text("x")
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: Path("ffmpeg"))
    src = tmp_path / "s.mp4"
    src.write_bytes(b"x")
    _, events, t = run_job(src, [{"name": "A", "start": 0, "end": 1}], blocker / "sub", "fast")
    t.join(10)
    assert events[-1]["status"] == "error" and "tidak bisa ditulis" in events[-1]["message"]


# ------------------------------------------------------------ template nama file

import datetime  # noqa: E402


@pytest.mark.parametrize("template, expected", [
    ("{judul} - {segmen}", "Video Keren - Gol"),
    ("{no}. {segmen}", "03. Gol"),
    ("{segmen} [{start}-{end}]", "Gol [02m39s-1h02m05s]"),
    ("{tanggal} {judul} {segmen}", "2026-12-11 Video Keren Gol"),
    ("{segmen}: {judul}?", "Gol Video Keren"),  # karakter terlarang dibuang
])
def test_output_stem_template(template, expected):
    day = datetime.date(2026, 12, 11)
    assert cutter.output_stem("Video: Keren", "Gol", "", template, 3, 159.2, 3725, day) == expected


def test_output_stem_template_edges():
    # judul kosong: pemisah sisa di pinggir dibuang
    assert cutter.output_stem("", "Intro", "", "{judul} - {segmen}") == "Intro"
    # template tidak valid -> default
    assert cutter.output_stem("T", "S", "", "{x}") == "T - S"
    # merge (index None): {no} kosong
    assert cutter.output_stem("T", "Gabungan", "9x16", "{no} {segmen}") == "Gabungan 9x16"


@pytest.mark.parametrize("template, msg", [
    ("", "kosong"), ("   ", "kosong"), ("{judul}", "{segmen} atau {no}"), ("{segmen} {nama}", "tidak dikenal"),
    ("{segmen} {", "berpasangan"), ("x" * 121 + "{no}", "maksimal"), (None, "kosong"),
])
def test_validate_template(template, msg):
    assert msg in cutter.validate_template(template)


def test_template_setting_and_api(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path))
    from app.api import Api
    api = Api()
    try:
        assert settings.load()["nameTemplate"] == "{judul} - {segmen}"
        assert api.preview_name("{no}. {segmen}", "Judul")["example"] == "02. Gol Menalo.mp4"
        assert api.preview_name("{judul}")["ok"] is False
        assert api.set_settings({"nameTemplate": "{no} {segmen}"})["settings"]["nameTemplate"] == "{no} {segmen}"
        res = api.set_settings({"nameTemplate": "{judul}"})
        assert res["ok"] is False and "{segmen}" in res["message"]
    finally:
        api._shutdown()


@needs_ffmpeg
def test_cut_uses_template(sample, tmp_path, use_bin_ffmpeg):
    video, _ = sample
    events = []
    job = cutter.CutJob(video, "Judul", cutter.validate_segments(
        [{"name": "A", "start": 0, "end": 1}, {"name": "B", "start": 2, "end": 3}]),
        tmp_path, "fast", "m4a", emit=lambda **d: events.append(d), name_template="{no} - {segmen} ({start})")
    job.run()
    assert [r["file"] for r in events[-1]["results"]] == ["01 - A (00m00s).mp4", "02 - B (00m02s).mp4"]
