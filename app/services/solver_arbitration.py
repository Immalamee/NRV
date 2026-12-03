from __future__ import annotations

import math
from bisect import bisect_left
from statistics import median
from typing import Any


SOLVER_LABELS = {
    "fast": {"en": "fast solver", "ru": "быстрый решатель"},
    "numerov": {"en": "Numerov", "ru": "Нумеров"},
}


def workflow_calculation(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Extract the optical calculation from either an agent or workflow result."""
    if not isinstance(payload, dict):
        return None
    direct = payload.get("optical_model")
    if isinstance(direct, dict):
        return direct
    workflow = payload.get("optical_workflow")
    if not isinstance(workflow, dict):
        workflow = payload
    candidates = (
        workflow.get("final_calculation"),
        workflow.get("provisional_calculation"),
        (workflow.get("selected") or {}).get("calculation") if isinstance(workflow.get("selected"), dict) else None,
        (workflow.get("selected_baseline") or {}).get("calculation") if isinstance(workflow.get("selected_baseline"), dict) else None,
        (((workflow.get("artifacts") or {}).get("fit") or {}).get("final_calculation")
         if isinstance(workflow.get("artifacts"), dict) else None),
        ((((workflow.get("artifacts") or {}).get("baseline") or {}).get("selected") or {}).get("calculation")
         if isinstance(workflow.get("artifacts"), dict) else None),
    )
    return next((item for item in candidates if isinstance(item, dict)), None)


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _positive_pairs(xs: Any, ys: Any) -> list[tuple[float, float]]:
    if not isinstance(xs, list) or not isinstance(ys, list):
        return []
    pairs: list[tuple[float, float]] = []
    for x, y in zip(xs, ys):
        xf, yf = _number(x), _number(y)
        if xf is not None and yf is not None and yf > 0:
            pairs.append((xf, yf))
    pairs.sort(key=lambda item: item[0])
    return pairs


def _log_interpolate(pairs: list[tuple[float, float]], x: float) -> float | None:
    if not pairs:
        return None
    xs = [item[0] for item in pairs]
    pos = bisect_left(xs, x)
    if pos < len(pairs) and math.isclose(pairs[pos][0], x, rel_tol=0.0, abs_tol=1e-9):
        return pairs[pos][1]
    if pos == 0 or pos >= len(pairs):
        return None
    x0, y0 = pairs[pos - 1]
    x1, y1 = pairs[pos]
    if x1 <= x0 or y0 <= 0 or y1 <= 0:
        return None
    weight = (x - x0) / (x1 - x0)
    return 10.0 ** ((1.0 - weight) * math.log10(y0) + weight * math.log10(y1))


def _comparison_curve(calculation: dict[str, Any]) -> tuple[list[float], list[float], str]:
    series = calculation.get("series") if isinstance(calculation.get("series"), dict) else {}
    angles = series.get("angles_deg") if isinstance(series.get("angles_deg"), list) else []
    after = series.get("calculated_after") if isinstance(series.get("calculated_after"), list) else []
    before = series.get("calculated_before") if isinstance(series.get("calculated_before"), list) else []
    if after and len(after) == len(angles):
        return angles, after, "after_fit"
    return angles, before, "before_fit"


def _quality(calculation: dict[str, Any], curve_stage: str) -> dict[str, Any]:
    preferred = calculation.get("quality_after") if curve_stage == "after_fit" else calculation.get("quality_before")
    if isinstance(preferred, dict):
        return preferred
    fallback = calculation.get("quality_before")
    return fallback if isinstance(fallback, dict) else {}


def diagnose_solver_run(payload: dict[str, Any] | None, solver: str) -> dict[str, Any]:
    calculation = workflow_calculation(payload)
    if not isinstance(calculation, dict):
        return {
            "solver": solver,
            "available": False,
            "score": math.inf,
            "reason": "No optical-model calculation was returned.",
        }

    series = calculation.get("series") if isinstance(calculation.get("series"), dict) else {}
    theory_angles, theory_values, curve_stage = _comparison_curve(calculation)
    theory_pairs = _positive_pairs(theory_angles, theory_values)
    exp_angles = series.get("experimental_angles_deg") if isinstance(series.get("experimental_angles_deg"), list) else []
    exp_values = series.get("experimental") if isinstance(series.get("experimental"), list) else []

    log_errors: list[float] = []
    signed_log_ratios: list[float] = []
    for angle, experimental in _positive_pairs(exp_angles, exp_values):
        predicted = _log_interpolate(theory_pairs, angle)
        if predicted is None or predicted <= 0:
            continue
        ratio_log = math.log10(predicted / experimental)
        signed_log_ratios.append(ratio_log)
        log_errors.append(abs(ratio_log))

    median_abs_log = median(log_errors) if log_errors else None
    median_signed_log = median(signed_log_ratios) if signed_log_ratios else None
    quality = _quality(calculation, curve_stage)
    chi2 = _number(quality.get("chi2_per_point"))
    robust_score = _number(quality.get("robust_score"))
    observable_audit = calculation.get("observable_audit") if isinstance(calculation.get("observable_audit"), dict) else {}
    comparison_ready = observable_audit.get("comparison_ready") is not False
    curve_diagnostics = (
        calculation.get("curve_diagnostics_after")
        if curve_stage == "after_fit" and isinstance(calculation.get("curve_diagnostics_after"), dict)
        else calculation.get("curve_diagnostics")
    )
    curve_diagnostics = curve_diagnostics if isinstance(curve_diagnostics, dict) else {}
    nonfinite_count = int(curve_diagnostics.get("nonfinite_count") or 0)
    nonpositive_count = int(curve_diagnostics.get("nonpositive_count") or 0)
    jump_count = len(curve_diagnostics.get("jump_indices") or [])

    # Primary evidence is the order-of-magnitude agreement at the measured angles.
    # Chi-square is only a secondary term because it can be very large and is
    # sensitive to incomplete/very small published uncertainties.
    if median_abs_log is not None:
        score = float(median_abs_log)
    elif theory_pairs:
        score = 2.5
    else:
        score = 25.0
    if chi2 is not None:
        score += 0.12 * min(12.0, math.log10(1.0 + max(chi2, 0.0)))
    if robust_score is not None and robust_score > 0:
        score -= min(0.15, robust_score / 1000.0)
    score += min(4.0, nonfinite_count * 0.5 + nonpositive_count * 0.02 + jump_count * 0.2)
    if not comparison_ready:
        score += 8.0

    scale_ratio = 10.0 ** median_signed_log if median_signed_log is not None and abs(median_signed_log) < 300 else None
    scale_mismatch = median_abs_log is not None and median_abs_log >= 2.0
    unit = str(observable_audit.get("comparison_unit") or ("ratio" if "ratio" in str(series.get("observable") or "") else "mb/sr"))
    return {
        "solver": solver,
        "available": True,
        "score": round(float(score), 8),
        "curve_stage": curve_stage,
        "comparison_points": len(log_errors),
        "median_abs_log10_ratio": round(float(median_abs_log), 8) if median_abs_log is not None else None,
        "median_signed_log10_ratio": round(float(median_signed_log), 8) if median_signed_log is not None else None,
        "median_theory_to_experiment_ratio": scale_ratio,
        "scale_mismatch_suspected": scale_mismatch,
        "chi2_per_point": chi2,
        "robust_score": robust_score,
        "quality_available": bool(quality.get("available", chi2 is not None)),
        "quality_acceptable": bool(quality.get("acceptable", quality.get("accepted", False))),
        "comparison_ready": comparison_ready,
        "comparison_unit": unit,
        "declared_observable": observable_audit.get("declared_observable"),
        "interpreted_observable": observable_audit.get("interpreted_kind") or series.get("observable"),
        "theory_transform": observable_audit.get("theory_transform"),
        "hidden_normalization_used": False,
        "curve_nonfinite_count": nonfinite_count,
        "curve_nonpositive_count": nonpositive_count,
        "curve_jump_count": jump_count,
    }


def _fmt_order(value: Any) -> str:
    number = _number(value)
    return "—" if number is None else f"{number:.2f}"


def arbitrate_solver_runs(
    fast_result: dict[str, Any] | None,
    numerov_result: dict[str, Any] | None,
    *,
    locale: str = "en",
) -> dict[str, Any]:
    language = "ru" if locale == "ru" else "en"
    fast = diagnose_solver_run(fast_result, "fast")
    numerov = diagnose_solver_run(numerov_result, "numerov")

    if not fast.get("available") and not numerov.get("available"):
        selected = "numerov"
        rationale_code = "both_unavailable"
    elif not numerov.get("available"):
        selected = "fast"
        rationale_code = "numerov_unavailable"
    elif not fast.get("available"):
        selected = "numerov"
        rationale_code = "fast_unavailable"
    elif fast.get("comparison_points", 0) == 0 and numerov.get("comparison_points", 0) == 0:
        # Without experiment, prefer the physical partial-wave solver.
        selected = "numerov"
        rationale_code = "no_experiment_prefer_physical"
    else:
        fast_score = float(fast.get("score", math.inf))
        numerov_score = float(numerov.get("score", math.inf))
        # Numerov remains preferred when the evidence is close. The surrogate is
        # selected only when it is materially closer to the measured scale/shape
        # or when Numerov shows a clear order-of-magnitude pathology.
        if numerov.get("scale_mismatch_suspected") and not fast.get("scale_mismatch_suspected"):
            selected = "fast"
            rationale_code = "numerov_scale_mismatch"
        elif fast_score + 0.35 < numerov_score:
            selected = "fast"
            rationale_code = "fast_materially_better"
        else:
            selected = "numerov"
            rationale_code = "prefer_physical_when_close"

    selected_diag = fast if selected == "fast" else numerov
    other_diag = numerov if selected == "fast" else fast
    unit = selected_diag.get("comparison_unit") or other_diag.get("comparison_unit") or "mb/sr"
    selected_label = SOLVER_LABELS[selected][language]

    if language == "ru":
        reason_map = {
            "both_unavailable": "оба расчёта не вернули пригодную оптическую кривую; Нумеров оставлен как безопасный режим по умолчанию",
            "numerov_unavailable": "расчёт Нумерова не завершился, поэтому сохранён результат быстрого решателя",
            "fast_unavailable": "быстрый решатель не вернул кривую, поэтому сохранён расчёт Нумерова",
            "no_experiment_prefer_physical": "экспериментальных точек для ранжирования нет, поэтому выбран физический частично-волновой расчёт Нумерова",
            "numerov_scale_mismatch": "у Нумерова обнаружено расхождение масштаба не менее чем на два порядка, а у быстрого решателя такого признака нет",
            "fast_materially_better": "быстрый решатель заметно лучше совпал с экспериментом по масштабу и форме",
            "prefer_physical_when_close": "качество расчётов близко, поэтому выбран физический решатель Нумерова",
        }
        summary = (
            f"Агент выполнил оба решателя и выбрал {selected_label}: {reason_map[rationale_code]}. "
            f"Медианное расхождение |log10(теория/эксперимент)|: быстрый — {_fmt_order(fast.get('median_abs_log10_ratio'))}, "
            f"Нумеров — {_fmt_order(numerov.get('median_abs_log10_ratio'))}. "
            f"Оба результата сравнивались в одной наблюдаемой ({unit}); скрытая перенормировка не применялась."
        )
        title = "Выбор решателя агентом"
    else:
        reason_map = {
            "both_unavailable": "neither run returned a usable optical curve; Numerov was kept as the conservative default",
            "numerov_unavailable": "the Numerov run did not complete, so the fast-solver result was retained",
            "fast_unavailable": "the fast solver did not return a curve, so the Numerov result was retained",
            "no_experiment_prefer_physical": "there are no experimental points for ranking, so the physical partial-wave Numerov calculation was selected",
            "numerov_scale_mismatch": "Numerov shows an order-of-magnitude mismatch of at least two decades while the fast solver does not",
            "fast_materially_better": "the fast solver agrees materially better with the experimental scale and shape",
            "prefer_physical_when_close": "the two results are close, so the physical Numerov solver was preferred",
        }
        summary = (
            f"The agent ran both solvers and selected the {selected_label}: {reason_map[rationale_code]}. "
            f"Median |log10(theory/experiment)|: fast {_fmt_order(fast.get('median_abs_log10_ratio'))}, "
            f"Numerov {_fmt_order(numerov.get('median_abs_log10_ratio'))}. "
            f"Both runs were compared in the same observable ({unit}); no hidden normalization was applied."
        )
        title = "Agent solver selection"

    return {
        "selected_solver": selected,
        "rationale_code": rationale_code,
        "title": title,
        "summary": summary,
        "comparison_unit": unit,
        "diagnostics": {"fast": fast, "numerov": numerov},
    }


def arbitration_trace(decision: dict[str, Any]) -> dict[str, Any]:
    diagnostics = decision.get("diagnostics") if isinstance(decision.get("diagnostics"), dict) else {}
    return {
        "id": "solver_arbitration",
        "title": decision.get("title") or "Solver arbitration",
        "status": "done",
        "decision": decision.get("summary") or "",
        "inputs": {"solvers": ["fast", "numerov"], "hidden_normalization": False},
        "output_summary": {
            "selected_solver": decision.get("selected_solver"),
            "comparison_unit": decision.get("comparison_unit"),
            "diagnostics": diagnostics,
        },
        "alternatives": [
            {"solver": name, **(value if isinstance(value, dict) else {})}
            for name, value in diagnostics.items()
        ],
        "editable_fields": ["solver_strategy"],
    }
