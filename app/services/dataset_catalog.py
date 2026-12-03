from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from app.config import KB_ROOT
from app.services.dataset_frame import canonical_dataset_frame, normalize_dataset_observable
from app.services.kb_store import PATHS, _append, _read, append_dataset_frame
from app.services.workspace import select_dataset

EVENTS = KB_ROOT / "datasets" / "dataset_events.jsonl"


def _particle(frame: dict[str, Any], key: str) -> str:
    value = frame.get(key) or {}
    if isinstance(value, dict):
        return str(value.get("normalized") or value.get("compact") or value.get("raw") or "")
    return str(value or "")


def _states() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for event in _read(EVENTS, 0):
        ident = str(event.get("dataset_id") or "")
        if ident:
            out.setdefault(ident, {}).update(event)
    return out


def quality_score(frame: dict[str, Any]) -> dict[str, Any]:
    points = frame.get("points") or []
    q = frame.get("quality") or {}
    uncertainty_count = sum(
        1 for point in points
        if point.get("uncertainty") is not None or point.get("error") is not None
    )
    has_uncertainty = bool(q.get("has_uncertainty") or uncertainty_count)
    score = 0.0
    score += min(len(points), 30) * 1.5
    if has_uncertainty:
        score += 20
    if q.get("experimental"):
        score += 20
    if frame.get("reference") or frame.get("source_id"):
        score += 10
    if frame.get("energy_mev") is not None:
        score += 5
    if _particle(frame, "projectile") and _particle(frame, "target"):
        score += 5
    if q.get("demo_only"):
        score = min(score, 20)
    score = max(0, min(100, round(score)))

    label = "high" if score >= 75 else "medium" if score >= 45 else "low"
    label_ru = "высокое" if score >= 75 else "среднее" if score >= 45 else "низкое"
    reasons: list[str] = []
    reasons_ru: list[str] = []
    if len(points) >= 20:
        reasons.append("sufficient angular coverage")
        reasons_ru.append("достаточно точек")
    elif points:
        reasons.append("limited number of points")
        reasons_ru.append("мало точек")
    if has_uncertainty:
        reasons.append(f"uncertainties for {uncertainty_count}/{len(points)} points")
        reasons_ru.append(f"погрешности для {uncertainty_count}/{len(points)} точек")
    else:
        reasons.append("uncertainties are unavailable")
        reasons_ru.append("погрешности отсутствуют")
    if q.get("experimental"):
        reasons.append("experimental provenance")
        reasons_ru.append("экспериментальное происхождение")
    if q.get("demo_only"):
        reasons.append("synthetic demonstration dataset")
        reasons_ru.append("учебный синтетический набор")
    if frame.get("reference") or frame.get("source_id"):
        reasons.append("traceable source")
        reasons_ru.append("есть трассируемый источник")
    return {
        "score": score,
        "label": label,
        "label_ru": label_ru,
        "reasons": reasons,
        "reasons_ru": reasons_ru,
        "uncertainty_count": uncertainty_count,
        "uncertainty_fraction": uncertainty_count / max(1, len(points)),
        "policy": "score combines point count, uncertainty coverage, experimental provenance, energy, identified participants and source traceability",
        "policy_ru": "оценка учитывает число точек, покрытие погрешностями, экспериментальное происхождение, энергию, участников реакции и источник",
    }


def fingerprint(frame: dict[str, Any]) -> str:
    points = frame.get("points") or []
    compact = [
        _particle(frame, "projectile").lower(), _particle(frame, "target").lower(),
        str(frame.get("reaction_type") or ""), str(round(float(frame.get("energy_mev") or 0), 4)),
        str(frame.get("observable") or ""),
        ";".join(f"{float(p.get('angle_deg',0)):.4g}:{float(p.get('value',0)):.6g}" for p in points),
    ]
    return hashlib.sha1("|".join(compact).encode()).hexdigest()


