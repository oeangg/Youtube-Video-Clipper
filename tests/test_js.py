"""Jalankan unit test JavaScript (ui/lib) lewat Node kalau tersedia."""

import shutil
import subprocess
from pathlib import Path

import pytest

JS_DIR = Path(__file__).parent / "js"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js tidak terpasang")
def test_js_logic():
    files = sorted(str(p) for p in JS_DIR.glob("*.test.cjs"))
    res = subprocess.run(["node", "--test", *files], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=120)
    failures = [line for line in res.stdout.splitlines() if "✖" in line or "not ok" in line]
    assert res.returncode == 0, "\n".join(failures) or res.stdout + res.stderr
