from __future__ import annotations

import logging
import hashlib
import json
import math
from typing import Any

from app.config import EXFOR_ENERGY_ABS_TOL_MEV, EXFOR_ENERGY_REL_TOL, KB_ROOT
from app.services.coordinate_systems import (
    canonicalize_angular_points,
    energy_from_cm,
    energy_to_cm,
    normalize_reference_frame,
)
from app.services.dataset_frame import (
    _legacy_exfor_absolute_scale,
    angular_cross_section_scale,
    angular_unit_scale,
    dataset_compatibility,
    infer_dataset_observable,
    normalize_dataset_observable,
    normalize_dataset_uncertainties,
)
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
        1 for point in points if point.get("uncertainty") is not None or point.get("error") is not None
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
        _particle(frame, "projectile").lower(),
        _particle(frame, "target").lower(),
        str(frame.get("reaction_type") or ""),
        str(round(float(frame.get("energy_mev") or 0), 4)),
        str(frame.get("observable") or ""),
        ";".join(f"{float(p.get('angle_deg', 0)):.4g}:{float(p.get('value', 0)):.6g}" for p in points),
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


def list_datasets(
    *,
    query: str = "",
    projectile: str = "",
    target: str = "",
    reaction_type: str = "",
    status: str = "active",
    limit: int = 500,
    calculation: bool = False,
) -> dict[str, Any]:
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
        hay = " ".join(
            [
                ident,
                str(frame.get("reaction") or ""),
                str(frame.get("source") or ""),
                str(frame.get("reference") or ""),
            ]
        ).lower()
        if query_l and query_l not in hay:
            continue
        if projectile and projectile.lower() not in _particle(frame, "projectile").lower():
            continue
        if target and target.lower() not in _particle(frame, "target").lower():
            continue
        if reaction_type and str(frame.get("reaction_type") or "").lower() != reaction_type.lower():
            continue
        item = {
            **frame,
            "catalog_status": item_status,
            "catalog_event": state or None,
            "quality_summary": quality_score(frame),
            "fingerprint": fingerprint(frame),
            "provenance_chain": provenance(frame),
        }
        if (
            calculation
            and len(items) < limit
            and str(frame.get("reaction_type") or "").lower() in ELASTIC_CHANNELS
        ):
            try:
                prepared = prepare_calculation_series(stored_frame)
                item["calculation_series"] = {
                    key: prepared[key]
                    for key in (
                        "points",
                        "observable",
                        "x_unit",
                        "y_unit",
                        "angle_frame",
                        "energy_lab_mev",
                        "normalization_key",
                        "absolute_points",
                    )
                }
            except ValueError:
                item["calculation_series"] = None
        items.append(item)
    groups: dict[str, list[str]] = {}
    for item in items:
        groups.setdefault(item["fingerprint"], []).append(item["id"])
    duplicates = [ids for ids in groups.values() if len(ids) > 1]
    return {"items": items[:limit], "total": len(items), "duplicate_groups": duplicates}


def set_status(dataset_id: str, status: str, note: str = "") -> dict[str, Any]:
    if status not in {"active", "archived", "deleted"}:
        raise ValueError("Неподдерживаемый статус набора данных.")
    event = _append(
        EVENTS, {"dataset_id": dataset_id, "status": status, "note": note, "event": "status_changed"}
    )
    if status == "deleted":
        current = None
        try:
            from app.services.workspace import get_workspace

            current = get_workspace()
        except Exception:
            logging.getLogger(__name__).debug("Чтение активного набора", exc_info=True)
        if current and current.get("dataset_frame_id") == dataset_id:
            select_dataset(None)
    return event


def select(dataset_id: str | None) -> dict[str, Any]:
    return select_dataset(dataset_id)


def _assemble(frames, dataset_ids, *, title=None, working=False):
    base = dict(frames[0])
    points: list[dict[str, Any]] = []
    series: list[dict[str, Any]] = []
    for index, frame in enumerate(frames, 1):
        series_id = str(frame.get("id") or f"series-{index}")
        series.append(
            {
                "series_id": series_id,
                "dataset_id": frame.get("id"),
                "source": frame.get("source"),
                "source_id": frame.get("source_id"),
                "reference": frame.get("reference"),
                **(
                    {
                        "title": frame.get("title"),
                        "metadata": frame.get("metadata") or {},
                        "provenance": frame.get("provenance"),
                        "source_url": frame.get("source_url"),
                        "quality_score": quality_score(frame)["score"],
                    }
                    if working
                    else {}
                ),
                "energy_mev": frame.get("energy_mev"),
                "points_count": len(frame.get("points") or []),
            }
        )
        for point_index, point in enumerate(frame.get("points") or [], 1):
            entry = {**point, "series_id": series_id, "source_dataset_id": frame.get("id")}
            if working:
                entry.update(
                    id=f"{series_id}:{point_index}", source_point_id=point.get("id") or point.get("point_id")
                )
            points.append(entry)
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
    return base


