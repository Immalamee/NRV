from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from typing import Any

from app.services.nuclear_utils import parse_nucleus


def normalize_reference_frame(value: Any, *, default: str = "unknown") -> str:
    text = str(value or "").strip().lower().replace(".", "").replace("_", "-")
    compact = text.replace(" ", "")
    if compact in {"cm", "cms", "c-m", "center-of-mass", "centre-of-mass", "centerofmass", "centreofmass"}:
        return "cm"
    if compact in {"lab", "laboratory", "laboratory-system", "labsystem"}:
        return "lab"
    if compact in {"per-nucleon", "pernucleon", "e/a", "a"}:
        return "per_nucleon"
    return default


def _mass_number(value: Any) -> float:
    if isinstance(value, Mapping):
        mass = value.get("a")
        if type(mass) is int and mass > 0:
            return float(mass)
        value = value.get("normalized") or value.get("raw")
    nucleus = parse_nucleus(str(value or ""))
    if not nucleus or nucleus.a <= 0:
        raise ValueError(f"Could not determine mass number for {value!r}")
    return float(nucleus.a)


def energy_to_cm(energy_mev: float, frame: str, projectile: Any, target: Any) -> float:
    ap = _mass_number(projectile)
    at = _mass_number(target)
    normalized = normalize_reference_frame(frame, default="lab")
    energy = float(energy_mev)
    if normalized == "cm":
        return energy
    if normalized == "per_nucleon":
        energy *= ap
    return energy * at / (ap + at)


def energy_from_cm(energy_cm_mev: float, frame: str, projectile: Any, target: Any) -> float:
    ap = _mass_number(projectile)
    at = _mass_number(target)
    normalized = normalize_reference_frame(frame, default="lab")
    energy_lab = float(energy_cm_mev) * (ap + at) / at
    if normalized == "cm":
        return float(energy_cm_mev)
    if normalized == "per_nucleon":
        return energy_lab / ap
    return energy_lab


def projectile_lab_angle_to_cm(
    theta_lab_deg: float, projectile: Any, target: Any, *, branch: str = "forward"
) -> dict[str, Any]:
    """При тяжёлом снаряде и лёгкой мишени одному лабораторному углу могут отвечать два угла в системе центра масс
    По умолчанию берём переднюю ветвь и отмечаем неоднозначность
    """
    theta_lab = math.radians(float(theta_lab_deg))
    rho = _mass_number(projectile) / _mass_number(target)
    argument = rho * math.sin(theta_lab)
    if abs(argument) > 1.0 + 1e-10:
        raise ValueError(
            f"Laboratory angle {theta_lab_deg:g} deg is kinematically inaccessible for projectile/target mass ratio {rho:.6g}"
        )
    argument = max(-1.0, min(1.0, argument))
    alpha = math.asin(argument)
    first = theta_lab + alpha
    second = theta_lab + math.pi - alpha
    raw_candidates = [value for value in (first, second) if -1e-10 <= value <= math.pi + 1e-10]
    candidates = []
    for value in raw_candidates:
        value = max(0.0, min(math.pi, value))
        d = math.sqrt(max(0.0, 1.0 + 2.0 * rho * math.cos(value) + rho * rho))
        if d <= 1e-10:
            continue
        reconstructed = math.atan2(math.sin(value), math.cos(value) + rho)
        if reconstructed < 0:
            reconstructed += math.pi
        if abs(reconstructed - theta_lab) <= 1e-7:
            candidates.append(value)
    candidates = sorted({round(value, 14) for value in candidates})
    if not candidates:
        raise ValueError("No physical c.m. angle corresponds to the laboratory angle")
    chosen = (
        candidates[-1]
        if str(branch).lower() in {"backward", "second", "upper"} and len(candidates) > 1
        else candidates[0]
    )
    return {
        "theta_cm_deg": math.degrees(chosen),
        "theta_lab_deg": float(theta_lab_deg),
        "mass_ratio": rho,
        "ambiguous": len(candidates) > 1,
        "candidate_theta_cm_deg": [math.degrees(value) for value in candidates],
        "branch": "backward" if chosen == candidates[-1] and len(candidates) > 1 else "forward",
    }


def projectile_cm_angle_to_lab(theta_cm_deg: float, projectile: Any, target: Any) -> float:
    theta = math.radians(float(theta_cm_deg))
    rho = _mass_number(projectile) / _mass_number(target)
    angle = math.atan2(math.sin(theta), math.cos(theta) + rho)
    if angle < 0:
        angle += math.pi
    return math.degrees(angle)


