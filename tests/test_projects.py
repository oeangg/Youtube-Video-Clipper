"""Simpan & pulihkan segmen per video (app/projects.py + Api)."""

import json

import pytest

from app import projects
from app.api import Api


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(tmp_path))
    return tmp_path


SEGS = [{"name": "Gol 1", "start": 159.254, "end": 174.85}, {"name": "Intro", "start": 0, "end": 10}]


def test_save_and_load_roundtrip(data_dir):
    assert projects.save("aqz-KE-bpKQ", SEGS, "Judul") == 2
    assert projects.load("aqz-KE-bpKQ") == SEGS
    data = json.loads((data_dir / "projects" / "aqz-KE-bpKQ.json").read_text(encoding="utf-8"))
    assert data["version"] == 1 and data["title"] == "Judul"


def test_local_key_and_unknown_key():
    assert projects.save("local-0123456789ab", SEGS) == 2
    assert projects.load("local-0123456789ab") == SEGS
    assert projects.load("dQw4w9WgXcQ") == []


@pytest.mark.parametrize("key", ["../../etc", "local-XYZ", "", None, "a" * 12, "aqz-KE-bpK/"])
def test_invalid_key_rejected(key):
    with pytest.raises(projects.ProjectError):
        projects.save(key, SEGS)


def test_invalid_segments_dropped():
    raw = [{"name": "ok", "start": 1, "end": 2}, {"name": "", "start": 1, "end": 2},
           {"name": "x", "start": 5, "end": 3}, {"name": "x", "start": -1, "end": 3},
           {"name": "x", "start": "a", "end": 3}, {"name": "x", "start": float("nan"), "end": 3},
           "bukan dict", {"name": "n" * 200, "start": 0, "end": 1}]
    assert projects.save("aqz-KE-bpKQ", raw) == 2
    saved = projects.load("aqz-KE-bpKQ")
    assert saved[0] == {"name": "ok", "start": 1.0, "end": 2.0} and len(saved[1]["name"]) == 80


def test_empty_list_deletes_file(data_dir):
    projects.save("aqz-KE-bpKQ", SEGS)
    assert projects.save("aqz-KE-bpKQ", []) == 0
    assert not (data_dir / "projects" / "aqz-KE-bpKQ.json").exists()


def test_corrupt_file_ignored(data_dir):
    f = projects.project_file("aqz-KE-bpKQ")
    f.write_text("{rusak", encoding="utf-8")
    assert projects.load("aqz-KE-bpKQ") == []


def test_api_get_save():
    api = Api()
    try:
        assert api.save_segments("aqz-KE-bpKQ", SEGS, "T") == {"ok": True, "count": 2}
        assert api.get_segments("aqz-KE-bpKQ") == {"ok": True, "segments": SEGS}
        assert api.get_segments("../x")["ok"] is False
        assert api.save_segments("aqz-KE-bpKQ", "bukan list")["ok"] is False
    finally:
        api._shutdown()
