#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f .venv-nrv/bin/activate ]]; then
  echo "Virtual environment not found. Run scripts/setup_linux.sh first."
  exit 1
fi
source .venv-nrv/bin/activate
export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen3.5:9b}"
python run.py
