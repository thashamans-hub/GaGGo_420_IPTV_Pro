@echo off
REM IPTV Pro Launcher - Double-click to start the application
chcp 65001 >nul
title IPTV Pro Launcher

cd /d "%~dp0iptv_player"

echo ================================================
echo    IPTV Pro Channels Fetcher & Player
echo ================================================
echo.

if exist ".venv\Scripts\activate.bat" (
    echo Activating virtual environment...
    call .venv\Scripts\activate.bat
)

echo Starting IPTV Pro...
echo.
python gui_complete.py

if %ERRORLEVEL% EQU 0 (
    echo.
    echo Application started successfully!
) else (
    echo.
    echo ERROR: Failed to start the application.
    echo Please check for any error messages above.
    pause
)
