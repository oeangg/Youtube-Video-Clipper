"""Kirim event JSON dari Python ke JS lewat window.evaluate_js.

Di sisi JS, event diterima oleh `window.__onPyEvent(event)`.
Bentuk event: {"type": "<nama>", ...data}.
"""

from __future__ import annotations

import json
import logging
import threading

log = logging.getLogger(__name__)


def to_js_literal(payload: dict) -> str:
    text = json.dumps(payload, ensure_ascii=False)
    # U+2028/2029 valid di JSON tapi bukan di string literal JS lama.
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


class EventEmitter:
    def __init__(self) -> None:
        self._window = None
        self._lock = threading.Lock()

    def attach(self, window) -> None:
        self._window = window

    def emit(self, type_: str, **data) -> None:
        window = self._window
        if window is None:
            log.debug("Event %s dibuang (window belum ada)", type_)
            return
        script = f"window.__onPyEvent && window.__onPyEvent({to_js_literal({'type': type_, **data})})"
        try:
            with self._lock:
                window.evaluate_js(script)
        except Exception:  # noqa: BLE001
            log.exception("Gagal mengirim event %s ke UI", type_)
