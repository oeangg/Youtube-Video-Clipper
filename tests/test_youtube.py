import json
from pathlib import Path

import pytest

from app import errors, youtube

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def qmap(info):
    return {q["id"]: q for q in info["qualities"]}


# ------------------------------------------------------------ URL

VID = "dQw4w9WgXcQ"
CANON = f"https://www.youtube.com/watch?v={VID}"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={VID}",
    f"http://youtube.com/watch?v={VID}",
    f"https://m.youtube.com/watch?v={VID}&feature=share",
    f"https://music.youtube.com/watch?v={VID}&si=xyz",
    f"https://www.youtube.com/watch?list=PL123&v={VID}&index=3",
    f"https://www.youtube.com/watch?v={VID}&t=42s",
    f"https://youtu.be/{VID}",
    f"https://youtu.be/{VID}?si=AbC123&t=10",
    f"https://www.youtube.com/shorts/{VID}",
    f"https://youtube.com/shorts/{VID}?feature=share",
    f"https://www.youtube.com/live/{VID}",
    f"https://www.youtube.com/embed/{VID}",
    f"https://www.youtube-nocookie.com/embed/{VID}",
    f"www.youtube.com/watch?v={VID}",
    f"youtu.be/{VID}",
    f"   https://youtu.be/{VID}   ",
    f"HTTPS://WWW.YOUTUBE.COM/watch?v={VID}",
])
def test_valid_urls_normalized(url):
    assert youtube.normalize_url(url) == CANON


@pytest.mark.parametrize("url", [
    "https://vimeo.com/123456",
    "https://www.youtube.com/",
    "https://www.youtube.com/@channelname",
    "https://www.youtube.com/channel/UCSMOQeBJ2RAnuFungnQOxLg",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ!!",
    "https://youtu.be/",
    "https://evil.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
    "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
    "javascript:alert(1)",
    "bukan link",
])
def test_invalid_urls(url):
    with pytest.raises(youtube.InvalidUrlError) as exc:
        youtube.normalize_url(url)
    assert str(exc.value) == youtube.MSG_INVALID


@pytest.mark.parametrize("url", ["", "   ", None])
def test_empty_url(url):
    with pytest.raises(youtube.InvalidUrlError) as exc:
        youtube.normalize_url(url)
    assert str(exc.value) == youtube.MSG_EMPTY


def test_playlist_only_url():
    with pytest.raises(youtube.InvalidUrlError) as exc:
        youtube.normalize_url("https://www.youtube.com/playlist?list=PLx0sYbCqOb8TBPRdmBHs5Iftvv9TPboYG")
    assert str(exc.value) == youtube.MSG_PLAYLIST


# ------------------------------------------------------------ parsing

def test_parse_full_video():
    info = youtube.parse_info(load("video_1080.json"))
    assert info["id"] == "aqz-KE-bpKQ"
    assert info["title"].startswith("Big Buck Bunny")
    assert info["channel"] == "Blender"
    assert info["duration"] == 635.0
    assert info["durationText"] == "10:35"
    assert info["thumbnail"].startswith("https://i.ytimg.com/")
    q = qmap(info)
    # Big Buck Bunny tersedia sampai 4K: 1440p & 2160p ikut ditawarkan, default tetap 1080p.
    assert list(q) == ["720", "1080", "1440", "2160", "m4a", "mp3"]
    assert q["2160"]["sizeBytes"] > q["1440"]["sizeBytes"] > q["1080"]["sizeBytes"]
    assert q["1080"]["available"] and q["1080"]["enabled"] and q["1080"]["height"] == 1080
    assert q["720"]["available"] and q["720"]["height"] == 720
    assert q["720"]["sizeBytes"] and q["1080"]["sizeBytes"] > q["720"]["sizeBytes"]
    assert q["m4a"]["enabled"] and q["mp3"]["enabled"]
    assert info["defaultQuality"] == "1080"


def test_parse_720_only_marks_1080_unavailable():
    info = youtube.parse_info(load("video_720_only.json"))
    q = qmap(info)
    assert info["maxHeight"] == 720
    assert q["1080"]["available"] is False
    assert q["1080"]["enabled"] is False
    assert "720p" in q["1080"]["note"]
    assert q["720"]["enabled"] and q["720"]["note"] is None
    # H.264 (avc1) diutamakan untuk estimasi: 400 MB video + 60 MB audio m4a
    assert q["720"]["sizeBytes"] == 460_000_000
    assert q["m4a"]["sizeBytes"] == 60_000_000
    assert info["defaultQuality"] == "720"
    assert info["durationText"] == "1:02:05"
    assert info["channel"] == "Channel Contoh"
    assert info["thumbnail"].endswith("hqdefault.jpg")  # dari daftar thumbnails


