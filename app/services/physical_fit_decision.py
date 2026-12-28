from time import monotonic

import numpy as np

from app.services.fit_quality import compare_fit_quality, evaluate_fit_quality
from app.services.fit_protocol import assess_physical_result, build_physical_fit_policy
from app.services.integration_defaults import opticmod_grid_check
from app.services.optical_model import OpticalModelInput


PROFILE = {
    "version": "3.0.2-1",
    "max_chi2_per_point_delta": 0.10,
    "max_rms_reported_sigma": 0.50,
    "max_rms_relative_difference": 0.02,
    "min_reported_points": 4,
    "min_reported_fraction": 0.5,
    "grid_relative_tolerance": 0.01,
    "max_finalists": 3,
    "extra_solver_calls": 30,
    "extra_seconds": 90,
}
GRID_FIELDS = (
    "radial_step",
    "rmax",
    "lcut",
    "lmax",
    "coulomb_matching",
    "output_angle_min_deg",
    "output_angle_max_deg",
    "output_angle_step_deg",
)
CONTEXT_FIELDS = (
    "projectile",
    "target",
    "energy_mev",
    "energy_frame",
    "dataset_frame_id",
    "experimental_angle_frame",
    "experimental_value_frame",
    "cross_section_scale",
    "solver_mode",
)
SOURCE_RULES = [
    {
        "id": "kd03_scope",
        "candidate_prefix": "builtin:koning-delaroche-2003-",
        "type": "publication_scope",
        "confidence": "verified_primary_source",
        "title": "Local and global nucleon optical models from 1 keV to 200 MeV",
        "doi": "10.1016/S0375-9474(02)01321-0",
        "section": "Abstract and sections 4-5",
        "scope": {
            "projectiles": ["p", "n"],
            "energy_mev": [0.001, 200],
            "frame": "lab",
            "target_mass": [24, 209],
            "structure": "near-spherical",
            "structure_verification": "unavailable",
        },
        "possible_training_overlap": "The paper used elastic angular distributions. Verify the specific dataset against the publication.",
    },
    {
        "id": "fulmer_hafele_ambiguity",
        "type": "empirical_guidance",
        "confidence": "verified_primary_source",
        "title": "Optical-Model-Family Ambiguity Resolved for Elastic Scattering",
        "doi": "10.1103/PhysRevC.8.172",
        "section": "Abstract",
        "scope": {"system": "He-3 + Ni-60", "energy_mev": [29.6, 71.1]},
    },
    {
        "id": "van_oers_cameron_observables",
        "type": "empirical_guidance",
        "confidence": "verified_primary_source",
        "title": "Optical-Model Analysis of p-O-16 Elastic Scattering",
        "doi": "10.1103/PhysRev.184.1061",
        "section": "Abstract",
        "scope": {"system": "p + O-16", "energy_mev": [23, 53]},
    },
    {
        "id": "lovell_parameter_correlation",
        "type": "empirical_guidance",
        "confidence": "verified_primary_source",
        "title": "Uncertainty Quantification for Optical Model Parameters",
        "url": "https://arxiv.org/abs/1611.01526",
        "section": "Abstract and results",
        "scope": {"projectiles": ["n", "d"], "energy_mev_per_a": [5, 25], "target_mass": [12, 208]},
    },
]


def samples(calculation):
    series = calculation.get("series") or {}
    arrays = [
        np.asarray(series.get(key) if series.get(key) is not None else [], dtype=float)
        for key in (
            "experimental_angles_deg",
            "experimental",
            "calculated_before_at_experiment",
            "experimental_uncertainty",
            "fit_uncertainty",
        )
    ]
    angles, values, predicted, reported, weights = arrays
    if not len(angles) or len(angles) != len(values) or len(values) != len(predicted):
        return None
    if len(reported) != len(values):
        reported = np.zeros_like(values)
    if len(weights) != len(values):
        weights = np.where(reported > 0, reported, np.maximum(0.08 * np.abs(values), 1e-6))
    if not all(np.isfinite(x).all() for x in (angles, values, predicted, weights)) or np.any(weights <= 0):
        return None
    return angles, values, predicted, reported, weights


