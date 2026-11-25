"""Entry point: buka jendela pywebview yang memuat ui/index.html."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# Supaya `python app/main.py` juga jalan (selain `python -m app.main`).
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview  # noqa: E402

from app import __version__, binaries, paths  # noqa: E402
from app.api import Api  # noqa: E402
from app.logs import setup_logging  # noqa: E402

APP_TITLE = "YT Clipper"
log = logging.getLogger(__name__)


def ui_index() -> Path:
    return paths.resource_dir() / "ui" / "index.html"


def main() -> None:
    log_path = setup_logging()
    log.info("YT Clipper %s mulai (log: %s)", __version__, log_path)
    binaries.enable_kill_on_exit()

    index = ui_index()
    if not index.exists():
        raise SystemExit(f"UI tidak ditemukan: {index}")

    api = Api()
    window = webview.create_window(
        APP_TITLE,
        url=str(index),
        js_api=api,
        width=1200,
        height=800,
        min_size=(960, 640),
        background_color="#0f1115",
    )
    api._attach_window(window)
    window.events.closed += api._shutdown
    try:
        webview.start(debug="--debug" in sys.argv)
    finally:
        api._shutdown()
        log.info("YT Clipper ditutup")


if __name__ == "__main__":
    main()