def merge(dataset_ids: list[str], *, title: str | None = None) -> dict[str, Any]:
    ids, frames = _load_series(dataset_ids, "ru")
    first = frames[ids[0]]
    prepared = _prepare_series(
        ids,
        frames,
        projectile=_particle(first, "projectile"),
        target=_particle(first, "target"),
        energy_mev=first.get("energy_mev"),
        requested_frame=normalize_reference_frame(first.get("energy_frame")),
        locale="ru",
        stitch_series=False,
    )
    for series in prepared:
        series.pop("absolute_points", None)
    result = append_dataset_frame(_assemble(prepared, ids, title=title), source="merged_catalog")
    for ident in ids:
        set_status(ident, "archived", "Объединён в новый набор")
    return result


ELASTIC_CHANNELS = {"elastic", "elastic_scattering"}
ABSOLUTE = "differential_cross_section"
RUTHERFORD_RATIO = "differential_cross_section_ratio_to_rutherford"
RATIOS = {RUTHERFORD_RATIO, "differential_cross_section_ratio_to_mott"}
OVERLAP_TOL_DEG = 1e-8


def _from_rutherford(points, projectile, target, energy_cm):
    from app.services.optical_model import E2, parse_system

    system = parse_system(projectile, target)
    if not system["charged"] or any(point["angle_deg"] <= 0.0 for point in points):
        return None
    coupling = system["zp"] * system["zt"] * E2 / (4.0 * energy_cm)
    converted = []
    for point in points:
        sin_theta = math.sin(math.radians(point["angle_deg"]) / 2.0)
        sin_squared = sin_theta * sin_theta
        if not sin_squared:
            return None
        amplitude = coupling / sin_squared
        factor = 10.0 * amplitude * amplitude
        value = point["value"] * factor
        if not math.isfinite(value):
            return None
        entry = {**point, "value": value}
        entry.setdefault("source_value", point["value"])
        entry.setdefault("source_value_unit", "1")
        if type(point.get("uncertainty")) in (int, float):
            entry["uncertainty"] = point["uncertainty"] * factor
            if not math.isfinite(entry["uncertainty"]):
                return None
            entry.setdefault("source_uncertainty", point["uncertainty"])
        converted.append(entry)
    return converted


