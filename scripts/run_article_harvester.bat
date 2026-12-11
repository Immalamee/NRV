@echo off
setlocal
cd /d "%~dp0\.."
if not exist .venv-nrv\Scripts\python.exe (
  echo Virtual environment not found. Run scripts\setup_windows.bat first.
  pause
  exit /b 1
)
if "%OLLAMA_MODEL%"=="" set OLLAMA_MODEL=qwen3.5:9b
if "%~1"=="" (
  echo Usage: scripts\run_article_harvester.bat "C:\path\to\articles"
  pause
  exit /b 1
)
".venv-nrv\Scripts\python.exe" -m tools.article_harvester "%~1"
pause
