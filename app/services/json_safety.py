from __future__ import annotations

import json
import math
from collections.abc import Mapping
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi.responses import JSONResponse


def json_safe(value: Any) -> Any:
    """Return a strict-JSON-compatible copy of a nested scientific result.

    Numerical fitting code may legitimately use NaN or +/-Infinity internally to
    mark a failed trial or an undefined relative change.  JSON used by browsers
    does not allow these values.  They are represented as ``null`` at the API and
    persistence boundary, while the accompanying status/error fields remain
    available to explain why a value is missing.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        return float(value)

    # NumPy scalar/array support without making NumPy a hard dependency of this
    # small boundary module.
    item = getattr(value, "item", None)
    if callable(item):
        try:
            converted = item()
        except (TypeError, ValueError):
            converted = value
        if converted is not value:
            return json_safe(converted)

    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            return json_safe(tolist())
        except (TypeError, ValueError):
            pass

    if isinstance(value, Mapping):
        return {str(key): json_safe(item_value) for key, item_value in value.items()}

    if isinstance(value, (list, tuple, set, frozenset)):
        return [json_safe(item_value) for item_value in value]

    if isinstance(value, Enum):
        return json_safe(value.value)

    if isinstance(value, Path):
        return str(value)

    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return json_safe(model_dump())

    return value


def strict_json_bytes(content: Any, *, indent: int | None = None) -> bytes:
    separators = None if indent is not None else (",", ":")
    return json.dumps(
        json_safe(content),
        ensure_ascii=False,
        allow_nan=False,
        indent=indent,
        separators=separators,
    ).encode("utf-8")


class StrictJSONResponse(JSONResponse):
    """Default API response that never crashes on non-finite fit diagnostics."""

    def render(self, content: Any) -> bytes:
        return strict_json_bytes(content)
