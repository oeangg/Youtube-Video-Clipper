"""Setup logging ke file di folder app data."""

from __future__ import annotations

import logging
import platform
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app import paths

LOG_FILE_NAME = "yt-clipper.log"


def log_file() -> Path:
    return paths.logs_dir() / LOG_FILE_NAME


def setup_logging(level: int = logging.INFO) -> Path:
    path = log_file()
    root = logging.getLogger()
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return path
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    fh = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)

    if sys.stderr is not None:  # build PyInstaller tanpa console tidak punya stderr
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)

    def log_uncaught(exc_type, exc, tb):
        logging.getLogger("uncaught").critical("Exception tak tertangani", exc_info=(exc_type, exc, tb))

    def log_thread_uncaught(args):
        logging.getLogger("uncaught").critical("Exception tak tertangani di thread %s",
                                               getattr(args.thread, "name", "?"),
                                               exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = log_uncaught
    threading.excepthook = log_thread_uncaught
    logging.getLogger(__name__).info("Python %s, %s", platform.python_version(), platform.platform())
    return path