def test_parse_vertical_short_uses_short_side():
    info = youtube.parse_info(load("short_vertical.json"))
    q = qmap(info)
    assert info["maxHeight"] == 1080  # 1080x1920 dihitung 1080p
    assert q["1080"]["available"] and q["720"]["height"] == 720
    assert info["channel"] == "Kreator Shorts"  # fallback ke uploader
    # tanpa filesize: estimasi dari tbr x durasi
    assert q["1080"]["sizeBytes"] == int(3000 * 1000 / 8 * 42) + 680000


def test_parse_lower_than_720_shows_fallback_note():
    data = load("video_720_only.json")
    data["formats"] = [f for f in data["formats"] if (f.get("height") or 0) <= 480]
    q = qmap(youtube.parse_info(data))
    assert q["720"]["enabled"] and q["720"]["height"] == 480
    assert "480p" in q["720"]["note"]
    assert not q["1080"]["enabled"]


def test_parse_live_and_upcoming_rejected():
    data = load("short_vertical.json")
    with pytest.raises(youtube.InfoError, match="live"):
        youtube.parse_info({**data, "live_status": "is_live"})
    with pytest.raises(youtube.InfoError, match="belum tayang"):
        youtube.parse_info({**data, "live_status": "is_upcoming"})


def test_parse_no_formats_rejected():
    with pytest.raises(youtube.InfoError):
        youtube.parse_info({"id": "x", "title": "t", "formats": []})


def test_format_duration():
    assert youtube.format_duration(None) == "--:--"
    assert youtube.format_duration(59.6) == "1:00"
    assert youtube.format_duration(3600) == "1:00:00"


# ------------------------------------------------------------ pesan error

@pytest.mark.parametrize("stderr, expected", [
    ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", "private"),
    ("ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate for some users.",
     "dibatasi usia"),
    ("ERROR: [youtube] abc: Video unavailable. This video has been removed by the uploader", "dihapus"),
    ("ERROR: [youtube] abc: Unable to download API page: <urlopen error [Errno 11001] getaddrinfo failed>",
     "koneksi internet"),
    ("ERROR: Failed to resolve 'www.youtube.com' ([Errno 11001] getaddrinfo failed)", "koneksi internet"),
    ("ERROR: [youtube] abc: Join this channel to get access to members-only content", "member"),
    ("ERROR: [youtube] abc: The uploader has not made this video available in your country", "negara"),
    ("ERROR: [youtube] aaaaaaaaaaa: This video is unavailable", "tidak tersedia"),
    ("ERROR: [youtube] abc: Unable to download API page: ('Unable to connect to proxy', "
     "NewConnectionError(\"[WinError 10061] No connection could be made because the target machine "
     "actively refused it\"))", "koneksi internet"),
    ("ERROR: something weird", "file log"),
])
def test_friendly_ytdlp_error(stderr, expected):
    assert expected in errors.friendly_ytdlp_error(stderr)


def test_parse_chapters():
    data = {"chapters": [
        {"start_time": 0, "end_time": 159.5, "title": "Kickoff"},
        {"start_time": 159.5, "end_time": 600, "title": None},
        {"start_time": 600, "end_time": 600},          # panjang nol: dibuang
        {"start_time": "x", "end_time": 700},          # rusak: dibuang
    ]}
    assert youtube.parse_chapters(data) == [
        {"start": 0.0, "end": 159.5, "title": "Kickoff"},
        {"start": 159.5, "end": 600.0, "title": ""},
    ]
    assert youtube.parse_chapters({}) == [] and youtube.parse_chapters({"chapters": None}) == []


def _fmt(fid, w, h, vcodec, size, ext="mp4"):
    return {"format_id": fid, "width": w, "height": h, "vcodec": vcodec, "acodec": "none",
            "ext": ext, "filesize": size, "tbr": 1000}


def test_high_qualities_only_when_available():
    data = {"id": "aqz-KE-bpKQ", "title": "4K", "duration": 60, "formats": [
        _fmt("136", 1280, 720, "avc1.4d401f", 10_000_000),
        _fmt("137", 1920, 1080, "avc1.640028", 20_000_000),
        _fmt("271", 2560, 1440, "vp09.00.50.08", 50_000_000, "webm"),
        _fmt("313", 3840, 2160, "vp09.00.51.08", 120_000_000, "webm"),
        {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "filesize": 1_000_000, "abr": 128},
    ]}
    info = youtube.parse_info(data)
    q = {x["id"]: x for x in info["qualities"]}
    assert list(q) == ["720", "1080", "1440", "2160", "m4a", "mp3"]
    assert q["2160"]["label"] == "2160p (4K)" and q["2160"]["enabled"] and "VP9" in q["2160"]["note"]
    assert q["2160"]["sizeBytes"] == 121_000_000 and q["1440"]["sizeBytes"] == 51_000_000
    assert info["defaultQuality"] == "1080"  # 4K tidak jadi default
    assert info["maxHeight"] == 2160

    data["formats"] = [f for f in data["formats"] if f["format_id"] != "313"]
    ids = [x["id"] for x in youtube.parse_info(data)["qualities"]]
    assert ids == ["720", "1080", "1440", "m4a", "mp3"]
