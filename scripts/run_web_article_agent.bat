@echo off
setlocal
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment not found. Run scripts\setup_windows.bat first.
  exit /b 1
)
if "%OLLAMA_MODEL%"=="" set OLLAMA_MODEL=qwen3.5:9b
if "%~1"=="" (
  echo Usage: scripts\run_web_article_agent.bat "research objective"
  echo Example: scripts\run_web_article_agent.bat "global optical model potential systematics elastic scattering"
  exit /b 2
)
".venv\Scripts\python.exe" tools\web_article_agent.py "%~1" --mode fast --rounds 1 --max-articles 35 --max-llm-articles 8 --limit-per-query 8 --sources openalex,crossref
endlocal
