import sys
import threading
import time
from pathlib import Path

import pytest

from app import binaries, downloader

FAKE = Path(__file__).parent / "fake_ytdlp.py"
VID = "aqz-KE-bpKQ"
URL = f"https://www.youtube.com/watch?v={VID}"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path))
    return tmp_path


def use_fake(monkeypatch, mode):
    monkeypatch.setattr(downloader, "build_command",
                        lambda url, quality, work: [sys.executable, str(FAKE), mode, str(work)])


def run_job(quality):
    events = []
    job = downloader.DownloadJob(URL, VID, quality, emit=lambda **d: events.append(d))
    t = threading.Thread(target=job.run)
    t.start()
    return job, events, t


# ------------------------------------------------------------ command & cache

def test_build_command_video(data_dir, monkeypatch):
    monkeypatch.setattr(binaries, "ytdlp_cmd", lambda *a: ["yt-dlp", "--js-runtimes", "deno:/x/deno", *a])
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: Path("/bin/dir/ffmpeg"))
    work = data_dir / "w"
    cmd = downloader.build_command(URL, "1080", work)
    assert cmd[:3] == ["yt-dlp", "--js-runtimes", "deno:/x/deno"]
    assert cmd[cmd.index("-S") + 1] == "res:1080,fps,channels:2"
    assert cmd[cmd.index("-f") + 1].startswith("bv[vcodec^=avc1]+ba[ext=m4a]")
    assert cmd[cmd.index("--merge-output-format") + 1] == "mp4"
    assert cmd[cmd.index("--ffmpeg-location") + 1] == str(Path("/bin/dir"))
    assert "--newline" in cmd and "--no-playlist" in cmd
    assert cmd[cmd.index("--progress-template") + 1] == downloader.PROGRESS_TEMPLATE
    assert cmd[cmd.index("-o") + 1] == str(work / "media.%(ext)s")
    assert cmd[-2:] == ["--", URL]


def test_build_command_audio(data_dir, monkeypatch):
    monkeypatch.setattr(binaries, "ytdlp_cmd", lambda *a: ["yt-dlp", *a])
    monkeypatch.setattr(binaries, "ffmpeg_path", lambda: Path("/b/ffmpeg"))
    cmd = downloader.build_command(URL, "m4a", data_dir)
    assert cmd[cmd.index("-f") + 1] == "ba[ext=m4a]/ba[acodec^=mp4a]/ba"
    assert cmd[cmd.index("--audio-format") + 1] == "m4a"
    assert "--merge-output-format" not in cmd


def test_cache_paths(data_dir):
    assert downloader.cache_file(VID, "720").name == "720p.mp4"
    assert downloader.cache_file(VID, "mp3") == downloader.cache_file(VID, "m4a")
    assert downloader.cached_file(VID, "720") is None
    with pytest.raises(ValueError):
        downloader.video_cache_dir("../../etc")


# ------------------------------------------------------------ progress

def test_parse_progress_line():
    line = "YTC|downloading|5242880|10485760|NA|2097152.5|2|NA|NA|avc1.64002A|none"
    p = downloader.parse_progress_line(line)
    assert p["percent"] == 50.0
    assert p["speed"] == 2097152.5 and p["eta"] == 2
    assert p["totalBytes"] == 10485760
    assert p["vcodec"] == "avc1.64002A"


def test_parse_progress_estimate_and_fragments():
    p = downloader.parse_progress_line("YTC|downloading|250|NA|1000|NA|NA|NA|NA|none|opus")
    assert p["percent"] == 25.0 and p["speed"] is None
    p = downloader.parse_progress_line("YTC|downloading|NA|NA|NA|NA|NA|3|12|avc1|none")
    assert p["percent"] == 25.0
    assert downloader.parse_progress_line("[download] 50% of 10MiB") is None


def test_tracker_video_stages():
    t = downloader.ProgressTracker("video")
    u = t.feed("YTC|downloading|50|100|NA|NA|NA|NA|NA|avc1|none")
    assert u["stage"] == "video" and u["overall"] == 40.0
    u = t.feed("YTC|downloading|50|100|NA|NA|NA|NA|NA|none|mp4a.40.2")
    assert u["stage"] == "audio" and u["overall"] == 87.5
    u = t.feed('[Merger] Merging formats into "x.mp4"')
    assert u["stage"] == "merge" and u["overall"] == 95 and u["percent"] is None
    assert t.feed("[FixupM4a] Correcting container") is None  # tetap di tahap merge
    assert t.feed("[youtube] something") is None


def test_tracker_audio_and_monotonic():
    t = downloader.ProgressTracker("audio")
    assert t.feed("YTC|downloading|80|100|NA|NA|NA|NA|NA|none|mp4a")["overall"] == 76.0
    assert t.feed("YTC|downloading|10|100|NA|NA|NA|NA|NA|none|mp4a")["overall"] == 76.0
    assert t.feed("[ExtractAudio] Destination: a.m4a")["stage"] == "process"


# ------------------------------------------------------------ job (yt-dlp palsu)

def test_job_video_success(data_dir, monkeypatch):
    use_fake(monkeypatch, "video")
    job, events, t = run_job("720")
    t.join(30)
    final = downloader.cache_file(VID, "720")
    assert events[-1]["status"] == "done"
    assert events[-1]["path"] == str(final)
    assert final.read_bytes() == b"\x00" * 1200
    assert not job.work_dir.exists()
    stages = [e["stage"] for e in events if e["status"] == "progress"]
    assert stages[0] == "prepare" and "video" in stages and "audio" in stages and "merge" in stages
    overall = [e["overall"] for e in events if "overall" in e]
    assert overall == sorted(overall) and overall[-1] == 100
    assert downloader.cached_file(VID, "720") == final


def test_job_audio_success_shared_by_mp3(data_dir, monkeypatch):
    use_fake(monkeypatch, "audio")
    _, events, t = run_job("mp3")
    t.join(30)
    assert events[-1]["status"] == "done"
    assert downloader.cached_file(VID, "m4a") is not None


def test_job_error_message(data_dir, monkeypatch):
    use_fake(monkeypatch, "fail")
    job, events, t = run_job("1080")
    t.join(30)
    assert events[-1]["status"] == "error"
    assert "private" in events[-1]["message"]
    assert not job.work_dir.exists()
    assert downloader.cached_file(VID, "1080") is None


def test_job_cancel_removes_partial(data_dir, monkeypatch):
    use_fake(monkeypatch, "hang")
    job, events, t = run_job("1080")
    deadline = time.time() + 15
    while not any(e.get("stage") == "video" for e in events) and time.time() < deadline:
        time.sleep(0.05)
    assert (job.work_dir / "media.f137.mp4.part").exists()
    start = time.time()
    job.cancel()
    t.join(20)
    assert time.time() - start < 10
    assert events[-1]["status"] == "cancelled"
    assert not job.running  # sudah selesai saat event terakhir dikirim
    assert not job.work_dir.exists()
    assert downloader.cached_file(VID, "1080") is None


def test_format_args_high_resolution_prefers_vp9():
    args = downloader.format_args("2160")
    sort = args[args.index("-S") + 1]
    assert sort.startswith("res:2160,vcodec:vp9")
    assert "avc1" not in args[args.index("-f") + 1]  # H.264 tidak ada di atas 1080p
    assert "mp4" in args and downloader.cache_file("aqz-KE-bpKQ", "1440").name == "1440p.mp4"
    assert "avc1" in downloader.format_args("1080")[1]
