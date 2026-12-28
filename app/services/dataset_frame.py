from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from app.services.coordinate_systems import (
    canonicalize_angular_points,
    energy_to_cm,
    normalize_reference_frame,
)
from app.services.nuclear_utils import parse_nucleus, solver_nuclide_name

ANGLE_ALIASES = (
    "angle_deg",
    "angle",
    "theta",
    "ang",
    "ang-cm",
    "ang-lab",
    "x",
)
VALUE_ALIASES = (
    "value",
    "data",
    "sigma",
    "dsigma",
    "d-sigma",
    "cross_section",
    "cross-section",
    "y",
)
ERROR_ALIASES = (
    "uncertainty",
    "uncert",
    "error",
    "errors",
    "err",
    "err-t",
    "err-sys",
    "err-stat",
    "data-err",
    "data_err",
    "data-err1",
    "data-err2",
    "data-err3",
    "data-err4",
    "sigma-err",
    "dsigma-err",
    "dy",
    "delta-y",
    "standard-deviation",
    "stddev",
    "stdev",
)
ENERGY_ALIASES = ("energy_mev", "energy", "en", "e", "e_incident")

_BARN_TO_MB = {
    "b": 1e3,
    "mb": 1.0,
    "ub": 1e-3,
    "nb": 1e-6,
    "pb": 1e-9,
    "fb": 1e-12,
    "fm2": 10.0,
    "cm2": 1e27,
    "m2": 1e31,
}


def angular_cross_section_scale(unit: Any) -> float | None:
    """Множитель для перевода дифференциального сечения в мб/ср"""
    unit = str(unit or "").strip().lower().translate(str.maketrans("µμ²⁻¹−·×", "uu2-1-*x"))
    unit = re.sub(r"\s+|[\^{}]", "", unit)
    match = re.fullmatch(
        r"(?:(?:[x*]?(?:10|1e|e)([+-]?\d+))[x*]?)?"
        r"([a-z0-9]+)(?:/sr|\*?sr-1)",
        unit,
    )
    if not match:
        return None
    exponent, area = match.groups()
    area = re.sub(r"barns?$", "b", area)
    area = re.sub(r"^(milli|micro|nano|pico|femto)", lambda m: m[1][0] if m[1] != "micro" else "u", area)
    scale = _BARN_TO_MB.get(area)
    power = int(exponent or 0)
    return scale * 10.0**power if scale is not None and abs(power) <= 100 else None


def angular_unit_scale(unit: Any) -> float | None:
    unit = str(unit or "").strip().lower()
    if unit in {"deg", "degree", "degrees", "°"}:
        return 1.0
    if unit in {"rad", "radian", "radians"}:
        return 180 / math.pi
    if unit in {"mrad", "milliradian", "milliradians"}:
        return 0.18 / math.pi
    return None


def _num(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        value = float(value)
        return value if math.isfinite(value) else None
    try:
        value = float(
            str(value).strip().replace(",", ".").replace("D", "E").replace("d", "e").replace("−", "-")
        )
        return value if math.isfinite(value) else None
    except ValueError:
        return None


def _norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9%+_-]+", "-", str(value or "").strip().lower()).strip("-")


def _find(row: dict[str, Any], aliases: tuple[str, ...]) -> float | None:
    normalized = {_norm_key(k): v for k, v in row.items()}
    alias_keys = {_norm_key(alias) for alias in aliases}
    for alias in alias_keys:
        if alias in normalized:
            number = _num(normalized[alias])
            if number is not None:
                return number
    for key, value in normalized.items():
        if any(alias == key or alias in key for alias in alias_keys):
            number = _num(value)
            if number is not None:
                return number
    return None


