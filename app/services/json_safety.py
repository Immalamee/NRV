from __future__ import annotations

import logging
import json
import math
from collections.abc import Mapping
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi.responses import JSONResponse


def json_safe(value: Any) -> Any:
    """В диагностике неудачного подбора бывают NaN и Inf
    В JSON на их месте будет null, причина отказа останется в статусе расчёта
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        return float(value)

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
            logging.getLogger(__name__).debug("Преобразование массива в JSON", exc_info=True)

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
    def render(self, content: Any) -> bytes:
        return strict_json_bytes(content)
