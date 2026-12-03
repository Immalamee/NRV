"""Paths owned by the integration, independent of the NRV application."""
import os
from pathlib import Path
PROJECT_ROOT=Path(os.getenv('NRV_OPTICMOD_HOME',str(Path(__file__).resolve().parent.parent))).expanduser().resolve()
STORAGE_ROOT=Path(os.getenv('NRV_STORAGE_ROOT',str(PROJECT_ROOT/'app'/'storage'))).expanduser().resolve()