def quality(calculation, n_parameters=0, changes=None):
    points = samples(calculation)
    if points is None:
        return {"available": False, "acceptable": False}
    angles, observed, predicted, _, weights = points
    rows = (calculation.get("data_card") or {}).get("comparison_points") or []
    series_ids = (
        [row["series_id"] for row in rows]
        if len(rows) == len(angles) and all(row.get("series_id") for row in rows)
        else None
    )
    return evaluate_fit_quality(
        angles,
        observed,
        predicted,
        weights,
        fitted_parameter_count=n_parameters,
        parameter_changes=changes,
        series_ids=series_ids,
    )


def context(calculation):
    inp = calculation.get("input") or {}
    meta = calculation.get("solver_meta") or {}
    series = calculation.get("series") or {}
    observable = series.get("observable")
    reported = samples(calculation)
    return {
        **{key: inp.get(key) for key in (*CONTEXT_FIELDS, *GRID_FIELDS)},
        "kernel": meta.get("binary_sha256") or PROFILE["version"],
        "adapter": meta.get("adapter_version"),
        "effective_lmax": meta.get("lmax", inp.get("lmax")),
        "observable": observable,
        "units": "dimensionless" if str(observable).startswith("ratio") else "mb/sr",
        "interpolation": "solver experimental-angle samples only",
        "point_ids": [
            str(row.get("point_id"))
            for row in (calculation.get("data_card") or {}).get("comparison_points", [])
        ],
        "weights": "selected_weights" if reported is not None and np.any(reported[3] <= 0) else "reported",
    }


def paired(a, b, *, common_grid=True):
    left, right = samples(a), samples(b)
    ac, bc = context(a), context(b)
    if not common_grid:
        for key in GRID_FIELDS:
            ac.pop(key, None)
            bc.pop(key, None)
    return (
        left is not None
        and right is not None
        and ac == bc
        and all(np.array_equal(left[i], right[i]) for i in (0, 1, 3, 4))
    )


def volume_integrals(calculation):
    validation = calculation.get("validation_before") or {}
    integrals = validation.get("volume_integrals") or {}
    return {
        "definition": "4π∫U(r)r²dr/(Ap At)",
        "unit": "MeV fm³ per nucleon pair",
        "components": ["central volume", "central surface"],
        "signed": integrals,
        "magnitude": {key: abs(x) if x is not None else None for key, x in integrals.items()},
    }


