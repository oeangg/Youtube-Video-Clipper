"""Entry point: buka jendela pywebview yang memuat ui/index.html."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# Supaya `python app/main.py` juga jalan (selain `python -m app.main`).
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview  # noqa: E402

from app import __version__, binaries, logs, paths  # noqa: E402
from app.api import Api  # noqa: E402
from app.logs import setup_logging  # noqa: E402

APP_TITLE = "YT Clipper"
WEBVIEW2_DOWNLOAD = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
_WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
log = logging.getLogger(__name__)


def ui_index() -> Path:
    return paths.resource_dir() / "ui" / "index.html"


def webview2_version() -> str | None:
    """Versi Microsoft Edge WebView2 Runtime yang terpasang (Windows), atau None."""
    import winreg

    places = [
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\{_WEBVIEW2_CLIENT}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\{_WEBVIEW2_CLIENT}"),
        (winreg.HKEY_CURRENT_USER, rf"Software\{_WEBVIEW2_CLIENT}"),
    ]
    for hive, key in places:
        try:
            with winreg.OpenKey(hive, key) as k:
                value, _ = winreg.QueryValueEx(k, "pv")
        except OSError:
            continue
        if value and value != "0.0.0.0":
            return str(value)
    return None


def show_fatal(message: str, offer_url: str | None = None) -> None:
    """Pesan error native (dipakai sebelum UI bisa tampil; build tanpa console tidak punya stderr)."""
    log.error(message)
    if sys.platform != "win32":
        print(message, file=sys.stderr or sys.stdout)
        return
    import ctypes
    MB_ICONERROR, MB_YESNO, IDYES = 0x10, 0x4, 6
    text = message + ("\n\nBuka halaman download sekarang?" if offer_url else f"\n\nLog: {logs.log_file()}")
    flags = MB_ICONERROR | (MB_YESNO if offer_url else 0)
    if ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, flags) == IDYES and offer_url:
        import webbrowser
        webbrowser.open(offer_url)


APP_MUTEX = "YTClipperAppMutex"  # harus sama dengan AppMutex di packaging/installer.iss
_mutex_handle = None


def create_app_mutex() -> None:
    """Windows: named mutex supaya installer/uninstaller tahu aplikasi sedang berjalan."""
    global _mutex_handle
    if sys.platform == "win32":
        import ctypes
        _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, APP_MUTEX)


def main() -> None:
    log_path = setup_logging()
    log.info("YT Clipper %s mulai (frozen=%s, log: %s)", __version__, paths.is_frozen(), log_path)
    create_app_mutex()
    binaries.enable_kill_on_exit()

    gui = None
    if sys.platform == "win32":
        version = webview2_version()
        if version is None:
            show_fatal("YT Clipper membutuhkan Microsoft Edge WebView2 Runtime, tapi komponen itu "
                       "belum terpasang di komputer ini.", offer_url=WEBVIEW2_DOWNLOAD)
            sys.exit(1)
        log.info("WebView2 Runtime %s", version)
        gui = "edgechromium"  # jangan diam-diam jatuh ke engine lama

    index = ui_index()
    if not index.exists():
        show_fatal(f"File tampilan aplikasi tidak ditemukan ({index}). Silakan install ulang YT Clipper.")
        sys.exit(1)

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
        webview.start(gui=gui, debug="--debug" in sys.argv)
    except Exception:  # noqa: BLE001
        log.exception("webview.start gagal")
        show_fatal("Jendela aplikasi gagal dibuka. Detail ada di file log.")
    finally:
        api._shutdown()
        log.info("YT Clipper ditutup")


if __name__ == "__main__":
    main()
