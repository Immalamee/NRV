@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "NRV_RELEASE_VERSION="
if exist "%~dp0VERSION" set /p "NRV_RELEASE_VERSION="<"%~dp0VERSION"
if not defined NRV_RELEASE_VERSION (
    echo [NRV] ERROR: VERSION is missing or empty.
    exit /b 2
)
if /i "%~1"=="--version" (
    echo %NRV_RELEASE_VERSION%
    exit /b 0
)
title NRV Launcher %NRV_RELEASE_VERSION%

where powershell.exe >nul 2>nul
if errorlevel 1 (
    echo.
    echo [NRV] ERROR: powershell.exe was not found.
    echo [NRV] Open PowerShell manually in this folder and run START_NRV.ps1.
    echo.
    pause
    exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0START_NRV.ps1"
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo [NRV] Launcher finished with error code %RC%.
    echo [NRV] See the newest file in app\storage\logs\launcher_*.log
    echo.
    pause
)

endlocal & exit /b %RC%