def curve_distance(a, b):
    if not paired(a, b, common_grid=False):
        return {"classification": "incomparable"}
    angles, obs, left, errors, weights = samples(a)
    right = samples(b)[2]
    order = np.argsort(angles, kind="stable")
    reported = errors > 0
    delta = abs(left - right)
    reliable = int(reported.sum()) >= max(
        PROFILE["min_reported_points"], len(obs) * PROFILE["min_reported_fraction"]
    )
    rms = float(np.sqrt(np.mean((delta[reported] / errors[reported]) ** 2))) if reported.any() else None
    relative = float(np.sqrt(np.mean((delta / np.maximum(np.maximum(abs(left), abs(right)), 1e-12)) ** 2)))
    separated = (reported & (delta > errors))[order]
    run = bool(np.any(separated[:-1] & separated[1:]))
    diff = abs(quality(a)["chi2_per_point"] - quality(b)["chi2_per_point"])
    close = diff <= PROFILE["max_chi2_per_point_delta"]
    if reliable:
        status = "close" if close and rms <= PROFILE["max_rms_reported_sigma"] and not run else "distinct"
    else:
        status = (
            "limited_close"
            if close and relative <= PROFILE["max_rms_relative_difference"]
            else "limited_distinct"
        )
    differences = [
        {
            "angle_deg": float(angles[i]),
            "left": float(left[i]),
            "right": float(right[i]),
            "difference_in_weight_units": float(delta[i] / weights[i]),
            "chi2_left": float(((left[i] - obs[i]) / weights[i]) ** 2),
            "chi2_right": float(((right[i] - obs[i]) / weights[i]) ** 2),
        }
        for i in order
    ]
    outside = []
    sa, sb = a["series"], b["series"]
    xa, xb = np.asarray(sa.get("angles_deg", [])), np.asarray(sb.get("angles_deg", []))
    ya, yb = sa.get("calculated_before"), sb.get("calculated_before")
    if (
        len(xa)
        and len(xb)
        and ya is not None
        and yb is not None
        and len(xa) == len(ya)
        and len(xb) == len(yb)
    ):
        mask = ((xa < angles.min()) | (xa > angles.max())) & (xa >= xb.min()) & (xa <= xb.max())
        indexes = np.flatnonzero(mask)
        for i, y in zip(indexes, np.interp(xa[indexes], xb, yb)):
            outside.append({"angle_deg": float(xa[i]), "left": float(ya[i]), "right": float(y)})
    return {
        "classification": status,
        "chi2_per_point_delta": diff,
        "rms_reported_sigma": rms,
        "rms_relative": relative,
        "consecutive_separation": run,
        "reported_points": int(reported.sum()),
        "measured_points": differences,
        "outside_measured_range": outside,
    }


def baseline_usable(trial):
    calc = trial.get("calculation") or {}
    if not calc or trial.get("error") or not (trial.get("validation") or {}).get("ok"):
        return False
    protocol = calc.get("numerical_protocol") or {}
    if (calc.get("input") or {}).get("solver_mode") != "nrv_original":
        return protocol.get("converged") is True
    if protocol.get("convergence_checked") is not True or protocol.get("convergence_error"):
        return False
    measured = opticmod_grid_check(protocol.get("maximum_relative_curve_change"))
    if measured["converged"]:
        return protocol.get("converged") is True
    return measured["grid_warning"] and protocol.get("grid_warning") is True


def choose_baseline(ranked, preferred=None):
    """Сначала выбираем семейство по оценке кривой, затем сравниваем области применимости внутри него"""
    if not ranked:
        return None, {}
    eligible = [row for row in ranked if baseline_usable(row)]
    ordered = eligible or [row for row in ranked if row.get("calculation")]
    if not ordered:
        return None, {}
    seed = ordered[0]
    choices = [
        row
        for row in ordered
        if row is seed
        or curve_distance(seed.get("calculation") or {}, row.get("calculation") or {})["classification"]
        in {"close", "limited_close"}
    ]

    def tie_order(row):
        scope = row.get("applicability") or {}
        return (
            scope.get("screening_level")
            or (1 if scope.get("applicability_match") == "declared_range" else 2),
            bool(scope.get("requires_experimental_validation")),
            float(row.get("scope_penalty") or 0),
            str(row["candidate_id"]),
        )

    explicit = next((row for row in ordered if row["candidate_id"] == preferred), None)
    measured = any(samples(row["calculation"]) is not None for row in ordered)
    winner = explicit or (
        min(choices, key=tie_order)
        if measured
        else min(
            ordered,
            key=lambda row: (
                tie_order(row)[:3],
                row.get("rank_from_registry") or float("inf"),
                row["candidate_id"],
            ),
        )
    )
    starting_only = not measured
    alternatives = []
    for row in ranked:
        if row is winner:
            continue
        similarity = curve_distance(winner["calculation"], row.get("calculation") or {})
        alternatives.append(
            {
                "candidate_id": row["candidate_id"],
                "source": row.get("omp_selection"),
                "scope": row.get("applicability"),
                "usable": baseline_usable(row),
                "comparison": similarity,
                "angle_bands": (row.get("quality") or {}).get("angle_bands"),
                "volume_integrals": volume_integrals(row.get("calculation") or {}),
                "same_effective_input": bool(
                    row.get("reused_calculation_from")
                    in {winner["candidate_id"], winner.get("reused_calculation_from")}
                    and row.get("reused_calculation_from")
                )
                or winner.get("reused_calculation_from") == row["candidate_id"],
            }
        )
    return winner, {
        "profile": PROFILE["version"],
        "candidate_id": winner["candidate_id"],
        "reason": "researcher_choice"
        if explicit or winner["candidate_id"] == "manual"
        else "starting_scope"
        if starting_only
        else "scope_and_record_order"
        if len(choices) > 1
        else "best_baseline_score",
        "starting_only": starting_only,
        "usable": baseline_usable(winner),
        "source": winner.get("omp_selection"),
        "scope": winner.get("applicability"),
        "source_rules": [
            rule
            for rule in SOURCE_RULES
            if not rule.get("candidate_prefix")
            or any(row["candidate_id"].startswith(rule["candidate_prefix"]) for row in ranked)
        ],
        "volume_integrals": volume_integrals(winner["calculation"]),
        "alternatives": alternatives,
        "additional_observable": {"status": "unavailable", "uncalibrated_native_fields": ["SIG", "SIG_TOT"]},
        "curve_family": [
            winner["candidate_id"],
            *(row["candidate_id"] for row in alternatives if row["comparison"]["classification"] == "close"),
        ],
        "reference_comparison": "unavailable_without_matching_definition_and_measurements",
    }


