# MXBridge — ishga tushirish skripti (Windows PowerShell)
#
#   .\run.ps1                  # dastur oynasi (standart) — konsol yopiladi, oyna qoladi
#   .\run.ps1 -Mode browser    # panel brauzerda
#   .\run.ps1 -Mode tray       # tray ikonkasi bilan
#   .\run.ps1 -Mode run        # oynasiz (NSSM / xizmat uchun) — konsolda jurnal ko'rinadi
#   .\run.ps1 -Mode check      # server va terminal aloqasini tekshirish
#   .\run.ps1 -Mode discover   # tarmoqdagi terminallarni qidirish (SADP)
#   .\run.ps1 -Mode probe   -Target 192.168.1.64 -Login admin -Password ...
#   .\run.ps1 -Mode events  -Target 192.168.1.64 -Login admin -Password ...
#   .\run.ps1 -Mode install-service   # administrator sifatida
#   .\run.ps1 -Mode remove-service
#   .\run.ps1 -Mode version
#   .\run.ps1 -Mode window -Attach    # konsolni ushlab turish (jurnal ko'rinadi)
#
# `-Extra` bilan qo'shimcha argumentlar: .\run.ps1 -Mode window -Extra '--server','https://...'

param(
    [ValidateSet('window', 'browser', 'tray', 'run', 'check', 'discover', 'version', 'probe', 'events', 'install-service', 'remove-service')]
    [string]$Mode = 'window',
    [string]$Target = '',
    [string]$Login = 'admin',
    [string]$Password = '',
    [int]$Port = 80,
    [string]$Server = '',
    [switch]$Attach,
    [string[]]$Extra = @()
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $here 'dist\MXBridge.exe'

if (-not (Test-Path $exe)) {
    Write-Host "Topilmadi: $exe" -ForegroundColor Red
    Write-Host "Avval yig'ing:  .\build.ps1" -ForegroundColor Yellow
    exit 1
}

# Ishlab turgan nusxa bo'lsa — ikkinchi dvigatel ochilmaydi, oyna unga ulanadi (bridge/instance.py).
[string[]]$argsList = @(switch ($Mode) {
    'window'          { @('--desktop') }
    'browser'         { @('--ui') }
    'tray'            { @('--tray') }
    'run'             { @('--run') }
    'check'           { @('--check') }
    'discover'        { @('--discover') }
    'version'         { @('--version') }
    'probe'           { @('--probe', $Target, '--login', $Login, '--password', $Password, '--port', "$Port") }
    'events'          { @('--events', $Target, '--login', $Login, '--password', $Password, '--port', "$Port") }
    'install-service' { @('--install-service') }
    'remove-service'  { @('--remove-service') }
})

if ($Mode -in @('probe', 'events') -and -not $Target) {
    Write-Host "-Mode $Mode uchun -Target manzil kerak, masalan: -Target 192.168.1.64" -ForegroundColor Red
    exit 1
}
if ($Server) { $argsList += @('--server', $Server) }
$argsList += $Extra

# Oynali rejimlar — konsolni bo'shatish uchun alohida jarayonda (faqat -Attach bilan kutadi)
$detached = $Mode -in @('window', 'browser', 'tray') -and -not $Attach
if ($detached) {
    Start-Process -FilePath $exe -ArgumentList $argsList -WorkingDirectory $here | Out-Null
    Write-Host "MXBridge ishga tushirildi ($Mode)." -ForegroundColor Green
    Write-Host "Jurnal: $env:PROGRAMDATA\MXBridge\mxbridge.log"
    exit 0
}

Write-Host "MXBridge ($Mode)..." -ForegroundColor Cyan
& $exe @argsList
exit $LASTEXITCODE
