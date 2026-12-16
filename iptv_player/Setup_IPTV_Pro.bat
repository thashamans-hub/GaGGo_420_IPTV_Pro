@echo off
title IPTV Pro - Automatisk Installation
cd /d "%~dp0"
echo ==================================================
echo   IPTV PRO - MADE BY GAGGO
echo ==================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [1/4] Python saknas - installerar Python automatiskt via Windows winget...
    winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    set "PATH=%LocalAppData%\Programs\Python\Python312;%LocalAppData%\Programs\Python\Python312\Scripts;%PATH%"
) else (
    echo [1/4] Python hittades!
)

if not exist "C:\Program Files\VideoLAN\VLC\libvlc.dll" (
    echo [2/4] VLC 64-bit saknas - installerar VLC automatiskt via Windows winget...
    winget install -e --id VideoLAN.VLC --architecture x64 --silent --accept-package-agreements --accept-source-agreements
) else (
    echo [2/4] VLC 64-bit hittades!
)

echo [3/4] Installerar IPTV Pro-paket...
if not exist .venv (
    python -m venv .venv
)
.venv\Scripts\python.exe -m pip install --upgrade pip >nul 2>nul
.venv\Scripts\pip.exe install -r requirements.txt

echo [4/4] Skapar skrivbordsgenvagen "IPTV Pro"...
powershell -NoProfile -Command " = New-Object -ComObject WScript.Shell;  = .CreateShortcut([Environment]::GetFolderPath('Desktop') + '\IPTV Pro.lnk'); .TargetPath = '%~dp0.venv\Scripts\pythonw.exe'; .Arguments = 'app_entry.py'; .WorkingDirectory = '%~dp0'; .Save()"

echo.
echo Klart! Startar IPTV Pro...
start "" "%~dp0.venv\Scripts\pythonw.exe" app_entry.py
exit