def one_fallback_point(before, after):
    angles, obs, left, reported, weights = samples(before)
    right = samples(after)[2]
    gain = ((left - obs) / weights) ** 2 - ((right - obs) / weights) ** 2
    total = float(gain.sum())
    return [float(angles[i]) for i in np.flatnonzero((reported <= 0) & (gain >= total))] if total > 0 else []


def comparable_measurements(baseline, calculation):
    if not calculation:
        return True
    left, right = context(baseline), context(calculation)
    for key in (*CONTEXT_FIELDS, "observable", "units", "point_ids", "weights"):
        if left[key] and right[key] and left[key] != right[key]:
            return False
    measured, compared = samples(baseline), samples(calculation)
    return (
        measured is None
        or compared is None
        or all(np.array_equal(measured[i], compared[i]) for i in (0, 1, 3, 4))
    )


def fit_rank(trial, metrics):
    chi2 = metrics.get("chi2_per_point")
    return (
        chi2 if chi2 is not None and np.isfinite(chi2) else float("inf"),
        len(trial["free_parameters"]),
        trial["attempt_id"],
    )


def final_decision(winner, trials, dataset, calculate, cancel, *, auto_fit, drift_limit):
    started = monotonic()
    result = {
        "profile": PROFILE,
        "baseline_id": winner.get("candidate_id"),
        "status": "fit_skipped",
        "reason": "fit_not_requested" if not auto_fit else "no_compatible_dataset",
        "finalists": [],
    }
    if dataset:
        result["experiment_source"] = {
            key: dataset.get(key)
            for key in ("id", "source", "source_id", "source_url", "angle_frame", "value_frame", "y_unit")
        }
    baseline = winner.get("calculation") or {}
    baseline_samples = samples(baseline)
    if baseline_samples is not None:
        result.update(
            context=context(baseline),
            baseline_quality=quality(baseline),
            baseline_numerical_protocol=baseline.get("numerical_protocol"),
            comparison_points=(baseline.get("data_card") or {}).get("comparison_points", []),
            fallback_points=int(np.sum(baseline_samples[3] <= 0)),
        )
    if not baseline_usable(winner):
        result.update(status="review", reason="baseline_not_verified")
        return None, result
    if not auto_fit or not dataset or len(dataset.get("points") or []) < 4:
        return None, result
    result.update(status="baseline_retained", reason="no_eligible_local_fit")
    eligible = sorted(
        (
            trial
            for trial in trials
            if trial.get("fit_success")
            and (trial.get("comparison") or {}).get("accepted")
            and (trial.get("physical_assessment") or {}).get("ok")
            and (trial.get("validation_after") or {}).get("ok")
            and not (trial.get("statistical_diagnostics") or {}).get("rank_deficient")
            and not (trial.get("statistical_diagnostics") or {}).get("ill_conditioned")
            and comparable_measurements(baseline, trial.get("calculation"))
        ),
        key=lambda trial: fit_rank(trial, trial["after_quality"]),
    )[: PROFILE["max_finalists"]]
    if not eligible:
        if trials and all(trial.get("error") for trial in trials):
            result.update(status="review", reason="all_fit_attempts_failed")
        return None, result
    inp = dict(baseline["input"])
    requested = baseline.get("requested_input") or inp
    inp.update(
        experimental_points=requested.get("experimental_points") or dataset["points"],
        experimental_angle_frame=requested.get("experimental_angle_frame")
        or dataset.get("angle_frame")
        or "cm",
        experimental_value_frame=requested.get("experimental_value_frame") or dataset.get("value_frame"),
        fit=False,
        fit_parameters=[],
        auto_integration_grid=False,
        fit_profile_normalization=False,
    )
    native = inp.get("solver_mode") == "nrv_original"
    out_range = (baseline.get("data_card") or {}).get("output_angle_range_deg")
    if out_range:
        inp.update(output_angle_min_deg=out_range[0], output_angle_max_deg=out_range[1])
    cache = {}

    def solve(fields):
        cancel()
        model = OpticalModelInput.model_validate(fields)
        key = model.model_dump_json()
        if key not in cache:
            if (
                monotonic() - started > PROFILE["extra_seconds"]
                or len(cache) >= PROFILE["extra_solver_calls"]
            ):
                result["budget_exhausted"] = True
                raise TimeoutError("Final verification budget exhausted.")
            cache[key] = None
            cache[key] = calculate(model)
        if cache[key] is None:
            raise ValueError("The equivalent calculation failed.")
        cancel()
        return cache[key]

    grids = {key: inp[key] for key in GRID_FIELDS if key in inp}
    h = inp["radial_step"]
    refined_h = baseline["numerical_protocol"].get("refined_step_fm") or h * 0.5
    if native and inp["rmax"] / refined_h > 500:
        result.update(status="review", reason="common_refinement_unavailable")
        return None, result
    fine = {**grids, "radial_step": refined_h}
    result["grid"] = {"coarse": grids, "refined": fine}
    chosen = None
    try:
        coarse_base = solve(inp)
        fine_base = solve({**inp, **fine})
        if native:
            baseline_grid = _opticmod_refinement_protocol(coarse_base, fine_base)
            result["baseline_grid_check"] = baseline_grid
            baseline_grid_usable = baseline_grid["converged"] or baseline_grid["grid_warning"]
        else:
            baseline_grid_usable = grid_stable(coarse_base, fine_base)
        if not baseline_grid_usable:
            raise ValueError("The baseline is unstable on the shared grid.")
        result.update(context=context(fine_base), baseline_quality=quality(fine_base))
        result["comparison_points"] = (fine_base.get("data_card") or {}).get("comparison_points", [])
        result["fallback_points"] = int(np.sum(samples(fine_base)[3] <= 0))
        result["reason"] = "no_fit_beats_baseline"
        for trial in eligible:
            audit = {
                "attempt_id": trial["attempt_id"],
                "candidate_id": trial["candidate_id"],
                "optimizer_success": trial["fit_success"],
                "local_improvement": trial["comparison"]["accepted"],
                "free_parameters": trial["free_parameters"],
            }
            result["finalists"].append(audit)
            fields = {**inp, **trial["fitted_parameters"], **grids, "auto_integration_grid": False}
            fields.update({key: inp.get(key) for key in CONTEXT_FIELDS})
            try:
                coarse_fit = solve(fields)
                fine_fit = solve({**fields, **fine})
                if not paired(coarse_base, coarse_fit) or not paired(fine_base, fine_fit):
                    raise ValueError(
                        "The experimental points, observable, solver or effective grids are different."
                    )
                if not (fine_fit.get("validation_before") or {}).get("ok"):
                    raise ValueError("The finalized potential failed validation.")
                count = len(trial["free_parameters"])

                def compare(a, b):
                    fitted_quality = quality(b, count, trial.get("parameter_relative_changes"))
                    return compare_fit_quality(
                        quality(a), fitted_quality, max_allowed_parameter_change=drift_limit
                    ), fitted_quality

                coarse_comparison, _ = compare(coarse_base, coarse_fit)
                comparison, fitted_quality = compare(fine_base, fine_fit)
                if native:
                    fitted_grid = _opticmod_refinement_protocol(coarse_fit, fine_fit)
                    audit["numerical_protocol"] = {"fitted_solution_convergence": fitted_grid}
                    stable = fitted_grid["converged"]
                    grid_usable = stable or fitted_grid["grid_warning"]
                else:
                    stable = grid_usable = grid_stable(coarse_fit, fine_fit)
                influence = one_fallback_point(fine_base, fine_fit)
                audit.update(
                    quality=fitted_quality,
                    coarse_comparison=coarse_comparison,
                    comparison=comparison,
                    grid_stable=stable,
                    dominant_fallback_angles=influence,
                )
                if (
                    not grid_usable
                    or coarse_comparison["accepted"] != comparison["accepted"]
                    or (comparison["accepted"] and influence)
                ):
                    audit["status"] = "review"
                elif comparison["accepted"]:
                    audit["status"] = "accepted"
                    rank = fit_rank(trial, fitted_quality)
                    if np.isfinite(rank[0]) and (chosen is None or rank < chosen[0]):
                        if native:
                            trial = {
                                **trial,
                                "numerical_protocol": {
                                    **(trial.get("numerical_protocol") or {}),
                                    **audit["numerical_protocol"],
                                },
                            }
                        chosen = (rank, trial, fields, fine_fit, fitted_quality, comparison)
                else:
                    audit["status"] = "baseline_retained"
            except InterruptedError:
                raise
            except (ValueError, RuntimeError, OSError) as exc:
                audit.update(status="review", error=str(exc))
                if result.get("budget_exhausted"):
                    break
        if chosen is not None:
            _, trial, fields, fit, q, comparison = chosen
            if not result.get("budget_exhausted"):
                result["explanation"] = explain(fine_base, fit, trial, {**fields, **fine}, solve)
            result.update(
                status="fit_accepted", reason="wins_final_comparison", attempt_id=trial["attempt_id"]
            )
            return verified_calculation(trial, fine_base, fit, q, comparison), result
        if result.get("budget_exhausted") or any(row["status"] == "review" for row in result["finalists"]):
            result.update(status="review", reason="verification_incomplete_or_unstable")
        return None, result
    except InterruptedError:
        raise
    except (ValueError, RuntimeError, OSError) as exc:
        result.update(status="review", reason="verification_incomplete_or_unstable", error=str(exc))
        return None, result
    finally:
        result["direct_calls"] = len(cache)
        result["elapsed_seconds"] = monotonic() - started