def lab_to_cm_cross_section_factor(theta_cm_deg: float, projectile: Any, target: Any) -> float:
    """На этот множитель нужно умножить лабораторное dσ/dΩ для перехода в систему центра масс"""
    theta = math.radians(float(theta_cm_deg))
    rho = _mass_number(projectile) / _mass_number(target)
    d = math.sqrt(max(1e-30, 1.0 + 2.0 * rho * math.cos(theta) + rho * rho))
    numerator = abs(1.0 + rho * math.cos(theta))
    return numerator / max(d**3, 1e-30)


def canonicalize_angular_points(
    points: list[dict[str, Any]],
    *,
    projectile: Any,
    target: Any,
    angle_frame: str,
    value_frame: str = "unknown",
    observable: str = "differential_cross_section",
    branch: str = "forward",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    source_angle_frame = normalize_reference_frame(angle_frame, default="unknown")
    source_value_frame = normalize_reference_frame(value_frame, default=source_angle_frame)
    ratio_observable = "ratio" in str(observable or "").lower()
    converted: list[dict[str, Any]] = []
    ambiguous = 0
    failures: list[str] = []
    for source in points or []:
        item = dict(source)
        try:
            angle = float(item.get("angle_deg", item.get("angle")))
            value = float(item.get("value", item.get("data")))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(angle) or not math.isfinite(value):
            continue
        original_angle = angle
        theta_cm = angle
        angle_audit: dict[str, Any] = {"ambiguous": False}
        if source_angle_frame == "lab":
            try:
                angle_audit = projectile_lab_angle_to_cm(angle, projectile, target, branch=branch)
                theta_cm = float(angle_audit["theta_cm_deg"])
                ambiguous += int(bool(angle_audit.get("ambiguous")))
            except Exception as exc:
                failures.append(str(exc))
                continue
        elif source_angle_frame != "cm":
            failures.append("angle reference frame is unknown")
            continue
        item["source_angle_deg"] = original_angle
        item["source_angle_frame"] = source_angle_frame
        item["angle_deg"] = theta_cm
        item["angle_frame"] = "cm"
        if angle_audit.get("ambiguous"):
            item["angle_conversion_candidates_deg"] = angle_audit.get("candidate_theta_cm_deg")
            item["angle_conversion_branch"] = angle_audit.get("branch")

        factor = 1.0
        if source_value_frame == "lab" and not ratio_observable:
            factor = lab_to_cm_cross_section_factor(theta_cm, projectile, target)
            item["value"] = value * factor
            if item.get("uncertainty") is not None:
                try:
                    item["uncertainty"] = abs(float(item["uncertainty"]) * factor)
                except (TypeError, ValueError):
                    item.pop("uncertainty", None)
        else:
            item["value"] = value
        if (
            item.get("uncertainty_percent") is None
            and item.get("uncertainty") is not None
            and abs(float(item["value"])) > 1e-300
        ):
            try:
                item["uncertainty_percent"] = (
                    100.0 * abs(float(item["uncertainty"])) / abs(float(item["value"]))
                )
            except (TypeError, ValueError, ZeroDivisionError):
                logging.getLogger(__name__).debug("Пересчёт погрешности в проценты", exc_info=True)
        item["source_value_frame"] = source_value_frame
        item["value_frame"] = "cm" if (source_value_frame in {"lab", "cm"}) else source_value_frame
        item["solid_angle_jacobian_lab_to_cm"] = factor
        converted.append(item)
    audit = {
        "source_angle_frame": source_angle_frame,
        "canonical_angle_frame": "cm" if converted else source_angle_frame,
        "source_value_frame": source_value_frame,
        "canonical_value_frame": "cm"
        if converted and source_value_frame in {"lab", "cm"}
        else source_value_frame,
        "angle_conversion": source_angle_frame == "lab",
        "cross_section_jacobian_applied": source_value_frame == "lab" and not ratio_observable,
        "ratio_value_invariant": ratio_observable,
        "converted_points": len(converted),
        "ambiguous_points": ambiguous,
        "branch": branch,
        "failures": failures[:10],
        "usable_for_cm_calculation": len(converted) >= 4 and ambiguous == 0,
    }
    return converted, audit
