"""Test Step 7: registry proses, pesan error, panjang path, cache, bantuan."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import binaries, cutter, downloader, errors
from app.api import Api

SLEEPER = [sys.executable, "-c", "import time; time.sleep(60)"]


# ------------------------------------------------------------ proses

def test_popen_registered_and_kill_all():
    procs = [binaries.popen(SLEEPER) for _ in range(2)]
    try:
        assert all(p in binaries.live_processes() for p in procs)
        start = time.time()
        assert binaries.kill_all() >= 2
        for p in procs:
            p.wait(10)
        assert time.time() - start < 10
        assert all(p.poll() is not None for p in procs)
        assert binaries.live_processes() == []
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()


def test_kill_tree_kills_grandchildren(tmp_path):
    marker = tmp_path / "anak.pid"
    code = ("import subprocess, sys, time; "
            f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            f"open(r'{marker}', 'w').write(str(c.pid)); time.sleep(60)")
    parent = binaries.popen([sys.executable, "-c", code])
    deadline = time.time() + 15
    while not (marker.exists() and marker.read_text()) and time.time() < deadline:
        time.sleep(0.05)
    child_pid = int(marker.read_text())
    binaries.kill_tree(parent)
    parent.wait(10)
    time.sleep(0.5)
    assert not _pid_alive(child_pid)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                             **binaries.subprocess_flags()).stdout
        return str(pid) in out
    try:
        import os
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def test_run_capture_timeout_kills():
    with pytest.raises(subprocess.TimeoutExpired):
        binaries.run_capture(SLEEPER, timeout=0.5)
    assert binaries.live_processes() == []


def test_run_capture_utf8():
    res = binaries.run_capture([sys.executable, "-c", "import sys; sys.stdout.buffer.write('héllo ✓'.encode())"])
    assert res.returncode == 0 and res.stdout == "héllo ✓"


def test_no_shell_true_anywhere():
    root = Path(__file__).resolve().parent.parent
    for f in list((root / "app").glob("*.py")) + list((root / "scripts").glob("*.py")):
        code = [ln for ln in f.read_text(encoding="utf-8").splitlines() if not ln.strip().startswith("#")]
        assert not any("shell=True" in ln.replace(" ", "") for ln in code), f
        assert not any("os.system(" in ln for ln in code), f


# ------------------------------------------------------------ pesan error

@pytest.mark.parametrize("output, expected", [
    ("ERROR: [youtube] abc: nsig extraction failed: Some formats may be missing", errors.MSG_UPDATE),
    ("ERROR: [youtube] abc: Requested format is not available. Use --list-formats", errors.MSG_UPDATE),
    ("ERROR: [youtube] abc: Unable to extract yt initial data; please report this issue on "
     "https://github.com/yt-dlp/yt-dlp/issues", errors.MSG_UPDATE),
    ("WARNING: [youtube] [jsc:deno] Failed to solve challenge: deno exited with code 1\n"
     "ERROR: [youtube] abc: something odd", errors.MSG_DENO),
    ("ERROR: [youtube] abc: No supported JavaScript runtime could be found", errors.MSG_DENO),
    ("[download] 10%\nERROR: unable to write data: [Errno 28] No space left on device", errors.MSG_DISK_FULL),
    ("ERROR: unable to open for writing: [Errno 36] File name too long", errors.MSG_FILENAME),
])
def test_friendly_ytdlp_new_cases(output, expected):
    assert errors.friendly_ytdlp_error(output) == expected


def test_normal_deno_output_line_is_not_blamed():
    # Baris info normal yang menyebut deno tidak boleh membuat pesan "deno bermasalah".
    out = "[youtube] [jsc:deno] Solving JS challenges using deno\nERROR: something weird happened"
    assert "file log" in errors.friendly_ytdlp_error(out)


@pytest.mark.parametrize("output, expected", [
    ("Error opening output file x.mp4: No space left on device", errors.MSG_DISK_FULL),
    ("Error opening output C:\\a\\b.mp4: Invalid argument", errors.MSG_FILENAME),
    ("File 'x.mp4' already exists. Exiting.", "sudah ada"),
])
def test_friendly_ffmpeg_new_cases(output, expected):
    assert expected in errors.friendly_ffmpeg_error(output)


# ------------------------------------------------------------ panjang path

def test_fit_stem_short_dir_untouched(tmp_path):
    assert cutter.fit_stem(tmp_path, "Judul - Klip 1", "mp4") == "Judul - Klip 1"


@pytest.mark.skipif(sys.platform != "win32", reason="batas MAX_PATH khusus Windows")
def test_fit_stem_long_dir_truncates(tmp_path):
    deep = Path("C:\\") / ("a" * 150) / ("b" * 50)
    stem = cutter.fit_stem(deep, "J" * 200, "mp4")
    assert len(str(deep / f"{stem} (99).mp4")) <= cutter.MAX_PATH_WINDOWS
    with pytest.raises(cutter.CutError, match="terlalu panjang"):
        cutter.fit_stem(Path("C:\\") / ("x" * 235), "Judul", "mp4")


def test_fit_stem_filename_limit(tmp_path):
    stem = cutter.fit_stem(Path("/"), "z" * 400, "mp3")
    assert len(stem) + len(".mp3") + 6 <= cutter.MAX_FILENAME


# ------------------------------------------------------------ cache & bantuan

@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path / "data"))
    a = Api()
    yield a
    a._shutdown()


def test_cache_info_and_clear(api):
    for vid, size in (("aqz-KE-bpKQ", 1000), ("jNQXAC9IVRw", 500)):
        d = downloader.video_cache_dir(vid)
        d.mkdir(parents=True)
        (d / "720p.mp4").write_bytes(b"x" * size)
    info = api.get_cache_info()
    assert info["ok"] and info["bytes"] == 1500 and info["videos"] == 2
    res = api.clear_cache()
    assert res["ok"] and res["freedBytes"] == 1500 and res["failed"] == [] and res["bytes"] == 0
    assert api.get_cache_info()["videos"] == 0


def test_clear_cache_revokes_media_urls(api):
    import urllib.error
    import urllib.request
    d = downloader.video_cache_dir("aqz-KE-bpKQ")
    d.mkdir(parents=True)
    f = d / "720p.mp4"
    f.write_bytes(b"x" * 10)
    url = api.get_media_url(str(f))["url"]
    api.clear_cache()
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(url, timeout=5)
    assert e.value.code == 404


def test_clear_cache_refused_while_busy(api, monkeypatch):
    monkeypatch.setattr(api, "_busy_message", lambda: "Download sedang berjalan.")
    res = api.clear_cache()
    assert res["ok"] is False and "Download" in res["message"]
    res = api.update_ytdlp()
    assert res["ok"] is False and "Tunggu" in res["message"]


def test_about(api):
    a = api.get_about()
    assert a["ok"] and a["app"] and a["python"] and a["pywebview"] != "?"
    assert a["logFile"].endswith("yt-clipper.log")


def test_log_client_error_limited(api, caplog):
    for i in range(60):
        api.log_client_error(f"err {i}")
    assert sum("[UI]" in r.message for r in caplog.records) == 50


def test_about_has_copyright(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path))
    from app.api import Api
    api = Api()
    try:
        assert api.get_about()["copyright"] == "© 2026 by Oeangg"
    finally:
        api._shutdown()