def _declared_uncertainty_mode(row: dict[str, Any]) -> str:
    raw = " ".join(
        str(row.get(key) or "")
        for key in (
            "uncertainty_kind",
            "error_kind",
            "uncertainty_unit",
            "error_unit",
            "uncertainty_source_mode",
            "error_source_mode",
        )
    ).lower()
    compact = re.sub(r"[^a-z0-9%]+", "", raw)
    if (
        "%" in raw
        or any(token in raw for token in ("percent", "per-cent", "per_cent", "pct"))
        or compact.endswith("pc")
    ):
        return "percent"
    if any(token in raw for token in ("relative", "fraction", "no-dim", "no_dim", "dimensionless")):
        return "relative"
    return "absolute"


def _error_values(row: dict[str, Any], measured_value: float) -> list[float]:
    independent: list[float] = []
    asymmetric: dict[str, list[float]] = {}
    alias_keys = {_norm_key(alias) for alias in ERROR_ALIASES}
    for raw_key, raw_value in row.items():
        key = _norm_key(raw_key)
        if not any(alias == key or alias in key for alias in alias_keys):
            continue
        number = _num(raw_value)
        if number is None:
            continue
        number = abs(number)
        is_percent = "%" in str(raw_key) or any(token in key for token in ("percent", "per-cent", "pct"))
        is_relative = any(token in key for token in ("relative", "rel-err", "fraction"))
        if is_percent:
            number = abs(measured_value) * number / 100.0
        elif is_relative:
            number = abs(measured_value) * number
        is_asymmetric = bool(
            re.search(r"(?:^|[-_])(plus|minus|p|m)(?:$|[-_])", key)
            or "+" in str(raw_key)
            or "-ERR" in str(raw_key).upper()
        )
        if is_asymmetric:
            base = re.sub(r"(?:^|[-_])(plus|minus|p|m)(?:$|[-_])", "-", key).strip("-")
            asymmetric.setdefault(base, []).append(number)
        else:
            independent.append(number)
    independent.extend(max(values) for values in asymmetric.values() if values)
    return independent