def grid_stable(coarse, fine):
    if not paired(coarse, fine, common_grid=False):
        return False
    return _grid_change(coarse, fine) < PROFILE["grid_relative_tolerance"]


def _grid_change(coarse, fine):
    a, b = samples(coarse)[2], samples(fine)[2]
    return float(np.max(abs(a - b) / np.maximum(abs(b), 1e-12)))


def _opticmod_refinement_protocol(coarse, fine):
    valid = paired(coarse, fine, common_grid=False) and all(
        (calculation.get("validation_before") or {}).get("ok") for calculation in (coarse, fine)
    )
    return {
        **opticmod_grid_check(_grid_change(coarse, fine) if valid else None),
        "successful_step_fm": (coarse.get("input") or {}).get("radial_step"),
        "refined_step_fm": (fine.get("input") or {}).get("radial_step"),
    }


def verified_calculation(trial, baseline, fit, q, comparison):
    original = trial["calculation"]
    baseline_series, fit_series = baseline["series"], fit["series"]
    combined = {
        **baseline_series,
        "calculated_after": fit_series["calculated_before"],
        "calculated_after_at_experiment": fit_series["calculated_before_at_experiment"],
    }
    result = {
        **baseline,
        "series": combined,
        "quality_before": quality(baseline),
        "quality_after": q,
        "fit_comparison": comparison,
        "fit_engine": original.get("fit_engine"),
        "potential_after": fit.get("potential"),
        "validation_after": fit.get("validation_before"),
        "integral_cross_sections_after": fit.get("integral_cross_sections"),
    }
    if fit.get("solver_meta"):
        result["solver_meta_after"] = fit["solver_meta"]
    if (
        fit_series.get("polarization") is not None
        and fit_series["angles_deg"] == baseline_series["angles_deg"]
    ):
        combined["polarization_after"] = fit_series["polarization"]
    result["fit"] = {**original["fit"], "accepted": True, "quality_decision": comparison}
    return {
        **trial,
        "calculation": result,
        "after_quality": q,
        "validation_after": result["validation_after"],
    }


