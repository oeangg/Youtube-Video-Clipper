@echo off
REM Jalankan YT Clipper dari source (Windows). Tambahkan --debug untuk DevTools.
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
    echo Membuat virtualenv .venv ...
    py -3.12 -m venv .venv || exit /b 1
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1
)
".venv\Scripts\python.exe" -m app.main %*
