from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares


def solve_curve_fit(residual, *, jac, x0, bounds, max_nfev, ftol, xtol, gtol):
    return least_squares(
        residual,
        jac=jac,
        x0=x0,
        bounds=bounds,
        max_nfev=max_nfev,
        ftol=ftol,
        xtol=xtol,
        gtol=gtol,
        x_scale="jac",
        loss="soft_l1",
        f_scale=1.0,
    )


def _safe_array(values: list[float] | np.ndarray | None) -> np.ndarray | None:
    if values is None:
        return None
    arr = np.asarray(values, dtype=float)
    return arr if arr.size else None


def _longest_true_run(mask: np.ndarray) -> int:
    longest = current = 0
    for value in np.asarray(mask, dtype=bool):
        if value:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return int(longest)


def evaluate_fit_quality(
    angles: list[float] | np.ndarray,
    experimental: list[float] | np.ndarray | None,
    predicted: list[float] | np.ndarray | None,
    uncertainty: list[float] | np.ndarray | None = None,
    *,
    fitted_parameter_count: int = 0,
    parameter_changes: dict[str, float | None] | None = None,
    max_allowed_parameter_change: float | None = 0.10,
    normalization_penalty: float = 0.0,
    series_ids: list[str] | None = None,
) -> dict[str, Any]:
    exp = _safe_array(experimental)
    pred = _safe_array(predicted)
    ang = np.asarray(angles, dtype=float)
    if exp is None or pred is None or len(exp) != len(pred) or len(exp) == 0:
        return {"available": False, "acceptable": False, "reason": "experimental data are unavailable"}
    err = _safe_array(uncertainty)
    if err is None or len(err) != len(exp):
        err = np.maximum(0.08 * np.abs(exp), 1e-8)
    err = np.maximum(np.abs(err), 1e-12)
    z = (pred - exp) / err
    z = np.nan_to_num(z, nan=1e100, posinf=1e100, neginf=-1e100)
    z = np.clip(z, -1e100, 1e100)
    abs_z = np.abs(z)
    z2 = np.square(z)
    chi2_sum = float(np.sum(z2)) + normalization_penalty
    series_quality = {}
    if series_ids is not None:
        for series_id, contribution in zip(series_ids, z2, strict=True):
            entry = series_quality.setdefault(series_id, {"points": 0, "chi2": 0.0})
            entry["points"] += 1
            entry["chi2"] += float(contribution)
    dof = len(exp) - max(0, int(fitted_parameter_count))
    chi2_per_point = chi2_sum / len(exp)
    reduced_chi2 = chi2_sum / dof if dof > 0 else None
    ratios = np.maximum(pred, 1e-300) / np.maximum(exp, 1e-300)
    ratios = np.nan_to_num(ratios, nan=1e300, posinf=1e300, neginf=1e-300)
    log_residual = np.log10(np.maximum(pred, 1e-300)) - np.log10(np.maximum(exp, 1e-300))

    order = np.argsort(ang)
    exp_o, pred_o, log_o, ang_o = exp[order], pred[order], log_residual[order], ang[order]
    if len(exp_o) > 2:
        de = np.diff(np.log10(np.maximum(exp_o, 1e-300)))
        dp = np.diff(np.log10(np.maximum(pred_o, 1e-300)))
        shape_rmse = float(np.sqrt(np.mean((dp - de) ** 2)))
    else:
        shape_rmse = 0.0

    bands = {}
    for name, lo, hi in (("forward", 0, 60), ("middle", 60, 120), ("backward", 120, 181)):
        mask = (ang_o >= lo) & (ang_o < hi)
        if np.any(mask):
            band_z = z[order][mask]
            bands[name] = {
                "points": int(mask.sum()),
                "chi2_per_point": float(np.mean(band_z**2)),
                "max_abs_sigma": float(np.max(np.abs(band_z))),
                "log_rmse": float(np.sqrt(np.mean(log_o[mask] ** 2))),
            }

    catastrophic_mask = (abs_z > 8.0) | (ratios > 50.0) | (ratios < 0.02)
    severe_mask = (abs_z > 5.0) | (ratios > 10.0) | (ratios < 0.10)
    severe_run = _longest_true_run(severe_mask[order])
    p90 = float(np.percentile(abs_z, 90))
    max_abs = float(np.max(abs_z))
    catastrophic_fraction = float(np.mean(catastrophic_mask))
    backward = bands.get("backward", {})
    backward_chi2 = float(backward.get("chi2_per_point", chi2_per_point))
    k_params = max(0, int(fitted_parameter_count))
    n_points = max(1, int(len(exp)))
    aic = float(chi2_sum + 2.0 * k_params)
    aicc = float(aic + (2.0 * k_params * (k_params + 1)) / (dof - 1)) if dof > 1 else None
    bic = float(chi2_sum + k_params * math.log(n_points))
    robust_score = (
        chi2_per_point
        + 0.08 * p90**2
        + 0.015 * max_abs**2
        + 6.0 * catastrophic_fraction
        + 0.8 * shape_rmse
        + 0.06 * max(0.0, backward_chi2 - chi2_per_point)
        + 1.5 * max(0, severe_run - 1)
    )
    changes = parameter_changes or {}
    max_change = max((abs(float(v)) for v in changes.values() if v is not None), default=0.0)
    drift_ok = (
        max_allowed_parameter_change is None
        or max_allowed_parameter_change <= 0
        or max_change <= float(max_allowed_parameter_change) * 1.05
    )
    acceptable = bool(
        chi2_per_point <= 5.0
        and p90 <= 3.5
        and max_abs <= 8.0
        and catastrophic_fraction == 0.0
        and backward_chi2 <= 8.0
        and severe_run <= 2
        and drift_ok
    )
    point_diagnostics = [
        {
            "angle_deg": float(ang[i]),
            "experimental": float(exp[i]),
            "predicted": float(pred[i]),
            "uncertainty": float(err[i]),
            "uncertainty_percent": float(100.0 * err[i] / max(abs(exp[i]), 1e-300)),
            "residual_percent": float(100.0 * (pred[i] - exp[i]) / max(abs(exp[i]), 1e-300)),
            "residual_sigma": float(z[i]),
            "ratio": float(ratios[i]),
            "catastrophic": bool(catastrophic_mask[i]),
            "severe": bool(severe_mask[i]),
        }
        for i in range(len(exp))
    ]
    worst_points = sorted(point_diagnostics, key=lambda item: abs(item["residual_sigma"]), reverse=True)[:10]
    return {
        "available": True,
        "points": int(len(exp)),
        "degrees_of_freedom": dof if dof > 0 else None,
        "chi2": chi2_sum,
        **({"by_series": series_quality} if series_quality else {}),
        "chi2_per_point": chi2_per_point,
        "uncertainty_convention": "percentage",
        "reduced_chi2": reduced_chi2,
        "aic": aic,
        "aicc": aicc,
        "bic": bic,
        "median_abs_sigma": float(np.median(abs_z)),
        "p90_abs_sigma": p90,
        "max_abs_sigma": max_abs,
        "within_1sigma_fraction": float(np.mean(abs_z <= 1.0)),
        "within_2sigma_fraction": float(np.mean(abs_z <= 2.0)),
        "within_3sigma_fraction": float(np.mean(abs_z <= 3.0)),
        "log_rmse": float(np.sqrt(np.mean(log_residual**2))),
        "shape_log_slope_rmse": shape_rmse,
        "catastrophic_point_count": int(catastrophic_mask.sum()),
        "catastrophic_fraction": catastrophic_fraction,
        "severe_point_count": int(severe_mask.sum()),
        "longest_severe_run": severe_run,
        "worst_points": worst_points,
        "point_diagnostics": point_diagnostics,
        "parameter_relative_changes": changes,
        "max_parameter_relative_change": max_change,
        "angle_bands": bands,
        "robust_score": float(robust_score),
        "acceptable": acceptable,
        "acceptance_policy": {
            "chi2_per_point_max": 5.0,
            "p90_abs_sigma_max": 3.5,
            "max_abs_sigma_max": 8.0,
            "backward_chi2_per_point_max": 8.0,
            "longest_severe_run_max": 2,
            "max_parameter_relative_change": max_allowed_parameter_change,
        },
    }


