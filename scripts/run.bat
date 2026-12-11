@echo off
REM Jalankan YT Clipper dari source (Windows). Tambahkan --debug untuk DevTools.
cd /d "%~dp0\.."

REM .venv bisa rusak kalau dibuat di komputer/folder lain (Python-nya tidak ada di sini).
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import webview" >nul 2>&1
    if errorlevel 1 (
        echo .venv rusak atau tidak lengkap, membuat ulang ...
        rmdir /s /q ".venv"
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo Membuat virtualenv .venv ...
    py -3.12 -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)

REM bin\ tidak ikut di Git: unduh yt-dlp, ffmpeg, ffprobe, deno kalau ada yang belum ada.
set NEED_BIN=
for %%B in (yt-dlp ffmpeg ffprobe deno) do if not exist "bin\%%B.exe" set NEED_BIN=1
if defined NEED_BIN (
    echo Mengunduh yt-dlp, ffmpeg, ffprobe, dan deno ke bin\ ^(sekali saja, sekitar 150-200 MB^) ...
    ".venv\Scripts\python.exe" scripts\fetch_binaries.py || goto :error
)

".venv\Scripts\python.exe" -m app.main %*
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo YT Clipper gagal dijalankan. Lihat pesan di atas.
pause
exit /b 1
