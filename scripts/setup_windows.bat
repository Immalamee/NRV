@echo off
setlocal
cd /d %~dp0\..

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found in PATH.
  echo Install Python 3.11 or 3.12 and enable "Add Python to PATH".
  pause
  exit /b 1
)

if not exist .venv (
  echo [1/3] Creating virtual environment...
  python -m venv .venv
)

call .venv\Scripts\activate.bat
if errorlevel 1 (
  echo [ERROR] Failed to activate .venv
  pause
  exit /b 1
)

echo [2/3] Updating pip...
python -m pip install --upgrade pip
if errorlevel 1 goto :failed

echo [3/3] Installing dependencies...
python -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo Setup complete.
echo Start with: scripts\run_dev.bat
pause
exit /b 0

:failed
echo.
echo [ERROR] Installation failed. See messages above.
pause
exit /b 1
