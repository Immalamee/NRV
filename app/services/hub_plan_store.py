"""Ключ плана зависит от сеанса и диалога, поэтому одного идентификатора плана недостаточно"""

import logging
import json
import re
from time import time
from uuid import uuid4

from app.sessions import private
from app.config import STORAGE_ROOT
from app.services.workflow_store import _json_safe


ROOT = STORAGE_ROOT / "hub_plans"
TTL = 86400
_last_cleanup = 0.0


def _path(owner, name):
    if not re.fullmatch(r"[0-9a-f]{64}", owner) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Invalid plan reference.")
    return private(ROOT) / owner / (name + ".json")


def read(owner, name):
    try:
        path = _path(owner, name)
        if time() - path.stat().st_mtime <= TTL:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version") == 1:
                return data
    except (OSError, ValueError):
        logging.getLogger(__name__).debug("Чтение плана", exc_info=True)
    return None


def write(owner, name, data):
    global _last_cleanup
    path = _path(owner, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        temp.write_text(
            json.dumps(_json_safe({"version": 1, **data}), ensure_ascii=False, allow_nan=False),
            encoding="utf-8",
        )
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    now = time()
    if now - _last_cleanup >= 3600:
        _last_cleanup = now
        for expired in private(ROOT).glob("*/*.json"):
            try:
                if now - expired.stat().st_mtime > TTL:
                    expired.unlink()
            except OSError:
                continue
