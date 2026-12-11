import json
import logging
import time
from pathlib import Path
from typing import Any


def read_cache(path: Path, max_age_seconds: int = 7 * 86400) -> Any | None:
    try:
        if time.time() - path.stat().st_mtime > max_age_seconds:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None


def write_cache(path: Path, payload: Any) -> None:
    try:
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except (OSError, TypeError, ValueError, RecursionError):
        logging.getLogger(__name__).debug("Запись справочного кэша", exc_info=True)
