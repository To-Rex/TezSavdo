@echo off
rem MXBridge — ishga tushirish (cmd / ikki marta bosish uchun).
rem   run.cmd              dastur oynasi
rem   run.cmd check        server va terminal aloqasini tekshirish
rem   run.cmd run          oynasiz (konsolda jurnal)
rem   run.cmd probe 192.168.1.64 admin parol
rem   run.cmd events 192.168.1.64 admin parol
rem   run.cmd install-service      (administrator sifatida)
rem   run.cmd remove-service
rem   run.cmd version
rem Boshqa argumentlar to'g'ridan-to'g'ri MXBridge.exe ga o'tadi: run.cmd --ui --server https://...

setlocal
set "HERE=%~dp0"
set "EXE=%HERE%dist\MXBridge.exe"
if not exist "%EXE%" (
    echo Topilmadi: %EXE%
    echo Avval yig'ing:  powershell -ExecutionPolicy Bypass -File "%HERE%build.ps1"
    exit /b 1
)

set "MODE=%~1"
if "%MODE%"=="" (
    start "" "%EXE%"
    exit /b 0
)
shift

if /i "%MODE%"=="window"  ( start "" "%EXE%" & exit /b 0 )
if /i "%MODE%"=="browser" ( start "" "%EXE%" --ui & exit /b 0 )
if /i "%MODE%"=="tray"    ( start "" "%EXE%" --tray & exit /b 0 )
if /i "%MODE%"=="run"     ( "%EXE%" --run & exit /b %ERRORLEVEL% )
if /i "%MODE%"=="check"   ( "%EXE%" --check & exit /b %ERRORLEVEL% )
if /i "%MODE%"=="discover" ( "%EXE%" --discover & exit /b %ERRORLEVEL% )
if /i "%MODE%"=="version" ( "%EXE%" --version & exit /b %ERRORLEVEL% )
if /i "%MODE%"=="install-service" ( "%EXE%" --install-service & exit /b %ERRORLEVEL% )
if /i "%MODE%"=="remove-service"  ( "%EXE%" --remove-service & exit /b %ERRORLEVEL% )

if /i "%MODE%"=="probe" (
    "%EXE%" --probe %1 --login %2 --password %3 & exit /b %ERRORLEVEL%
)
if /i "%MODE%"=="events" (
    "%EXE%" --events %1 --login %2 --password %3 & exit /b %ERRORLEVEL%
)

rem Noma'lum rejim — argumentlarni o'zidek uzatamiz
"%EXE%" %MODE% %*
exit /b %ERRORLEVEL%
