from __future__ import annotations

from app.services.json_safety import json_safe
from app.services.run_manager import create_run as _create_run


def _safe_create_run(*args, **kwargs):
    if "inputs" in kwargs:
        kwargs["inputs"] = json_safe(kwargs["inputs"])
    if "result" in kwargs:
        kwargs["result"] = json_safe(kwargs["result"])
    return json_safe(_create_run(*args, **kwargs))


def _run_reference(record: dict) -> dict:
    return json_safe({key: value for key, value in record.items() if key != "result"})
