from pathlib import Path

import pytest

from app import api as api_module
from app import downloader, settings
from app.api import Api


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path / "data"))
    a = Api()
    yield a
    a._shutdown()


@pytest.fixture
def cached(api):
    d = downloader.video_cache_dir("aqz-KE-bpKQ")
    d.mkdir(parents=True)
    f = d / "720p.mp4"
    f.write_bytes(b"x")
    return f


SEG = [{"name": "A", "start": 0, "end": 1}]


def test_start_cut_rejects_source_outside_cache(api, tmp_path):
    outside = tmp_path / "lain.mp4"
    outside.write_bytes(b"x")
    res = api.start_cut({"source": str(outside), "segments": SEG, "mode": "fast"})
    assert res["ok"] is False and "tidak ditemukan" in res["message"]


@pytest.mark.parametrize("params, msg", [
    ({"mode": "turbo"}, "Mode"),
    ({"mode": "fast", "audioFormat": "flac"}, "Mode"),
    ({"mode": "fast", "segments": []}, "segmen"),
    ({"mode": "fast", "segments": [{"start": 5, "end": 2}]}, "start"),
])
def test_start_cut_validation(api, cached, params, msg):
    res = api.start_cut({"source": str(cached), "segments": SEG, **params})
    assert res["ok"] is False and msg in res["message"]


def test_set_settings_only_allows_known_keys(api, tmp_path):
    before = settings.load()["outputDir"]
    res = api.set_settings({"cutMode": "accurate", "outputDir": str(tmp_path)})
    assert res["ok"] and res["settings"]["cutMode"] == "accurate"
    assert settings.load()["outputDir"] == before  # outputDir hanya lewat dialog
    assert api.set_settings({"cutMode": "turbo"})["ok"] is False


def test_open_folder_never_executes_files(api, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(api_module.os, "startfile", lambda p: calls.append(("startfile", p)), raising=False)
    monkeypatch.setattr(api_module.subprocess, "Popen", lambda cmd, **k: calls.append(("popen", cmd)))
    exe = tmp_path / "berbahaya.bat"
    exe.write_text("echo hi")

    assert api.open_folder(str(tmp_path))["ok"]
    assert api.open_folder(str(exe))["ok"]
    assert api.open_folder(str(tmp_path / "tidak-ada"))["ok"] is False

    started = [c[1] for c in calls if c[0] == "startfile"]
    assert all(Path(p).is_dir() for p in started)  # startfile hanya untuk folder
    popen_cmds = [c[1] for c in calls if c[0] == "popen"]
    # file hanya "ditunjuk" lewat explorer /select (Windows) atau open -R (macOS)
    assert all(("/select," in cmd) or ("-R" in cmd) for cmd in popen_cmds)
