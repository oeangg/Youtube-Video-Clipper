<#
.SYNOPSIS
  Build YT Clipper untuk Windows: fetch_binaries -> test -> PyInstaller -> Inno Setup.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
  powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -SkipFetch -SkipTests
  powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -SkipInstaller

.NOTES
  Hasil:
    dist\YTClipper\YTClipper.exe                    (versi portable / onedir)
    dist\installer\YTClipper-Setup-<versi>.exe       (installer)
#>
[CmdletBinding()]
param(
    [switch]$SkipFetch,      # pakai binary yang sudah ada di bin\ (fetch tetap jalan kalau ada yang hilang)
    [switch]$SkipTests,
    [switch]$SkipInstaller,  # berhenti setelah PyInstaller
    [string]$PythonLauncher = "py",
    [string]$PythonVersion = "3.12"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Perintah gagal (exit $LASTEXITCODE): $Exe $($Arguments -join ' ')"
    }
}

$sw = [Diagnostics.Stopwatch]::StartNew()

# ------------------------------------------------------------------ 1. virtualenv
Step "Virtualenv & dependensi"
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Invoke-Checked $PythonLauncher @("-$PythonVersion", "-m", "venv", ".venv")
}
Invoke-Checked $Py @("-m", "pip", "install", "--disable-pip-version-check", "-q",
                     "-r", "requirements.txt", "-r", "requirements-build.txt")
$Version = (& $Py -c "import app; print(app.__version__)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $Version) { throw "Gagal membaca versi dari app/__init__.py" }
Write-Host "Versi: $Version"

# ------------------------------------------------------------------ 2. binary
$Needed = @("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")
$Missing = @($Needed | Where-Object { -not (Test-Path (Join-Path $Root "bin\$_")) })
if (-not $SkipFetch -or $Missing.Count -gt 0) {
    Step "Download binary terbaru (yt-dlp, ffmpeg, ffprobe, deno)"
    Invoke-Checked $Py @("scripts\fetch_binaries.py")
} else {
    Step "Pakai binary yang sudah ada di bin\"
}

# ------------------------------------------------------------------ 3. test
if (-not $SkipTests) {
    Step "Menjalankan test"
    Invoke-Checked $Py @("-m", "pytest", "-q")
}

# ------------------------------------------------------------------ 4. PyInstaller
Step "PyInstaller (onedir, tanpa console)"
Invoke-Checked $Py @("-m", "PyInstaller", "--noconfirm", "--clean", "packaging\yt-clipper.spec",
                     "--distpath", "dist", "--workpath", "build\pyinstaller")
$Exe = Join-Path $Root "dist\YTClipper\YTClipper.exe"
if (-not (Test-Path $Exe)) { throw "PyInstaller tidak menghasilkan $Exe" }
foreach ($b in $Needed) {
    if (-not (Test-Path (Join-Path $Root "dist\YTClipper\_internal\bin\$b"))) { throw "$b tidak ikut dibundel" }
}
$SizeMB = [math]::Round(((Get-ChildItem "dist\YTClipper" -Recurse | Measure-Object Length -Sum).Sum / 1MB), 0)
Write-Host "OK: $Exe ($SizeMB MB)"

if ($SkipInstaller) {
    Write-Host ""
    Write-Host "Selesai tanpa installer dalam $([int]$sw.Elapsed.TotalSeconds) detik." -ForegroundColor Green
    exit 0
}

# ------------------------------------------------------------------ 5. Inno Setup
Step "Inno Setup"
$Iscc = (Get-Command "ISCC.exe" -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $Candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $Iscc = $Candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}
if (-not $Iscc) {
    throw "ISCC.exe (Inno Setup 6) tidak ditemukan. Install dari https://jrsoftware.org/isdl.php " +
          "atau: winget install JRSoftware.InnoSetup  (atau jalankan dengan -SkipInstaller)"
}
Invoke-Checked $Iscc @("/Qp", "/DAppVersion=$Version", "packaging\installer.iss")
$Setup = Join-Path $Root "dist\installer\YTClipper-Setup-$Version.exe"
if (-not (Test-Path $Setup)) { throw "Installer tidak ditemukan: $Setup" }
$SetupMB = [math]::Round((Get-Item $Setup).Length / 1MB, 1)

Write-Host ""
Write-Host "Selesai dalam $([int]$sw.Elapsed.TotalSeconds) detik." -ForegroundColor Green
Write-Host "  Portable : $Exe"
Write-Host "  Installer: $Setup ($SetupMB MB)"
