@echo off
setlocal enabledelayedexpansion

title IPTV Pro - Professional IPTV Player

:: Display welcome message
echo.
echo ================================================
echo   IPTV Pro - Professional IPTV Player
echo ================================================
echo.
echo This application provides:
echo   * Hardware-accelerated video playback (MPV/VLC)
echo   * Automatic playlist updates (background threads)
echo   * Favorites management with visual indicators
echo   * Watch history and EPG integration
echo.

:: Check for virtual environment
if exist "venv\Scripts\python.exe" (
    echo Using virtual environment: venv
    call venv\Scripts\activate.bat
) else if exist ".venv\Scripts\python.exe" (
    echo Using virtual environment: .venv  
    call .venv\Scripts\activate.bat
)

:: Run main.py with any arguments passed
if "%~1"=="" (
    python "main.py"
) else (
    python "main.py" %*
)

endlocal