def provenance(frame: dict[str, Any]) -> list[dict[str, Any]]:
    chain = [{"этап": "источник", "значение": frame.get("source") or "не указан"}]
    if frame.get("source_id"):
        chain.append({"этап": "идентификатор источника", "значение": frame["source_id"]})
    if frame.get("reference"):
        chain.append({"этап": "публикация", "значение": frame["reference"]})
    if frame.get("saved_at"):
        chain.append({"этап": "добавление в NRV", "значение": frame["saved_at"]})
    return chain


def list_datasets(*, query: str = "", projectile: str = "", target: str = "", reaction_type: str = "", status: str = "active", limit: int = 500) -> dict[str, Any]:
    states = _states()
    items = []
    query_l = query.strip().lower()
    for stored_frame in _read(PATHS["datasets"], 0):
        frame = normalize_dataset_observable(stored_frame)
        ident = str(frame.get("id") or "")
        state = states.get(ident, {})
        item_status = state.get("status", "active")
        if status and status != "all" and item_status != status:
            continue
        hay = " ".join([ident, str(frame.get("reaction") or ""), str(frame.get("source") or ""), str(frame.get("reference") or "")]).lower()
        if query_l and query_l not in hay:
            continue
        if projectile and projectile.lower() not in _particle(frame, "projectile").lower():
            continue
        if target and target.lower() not in _particle(frame, "target").lower():
            continue
        if reaction_type and str(frame.get("reaction_type") or "").lower() != reaction_type.lower():
            continue
        items.append({**frame, "catalog_status": item_status, "catalog_event": state or None, "quality_summary": quality_score(frame), "fingerprint": fingerprint(frame), "provenance_chain": provenance(frame)})
    groups: dict[str, list[str]] = {}
    for item in items:
        groups.setdefault(item["fingerprint"], []).append(item["id"])
    duplicates = [ids for ids in groups.values() if len(ids) > 1]
    return {"items": items[:limit], "total": len(items), "duplicate_groups": duplicates}


def set_status(dataset_id: str, status: str, note: str = "") -> dict[str, Any]:
    if status not in {"active", "archived", "deleted"}:
        raise ValueError("Неподдерживаемый статус набора данных.")
    event = _append(EVENTS, {"dataset_id": dataset_id, "status": status, "note": note, "event": "status_changed"})
    if status == "deleted":
        current = None
        try:
            from app.services.workspace import get_workspace
            current = get_workspace()
        except Exception:
            pass
        if current and current.get("dataset_frame_id") == dataset_id:
            select_dataset(None)
    return event


def select(dataset_id: str | None) -> dict[str, Any]:
    return select_dataset(dataset_id)


def merge(dataset_ids: list[str], *, title: str | None = None) -> dict[str, Any]:
    wanted = set(dataset_ids)
    frames = [f for f in _read(PATHS["datasets"], 0) if str(f.get("id")) in wanted]
    if len(frames) < 2:
        raise ValueError("Для объединения нужно выбрать минимум два набора.")
    base = dict(frames[0])
    points: list[dict[str, Any]] = []
    series: list[dict[str, Any]] = []
    for index, frame in enumerate(frames, 1):
        series_id = str(frame.get("id") or f"series-{index}")
        series.append({
            "series_id": series_id,
            "dataset_id": frame.get("id"),
            "source": frame.get("source"),
            "source_id": frame.get("source_id"),
            "reference": frame.get("reference"),
            "energy_mev": frame.get("energy_mev"),
            "points_count": len(frame.get("points") or []),
        })
        for point in frame.get("points") or []:
            points.append({**point, "series_id": series_id, "source_dataset_id": frame.get("id")})
    base.pop("id", None)
    base["points"] = sorted(points, key=lambda x: (str(x.get("series_id")), float(x.get("angle_deg", 0))))
    base["source"] = "merged_catalog"
    base["source_id"] = "+".join(dataset_ids)
    base["reference"] = title or "Объединённый набор NRV"
    base["metadata"] = {
        **(base.get("metadata") or {}),
        "merged_from": dataset_ids,
        "series": series,
        "merge_policy": "preserve_source_series",
        "note": "Точки исходных наборов сохранены раздельными сериями для визуального сравнения.",
    }
    result = append_dataset_frame(base, source="merged_catalog")
    for ident in dataset_ids:
        set_status(ident, "archived", "Объединён в новый набор")
    return result
