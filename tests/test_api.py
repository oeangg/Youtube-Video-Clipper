from pathlib import Path

from app.api import Api
from app.main import ui_index


def test_ping_returns_pong():
    res = Api().ping()
    assert res["ok"] is True
    assert res["message"] == "pong"


def test_ui_index_exists():
    assert ui_index().exists()
    assert ui_index().parent == Path(__file__).resolve().parent.parent / "ui"
