from __future__ import annotations

from typing import Any

import numpy as np

from app.services.legacy_io import parse_legacy_potential, parse_legacy_series
from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering


def _metrics(reference: np.ndarray, predicted: np.ndarray, normalize: bool = True) -> dict[str, float]:
    scale = 1.0
    if normalize:
        denominator = float(np.dot(predicted, predicted))
        if denominator > 1e-20:
            scale = float(np.dot(reference, predicted) / denominator)
            predicted = predicted * scale
    difference = predicted - reference
    rmse = float(np.sqrt(np.mean(difference**2)))
    max_abs = float(np.max(np.abs(difference)))
    relative = float(np.mean(np.abs(difference) / np.maximum(np.abs(reference), 1e-12)))
    correlation = (
        float(np.corrcoef(reference, predicted)[0, 1])
        if len(reference) >= 3 and np.std(reference) > 0 and np.std(predicted) > 0
        else 0.0
    )
    return {
        "rmse": rmse,
        "max_abs_error": max_abs,
        "mean_relative_error": relative,
        "pearson_correlation": correlation,
        "shape_similarity": max(0.0, min(1.0, (correlation + 1.0) / 2.0)),
        "scale_applied": scale,
    }


def validate_cross_section(
    filename: str, content: bytes, model_input: OpticalModelInput, normalize: bool = True
) -> dict[str, Any]:
    legacy = parse_legacy_series(filename, content)
    if legacy["points_count"] < 2:
        return {
            "ok": False,
            "status": "FAIL",
            "error": "No numerical series was found in the legacy file. / В legacy-файле не найден численный ряд.",
        }
    x = np.asarray([item["x"] for item in legacy["points"]], dtype=float)
    y = np.asarray([item["y"] for item in legacy["points"]], dtype=float)
    payload = model_input.model_copy(update={"angles_deg": x.tolist(), "fit": False})
    result = calculate_elastic_scattering(payload)
    predicted = np.asarray(result["series"]["calculated_before"], dtype=float)
    angles = np.asarray(result["series"]["angles_deg"], dtype=float)
    if len(angles) != len(predicted) or len(angles) < 2 or not np.all(np.diff(angles) > 0):
        return {"ok": False, "status": "FAIL", "error": "Некорректная угловая сетка решателя"}
    # Не продолжаем кривую за последний угол решателя
    inside = (x >= angles[0]) & (x <= angles[-1])
    excluded = x[~inside].tolist()
    x, y = x[inside], y[inside]
    if len(x) < 2:
        return {
            "ok": False,
            "status": "FAIL",
            "error": "Недостаточно точек в диапазоне расчёта",
            "excluded_angles_deg": excluded,
        }
    predicted = np.interp(x, angles, predicted)
    metrics = _metrics(y, predicted, normalize)
    status = (
        "OK"
        if metrics["shape_similarity"] >= 0.92 and metrics["mean_relative_error"] <= 0.25
        else "WARNING"
        if metrics["shape_similarity"] >= 0.75
        else "FAIL"
    )
    return {
        "ok": True,
        "kind": "LegacyValidationReport",
        "validation_type": "cross_section",
        "compared_points": len(x),
        "excluded_angles_deg": excluded,
        "status": status,
        "filename": filename,
        "system": result["system"],
        "metrics": metrics,
        "legacy_points": legacy["points_count"],
        "preview": [
            {"x": float(x[i]), "legacy": float(y[i]), "python": float(predicted[i])}
            for i in range(min(20, len(x)))
        ],
        "model_summary": {"solver_meta": result["solver_meta"], "input": result["input"]},
    }


def validate_potential(
    filename: str, content: bytes, model_input: OpticalModelInput, normalize: bool = False
) -> dict[str, Any]:
    legacy = parse_legacy_potential(filename, content)
    if legacy["points_count"] < 2:
        return {
            "ok": False,
            "status": "FAIL",
            "error": "No radial series was found in Pot.txt. / В Pot.txt не найден радиальный ряд.",
        }
    result = calculate_elastic_scattering(model_input.model_copy(update={"fit": False}))
    r_ref = np.asarray([row["r_fm"] for row in legacy["rows"]], dtype=float)
    real_ref = np.asarray([row["real"] for row in legacy["rows"]], dtype=float)
    imag_ref = np.asarray([row["imag"] for row in legacy["rows"]], dtype=float)
    r_py = np.asarray(result["potential"]["r_fm"], dtype=float)
    real_py = np.asarray(result["potential"]["real_total"], dtype=float)
    imag_py = np.asarray(result["potential"]["imag_total"], dtype=float)
    real_interp = np.interp(r_ref, r_py, real_py)
    imag_interp = np.interp(r_ref, r_py, imag_py)
    real_metrics = _metrics(real_ref, real_interp, normalize)
    imag_metrics = _metrics(imag_ref, imag_interp, normalize)
    similarity = min(real_metrics["shape_similarity"], imag_metrics["shape_similarity"])
    status = "OK" if similarity >= 0.92 else "WARNING" if similarity >= 0.75 else "FAIL"
    return {
        "ok": True,
        "kind": "LegacyValidationReport",
        "validation_type": "potential",
        "status": status,
        "filename": filename,
        "real_metrics": real_metrics,
        "imag_metrics": imag_metrics,
        "legacy_points": legacy["points_count"],
        "model_summary": {"solver_meta": result["solver_meta"], "input": result["input"]},
    }