def compare_fit_quality(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    max_allowed_parameter_change: float | None = 0.10,
) -> dict[str, Any]:
    if not before.get("available") or not after.get("available"):
        return {
            "accepted": False,
            "reason": "quality metrics are unavailable",
            "reason_code": "quality_unavailable",
        }
    before_score = float(before.get("robust_score", math.inf))
    after_score = float(after.get("robust_score", math.inf))
    improved = after_score < before_score * 0.995
    chi2, chi2_limit = (
        float(after.get("chi2_per_point", math.inf)),
        float(before.get("chi2_per_point", math.inf)) * 1.01,
    )
    maximum, maximum_limit = (
        float(after.get("max_abs_sigma", math.inf)),
        max(8.0, float(before.get("max_abs_sigma", math.inf)) * 1.20),
    )
    catastrophic, catastrophic_limit = (
        int(after.get("catastrophic_point_count", 0)),
        int(before.get("catastrophic_point_count", 0)),
    )
    severe, severe_limit = (
        int(after.get("longest_severe_run", 0)),
        max(2, int(before.get("longest_severe_run", 0))),
    )
    chi2_ok, max_ok = chi2 <= chi2_limit, maximum <= maximum_limit
    catastrophic_ok, severe_run_ok = catastrophic <= catastrophic_limit, severe <= severe_limit
    information_ok = (
        before.get("aicc") is not None
        and after.get("aicc") is not None
        and float(after["aicc"]) <= float(before["aicc"]) + 2.0
    )
    drift_ok = (
        max_allowed_parameter_change is None
        or max_allowed_parameter_change <= 0
        or float(after.get("max_parameter_relative_change", 0.0))
        <= float(max_allowed_parameter_change) * 1.05
    )
    accepted = bool(
        improved and chi2_ok and max_ok and catastrophic_ok and severe_run_ok and information_ok and drift_ok
    )
    reasons = []
    if not improved:
        reasons.append("robust score did not improve")
    if not chi2_ok:
        reasons.append("mean chi-square became worse")
    if not max_ok:
        reasons.append("a local residual became unacceptably large")
    if not catastrophic_ok:
        reasons.append("the number of catastrophic point mismatches increased")
    if not severe_run_ok:
        reasons.append("the fit created a long contiguous region of poor agreement")
    if not information_ok:
        reasons.append("the improvement does not justify the added parameter complexity")
    if not drift_ok:
        reasons.append(
            f"one or more potential parameters moved by more than {100.0 * float(max_allowed_parameter_change):g}%"
        )
    return {
        "accepted": accepted,
        "reason": "; ".join(reasons) if reasons else "fit improved both global and local quality",
        "robust_score_before": before_score,
        "robust_score_after": after_score,
        "relative_improvement": (before_score - after_score) / max(abs(before_score), 1e-12),
        "checks": {
            "score_improved": improved,
            "chi2_not_worse": chi2_ok,
            "local_residual_safe": max_ok,
            "catastrophic_points_not_increased": catastrophic_ok,
            "contiguous_bad_region_safe": severe_run_ok,
            "aicc_complexity_safe": information_ok,
            "parameter_drift_within_requested_limit": drift_ok,
        },
        "failed_rules": [
            {"rule": rule, "actual": actual, "expected": expected, "unit": unit}
            for ok, rule, actual, expected, unit in (
                (improved, "score_improved", after_score, before_score * 0.995, ""),
                (chi2_ok, "chi2_not_worse", chi2, chi2_limit, "χ²/N"),
                (max_ok, "local_residual_safe", maximum, maximum_limit, "σ"),
                (
                    catastrophic_ok,
                    "catastrophic_points_not_increased",
                    catastrophic,
                    catastrophic_limit,
                    "points",
                ),
                (severe_run_ok, "contiguous_bad_region_safe", severe, severe_limit, "points"),
                (
                    information_ok,
                    "aicc_complexity_safe",
                    after.get("aicc"),
                    float(before["aicc"]) + 2.0 if before.get("aicc") is not None else None,
                    "AICc",
                ),
                (
                    drift_ok,
                    "parameter_drift_within_requested_limit",
                    after.get("max_parameter_relative_change"),
                    float(max_allowed_parameter_change) * 1.05 if max_allowed_parameter_change else None,
                    "fraction",
                ),
            )
            if not ok
        ],
    }