def prepare_calculation_series(frame, locale="en"):
    """Углы и сечения приводим к системе центра масс, энергию пучка оставляем в лабораторной системе"""

    def fail(en, ru):
        raise ValueError(ru if locale == "ru" else en)

    p, t = _particle(frame, "projectile"), _particle(frame, "target")
    meta = frame.get("metadata") or {}
    energy_frame = normalize_reference_frame(frame.get("energy_frame"))
    energy = frame.get("energy_mev")
    if energy_frame == "unknown":
        fail("missing energy reference frame", "не указана система отсчёта энергии")
    if type(energy) not in (int, float) or not math.isfinite(energy) or energy <= 0:
        fail("missing or invalid energy", "отсутствует или некорректна энергия")
    try:
        cm_energy = energy_to_cm(energy, energy_frame, p, t)
        lab_energy = energy_from_cm(cm_energy, "lab", p, t)
    except ValueError:
        fail(
            "cannot convert projectile or target energy",
            "не удалось определить массу снаряда или мишени для перевода энергии",
        )
    angle_frame = normalize_reference_frame(frame.get("angle_frame"))
    value_frame = normalize_reference_frame(frame.get("value_frame"))
    if angle_frame not in {"lab", "cm"} or value_frame not in {"lab", "cm"}:
        fail(
            "unknown angular or cross section reference frame", "неизвестна система отсчёта углов или сечения"
        )
    previous = meta.get("coordinate_conversion") or {}
    if previous.get("ambiguous_points") or previous.get("failures"):
        fail(
            "ambiguous or inaccessible angular coordinates",
            "неоднозначные или кинематически недоступные углы",
        )
    x_scale = angular_unit_scale(frame.get("x_unit"))
    if x_scale is None:
        fail("unknown angular unit", "неизвестны единицы углов")
    observable = infer_dataset_observable(frame)[0].lower() if frame.get("observable") else ""
    if observable in {"dsigma_domega", "absolute_mb_sr"}:
        observable = ABSOLUTE
    if observable not in {ABSOLUTE, *RATIOS}:
        fail("unknown or unsupported observable", "неизвестная или неподдерживаемая наблюдаемая величина")
    unit = str(frame.get("y_unit") or "").strip().lower()
    if observable == ABSOLUTE:
        legacy_scale, _ = _legacy_exfor_absolute_scale(frame) if unit == "mb/sr" else (1.0, None)
        scale = angular_cross_section_scale(unit)
        if scale is None:
            fail(
                f"unknown cross section unit ({unit or '-'})", f"неизвестные единицы сечения ({unit or '-'})"
            )
        scale *= legacy_scale
        canonical_unit = "mb/sr"
    else:
        if unit not in {"1", "ratio", "dimensionless", "no-dim", "no dim", "%", "percent"}:
            fail(f"unknown ratio unit ({unit or '-'})", f"неизвестные единицы отношения ({unit or '-'})")
        scale = 0.01 if unit in {"%", "percent"} else 1.0
        canonical_unit = "1"
    published = meta.get("published_normalization") or {}
    normalization = frame.get("normalization", meta.get("normalization", 1))
    if normalization is None or not isinstance(published, dict):
        fail("invalid normalization metadata", "некорректные данные о нормировке")
    normalization_key = json.dumps(
        [normalization, {key: val for key, val in published.items() if key != "source"}], sort_keys=True
    )

    repaired = normalize_dataset_uncertainties(frame, preserve_points=True)
    points = []
    for data in repaired.get("points") or []:
        angle, value = data.get("angle_deg"), data.get("value")
        if (
            type(angle) not in (int, float)
            or not 0 <= angle * x_scale <= 180.0 + 1e-9
            or type(value) not in (int, float)
            or not math.isfinite(value * scale)
            or value < 0
        ):
            fail("invalid angular measurement", "некорректное угловое измерение")
        point = {**data, "angle_deg": min(angle * x_scale, 180.0), "value": value * scale}
        if x_scale != 1.0:
            point.update(source_angle=angle, source_angle_unit=frame["x_unit"])
        if scale != 1.0 or value_frame == "lab":
            point.update(source_value=value, source_value_unit=frame["y_unit"])
            if type(data.get("uncertainty")) in (int, float):
                point.setdefault("source_uncertainty", data["uncertainty"])
                point["uncertainty"] *= scale
        points.append(point)
    if not points:
        fail("no angular measurements", "нет угловых измерений")
    if angle_frame == "lab" or value_frame == "lab":
        converted, audit = canonicalize_angular_points(
            points,
            projectile=p,
            target=t,
            angle_frame=angle_frame,
            value_frame=value_frame,
            observable=observable,
        )
        if (
            len(converted) != len(points)
            or audit["ambiguous_points"]
            or audit["failures"]
            or any(
                not math.isfinite(row["value"]) or row["solid_angle_jacobian_lab_to_cm"] <= 1e-12
                for row in converted
            )
        ):
            fail(
                "ambiguous or singular LAB to CM conversion",
                "неоднозначный или вырожденный перевод углов из LAB в ЦМ",
            )
        points = converted
    return {
        **repaired,
        "points": points,
        "energy_lab_mev": lab_energy,
        "angle_frame": "cm",
        "value_frame": "cm",
        "x_unit": "deg",
        "y_unit": canonical_unit,
        "observable": observable,
        "normalization_key": normalization_key,
        "absolute_points": _from_rutherford(points, p, t, cm_energy)
        if observable == RUTHERFORD_RATIO
        else None,
    }


def _load_series(dataset_ids, locale):
    ru = locale == "ru"
    ids = list(dict.fromkeys(dataset_ids))
    if len(ids) < 2:
        raise ValueError("Выберите минимум две серии." if ru else "Select at least two series.")
    frames = {str(f.get("id")): f for f in _read(PATHS["datasets"], 0) if str(f.get("id")) in ids}
    if not all(ident in frames for ident in ids):
        raise ValueError("Серия не найдена" if ru else "Series not found")
    return ids, frames


