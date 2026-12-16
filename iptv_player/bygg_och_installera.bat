@echo off
title GaGGo 420 IPTV Pro v12.0 - 1-Click EXE Builder
cd /d "%~dp0"

set ICON_ARG=
if exist "gaggo420.ico" set ICON_ARG=--icon "gaggo420.ico" --add-data "gaggo420.ico;."

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onedir --windowed %ICON_ARG% --name "GaGGo_420_IPTV_Pro" --hidden-import "vlc" --hidden-import "sqlite3" --hidden-import "ssl" --hidden-import "urllib.request" --hidden-import "xml.etree.ElementTree" app_entry.py

if not exist "C:\GaGGo_420_IPTV_Pro" mkdir "C:\GaGGo_420_IPTV_Pro"
xcopy /E /I /Y "dist\GaGGo_420_IPTV_Pro\*" "C:\GaGGo_420_IPTV_Pro\" >nul
if exist "iptv.db" copy /Y "iptv.db" "C:\GaGGo_420_IPTV_Pro\iptv.db" >nul

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\GaGGo 420 IPTV Pro.lnk'); $s.TargetPath = 'C:\GaGGo_420_IPTV_Pro\GaGGo_420_IPTV_Pro.exe'; $s.WorkingDirectory = 'C:\GaGGo_420_IPTV_Pro'; $s.Save()"

echo KLART! Startar GaGGo_420_IPTV_Pro.exe...
start "" "C:\GaGGo_420_IPTV_Pro\GaGGo_420_IPTV_Pro.exe"