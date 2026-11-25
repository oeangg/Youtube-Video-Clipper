"""Entry point: buka jendela pywebview yang memuat ui/index.html."""

from __future__ import annotations

import sys
from pathlib import Path

# Supaya `python app/main.py` juga jalan (selain `python -m app.main`).
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview  # noqa: E402

from app.api import Api  # noqa: E402

APP_TITLE = "YT Clipper"


def base_dir() -> Path:
    """Root project saat development, atau folder bundle saat dibuild PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def ui_index() -> Path:
    return base_dir() / "ui" / "index.html"


def main() -> None:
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
    webview.start(debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