def structure(angles, observed, predicted, reported):
    """Для экстремума нужны измеренные точки с обеих сторон"""
    order = np.argsort(angles, kind="stable")
    angles, observed, predicted, reported = (x[order] for x in (angles, observed, predicted, reported))
    for i in range(1, len(angles) - 1):
        segment = slice(i - 1, i + 2)
        values, errors = observed[segment], reported[segment]
        if (
            angles[i - 1] < angles[i] < angles[i + 1]
            and np.all(values > 0)
            and np.all(errors > 0)
            and min(values[0] - errors[0], values[2] - errors[2]) > values[1] + errors[1]
        ):
            return {"indices": order[segment], "angles": angles[segment].tolist()}
    return None


def explain(baseline, fit, trial, fields, solve):
    angles, observed, base_curve, reported, weights = samples(baseline)
    feature = structure(angles, observed, base_curve, reported)
    out = {
        "status": "insufficient_data",
        "features": [],
        "probes": [],
        "curves": {
            "angles_deg": angles.tolist(),
            "experiment": observed.tolist(),
            "baseline": base_curve.tolist(),
            "fit": samples(fit)[2].tolist(),
            "experimental_uncertainty": reported.tolist(),
        },
        "volume_integrals": {"baseline": volume_integrals(baseline), "fitted": volume_integrals(fit)},
    }
    sensitivity = trial.get("sensitivity")
    if sensitivity:
        out["screening_sensitivity"] = {
            "sampled_points": sensitivity.get("sampled_points"),
            "correlations": sensitivity.get("correlations"),
            "purpose": "preliminary_screening_not_final_attribution",
        }
    if np.all(observed > 0) and np.all(base_curve > 0):
        offsets = np.log(base_curve / observed)
        if abs(float(np.median(offsets))) > 0.2 and float(np.std(offsets)) < 0.15:
            out["normalization_diagnostic"] = {
                "status": "check_source_units_and_frame",
                "log_scale_offset": float(np.median(offsets)),
            }
    if feature is None:
        return out
    indices = feature["indices"]
    reference = trial.get("candidate_starting_parameters") or trial.get("starting_parameters") or {}
    final_curve = samples(fit)[2]
    observed_min = angles[indices[1]]

    def measure(curve):
        local = np.maximum(curve[indices], 1e-300)
        return {
            "minimum_offset_deg": float(angles[indices[np.argmin(local)]] - observed_min),
            "log_contrast": float(np.log(max(local[0], local[2]) / local[1])),
        }

    point_ids = context(baseline)["point_ids"]
    out["features"] = [
        {
            "kind": "shift_and_contrast",
            "angle_interval_deg": feature["angles"],
            "point_ids": [point_ids[i] if i < len(point_ids) else f"row:{i + 1}" for i in indices],
            "experimental": measure(observed),
            "baseline": measure(base_curve),
            "fitted": measure(final_curve),
        }
    ]
    policy = build_physical_fit_policy(
        fields["projectile"],
        fields["target"],
        fields["energy_mev"],
        protocol_hint="nrv1" if fields.get("solver_mode") == "nrv_original" else "auto",
    )
    parameters = [
        p
        for p in ("r0", "v0", "w0", "surface_w0")
        if p in reference and fields.get(p) is not None and fields.get(p) != 0
    ]
    responses = {}
    for p in parameters:
        start, final = reference[p], fields[p]
        if start is None:
            continue
        lo, hi = policy.bounds.get(p, (-float("inf"), float("inf")))
        step = max(abs(float(final)) * 0.02, 0.002)
        for kind, target in (
            ("negative", max(lo, final - step)),
            ("positive", min(hi, final + step)),
            ("revert", start),
        ):
            if target == final:
                continue
            probe = {
                "parameter": p,
                "kind": kind,
                "start": start,
                "fitted": final,
                "requested": target,
                "unit": "fm" if p.endswith("r0") else "MeV",
            }
            out["probes"].append(probe)
            try:
                payload = {**fields, p: target}
                if not assess_physical_result(policy=policy, parameters=payload)["ok"]:
                    raise ValueError("The isolated change violates the physical bounds.")
                curve = solve(payload)
                if not paired(fit, curve):
                    raise ValueError("The probe does not share the final comparison inputs.")
                actual = curve["input"].get(p)
                prediction = samples(curve)[2]
                vector = (prediction - final_curve) / weights
                probe.update(
                    status="calculated",
                    effective=actual,
                    metrics=measure(prediction),
                    physical_change=list(vector[indices]),
                    curve_at_experiment=prediction.tolist(),
                    native_effective_input=(curve.get("solver_meta") or {}).get("effective_input"),
                    native_call_ids=[
                        c["call_id"] for c in (curve.get("solver_meta") or {}).get("native_calls", [])
                    ],
                )
                if kind == "revert":
                    responses[p] = vector
            except InterruptedError:
                raise
            except (ValueError, RuntimeError, OSError) as exc:
                probe.update(status="unavailable", reason=str(exc))
    out["status"] = "possible" if responses else "insufficient_data"
    keys = list(responses)
    ambiguous = []
    for i, p in enumerate(keys):
        for q in keys[i + 1 :]:
            a, b = responses[p], responses[q]
            norm = np.linalg.norm(a) * np.linalg.norm(b)
            if norm > 0 and abs(float(np.dot(a, b) / norm)) >= 0.9:
                ambiguous.append([p, q])
    if ambiguous:
        out.update(status="not_separable", correlated_groups=ambiguous)
    else:
        feature_evidence = out["features"][0]
        observed_features = feature_evidence["experimental"]
        fitted_features = feature_evidence["fitted"]
        baseline_features = feature_evidence["baseline"]
        confirmed = []
        for probe in out["probes"]:
            if probe["kind"] != "revert" or probe.get("status") != "calculated":
                continue
            for key in ("minimum_offset_deg", "log_contrast"):
                before = abs(baseline_features[key] - observed_features[key])
                after = abs(fitted_features[key] - observed_features[key])
                reverted = abs(probe["metrics"][key] - observed_features[key])
                if (
                    before > after
                    and reverted > after
                    and np.max(abs(responses[probe["parameter"]][indices])) >= 1
                ):
                    confirmed.append(
                        {"parameter": probe["parameter"], "feature": key, "reversion_error": reverted}
                    )
        if confirmed:
            out.update(
                status="confirmed_probe",
                scope="contribution_with_other_parameters_fixed",
                confirmed=confirmed,
                separability="not_tested_by_constrained_refit",
            )
    return out
