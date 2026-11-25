import os
import time

import pytest

from app import binaries


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Sumber bin/ dan app data palsu di folder temp."""
    src = tmp_path / "src_bin"
    src.mkdir()
    data = tmp_path / "data"
    monkeypatch.setenv("YTCLIPPER_DATA_DIR", str(data))
    monkeypatch.setattr(binaries, "source_dir", lambda: src)
    monkeypatch.setattr(binaries, "_installed", False)
    return src, data / "bin"


def _make(src, name, content=b"x"):
    p = src / binaries.exe_name(name)
    p.write_bytes(content)
    return p


def test_copies_to_app_data(env):
    src, dst = env
    for n in binaries.BINARIES:
        _make(src, n)
    copied = binaries.ensure_installed()
    assert sorted(copied) == sorted(binaries.BINARIES)
    assert binaries.get_path("ffmpeg") == dst / binaries.exe_name("ffmpeg")
    assert all(binaries.find(n) for n in binaries.BINARIES)


def test_updated_ytdlp_not_overwritten(env):
    src, dst = env
    _make(src, "yt-dlp", b"old")
    binaries.ensure_installed()
    # Simulasikan `yt-dlp -U` menimpa salinan di app data.
    (dst / binaries.exe_name("yt-dlp")).write_bytes(b"updated")
    binaries.ensure_installed(force=True)
    assert (dst / binaries.exe_name("yt-dlp")).read_bytes() == b"updated"


def test_recopied_when_source_changes(env):
    src, dst = env
    p = _make(src, "deno", b"v1")
    binaries.ensure_installed()
    p.write_bytes(b"version-2")
    later = time.time() + 10
    os.utime(p, (later, later))
    assert binaries.ensure_installed(force=True) == ["deno"]
    assert (dst / binaries.exe_name("deno")).read_bytes() == b"version-2"


def test_missing_raises_with_clear_message(env):
    with pytest.raises(binaries.BinaryMissingError) as exc:
        binaries.get_path("ffprobe")
    assert "ffprobe" in str(exc.value)
    assert "fetch_binaries.py" in str(exc.value)


def test_status_reports_missing(env):
    st = binaries.status()
    assert set(st["missing"]) == set(binaries.BINARIES)
    assert st["message"]


def test_ytdlp_cmd_includes_deno(env):
    src, dst = env
    _make(src, "yt-dlp")
    _make(src, "deno")
    cmd = binaries.ytdlp_cmd("--version")
    assert cmd[1] == "--js-runtimes"
    assert cmd[2] == f"deno:{dst / binaries.exe_name('deno')}"
    assert cmd[-1] == "--version"


def test_parse_versions():
    assert binaries.parse_ytdlp_version("2025.11.12\n") == "2025.11.12"
    assert binaries.parse_ffmpeg_version(
        "ffmpeg version 8.0-essentials_build-www.gyan.dev Copyright (c) 2000-2025") == "8.0"
    assert binaries.parse_ffmpeg_version("ffprobe version n7.1.1 Copyright") == "7.1.1"
    assert binaries.parse_ffmpeg_version("ffmpeg version N-118000-gabc Copyright").startswith("N-")
    assert binaries.parse_deno_version(
        "deno 2.5.6 (stable, release, x86_64-pc-windows-msvc)\nv8 14.0") == "2.5.6"


def test_friendly_update_error():
    assert "internet" in binaries.friendly_update_error("urlopen error [Errno 11001] getaddrinfo failed")
    assert "akses ditolak" in binaries.friendly_update_error("PermissionError: Access is denied")
