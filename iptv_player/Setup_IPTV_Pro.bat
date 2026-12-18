@echo off
setlocal
title IPTV Pro - Automatisk Installation
cd /d "%~dp0"
echo ==================================================
echo   IPTV PRO - MADE BY GAGGO
echo ==================================================
echo.

rem V34: pick a real, PyQt5-compatible interpreter. The Windows Store
rem alias python.exe is a 0-byte stub and must never be used, and the
rem newest Python may not have PyQt5 wheels yet - prefer py -3.13.
set "PYCMD="
where py >nul 2>nul
if not errorlevel 1 (
    py -3.13 --version >nul 2>nul
    if not errorlevel 1 set "PYCMD=py -3.13"
)
if not defined PYCMD (
    where py >nul 2>nul
    if not errorlevel 1 set "PYCMD=py -3"
)
if not defined PYCMD (
    python --version >nul 2>nul
    if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD (
    echo [1/4] Ingen fungerande Python hittades - installerar Python 3.12 via winget...
    winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    set "PATH=%LocalAppData%\Programs\Python\Python312;%LocalAppData%\Programs\Python\Python312\Scripts;%PATH%"
    set "PYCMD=python"
) else (
    echo [1/4] Python hittades: %PYCMD%
)

if not exist "C:\Program Files\VideoLAN\VLC\libvlc.dll" (
    echo [2/4] VLC 64-bit saknas - installerar VLC automatiskt via winget...
    winget install -e --id VideoLAN.VLC --architecture x64 --silent --accept-package-agreements --accept-source-agreements
) else (
    echo [2/4] VLC 64-bit hittades!
)

echo [3/4] Installerar IPTV Pro-paket...
if not exist .venv (
    %PYCMD% -m venv .venv
)
if not exist .venv\Scripts\python.exe (
    echo [FEL] Kunde inte skapa .venv - avbryter utan att ljuga om resultatet.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip >nul 2>nul
.venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo [FEL] Paketinstallationen misslyckades - se felmeddelandet ovan.
    pause
    exit /b 1
)

echo [4/4] Skapar skrivbordsgenvagen "IPTV Pro"...
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\IPTV Pro.lnk'); $s.TargetPath = '%~dp0.venv\Scripts\pythonw.exe'; $s.Arguments = 'app_entry.py'; $s.WorkingDirectory = '%~dp0'; $s.Save()"

echo.
echo Klart! Startar IPTV Pro...
start "" "%~dp0.venv\Scripts\pythonw.exe" app_entry.py
exit
