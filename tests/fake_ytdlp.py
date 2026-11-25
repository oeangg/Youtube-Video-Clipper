"""yt-dlp palsu untuk test DownloadJob tanpa internet.

Pemakaian: python fake_ytdlp.py <mode> <work_dir>
mode: video | audio | fail | hang
"""

import sys
import time
from pathlib import Path

P = "YTC|"


def prog(status, done, total, vcodec, acodec):
    print(f"{P}{status}|{done}|{total}|NA|1048576|{max(0, (total - done) // 1048576)}|NA|NA|{vcodec}|{acodec}",
          flush=True)


def main():
    mode, work = sys.argv[1], Path(sys.argv[2])
    print("[youtube] Extracting URL: https://www.youtube.com/watch?v=aqz-KE-bpKQ", flush=True)
    if mode == "video":
        for done in (0, 500, 1000):
            prog("downloading" if done < 1000 else "finished", done, 1000, "avc1.64002A", "none")
        for done in (0, 100, 200):
            prog("downloading" if done < 200 else "finished", done, 200, "none", "mp4a.40.2")
        print(f'[Merger] Merging formats into "{work / "media.mp4"}"', flush=True)
        (work / "media.mp4").write_bytes(b"\x00" * 1200)
    elif mode == "audio":
        for done in (0, 100, 200):
            prog("downloading" if done < 200 else "finished", done, 200, "none", "mp4a.40.2")
        print(f"[ExtractAudio] Destination: {work / 'media.m4a'}", flush=True)
        (work / "media.m4a").write_bytes(b"\x00" * 200)
    elif mode == "fail":
        print("ERROR: [youtube] aqz-KE-bpKQ: Private video. Sign in if you've been granted access", flush=True)
        sys.exit(1)
    elif mode == "hang":
        (work / "media.f137.mp4.part").write_bytes(b"\x00" * 100)
        prog("downloading", 100, 1000, "avc1.64002A", "none")
        time.sleep(60)


if __name__ == "__main__":
    main()