def _prepare_series(ids, frames, *, projectile, target, energy_mev, requested_frame, locale, stitch_series):
    ru = locale == "ru"
    states = _states()
    prepared = []
    for ident in ids:
        frame = frames.get(ident)

        def fail(en, russian):
            raise ValueError(f"{(frame or {}).get('source_id') or ident}: {russian if ru else en}")

        if not frame or states.get(ident, {}).get("status", "active") != "active":
            fail("series is unavailable", "серия недоступна")
        identity = dataset_compatibility(frame, projectile=projectile, target=target)
        if not identity["exact_projectile"]:
            fail("different or missing projectile", "различается или отсутствует налетающая частица")
        if not identity["exact_target"]:
            fail("different or missing target", "различается или отсутствует мишень")
        channel = str(frame.get("reaction_type") or "").lower()
        if not identity["reaction_compatible"] or channel not in ELASTIC_CHANNELS:
            fail("reaction channel must be elastic", "требуется канал упругого рассеяния")
        if requested_frame == "unknown":
            fail("unknown calculation energy frame", "неизвестная система отсчёта энергии расчёта")
        try:
            series = prepare_calculation_series(frame, locale)
        except ValueError as exc:
            fail(str(exc), str(exc))
        if not stitch_series:
            requested = energy_from_cm(
                energy_to_cm(energy_mev, requested_frame, projectile, target), "lab", projectile, target
            )
            energy = series["energy_lab_mev"]
            for reference_energy in (requested, *(row["energy_lab_mev"] for row in prepared)):
                if not math.isclose(
                    energy, reference_energy, rel_tol=EXFOR_ENERGY_REL_TOL, abs_tol=EXFOR_ENERGY_ABS_TOL_MEV
                ):
                    fail(
                        f"LAB energy {energy:g} MeV differs from {reference_energy:g} MeV "
                        f"(tolerance {EXFOR_ENERGY_REL_TOL:.1%} or {EXFOR_ENERGY_ABS_TOL_MEV:g} MeV)",
                        f"энергия LAB {energy:g} МэВ отличается от {reference_energy:g} МэВ "
                        f"(допуск {EXFOR_ENERGY_REL_TOL:.1%} или {EXFOR_ENERGY_ABS_TOL_MEV:g} МэВ)",
                    )
        if prepared and series["normalization_key"] != prepared[0]["normalization_key"]:
            fail("different normalization", "различается нормировка")
        prepared.append(series)
    observables = {row["observable"] for row in prepared}
    if len(observables) > 1:
        for series in prepared:
            if series["observable"] == ABSOLUTE:
                continue
            if series["absolute_points"] is None:
                source = series.get("source_id") or series["id"]
                raise ValueError(
                    f"{source}: "
                    + (
                        "нельзя привести наблюдаемую величину к абсолютному сечению для всех точек"
                        if ru
                        else "the observable cannot be converted to an absolute cross section for all points"
                    )
                )
            series.update(points=series["absolute_points"], y_unit="mb/sr", observable=ABSOLUTE)
    return prepared


def working_dataset(
    dataset_ids, *, projectile, target, energy_mev, energy_frame, locale="en", stitch_series=False
):
    ids, frames = _load_series(dataset_ids, locale)
    requested_frame = normalize_reference_frame(energy_frame)
    prepared = _prepare_series(
        ids,
        frames,
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        requested_frame=requested_frame,
        locale=locale,
        stitch_series=stitch_series,
    )
    result = _assemble(prepared, ids, title=" / ".join(ids), working=True)
    result.pop("absolute_points", None)
    result.update(
        source="working_series",
        energy_mev=energy_mev,
        energy_frame=requested_frame,
        reaction_type="elastic",
        id="working-" + hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:16],
    )
    if stitch_series:
        result["points"] = stitched_points(result)
    result["metadata"]["combined"] = stitch_series
    result["points_count"] = len(result["points"])
    return result


def stitched_points(dataset):
    scores = {row["series_id"]: row["quality_score"] for row in dataset["metadata"]["series"]}
    original_order = {sid: index for index, sid in enumerate(scores)}
    points = sorted(dataset["points"], key=lambda row: row["angle_deg"])
    result = []
    start = 0
    while start < len(points):
        stop = start + 1
        while (
            stop < len(points) and points[stop]["angle_deg"] - points[start]["angle_deg"] <= OVERLAP_TOL_DEG
        ):
            stop += 1
        group = points[start:stop]
        preferred = max(
            (row["series_id"] for row in group), key=lambda sid: (scores[sid], -original_order[sid])
        )
        result.extend(row for row in group if row["series_id"] == preferred)
        start = stop
    return result
