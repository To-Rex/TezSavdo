# MXBridge — yig'ish skripti (Windows PowerShell)
#
#   .\build.ps1
#
# Natija: .\dist\MXBridge.exe — bitta fayl, desktop dastur (konsol yo'q).
# Kerak: uv (https://docs.astral.sh/uv/), internet (paketlar bir marta yuklanadi).

param(
    [switch]$Clean   # build/ va dist/ ni avval o'chirish
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv topilmadi. O'rnatish: winget install astral-sh.uv" -ForegroundColor Red
    exit 1
}

if ($Clean) {
    Write-Host "Tozalanmoqda: build\, dist\ ..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force .\build, .\dist -ErrorAction SilentlyContinue
}

Write-Host "[1/2] Bog'liqliklar (desktop + tray + pywin32)..." -ForegroundColor Cyan
uv sync --extra all --extra windows
if ($LASTEXITCODE -ne 0) { Write-Host "uv sync yiqildi" -ForegroundColor Red; exit $LASTEXITCODE }

Write-Host "[2/2] PyInstaller..." -ForegroundColor Cyan
uv run --with pyinstaller==6.16.0 pyinstaller mxbridge.spec --noconfirm
if ($LASTEXITCODE -ne 0) { Write-Host "PyInstaller yiqildi" -ForegroundColor Red; exit $LASTEXITCODE }

$exe = Join-Path $here 'dist\MXBridge.exe'
if (-not (Test-Path $exe)) { Write-Host "dist\MXBridge.exe yaratilmadi" -ForegroundColor Red; exit 1 }

$mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host ""
Write-Host "Tayyor: dist\MXBridge.exe ($mb MB)" -ForegroundColor Green
Write-Host "Ishga tushirish: .\run.ps1   (yoki .\run.ps1 -Mode check)"
