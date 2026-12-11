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

".venv\Scripts\python.exe" -m app.main %*
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo YT Clipper gagal dijalankan. Lihat pesan di atas.
pause
exit /b 1
