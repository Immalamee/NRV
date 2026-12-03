@echo off
setlocal
cd /d %~dp0\..
if not exist .venv\Scripts\activate.bat (
  echo Virtual environment not found. Run scripts\setup_windows.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
if "%OLLAMA_MODEL%"=="" set OLLAMA_MODEL=qwen3.5:9b
if "%~1"=="" (
  echo Usage: scripts\run_article_harvester.bat "C:\path\to\articles"
  pause
  exit /b 1
)
python tools\article_harvester.py "%~1"
pause