def normalize_points(points: Any) -> list[dict[str, float]]:
    if not isinstance(points, list):
        return []
    out: list[dict[str, float]] = []
    for item in points:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            item = {
                "angle_deg": item[0],
                "value": item[1],
                "uncertainty": item[2] if len(item) > 2 else None,
            }
        if not isinstance(item, dict):
            continue
        angle = _find(item, ANGLE_ALIASES)
        value = _find(item, VALUE_ALIASES)
        if angle is None or value is None or not (0.0 <= angle <= 180.5):
            continue
        direct_error = _num(item.get("uncertainty", item.get("error")))
        direct_percent = _num(item.get("uncertainty_percent", item.get("error_percent")))
        declared_mode = _declared_uncertainty_mode(item)
        # Повторная нормализация готовой абсолютной ошибки не должна терять последний разряд.
        if (
            direct_error is not None
            and declared_mode == "absolute"
            and abs(value) > 1e-300
            and direct_percent == 100.0 * abs(direct_error) / abs(value)
        ):
            error = abs(direct_error)
        elif direct_percent is not None:
            error = abs(value) * abs(direct_percent) / 100.0
        elif direct_error is not None and declared_mode == "percent":
            direct_percent = abs(direct_error)
            error = abs(value) * direct_percent / 100.0
        elif direct_error is not None and declared_mode == "relative":
            direct_percent = 100.0 * abs(direct_error)
            error = abs(value) * abs(direct_error)
        elif direct_error is not None:
            error = abs(direct_error)
        else:
            errors = _error_values(item, value)
            error = math.sqrt(sum(component * component for component in errors)) if errors else None
        point: dict[str, float] = {"angle_deg": angle, "value": value}
        if error is not None and math.isfinite(error):
            point["uncertainty"] = error
            point["uncertainty_kind"] = "absolute"
            point["uncertainty_source_mode"] = str(item.get("uncertainty_source_mode") or declared_mode)
            if abs(value) > 1e-300:
                point["uncertainty_percent"] = (
                    abs(direct_percent) if direct_percent is not None else 100.0 * error / abs(value)
                )
        for key in ("source_angle", "source_angle_deg", "solid_angle_jacobian_lab_to_cm"):
            number = _num(item.get(key))
            if number is not None:
                point[key] = number
        for key in (
            "id",
            "source_angle_frame",
            "angle_frame",
            "source_value_frame",
            "value_frame",
            "angle_conversion_branch",
            "source_angle_unit",
        ):
            if item.get(key) not in (None, ""):
                point[key] = str(item.get(key))
        if isinstance(item.get("angle_conversion_candidates_deg"), list):
            point["angle_conversion_candidates_deg"] = item.get("angle_conversion_candidates_deg")
        out.append(point)
    out.sort(key=lambda p: (p["angle_deg"], p["value"], p.get("uncertainty", -1.0)))
    deduped: list[dict[str, float]] = []
    seen: set[tuple[float, float, float | None, str | None]] = set()
    for point in out:
        key = (
            round(point["angle_deg"], 10),
            round(point["value"], 12),
            round(point["uncertainty"], 12) if "uncertainty" in point else None,
            point.get("id"),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(point)
    return deduped


def normalize_particle(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        if isinstance(raw.get("normalized"), dict):
            return normalize_particle(raw.get("normalized"))
        if isinstance(raw.get("raw"), dict):
            return normalize_particle(raw.get("raw"))
        candidate = raw.get("compact") or raw.get("normalized") or raw.get("raw")
        nucleus = parse_nucleus(str(candidate or ""))
        if nucleus:
            return nucleus.as_dict()
        normalized = raw.get("normalized") or candidate or ""
        return {
            "raw": raw.get("raw") or candidate or "",
            "normalized": normalized,
            "solver_normalized": raw.get("solver_normalized") or solver_nuclide_name(str(normalized)),
            "kind": raw.get("kind") or "unknown",
            **{
                key: value
                for key, value in raw.items()
                if key not in {"raw", "normalized", "solver_normalized", "kind"}
            },
        }
    nucleus = parse_nucleus(str(raw or ""))
    if nucleus:
        return nucleus.as_dict()
    return {
        "raw": str(raw or ""),
        "normalized": str(raw or ""),
        "solver_normalized": solver_nuclide_name(str(raw or "")),
        "kind": "unknown",
    }


def particle_text(raw: Any) -> str:
    particle = normalize_particle(raw)
    return str(particle.get("normalized") or particle.get("compact") or particle.get("raw") or "").strip()


def particle_identity(raw: Any) -> tuple[int, int] | None:
    particle = normalize_particle(raw)
    try:
        z = int(particle.get("z"))
        a = int(particle.get("a"))
    except (TypeError, ValueError):
        nucleus = parse_nucleus(particle_text(particle))
        return (nucleus.z, nucleus.a) if nucleus else None
    return z, a


def normalize_authors(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        values = raw
    elif isinstance(raw, dict):
        values = list(raw.values())
    else:
        values = re.split(r"\s*;\s*|\s*\|\s*|\s+AND\s+", str(raw), flags=re.IGNORECASE)
    result: list[str] = []
    for value in values:
        text = str(value or "").strip(" ,;")
        if text and text not in result:
            result.append(text)
    return result


def infer_dataset_observable(frame: dict[str, Any]) -> tuple[str, str]:
    """Для безразмерных данных EXFOR знаменатель отношения определяем по модификатору реакции"""
    current = str(frame.get("observable") or "").strip()
    meta = frame.get("metadata") if isinstance(frame.get("metadata"), dict) else {}
    provenance = frame.get("provenance") if isinstance(frame.get("provenance"), dict) else {}
    parts = [
        frame.get("reaction"),
        frame.get("y_unit"),
        current,
        meta.get("reaction"),
        meta.get("quantity"),
        meta.get("modifier"),
        meta.get("observable"),
        meta.get("y_unit"),
        meta.get("unit"),
        provenance.get("reaction"),
        provenance.get("quantity"),
    ]
    # В старых записях модификатор реакции бывает только в metadata.exfor_record
    try:
        nested = json.dumps({"metadata": meta, "provenance": provenance}, ensure_ascii=False, default=str)[
            :100000
        ]
    except (TypeError, ValueError, RecursionError):
        nested = f"{meta} {provenance}"[:100000]
    parts.append(nested)
    text = " ".join(str(x or "") for x in parts).upper()
    compact = re.sub(r"\s+", "", text)
    if re.search(r"(?:^|[^A-Z0-9])RTH(?:[^A-Z0-9]|$)", compact) or "RUTHERFORD" in text:
        return "differential_cross_section_ratio_to_rutherford", "EXFOR RTH modifier"
    if re.search(r"(?:^|[^A-Z0-9])MOT(?:[^A-Z0-9]|$)", compact) or "MOTT" in text:
        return "differential_cross_section_ratio_to_mott", "EXFOR MOT modifier"
    unit = str(frame.get("y_unit") or meta.get("y_unit") or meta.get("unit") or "").strip().lower()
    if any(token in unit for token in ("ratio", "dimensionless", "no-dim", "no dim")):
        return (
            "dimensionless_angular_distribution",
            "dimensionless unit without an explicit RTH/MOT modifier; review required",
        )
    return current or "differential_cross_section", "declared observable"


def _legacy_exfor_absolute_scale(frame: dict[str, Any]) -> tuple[float, str | None]:
    """В старых записях EXFOR сечение могло остаться в единицах исходной таблицы"""
    metadata = frame.get("metadata") if isinstance(frame.get("metadata"), dict) else {}
    conversion = metadata.get("unit_conversion") if isinstance(metadata.get("unit_conversion"), dict) else {}
    if conversion.get("canonical_unit") == "mb/sr":
        return 1.0, None
    raw_candidates = [
        metadata.get("source_y_unit"),
        metadata.get("raw_y_unit"),
        metadata.get("unit"),
        metadata.get("y_unit"),
    ]
    try:
        nested = json.dumps(metadata, ensure_ascii=False, default=str)[:100000]
    except (TypeError, ValueError, RecursionError):
        nested = str(metadata)[:100000]
    raw_candidates.append(nested)
    text = " ".join(str(x or "") for x in raw_candidates).upper().replace("Μ", "U").replace("Μ", "U")
    # Сначала ищем составные единицы, чтобы не принять букву B внутри слова за барн
    patterns = [
        (r"(?:^|[^A-Z])(?:UB|MICROBARN)(?:/SR|\s*SR-1)(?:$|[^A-Z])", 1e-3, "ub/sr"),
        (r"(?:^|[^A-Z])(?:NB|NANOBARN)(?:/SR|\s*SR-1)(?:$|[^A-Z])", 1e-6, "nb/sr"),
        (r"(?:^|[^A-Z])(?:PB|PICOBARN)(?:/SR|\s*SR-1)(?:$|[^A-Z])", 1e-9, "pb/sr"),
        (r"(?:^|[^A-Z])(?:MB|MILLIBARN)(?:/SR|\s*SR-1)(?:$|[^A-Z])", 1.0, "mb/sr"),
        (r"(?:^|[^A-Z])(?:B|BARN)(?:/SR|\s*SR-1)(?:$|[^A-Z])", 1e3, "b/sr"),
        (r"FM(?:\^?2|2)/SR", 10.0, "fm2/sr"),
    ]
    for pattern, scale, label in patterns:
        if re.search(pattern, text):
            return float(scale), label
    return 1.0, None


def normalize_dataset_observable(frame: dict[str, Any]) -> dict[str, Any]:
    """Приводим к текущему формату только копию, исходная запись остаётся в архиве"""
    result = dict(frame)
    observable, reason = infer_dataset_observable(result)
    if observable != str(result.get("observable") or ""):
        result["observable"] = observable
        metadata = dict(result.get("metadata") or {})
        metadata["observable_inference"] = reason
        metadata["observable_original"] = frame.get("observable")
        result["metadata"] = metadata
        if "ratio" in observable and str(result.get("y_unit") or "").lower() in {"", "mb/sr", "b/sr"}:
            result["y_unit"] = "ratio"
    if "ratio" not in str(result.get("observable") or "").lower():
        scale, source_unit = _legacy_exfor_absolute_scale(result)
        if source_unit and not math.isclose(scale, 1.0):
            converted = []
            for point in result.get("points") or []:
                item = dict(point)
                if _num(item.get("value")) is not None:
                    item["value"] = float(item["value"]) * scale
                if _num(item.get("uncertainty")) is not None:
                    item["uncertainty"] = abs(float(item["uncertainty"]) * scale)
                converted.append(item)
            result["points"] = converted
            result["y_unit"] = "mb/sr"
            metadata = dict(result.get("metadata") or {})
            metadata["unit_conversion"] = {
                "source": source_unit,
                "canonical_unit": "mb/sr",
                "scale": scale,
                "runtime_migration": True,
            }
            result["metadata"] = metadata
    result = normalize_dataset_uncertainties(result)

    source_angle_frame = normalize_reference_frame(
        result.get("angle_frame") or (result.get("metadata") or {}).get("angle_frame"), default="cm"
    )
    source_value_frame = normalize_reference_frame(
        result.get("value_frame") or (result.get("metadata") or {}).get("value_frame"),
        default=source_angle_frame,
    )
    if source_angle_frame == "lab" or (
        source_value_frame == "lab" and "ratio" not in str(result.get("observable") or "").lower()
    ):
        projectile = particle_text(result.get("projectile"))
        target = particle_text(result.get("target"))
        if projectile and target:
            converted, audit = canonicalize_angular_points(
                list(result.get("points") or []),
                projectile=projectile,
                target=target,
                angle_frame=source_angle_frame,
                value_frame=source_value_frame,
                observable=str(result.get("observable") or "differential_cross_section"),
            )
            if converted:
                result["points"] = normalize_points(converted)
                result["angle_frame"] = "cm"
                if source_value_frame in {"lab", "cm"}:
                    result["value_frame"] = "cm"
                metadata = dict(result.get("metadata") or {})
                metadata["coordinate_conversion"] = audit
                metadata["source_angle_frame"] = source_angle_frame
                metadata["source_value_frame"] = source_value_frame
                metadata["angle_frame"] = "cm"
                metadata["value_frame"] = result.get("value_frame")
                result["metadata"] = metadata
    return result


def normalize_dataset_uncertainties(frame: dict[str, Any], *, preserve_points=False) -> dict[str, Any]:
    metadata = dict(frame.get("metadata") or {})
    schema = (
        metadata.get("uncertainty_schema") if isinstance(metadata.get("uncertainty_schema"), dict) else {}
    )
    frame_mode = str(schema.get("primary_mode") or metadata.get("uncertainty_mode") or "").lower()
    if frame_mode in {"percent", "relative"}:
        repaired_points = []
        repaired = 0
        for raw_point in frame.get("points") or []:
            item = dict(raw_point)
            if (
                item.get("uncertainty") not in (None, "")
                and item.get("uncertainty_percent") in (None, "")
                and item.get("uncertainty_source_mode") in (None, "")
            ):
                value = _num(item.get("value"))
                raw_error = _num(item.get("uncertainty"))
                if value is not None and raw_error is not None:
                    if preserve_points:
                        item["source_uncertainty"] = raw_error
                    if frame_mode == "percent":
                        item["uncertainty_percent"] = abs(raw_error)
                        item["uncertainty"] = abs(value) * abs(raw_error) / 100.0
                    else:
                        item["uncertainty_percent"] = 100.0 * abs(raw_error)
                        item["uncertainty"] = abs(value) * abs(raw_error)
                    item["uncertainty_kind"] = "absolute"
                    item["uncertainty_source_mode"] = frame_mode
                    repaired += 1
            repaired_points.append(item)
        if repaired:
            metadata["uncertainty_runtime_repair"] = {
                "points_repaired": repaired,
                "source_mode": frame_mode,
                "policy": "explicit EXFOR error-unit metadata only; no magnitude guessing",
            }
            return {
                **frame,
                "metadata": metadata,
                "points": repaired_points if preserve_points else normalize_points(repaired_points),
            }
    return frame


def stable_id(frame: dict[str, Any]) -> str:
    payload = "|".join(
        str(frame.get(k, ""))
        for k in (
            "source",
            "source_id",
            "reaction",
            "reaction_type",
            "observable",
            "energy_mev",
            "angle_frame",
        )
    )
    payload += "|" + str(len(frame.get("points", [])))
    return "DS-" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:14]


def canonical_dataset_frame(
    raw: dict[str, Any],
    *,
    projectile: str | None = None,
    target: str | None = None,
    reaction_type: str = "elastic",
    energy_mev: float | None = None,
    source: str = "manual",
    source_id: str | None = None,
) -> dict[str, Any]:
    p = normalize_particle(projectile or raw.get("projectile"))
    t = normalize_particle(target or raw.get("target"))
    points = normalize_points(raw.get("points") or raw.get("rows") or [])
    energy = _num(energy_mev)
    if energy is None:
        energy = _find(raw, ENERGY_ALIASES)
    observable = raw.get("observable") or raw.get("quantity") or "differential_cross_section"
    reaction = raw.get("reaction") or f"{p.get('normalized')} + {t.get('normalized')}"
    raw_quality = raw.get("quality") if isinstance(raw.get("quality"), dict) else {}
    metadata = dict(raw.get("metadata") or {})
    if "normalization" in raw:
        metadata.setdefault("normalization", raw["normalization"])
    x_unit = raw.get("x_unit") or raw.get("angle_unit") or "deg"
    if (angle_scale := angular_unit_scale(x_unit)) is not None and angle_scale != 1.0:
        points = [
            {
                **point,
                "source_angle": point["angle_deg"],
                "source_angle_unit": x_unit,
                "angle_deg": point["angle_deg"] * angle_scale,
            }
            for point in points
        ]
        x_unit = "deg"
    source_angle_frame = normalize_reference_frame(
        raw.get("angle_frame") or metadata.get("angle_frame"), default="cm"
    )
    source_value_frame = normalize_reference_frame(
        raw.get("value_frame") or metadata.get("value_frame"), default=source_angle_frame
    )
    converted_points, coordinate_audit = canonicalize_angular_points(
        points,
        projectile=p.get("normalized") or p.get("raw"),
        target=t.get("normalized") or t.get("raw"),
        angle_frame=source_angle_frame,
        value_frame=source_value_frame,
        observable=str(raw.get("observable") or raw.get("quantity") or "differential_cross_section"),
    )
    if converted_points:
        points = normalize_points(converted_points)
    if source == "merged_catalog" and metadata.get("merge_policy") == "preserve_source_series":
        # Already validated CM points. Generic import normalization coalesces equal rows
        # and drops series IDs, which would lose independent observations on readback.
        points = [dict(point) for point in raw["points"]]
    previous_audit = metadata.get("coordinate_conversion") or {}
    metadata["coordinate_conversion"] = (
        previous_audit
        if source_angle_frame == source_value_frame == "cm" and previous_audit.get("angle_conversion")
        else coordinate_audit
    )
    metadata["source_angle_frame"] = source_angle_frame
    metadata["source_value_frame"] = source_value_frame
    authors = normalize_authors(
        raw.get("authors") or raw.get("author") or metadata.get("authors") or metadata.get("author")
    )
    title = raw.get("title") or metadata.get("title") or raw.get("name") or raw.get("source_id")
    if not title:
        title = f"{reaction} · {energy:g} MeV" if energy is not None else reaction
    reference = raw.get("reference") or raw.get("ref") or metadata.get("reference")
    comment = raw.get("comment") or raw.get("comments") or metadata.get("comment") or metadata.get("comments")
    metadata.update(
        {
            "authors": authors,
            "title": title,
            "comment": comment,
            "reference": reference,
            "angle_frame": "cm" if converted_points else source_angle_frame,
            "value_frame": "cm"
            if converted_points and source_value_frame in {"lab", "cm"}
            else source_value_frame,
        }
    )
    frame = {
        "kind": "DatasetFrame",
        "title": title,
        "source": source,
        "source_id": source_id
        or raw.get("source_id")
        or raw.get("dataset_id")
        or raw.get("exfor_dataset_id"),
        "reference": reference,
        "source_url": raw.get("source_url")
        or metadata.get("source_url")
        or (raw.get("provenance") or {}).get("source_url"),
        "authors": authors,
        "comment": comment,
        "reaction": reaction,
        "reaction_type": reaction_type or raw.get("reaction_type") or "elastic",
        "projectile": p,
        "target": t,
        "observable": observable,
        "energy_mev": energy,
        "energy_frame": normalize_reference_frame(
            raw.get("energy_frame") or metadata.get("energy_frame"), default="lab"
        ),
        "angle_frame": "cm" if converted_points else source_angle_frame,
        "value_frame": "cm"
        if converted_points and source_value_frame in {"lab", "cm"}
        else source_value_frame,
        "x_unit": x_unit,
        "y_unit": raw.get("y_unit") or raw.get("value_unit") or "mb/sr",
        "points": points,
        "points_count": len(points),
        "quality": {
            "has_points": bool(points),
            "has_uncertainty": any("uncertainty" in point for point in points),
            "uncertainty_fraction": round(
                sum("uncertainty" in point for point in points) / max(1, len(points)), 5
            ),
            "usable_for_fit": len(points) >= 4
            and bool(coordinate_audit.get("usable_for_cm_calculation", True)),
            "experimental": bool(
                raw_quality.get("experimental", source.startswith("exfor") or source.startswith("legacy"))
            ),
            "demo_only": bool(raw.get("demo_only") or raw_quality.get("demo_only")),
        },
        "metadata": metadata,
        "provenance": raw.get("provenance")
        or {
            "source": source,
            "source_id": source_id
            or raw.get("source_id")
            or raw.get("dataset_id")
            or raw.get("exfor_dataset_id"),
            "reference": reference,
            "source_url": raw.get("source_url") or metadata.get("source_url"),
        },
    }
    frame = normalize_dataset_observable(frame)
    frame["id"] = raw.get("id") or stable_id(frame)
    return frame


def dataset_compatibility(
    frame: dict[str, Any],
    *,
    projectile: str,
    target: str,
    reaction_type: str = "elastic",
    energy_mev: float | None = None,
) -> dict[str, Any]:
    expected_p = particle_identity(projectile)
    expected_t = particle_identity(target)
    actual_p = particle_identity(frame.get("projectile"))
    actual_t = particle_identity(frame.get("target"))
    exact_projectile = bool(expected_p and actual_p and expected_p == actual_p)
    exact_target = bool(expected_t and actual_t and expected_t == actual_t)
    reasons: list[str] = []
    score = 0.0
    if exact_projectile:
        score += 45.0
        reasons.append("exact projectile")
    else:
        reasons.append(f"projectile mismatch: {particle_text(frame.get('projectile')) or '?'}")
    if exact_target:
        score += 45.0
        reasons.append("exact target")
    else:
        reasons.append(f"target mismatch: {particle_text(frame.get('target')) or '?'}")
    reaction_ok = reaction_type.lower() in str(frame.get("reaction_type") or "").lower()
    if reaction_ok:
        score += 8.0
        reasons.append("compatible reaction type")
    else:
        score -= 20.0
        reasons.append("reaction-type mismatch")
    frame_energy = _num(frame.get("energy_mev"))
    delta = None
    if energy_mev is not None and frame_energy is not None:
        try:
            frame_energy_cm = energy_to_cm(
                frame_energy,
                str(frame.get("energy_frame") or "lab"),
                particle_text(frame.get("projectile")),
                particle_text(frame.get("target")),
            )
            expected_energy_cm = energy_to_cm(float(energy_mev), "lab", projectile, target)
            delta = abs(frame_energy_cm - expected_energy_cm)
            comparison_energy = expected_energy_cm
            reasons.append(f"c.m. energy difference {delta:.4g} MeV")
        except Exception:
            delta = abs(frame_energy - float(energy_mev))
            comparison_energy = float(energy_mev)
            reasons.append(f"energy difference {delta:.4g} MeV")
        score += max(-25.0, 28.0 - 2.0 * delta)
        energy_compatible = delta <= max(2.0, 0.25 * max(comparison_energy, 1.0))
    else:
        energy_compatible = True
    points = frame.get("points") or []
    score += min(12.0, len(points) / 3.0)
    uncertainty_count = sum(1 for point in points if point.get("uncertainty") is not None)
    uncertainty_fraction = uncertainty_count / max(1, len(points))
    score += 10.0 * uncertainty_fraction
    if uncertainty_fraction:
        reasons.append(f"uncertainties for {uncertainty_fraction:.0%} of points")
    quality = frame.get("quality") or {}
    if quality.get("usable_for_fit"):
        score += 6.0
    if quality.get("experimental"):
        score += 4.0
    if quality.get("demo_only"):
        score -= 8.0
    compatible = bool(
        exact_projectile and exact_target and reaction_ok and energy_compatible and len(points) >= 2
    )
    return {
        "compatible": compatible,
        "score": round(score if exact_projectile and exact_target else score - 200.0, 4),
        "exact_projectile": exact_projectile,
        "exact_target": exact_target,
        "reaction_compatible": reaction_ok,
        "energy_compatible": energy_compatible,
        "energy_delta_mev": delta,
        "uncertainty_fraction": round(uncertainty_fraction, 5),
        "reasons": reasons,
    }


def match_score(
    frame: dict[str, Any],
    *,
    projectile: str,
    target: str,
    reaction_type: str = "elastic",
    energy_mev: float | None = None,
) -> float:
    return float(
        dataset_compatibility(
            frame,
            projectile=projectile,
            target=target,
            reaction_type=reaction_type,
            energy_mev=energy_mev,
        )["score"]
    )


def rank_matches(
    frames: list[dict[str, Any]],
    *,
    projectile: str,
    target: str,
    reaction_type: str = "elastic",
    energy_mev: float | None = None,
    include_incompatible: bool = False,
) -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    for frame in frames:
        compatibility = dataset_compatibility(
            frame,
            projectile=projectile,
            target=target,
            reaction_type=reaction_type,
            energy_mev=energy_mev,
        )
        if not compatibility["compatible"] and not include_incompatible:
            continue
        ranked.append({**frame, "match_score": compatibility["score"], "compatibility": compatibility})
    ranked.sort(key=lambda item: float(item.get("match_score") or -1e9), reverse=True)
    return ranked


def best_match(
    frames: list[dict[str, Any]],
    *,
    projectile: str,
    target: str,
    reaction_type: str = "elastic",
    energy_mev: float | None = None,
) -> dict[str, Any] | None:
    ranked = rank_matches(
        frames,
        projectile=projectile,
        target=target,
        reaction_type=reaction_type,
        energy_mev=energy_mev,
    )
    return ranked[0] if ranked else None
