#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3.13 -m venv .venv-nrv
.venv-nrv/bin/python -m pip install -r requirements.lock.txt
.venv-nrv/bin/python -m pip check
.venv-nrv/bin/python -m scripts.setup_reference_data --example
