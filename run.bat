@echo off
REM OpenStick Linux Installer launcher for Windows
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
chcp 65001 >nul 2>&1

where uv >nul 2>nul
if %ERRORLEVEL% equ 0 (
    REM uv syncs dependencies and provisions Python automatically on first run
    uv run main.py %*
    goto :end
)

echo.
echo ========================================================
echo [!] uv was not detected on your system.
echo.
echo Install uv by running this in PowerShell:
echo   powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
echo.
echo Then close and reopen this window and run it again.
echo ========================================================
echo.

:end
pause
