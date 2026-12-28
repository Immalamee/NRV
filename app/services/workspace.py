from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any

from app.sessions import SERVER, private
from app.config import STORAGE_ROOT
from app.services.json_files import read_object, write_object
from app.services.nuclear_utils import parse_nucleus

WORKSPACE_DIR = STORAGE_ROOT / "workspace"
WORKSPACE_PATH = WORKSPACE_DIR / "current.json"
_LOCK = threading.RLock()

_DEFAULT = {
    "projectile": "n",
    "target": "Fe-56",
    "energy_mev": 5.0,
    "energy_frame": "lab",
    "channel": "elastic",
    "dataset_frame_id": None,
    "label": "Current system",
}


def _normalize(payload: dict[str, Any]) -> dict[str, Any]:
    projectile_raw = str(payload.get("projectile") or _DEFAULT["projectile"]).strip()
    target_raw = str(payload.get("target") or _DEFAULT["target"]).strip()
    projectile = parse_nucleus(projectile_raw)
    target = parse_nucleus(target_raw)
    if not projectile:
        raise ValueError(
            f"Could not recognize the projectile: {projectile_raw}. / Не удалось распознать налетающую частицу: {projectile_raw}"
        )
    if not target:
        raise ValueError(
            f"Could not recognize the target: {target_raw}. / Не удалось распознать мишень: {target_raw}"
        )
    try:
        energy = float(payload.get("energy_mev", _DEFAULT["energy_mev"]))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Energy must be a numeric value in MeV. / Энергия должна быть числом в МэВ."
        ) from exc
    if not math.isfinite(energy) or energy <= 0:
        raise ValueError("Energy must be greater than zero. / Энергия должна быть больше нуля.")
    energy_frame = (
        str(payload.get("energy_frame") or "lab").strip().lower().replace("/", "_").replace("-", "_")
    )
    energy_frame = {
        "laboratory": "lab",
        "e_a": "per_nucleon",
        "ea": "per_nucleon",
        "center_of_mass": "cm",
    }.get(energy_frame, energy_frame)
    if energy_frame not in {"lab", "cm", "per_nucleon"}:
        raise ValueError("Energy frame must be lab, cm, or per_nucleon. / Система энергии: lab, cm или E/A.")
    channel = str(payload.get("channel") or "elastic").strip().lower()
    aliases = {
        "упругое": "elastic",
        "elastic": "elastic",
        "неупругое": "inelastic",
        "inelastic": "inelastic",
        "синтез": "fusion",
        "fusion": "fusion",
        "захват": "capture",
        "capture": "capture",
        "перенос": "transfer",
        "transfer": "transfer",
        "распад": "decay",
        "decay": "decay",
    }
    channel = aliases.get(channel, channel or "elastic")
    return {
        "projectile": projectile.normalized,
        "projectile_card": projectile.as_dict(),
        "target": target.normalized,
        "target_card": target.as_dict(),
        "energy_mev": round(energy, 9),
        "energy_frame": energy_frame,
        "channel": channel,
        "dataset_frame_id": payload.get("dataset_frame_id") or None,
        "label": str(payload.get("label") or _DEFAULT["label"]),
    }


def get_workspace() -> dict[str, Any]:
    with _LOCK:
        path = private(WORKSPACE_PATH)
        if path.exists():
            try:
                stored = read_object(path)
                if SERVER and stored is None:
                    raise OSError("Unable to read workspace")
                if stored is not None:
                    return {
                        **(stored if SERVER else {}),
                        **_normalize(stored),
                        "updated_at": stored.get("updated_at"),
                    }
            except (ValueError, TypeError, OverflowError) as exc:
                if SERVER:
                    raise OSError("Invalid workspace data") from exc
                logging.getLogger(__name__).debug("Настройки рабочей области", exc_info=True)
        value = {**_normalize(_DEFAULT), "updated_at": int(time.time())}
        if SERVER:
            value.update(revision=0, series_ids=[], stitch_series=False)
        write_object(path, value)
        return value


def update_workspace(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        current = get_workspace()
        merged = {**current, **payload}
        value = {**_normalize(merged), "updated_at": int(time.time())}
        if SERVER:
            from fastapi import HTTPException
            from app.services.dataset_catalog import require_series

            base = payload.get("base", {})
            if any(
                current.get(k) != old and current.get(k) != payload[k]
                for k, old in base.items()
                if k in payload
            ):
                raise HTTPException(409, "Workspace changed in another tab. Reload to review.")
            value.update(
                series_ids=merged.get("series_ids", []),
                stitch_series=merged.get("stitch_series", False),
                revision=current.get("revision", 0) + 1,
            )
            require_series(
                value["series_ids"] + ([value["dataset_frame_id"]] if value["dataset_frame_id"] else [])
            )
        write_object(private(WORKSPACE_PATH), value)
        return value


def select_dataset(dataset_frame_id: str | None) -> dict[str, Any]:
    selection = {"dataset_frame_id": dataset_frame_id or None}
    if SERVER:
        selection.update(series_ids=[], stitch_series=False)
    return update_workspace(selection)
