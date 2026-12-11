from __future__ import annotations

import logging
import threading
import time
from typing import Any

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
    if energy <= 0:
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
        if WORKSPACE_PATH.exists():
            try:
                stored = read_object(WORKSPACE_PATH)
                if stored is not None:
                    return {**_normalize(stored), "updated_at": stored.get("updated_at")}
            except (ValueError, TypeError, OverflowError):
                logging.getLogger(__name__).debug("Настройки рабочей области", exc_info=True)
        value = {**_normalize(_DEFAULT), "updated_at": int(time.time())}
        write_object(WORKSPACE_PATH, value)
        return value


def update_workspace(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        current = get_workspace()
        merged = {**current, **payload}
        value = {**_normalize(merged), "updated_at": int(time.time())}
        write_object(WORKSPACE_PATH, value)
        return value


def select_dataset(dataset_frame_id: str | None) -> dict[str, Any]:
    return update_workspace({"dataset_frame_id": dataset_frame_id or None})
