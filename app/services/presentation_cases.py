from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import APP_ROOT
from app.services.dataset_frame import canonical_dataset_frame

_CASES_PATH = APP_ROOT / "example_data" / "presentation_reactions.json"


def _load() -> list[dict[str, Any]]:
    if not _CASES_PATH.exists():
        return []
    payload = json.loads(_CASES_PATH.read_text(encoding="utf-8"))
    return list(payload.get("cases") or [])


def list_presentation_cases() -> list[dict[str, Any]]:
    return [
        {key: value for key, value in item.items() if key != "points"}
        | {"points_count": len(item.get("points") or []), "demo_only": True}
        for item in _load()
    ]


def presentation_case(case_id: str) -> dict[str, Any] | None:
    item = next((row for row in _load() if str(row.get("id")) == str(case_id)), None)
    if not item:
        return None
    raw = {
        **item,
        "title": f"Presentation case: {item.get('label')}",
        "reaction": f"{item.get('projectile')} + {item.get('target')}",
        "quality": {"experimental": False, "demo_only": True},
        "metadata": {
            "presentation_case": True,
            "warning": "Built-in deterministic demonstration data; not EXFOR and not a published experiment.",
            "source_angle_frame": "cm",
            "source_value_frame": "cm",
        },
        "provenance": {"source": "presentation_demo", "source_id": item.get("id")},
    }
    return canonical_dataset_frame(
        raw,
        projectile=str(item.get("projectile")),
        target=str(item.get("target")),
        reaction_type="elastic",
        energy_mev=float(item.get("energy_mev")),
        source="presentation_demo",
        source_id=str(item.get("id")),
    )
