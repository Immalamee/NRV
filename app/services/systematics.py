from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.services.dataset_frame import best_match
from app.services.exfor import ExforClient
from app.services.kb_store import (
    append_dataset_frame,
    append_systematics_report,
    read_dataset_frames,
)
from app.services.nuclear_utils import parse_nucleus
from app.services.optical_model import OpticalModelInput, calculate_once
from app.services.ripl4 import RIPL4Library


class SystematicsError(RuntimeError):
    pass


@dataclass
class ExperimentalSeries:
    angles: np.ndarray
    values: np.ndarray
    uncertainties: np.ndarray
    uncertainty_source: str


def _number(value: Any, default: float | None = None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def is_scientific_dataset(frame: dict[str, Any]) -> bool:
    quality = frame.get("quality") if isinstance(frame.get("quality"), dict) else {}
    source = str(frame.get("source") or "").lower()
    if quality.get("demo_only"):
        return False
    if any(marker in source for marker in ("demo", "synthetic", "seed_for_wiring")):
        return False
    return bool(quality.get("experimental") or source.startswith("exfor") or source.startswith("legacy"))


def _series_from_frame(frame: dict[str, Any]) -> ExperimentalSeries:
    points = frame.get("points") or []
    angles: list[float] = []
    values: list[float] = []
    errors: list[float] = []
    has_reported_error = False
    for point in points:
        angle = _number(point.get("angle_deg"))
        value = _number(point.get("value"))
        if angle is None or value is None or value <= 0:
            continue
        uncertainty = _number(point.get("uncertainty"))
        if uncertainty is not None and uncertainty > 0:
            has_reported_error = True
        else:
            uncertainty = max(0.08 * abs(value), 1e-8)
        angles.append(angle)
        values.append(value)
        errors.append(uncertainty)
    if len(angles) < 4:
        raise SystematicsError(
            (
                "DatasetFrame must contain at least four positive experimental points. / "
                "DatasetFrame должен содержать минимум 4 положительные экспериментальные точки"
            )
        )
    order = np.argsort(np.asarray(angles, dtype=float))
    return ExperimentalSeries(
        angles=np.asarray(angles, dtype=float)[order],
        values=np.asarray(values, dtype=float)[order],
        uncertainties=np.asarray(errors, dtype=float)[order],
        uncertainty_source="reported" if has_reported_error else "estimated_8_percent",
    )


def _pearson(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 3 or np.std(a) < 1e-15 or np.std(b) < 1e-15:
        return 0.0
    value = float(np.corrcoef(a, b)[0, 1])
    return value if math.isfinite(value) else 0.0


def _contiguous_regions(mask: np.ndarray, angles: np.ndarray, residual_z: np.ndarray) -> list[dict[str, Any]]:
    regions: list[dict[str, Any]] = []
    start: int | None = None
    for index, flag in enumerate(mask.tolist() + [False]):
        if flag and start is None:
            start = index
        if not flag and start is not None:
            end = index - 1
            local = residual_z[start : end + 1]
            regions.append(
                {
                    "angle_min_deg": float(angles[start]),
                    "angle_max_deg": float(angles[end]),
                    "points": int(end - start + 1),
                    "mean_signed_sigma": float(np.mean(local)),
                    "max_abs_sigma": float(np.max(np.abs(local))),
                    "direction": "overprediction" if float(np.mean(local)) > 0 else "underprediction",
                }
            )
            start = None
    return regions


def compare_prediction(series: ExperimentalSeries, predicted: np.ndarray) -> dict[str, Any]:
    predicted = np.asarray(predicted, dtype=float)
    if predicted.shape != series.values.shape:
        raise SystematicsError(
            "The calculated series length does not match the experiment. / Размер расчётного ряда не совпадает с экспериментом"
        )
    predicted = np.nan_to_num(predicted, nan=0.0, posinf=1e300, neginf=0.0)
    predicted = np.maximum(predicted, 1e-300)

    exp = series.values
    sigma = np.maximum(series.uncertainties, 1e-12)
    residual_abs = predicted - exp
    residual_z_abs = residual_abs / sigma
    weighted_chi2_n = float(np.mean(residual_z_abs**2))
    rmse = float(np.sqrt(np.mean(residual_abs**2)))
    mean_relative = float(np.mean(np.abs(residual_abs) / np.maximum(np.abs(exp), 1e-300)))
    log_rmse = float(np.sqrt(np.mean((np.log10(predicted) - np.log10(np.maximum(exp, 1e-300))) ** 2)))

    denominator = float(np.dot(predicted / sigma, predicted / sigma))
    shape_scale = float(np.dot(exp / sigma, predicted / sigma) / denominator) if denominator > 1e-30 else 1.0
    shape_scale = max(shape_scale, 1e-20)
    shape_prediction = predicted * shape_scale
    residual_shape = shape_prediction - exp
    residual_z_shape = residual_shape / sigma
    shape_chi2_n = float(np.mean(residual_z_shape**2))
    correlation = _pearson(np.log10(np.maximum(exp, 1e-300)), np.log10(shape_prediction))
    shape_similarity = max(0.0, min(1.0, (correlation + 1.0) / 2.0))
    coverage_1sigma = float(np.mean(np.abs(residual_z_abs) <= 1.0))
    coverage_2sigma = float(np.mean(np.abs(residual_z_abs) <= 2.0))
    failure_regions = _contiguous_regions(np.abs(residual_z_abs) > 2.0, series.angles, residual_z_abs)

    loss = (
        0.38 * math.log1p(weighted_chi2_n)
        + 0.27 * math.log1p(shape_chi2_n)
        + 0.18 * log_rmse
        + 0.12 * (1.0 - shape_similarity) * 3.0
        + 0.05 * min(abs(math.log10(shape_scale)), 4.0)
    )
    accuracy_score = float(100.0 / (1.0 + max(loss, 0.0)))

    if accuracy_score >= 75 and coverage_2sigma >= 0.7:
        status = "good"
    elif accuracy_score >= 45 or shape_similarity >= 0.8:
        status = "limited"
    else:
        status = "failed"

    dominant_pattern = "localized"
    if abs(math.log10(shape_scale)) > 0.25 and shape_chi2_n < 0.55 * weighted_chi2_n:
        dominant_pattern = "normalization"
    elif failure_regions:
        widest = max(failure_regions, key=lambda item: item["angle_max_deg"] - item["angle_min_deg"])
        if widest["angle_min_deg"] <= 25:
            dominant_pattern = "forward_angles"
        elif widest["angle_max_deg"] >= 120:
            dominant_pattern = "backward_angles"
        if sum(item["points"] for item in failure_regions) >= 0.65 * len(exp):
            dominant_pattern = "broad_range"

    worst_index = int(np.argmax(np.abs(residual_z_abs)))
    return {
        "status": status,
        "accuracy_score": round(accuracy_score, 4),
        "composite_loss": float(loss),
        "weighted_chi2_per_point": weighted_chi2_n,
        "shape_chi2_per_point": shape_chi2_n,
        "rmse": rmse,
        "log_rmse": log_rmse,
        "mean_relative_error": mean_relative,
        "shape_scale": shape_scale,
        "pearson_log": correlation,
        "shape_similarity": shape_similarity,
        "coverage_1sigma": coverage_1sigma,
        "coverage_2sigma": coverage_2sigma,
        "max_abs_sigma": float(np.max(np.abs(residual_z_abs))),
        "worst_point": {
            "angle_deg": float(series.angles[worst_index]),
            "experiment": float(exp[worst_index]),
            "calculation": float(predicted[worst_index]),
            "residual_sigma": float(residual_z_abs[worst_index]),
        },
        "failure_regions": failure_regions,
        "dominant_failure_pattern": dominant_pattern,
        "curves": {
            "angles_deg": series.angles.round(8).tolist(),
            "experiment": exp.round(12).tolist(),
            "uncertainty": sigma.round(12).tolist(),
            "calculation_absolute": predicted.round(12).tolist(),
            "calculation_shape_normalized": shape_prediction.round(12).tolist(),
            "residual_sigma": residual_z_abs.round(8).tolist(),
        },
    }


def _hypotheses(metrics: dict[str, Any]) -> list[str]:
    pattern = metrics.get("dominant_failure_pattern")
    hypotheses: list[str] = []
    if pattern == "normalization":
        hypotheses.append(
            (
                "The angular shape is described better than the absolute normalization; check "
                "experimental normalization, absorption, and cross-section units. / Форма "
                "распределения описана лучше абсолютной нормировки; проверьте нормировку, "
                "поглощение и единицы."
            )
        )
    elif pattern == "forward_angles":
        hypotheses.append(
            (
                "The disagreement is concentrated at forward angles; check Coulomb "
                "interference, angular resolution, and potential geometry. / Расхождение "
                "сосредоточено на малых углах; проверьте Coulomb-интерференцию и геометрию."
            )
        )
    elif pattern == "backward_angles":
        hypotheses.append(
            (
                "The disagreement increases at backward angles; coupled channels, "
                "compound-elastic contributions, or an insufficient surface term may matter. / "
                "Расхождение усиливается на задних углах; возможны связанные каналы, "
                "compound-elastic или недостаточный surface term."
            )
        )
    elif pattern == "broad_range":
        hypotheses.append(
            (
                "The disagreement covers most of the angular range; the systematic may lack "
                "energy, isospin, or deformation dependence. / Расхождение охватывает большую "
                "часть углового диапазона; систематике может не хватать зависимости от энергии, "
                "изоспина или деформации."
            )
        )
    else:
        hypotheses.append(
            (
                "The disagreement is local; inspect individual points, angular resolution, and "
                "neighboring energies. / Расхождение локальное; полезна проверка отдельных "
                "точек, разрешения и соседних энергий."
            )
        )
    hypotheses.append(
        (
            "These are diagnostic hypotheses, not an automatic physical conclusion; final "
            "interpretation remains with the researcher. / Это диагностические гипотезы, а "
            "не автоматический физический вывод."
        )
    )
    return hypotheses


def _dataset_identity(frame: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": frame.get("id"),
        "source": frame.get("source"),
        "source_id": frame.get("source_id"),
        "reference": frame.get("reference"),
        "reaction": frame.get("reaction"),
        "energy_mev": frame.get("energy_mev"),
        "points_count": frame.get("points_count") or len(frame.get("points") or []),
        "quality": frame.get("quality") or {},
    }


def _select_dataset(
    *,
    projectile: str,
    target: str,
    energy_mev: float,
    dataset_id: str | None,
    fetch_exfor: bool,
    import_exfor: bool,
    allow_demo: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    frames = read_dataset_frames(100000)
    dataset: dict[str, Any] | None = None
    if dataset_id:
        dataset = next((frame for frame in frames if str(frame.get("id")) == str(dataset_id)), None)
        if not dataset:
            raise SystematicsError(
                f"DatasetFrame {dataset_id} was not found. / DatasetFrame {dataset_id} не найден"
            )
    else:
        eligible = frames if allow_demo else [frame for frame in frames if is_scientific_dataset(frame)]
        dataset = best_match(
            eligible,
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            reaction_type="elastic",
        )

    exfor_result = None
    if not dataset and fetch_exfor:
        exfor_result = ExforClient().search_angular_distribution(
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            channel="elastic",
            max_datasets=8,
        )
        exfor_frames = exfor_result.get("dataset_frames") or []
        scientific = (
            exfor_frames if allow_demo else [frame for frame in exfor_frames if is_scientific_dataset(frame)]
        )
        dataset = best_match(
            scientific,
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            reaction_type="elastic",
        )
        if dataset and import_exfor:
            append_dataset_frame(dataset, source="exfor_systematics")

    return dataset, exfor_result


def _run_candidate(
    *,
    library: RIPL4Library,
    candidate: dict[str, Any],
    projectile: str,
    target: str,
    energy_mev: float,
    series: ExperimentalSeries,
    solver_mode: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    evaluated = library.evaluate(
        int(candidate["library_id"]),
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
    )
    payload = dict(evaluated["payload"])
    payload.update(
        {
            "projectile": projectile,
            "target": target,
            "energy_mev": energy_mev,
            "solver_mode": solver_mode,
            "angles_deg": series.angles.tolist(),
            "fit": False,
        }
    )
    model_input = OpticalModelInput(**payload)
    calculation = calculate_once(model_input, angles=series.angles)
    metrics = compare_prediction(series, calculation["total"])
    return {
        "library_id": candidate["library_id"],
        "name": f"RIPL-4 #{candidate['library_id']} · {candidate.get('first_author') or evaluated['record'].get('author') or 'unknown'}",
        "metadata": candidate,
        "adapter": {
            "status": evaluated["status"],
            "warnings": evaluated.get("warnings") or [],
            "parameters": evaluated["payload"],
            "components": evaluated.get("components") or {},
        },
        "metrics": metrics,
        "solver_provenance": {
            key: calculation["solver_meta"][key]
            for key in ("solver", "backend_id", "binary_sha256", "native_calls")
            if key in calculation["solver_meta"]
        },
        "hypotheses": _hypotheses(metrics),
        "solver_meta": calculation.get("solver_meta") or {},
        "integral_cross_sections": calculation.get("integral_cross_sections") or {},
        "runtime_seconds": round(time.perf_counter() - started, 5),
    }


def _disagreement(results: list[dict[str, Any]]) -> dict[str, Any]:
    if len(results) < 2:
        return {
            "available": False,
            "reason": "At least two executable systematics are required. / Нужно минимум две исполнимые систематики",
        }
    predictions = np.asarray(
        [result["metrics"]["curves"]["calculation_absolute"] for result in results],
        dtype=float,
    )
    logs = np.log10(np.maximum(predictions, 1e-300))
    spread = np.std(logs, axis=0)
    angles = results[0]["metrics"]["curves"]["angles_deg"]
    max_index = int(np.argmax(spread))
    return {
        "available": True,
        "median_log10_spread": float(np.median(spread)),
        "max_log10_spread": float(np.max(spread)),
        "max_disagreement_angle_deg": float(angles[max_index]),
        "spread_curve": spread.round(8).tolist(),
        "angles_deg": angles,
    }


def benchmark_systematics(
    *,
    projectile: str,
    target: str,
    energy_mev: float,
    dataset_id: str | None = None,
    fetch_exfor: bool = True,
    import_exfor: bool = True,
    max_systematics: int = 12,
    solver_mode: str = "nrv_original",
    allow_demo: bool = False,
    include_external: bool = True,
    save: bool = True,
) -> dict[str, Any]:
    started = time.perf_counter()
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        raise SystematicsError(
            f"Could not recognize the system {projectile} + {target}. / Не удалось распознать систему {projectile} + {target}"
        )

    dataset, exfor_result = _select_dataset(
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        dataset_id=dataset_id,
        fetch_exfor=fetch_exfor,
        import_exfor=import_exfor,
        allow_demo=allow_demo,
    )
    if not dataset:
        raise SystematicsError(
            (
                "No real experimental DatasetFrame was found. Import EXFOR/legacy data or "
                "explicitly enable allow_demo for technical testing only. / Не найден реальный "
                "экспериментальный DatasetFrame; импортируйте EXFOR/legacy данные или включите "
                "allow_demo только для технической проверки."
            )
        )
    if not allow_demo and not is_scientific_dataset(dataset):
        raise SystematicsError(
            (
                "Demo/synthetic DatasetFrame is not allowed in scientific systematics ranking. "
                "/ Demo/synthetic DatasetFrame запрещён для научного рейтинга систематик"
            )
        )

    experimental = _series_from_frame(dataset)
    library = RIPL4Library()
    candidates = library.candidates(
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        include_external=include_external,
        limit=max(25, max_systematics * 4),
    )
    executable = [item for item in candidates if item.get("adapter_status") in {"native", "adapted"}]
    external = [item for item in candidates if item.get("adapter_status") not in {"native", "adapted"}]

    results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for candidate in executable[: max(1, max_systematics)]:
        try:
            results.append(
                _run_candidate(
                    library=library,
                    candidate=candidate,
                    projectile=projectile,
                    target=target,
                    energy_mev=energy_mev,
                    series=experimental,
                    solver_mode=solver_mode,
                )
            )
        except Exception as exc:
            failures.append(
                {
                    "library_id": candidate.get("library_id"),
                    "adapter_status": candidate.get("adapter_status"),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    results.sort(key=lambda item: item["metrics"]["composite_loss"])
    for rank, result in enumerate(results, start=1):
        result["rank"] = rank
    disagreement = _disagreement(results)

    best = results[0] if results else None
    report_id_payload = f"{projectile}|{target}|{energy_mev}|{dataset.get('id')}|{time.time_ns()}"
    report = {
        "id": "SYS-" + hashlib.sha1(report_id_payload.encode("utf-8")).hexdigest()[:14],
        "kind": "SystematicsBenchmarkReport",
        "created_at": int(time.time()),
        "system": {
            "projectile": p.as_dict(),
            "target": t.as_dict(),
            "energy_mev": float(energy_mev),
            "reaction_type": "elastic",
        },
        "dataset": _dataset_identity(dataset),
        "scientific_mode": not allow_demo,
        "uncertainty_source": experimental.uncertainty_source,
        "solver_mode": solver_mode,
        "candidate_counts": {
            "compatible": len(candidates),
            "executable": len(executable),
            "benchmarked": len(results),
            "external_or_unsupported": len(external),
            "failed": len(failures),
        },
        "ranking": results,
        "best_systematic": {
            "library_id": best["library_id"],
            "name": best["name"],
            "metrics": best["metrics"],
            "hypotheses": best["hypotheses"],
        }
        if best
        else None,
        "disagreement": disagreement,
        "external_candidates": external[:25],
        "failed_candidates": failures,
        "exfor_diagnostics": {
            "status": exfor_result.get("status"),
            "diagnostics": exfor_result.get("diagnostics"),
        }
        if exfor_result
        else None,
        "interpretation": (
            "The ranking compares global systematics on one experimental dataset. It does "
            "not prove that the winner is universal; validate neighboring energies, "
            "isotopes, and independence from the original fitting sample. / Рейтинг "
            "сравнивает систематики на одном наборе и не доказывает универсальность "
            "победителя."
        ),
        "runtime_seconds": round(time.perf_counter() - started, 4),
    }
    if save:
        report["storage"] = append_systematics_report(report)
    return report


def _priority_from_report(report: dict[str, Any]) -> dict[str, Any]:
    ranking = report.get("ranking") or []
    dataset = report.get("dataset") or {}
    if not ranking:
        return {
            "score": 100.0,
            "components": {
                "model_failure": 100.0,
                "disagreement": 100.0,
                "data_sparsity": 100.0,
                "domain_risk": 100.0,
            },
            "reasons": [
                "No compatible systematic was calculated successfully. / Ни одна совместимая систематика не была успешно рассчитана."
            ],
        }
    best = ranking[0]
    metrics = best["metrics"]
    model_failure = max(0.0, min(100.0, 100.0 - float(metrics["accuracy_score"])))
    disagreement_data = report.get("disagreement") or {}
    disagreement = min(100.0, 100.0 * float(disagreement_data.get("median_log10_spread") or 0.0) / 0.6)
    points = int(dataset.get("points_count") or 0)
    data_sparsity = max(0.0, min(100.0, 100.0 * (1.0 - min(points, 30) / 30.0)))
    candidate = best.get("metadata") or {}
    edge = float(candidate.get("energy_edge_distance_mev") or 0.0)
    span = max(
        float(candidate.get("energy_max_mev") or 0.0) - float(candidate.get("energy_min_mev") or 0.0), 1e-6
    )
    domain_risk = 55.0 if candidate.get("globality") == "local" else 25.0
    if edge / span < 0.08:
        domain_risk += 25.0
    if candidate.get("adapter_status") == "adapted":
        domain_risk += 15.0
    domain_risk = min(100.0, domain_risk)
    score = 0.38 * model_failure + 0.28 * disagreement + 0.22 * data_sparsity + 0.12 * domain_risk
    reasons: list[str] = []
    if model_failure >= 55:
        reasons.append(
            "Even the best systematic disagrees noticeably with experiment. / Даже лучшая систематика заметно расходится с экспериментом."
        )
    if disagreement >= 45:
        reasons.append(
            "Compatible systematics give substantially different predictions. / Совместимые систематики дают существенно разные прогнозы."
        )
    if data_sparsity >= 55:
        reasons.append(
            "The experimental dataset is sparse or contains few angular points. / Экспериментальный набор редкий или содержит мало угловых точек."
        )
    if domain_risk >= 55:
        reasons.append(
            (
                "The case is near a declared applicability boundary or relies on an adapted "
                "potential. / Проверка близка к границе диапазона или опирается на "
                "адаптированный потенциал."
            )
        )
    pattern = metrics.get("dominant_failure_pattern")
    if pattern == "backward_angles":
        reasons.append(
            (
                "The main failure is at backward angles; inspect coupled channels and "
                "compound-elastic contributions. / Основной отказ наблюдается на задних углах; "
                "проверьте связанные каналы и compound-elastic."
            )
        )
    elif pattern == "forward_angles":
        reasons.append(
            (
                "The main failure is at forward angles; inspect Coulomb interference and "
                "geometry. / Основной отказ наблюдается на малых углах; проверьте "
                "Coulomb-интерференцию и геометрию."
            )
        )
    elif pattern == "broad_range":
        reasons.append(
            (
                "The failure covers a broad angular range; a new systematic or additional "
                "physics may be required. / Отказ охватывает широкий диапазон; возможна "
                "потребность в новой систематике или дополнительной физике."
            )
        )
    if not reasons:
        reasons.append(
            (
                "No critical failure was detected, but validate neighboring energies and "
                "isotopes. / Критических признаков не найдено, но проверьте соседние энергии и "
                "изотопы."
            )
        )
    return {
        "score": round(float(score), 3),
        "components": {
            "model_failure": round(model_failure, 3),
            "disagreement": round(disagreement, 3),
            "data_sparsity": round(data_sparsity, 3),
            "domain_risk": round(domain_risk, 3),
        },
        "reasons": reasons,
    }


def _neighborhood_comparisons(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for cell in cells:
        nucleus = parse_nucleus(cell.get("target") or "")
        symbol = nucleus.symbol if nucleus else str(cell.get("target") or "unknown")
        groups.setdefault((str(cell.get("projectile")), symbol), []).append(cell)
    output: list[dict[str, Any]] = []
    for (projectile, symbol), items in groups.items():
        if len(items) < 2:
            continue
        winners: dict[str, int] = {}
        for item in items:
            key = str(item.get("best_library_id"))
            winners[key] = winners.get(key, 0) + 1
        ordered_winners = sorted(winners.items(), key=lambda pair: (-pair[1], pair[0]))
        dominant_id, dominant_count = ordered_winners[0]
        switches = sum(
            1
            for left, right in zip(items, items[1:])
            if left.get("best_library_id") != right.get("best_library_id")
        )
        output.append(
            {
                "projectile": projectile,
                "target_chain": symbol,
                "cases": len(items),
                "dominant_library_id": int(dominant_id) if dominant_id not in {"None", "null"} else None,
                "dominant_fraction": dominant_count / len(items),
                "winner_switches": switches,
                "mean_accuracy": float(
                    np.mean([float(item.get("best_accuracy_score") or 0.0) for item in items])
                ),
                "mean_priority": float(
                    np.mean(
                        [float((item.get("research_priority") or {}).get("score") or 0.0) for item in items]
                    )
                ),
                "interpretation": (
                    "Победитель нестабилен вдоль цепочки; это приоритетная область для сравнения систематик."
                    if switches
                    else "Одна систематика сохраняет лидерство на доступных соседних реакциях; требуется независимая проверка на новых данных."
                ),
            }
        )
    return sorted(output, key=lambda item: (-item["mean_priority"], -item["winner_switches"]))


def build_applicability_map(
    *,
    max_cases: int = 25,
    max_systematics: int = 6,
    solver_mode: str = "nrv_original",
    allow_demo: bool = False,
    save: bool = True,
    progress_callback=None,
    cancel_callback=None,
) -> dict[str, Any]:
    frames = read_dataset_frames(100000)
    eligible = [frame for frame in frames if allow_demo or is_scientific_dataset(frame)]
    cases: list[dict[str, Any]] = []
    seen: set[tuple[str, str, float, str]] = set()
    for frame in eligible:
        p = frame.get("projectile") or {}
        t = frame.get("target") or {}
        projectile = p.get("normalized") or p.get("raw")
        target = t.get("normalized") or t.get("raw")
        energy = _number(frame.get("energy_mev"))
        if not projectile or not target or energy is None:
            continue
        key = (str(projectile), str(target), round(float(energy), 6), str(frame.get("id")))
        if key in seen:
            continue
        seen.add(key)
        cases.append(
            {
                "frame": frame,
                "projectile": str(projectile),
                "target": str(target),
                "energy_mev": float(energy),
            }
        )
    cases.sort(
        key=lambda item: (
            parse_nucleus(item["target"]).z if parse_nucleus(item["target"]) else 999,
            item["energy_mev"],
        )
    )

    reports: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    selected_cases = cases[: max(1, max_cases)]
    for case_index, case in enumerate(selected_cases, start=1):
        if cancel_callback and cancel_callback():
            break
        if progress_callback:
            progress_callback(
                case_index - 1,
                len(selected_cases),
                f"System {case['projectile']} + {case['target']} at {case['energy_mev']} MeV",
            )
        try:
            report = benchmark_systematics(
                projectile=case["projectile"],
                target=case["target"],
                energy_mev=case["energy_mev"],
                dataset_id=case["frame"].get("id"),
                fetch_exfor=False,
                import_exfor=False,
                max_systematics=max_systematics,
                solver_mode=solver_mode,
                allow_demo=allow_demo,
                include_external=True,
                save=False,
            )
            priority = _priority_from_report(report)
            best = report.get("best_systematic") or {}
            target_nucleus = parse_nucleus(case["target"])
            reports.append(
                {
                    "dataset_id": case["frame"].get("id"),
                    "projectile": case["projectile"],
                    "target": case["target"],
                    "z": target_nucleus.z if target_nucleus else None,
                    "n": target_nucleus.n if target_nucleus else None,
                    "a": target_nucleus.a if target_nucleus else None,
                    "energy_mev": case["energy_mev"],
                    "best_library_id": best.get("library_id"),
                    "best_name": best.get("name"),
                    "best_accuracy_score": (best.get("metrics") or {}).get("accuracy_score"),
                    "best_failure_pattern": (best.get("metrics") or {}).get("dominant_failure_pattern"),
                    "systematics_benchmarked": report["candidate_counts"]["benchmarked"],
                    "disagreement": report.get("disagreement"),
                    "research_priority": priority,
                }
            )
        except Exception as exc:
            failures.append(
                {
                    "dataset_id": case["frame"].get("id"),
                    "system": f"{case['projectile']} + {case['target']} @ {case['energy_mev']} MeV",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    if progress_callback:
        progress_callback(len(reports) + len(failures), len(selected_cases), "Building the applicability map")
    reports.sort(key=lambda item: item["research_priority"]["score"], reverse=True)
    map_id = "MAP-" + hashlib.sha1(f"{time.time_ns()}|{len(reports)}".encode()).hexdigest()[:14]
    result = {
        "id": map_id,
        "kind": "SystematicsApplicabilityMap",
        "created_at": int(time.time()),
        "scientific_mode": not allow_demo,
        "solver_mode": solver_mode,
        "cases_available": len(cases),
        "cases_analyzed": len(reports),
        "cells": reports,
        "failed_cases": failures,
        "top_research_priorities": reports[:10],
        "neighborhood_comparisons": _neighborhood_comparisons(reports),
        "interpretation": (
            "A high Research Priority Score combines poor model agreement, systematic "
            "disagreement, sparse data, and extrapolation risk. It is a planning aid, not "
            "an automatic physical diagnosis. / Высокий Research Priority Score - "
            "инструмент планирования, а не автоматический физический диагноз."
        ),
    }
    if save:
        result["storage"] = append_systematics_report(result)
    return result
