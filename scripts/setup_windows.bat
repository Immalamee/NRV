@echo off
setlocal
cd /d "%~dp0.."
set "PY=.venv-nrv\Scripts\python.exe"
if exist "%PY%" goto check
py -3.13 -V >nul 2>&1
if errorlevel 1 (
    python -c "import sys; sys.exit(sys.version_info[:2] != (3, 13))" || goto missing
    python -m venv .venv-nrv || exit /b 1
) else (
    py -3.13 -m venv .venv-nrv || exit /b 1
)
:check
"%PY%" -c "import sys,struct; sys.exit(sys.version_info[:2] != (3, 13) or struct.calcsize('P') != 8)" || goto missing
"%PY%" -m pip install -r requirements.lock.txt || exit /b 1
"%PY%" -m pip check || exit /b 1
set "NRV_STORAGE_ROOT=%CD%\app\storage"
"%PY%" -m scripts.setup_reference_data --example || exit /b 1
echo Ready. Run START_NRV.bat
exit /b 0

:missing
echo Python 3.13 x64 is required. Check Python and .venv-nrv.
exit /b 1
