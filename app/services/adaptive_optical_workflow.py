from __future__ import annotations

import math
import time
from dataclasses import dataclass, field as dataclass_field
from functools import wraps
from typing import Any, Callable

from app.services import physical_fit_decision
from app.services.dataset_frame import (
    dataset_compatibility,
    particle_text,
    rank_matches,
)
from app.services.fit_protocol import (
    PhysicalFitPolicy,
    assess_parameter_drift,
    build_form_variants,
    build_physical_fit_policy,
    diagnose_curve_mismatch,
    parameter_relative_changes,
    propose_diagnostic_seed,
)
from app.services.fit_quality import compare_fit_quality, evaluate_fit_quality
from app.services.fit_strategy import analyse_parameter_sensitivity, build_fit_stages
from app.services.global_omp import evaluate_global_omp, list_global_omp_candidates
from app.services.integration_defaults import (
    OPTICMOD_GRID_THRESHOLD,
    opticmod_grid_check,
    recommended_integration_parameters,
)
from app.services.kb_store import read_dataset_frames
from app.services.localization import bilingual, normalize_locale, tr
from app.services.nrv1_elastic import FIT_CODES, screening_cache
from app.services.omp_screening import SCOPE_FIELDS, excluded, exclusion, shortlist
from app.services.optical_model import (
    DEFAULT_FIT_ENGINE,
    DEFAULT_FIT_TOLERANCE,
    FitEngine,
    OpticalModelInput,
    _energy_frames,
    calculate_elastic_scattering,
    parse_system,
)
from app.services.profile_optical_workflow import (
    ProfileCurves,
    bind_experiment,
    pin_external_selection,
    run_profile_stages,
)
from app.services.workflow_store import (
    STAGE_ORDER,
    WorkflowStateError,
    invalidate_from,
    load_workflow,
    new_workflow,
    record_intervention,
    save_workflow,
)

_EXPLICIT_INPUT_FIELDS = {
    "projectile",
    "target",
    "energy_mev",
    "energy_frame",
    "solver_mode",
    "experimental_points",
    "experimental_angle_frame",
    "experimental_value_frame",
    "experimental_energy_mev",
    "experimental_energy_frame",
    "dataset_frame_id",
    "experimental_observable",
    "cross_section_scale",
    "fit",
    "fit_parameters",
    "fit_max_nfev",
    "fit_engine",
    "legacy_fit_steps",
    "legacy_fit_accuracy",
    "fit_relative_tolerance",
    "fit_max_relative_change",
    "fit_parameter_limit",
    "fit_profile_normalization",
    "fit_limit_parameter_drift",
    "fit_enforce_physical_bounds",
    "fit_protocol",
}


@dataclass(frozen=True)
class ConfirmedOpticalInputs:
    dataset: dict[str, Any] | None
    omp_energy_lab: float | None = None
    omp_radius_change: tuple[str, float] | None = None
    resumable: bool = False
    omp_shortlist: list[dict[str, Any]] | None = None


def _parameter_fields(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in payload.items()
        if key in OpticalModelInput.model_fields and key not in _EXPLICIT_INPUT_FIELDS
    }


_FITTABLE_PARAMETER_NAMES = {
    "v0",
    "r0",
    "a",
    "surface_v0",
    "surface_r0",
    "surface_a",
    "surface_real_r0",
    "surface_real_a",
    "w0",
    "imag_r0",
    "imag_a",
    "surface_w0",
    "surface_imag_r0",
    "surface_imag_a",
    "spin_orbit_v0",
    "spin_orbit_w0",
    "spin_orbit_r0",
    "spin_orbit_a",
    "spin_orbit_real_r0",
    "spin_orbit_real_a",
    "projectile_radius_r0",
    "target_radius_r0",
    "normalization",
}


def _normalise_fit_parameter_sets(value: Any) -> list[list[str]] | None:
    if not isinstance(value, (list, tuple)):
        return None
    result: list[list[str]] = []
    seen_sets: set[tuple[str, ...]] = set()
    for raw_group in value:
        if not isinstance(raw_group, (list, tuple)):
            continue
        group: list[str] = []
        for raw_name in raw_group:
            name = str(raw_name or "").strip()
            if name in _FITTABLE_PARAMETER_NAMES and name not in group:
                group.append(name)
            if len(group) >= 5:
                break
        key = tuple(group)
        if key and key not in seen_sets:
            seen_sets.add(key)
            result.append(group)
    return result or None


def _trace(
    step_id: str,
    title: str,
    status: str,
    decision: str,
    *,
    decision_code: str | None = None,
    locale: str = "en",
    tool_events: list[dict[str, Any]] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "title": title,
        "status": status,
        "decision": decision,
        "decision_code": decision_code,
        "decision_i18n": bilingual(decision_code, **(extra.get("decision_values") or {}))
        if decision_code
        else {locale: decision},
        "timestamp": time.time(),
        "tool_events": tool_events or [],
        **extra,
    }


def _tool_event(
    name: str,
    started: float,
    *,
    inputs: dict[str, Any],
    output: Any = None,
    error: str | None = None,
    source: dict[str, Any] | None = None,
) -> dict[str, Any]:
    summary: Any
    if isinstance(output, dict):
        summary = {
            key: output.get(key)
            for key in ("id", "status", "candidate_id", "dataset_id", "quality", "score")
            if key in output
        }
        if not summary:
            summary = {"keys": sorted(output.keys())[:30]}
    elif isinstance(output, list):
        summary = {"count": len(output)}
    else:
        summary = output
    return {
        "service": name,
        "started_at": started,
        "duration_seconds": max(0.0, time.time() - started),
        "inputs": inputs,
        "output_summary": summary,
        "source": source,
        "error": error,
    }


def _normalise_name(value: Any) -> str:
    return particle_text(value).strip().lower().replace(" ", "-")


def _dataset_score(
    item: dict[str, Any], projectile: str, target: str, energy_mev: float
) -> tuple[float, list[str]]:
    compatibility = dataset_compatibility(
        item,
        projectile=projectile,
        target=target,
        reaction_type="elastic",
        energy_mev=energy_mev,
    )
    return float(compatibility["score"]), list(compatibility["reasons"])


def _rank_datasets(
    projectile: str, target: str, energy_mev: float, requested_id: str | None
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    ranked = rank_matches(
        read_dataset_frames(5000),
        projectile=projectile,
        target=target,
        reaction_type="elastic",
        energy_mev=energy_mev,
    )
    rows = [
        {
            "dataset": item,
            "dataset_id": item.get("id"),
            "score": item.get("match_score"),
            "reasons": (item.get("compatibility") or {}).get("reasons") or [],
            "compatibility": item.get("compatibility") or {},
        }
        for item in ranked[:50]
    ]
    selected = None
    if requested_id:
        selected = next((row["dataset"] for row in rows if str(row["dataset_id"]) == str(requested_id)), None)
    if selected is None and rows:
        selected = rows[0]["dataset"]
    return selected, rows


def _quality_from_result(
    result: dict[str, Any],
    *,
    after: bool = False,
    fitted_parameter_count: int = 0,
    parameter_changes: dict[str, float] | None = None,
) -> dict[str, Any]:
    series = result.get("series") or {}
    calculated = series.get("calculated_after") if after else series.get("calculated_before")
    return evaluate_fit_quality(
        series.get("angles_deg") or [],
        series.get("experimental"),
        calculated,
        series.get("experimental_uncertainty"),
        fitted_parameter_count=fitted_parameter_count,
        parameter_changes=parameter_changes,
    )


def rank_omp_baselines(trials: list[dict[str, Any]]) -> list[dict[str, Any]]:
    completed = [trial for trial in trials if not trial.get("error")]
    valid = [trial for trial in completed if (trial.get("validation") or {}).get("ok", True)]
    return sorted(
        valid or completed,
        key=lambda trial: (
            float((trial.get("quality") or {}).get("robust_score", float("inf")))
            + 0.05 * float(trial.get("scope_penalty") or 0.0),
            -float((trial.get("validation") or {}).get("score", 0.0)),
            str(trial.get("candidate_id") or ""),
        ),
    )


def _candidate_payload(
    candidate_id: str, projectile: str, target: str, energy_mev: float
) -> tuple[dict[str, Any], dict[str, Any]]:
    evaluated = evaluate_global_omp(candidate_id, projectile, target, energy_mev)
    return dict(evaluated.get("payload") or {}), evaluated


def _selection_summary(
    candidate_id: str, evaluated: dict[str, Any] | None, payload: dict[str, Any]
) -> dict[str, Any]:
    evaluated = evaluated or {}
    candidate = evaluated.get("candidate") or {}
    forms = evaluated.get("forms") or {}
    return {
        "candidate_id": candidate_id,
        "name": candidate.get("name") or candidate_id,
        "source": candidate.get("source") or "manual",
        "reference": candidate.get("reference"),
        "publication_url": candidate.get("reference_article_url"),
        "scope": evaluated.get("applicability"),
        "calculation_kind": evaluated.get("calculation_kind"),
        "real_form": forms.get("real") or payload.get("real_form") or "superposition",
        "imaginary_form": forms.get("imaginary") or payload.get("imaginary_form") or "superposition",
        "formula": evaluated.get("formula") or {},
        "warnings": evaluated.get("warnings") or [],
    }


_CONTROL_FIELDS = {
    "projectile_radius_r0",
    "target_radius_r0",
    "coulomb_r0",
    "solver_mode",
    "coulomb_matching",
    "spin_orbit_mode",
    "projectile_spin",
    "lcut",
    "lmax",
    "rmax",
    "radial_step",
    "auto_integration_grid",
    "output_angle_min_deg",
    "output_angle_max_deg",
    "output_angle_step_deg",
    "fit_angle_min_deg",
    "fit_angle_max_deg",
    "cross_section_scale",
}


def _with_researcher_controls(
    payload: dict[str, Any], manual_parameters: dict[str, Any] | None
) -> dict[str, Any]:
    """Из формы берём настройки сетки и геометрии, а коэффициенты потенциала оставляем из выбранной формулы"""
    merged = dict(payload)
    for key in _CONTROL_FIELDS:
        if manual_parameters is not None and key in manual_parameters and manual_parameters[key] is not None:
            merged[key] = manual_parameters[key]
    return merged


def _curve_relative_change(reference: list[Any] | None, refined: list[Any] | None) -> float | None:
    if not reference or not refined or len(reference) != len(refined):
        return None
    pairs: list[float] = []
    for old, new in zip(reference, refined):
        try:
            a, b = float(old), float(new)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(a) or not math.isfinite(b):
            continue
        pairs.append(abs(b - a) / max(abs(a), abs(b), 1e-20))
    return max(pairs) if pairs else None


def _is_grid_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        token in text
        for token in (
            "rmax",
            "radial step",
            "radial_step",
            "mesh",
            "numerov",
            "integration grid",
            "too many intervals",
        )
    )


def _calculate_with_numerical_protocol(
    inp: OpticalModelInput,
    *,
    check_convergence: bool,
) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    candidate = inp
    rescue_actions = (
        (
            "increase_step",
            lambda current: current.model_copy(
                update={
                    "radial_step": min(0.2, float(current.radial_step) * 1.5),
                    "auto_integration_grid": False,
                }
            ),
        ),
        (
            "reduce_rmax",
            lambda current: current.model_copy(
                update={
                    "rmax": max(30.0, float(current.rmax) * 0.8)
                    if float(current.rmax) > 30.0
                    else float(current.rmax),
                    "auto_integration_grid": False,
                }
            ),
        ),
        (
            "increase_step_and_reduce_rmax",
            lambda current: current.model_copy(
                update={
                    "radial_step": min(0.2, float(current.radial_step) * 1.5),
                    "rmax": max(30.0, float(current.rmax) * 0.8)
                    if float(current.rmax) > 30.0
                    else float(current.rmax),
                    "auto_integration_grid": False,
                }
            ),
        ),
    )
    result: dict[str, Any] | None = None
    for index in range(4):
        try:
            result = calculate_elastic_scattering(candidate)
            attempts.append(
                {
                    "attempt": index + 1,
                    "status": "success",
                    "radial_step_fm": float(candidate.radial_step),
                    "rmax_fm": float(candidate.rmax),
                    "action": "initial" if index == 0 else rescue_actions[index - 1][0],
                }
            )
            break
        except InterruptedError:
            raise
        except Exception as exc:
            attempts.append(
                {
                    "attempt": index + 1,
                    "status": "failed",
                    "error": str(exc),
                    "radial_step_fm": float(candidate.radial_step),
                    "rmax_fm": float(candidate.rmax),
                    "action": "initial" if index == 0 else rescue_actions[index - 1][0],
                }
            )
            if index >= 3 or not _is_grid_error(exc):
                raise
            next_candidate = rescue_actions[index][1](candidate)
            if math.isclose(
                float(next_candidate.radial_step), float(candidate.radial_step), abs_tol=1e-14
            ) and math.isclose(float(next_candidate.rmax), float(candidate.rmax), abs_tol=1e-14):
                raise
            candidate = next_candidate
    if result is None:
        raise RuntimeError("Numerical protocol exhausted without a result")

    protocol: dict[str, Any] = {
        "attempts": attempts,
        "successful_step_fm": float((result.get("input") or {}).get("radial_step", candidate.radial_step)),
        "successful_rmax_fm": float((result.get("input") or {}).get("rmax", candidate.rmax)),
        "convergence_checked": False,
        "decision": "successful calculation",
    }
    if check_convergence and candidate.solver_mode != "fast" and not candidate.fit:
        effective = dict(result.get("input") or candidate.model_dump())
        coarse_step = float(effective.get("radial_step") or candidate.radial_step)
        refined_step = max(0.001, coarse_step * 0.5)
        native = candidate.solver_mode == "nrv_original"
        if native:
            protocol.update(
                threshold=OPTICMOD_GRID_THRESHOLD, maximum_relative_curve_change=None, converged=False
            )
        if native and float(effective["rmax"]) / refined_step > 500:
            refined_step = math.ceil(float(effective["rmax"]) / 499 * 1e6) / 1e6
            if refined_step >= coarse_step * 0.9:
                protocol["decision"] = "NRV1 has insufficient radial intervals for a meaningful refinement."
                result["numerical_protocol"] = protocol
                return result
            protocol["refinement_kind"] = "refinement_within_500_native_intervals"
        else:
            protocol["refinement_kind"] = "half_step"
        if native:
            # У OpticMod нет крайних углов сетки
            lo, hi = result["data_card"]["output_angle_range_deg"]
            effective.update(output_angle_min_deg=lo, output_angle_max_deg=hi)
        refined_input = OpticalModelInput.model_validate(
            {
                **effective,
                "fit": False,
                "fit_parameters": [],
                "radial_step": refined_step,
                "auto_integration_grid": False,
            }
        )
        try:
            refined = calculate_elastic_scattering(refined_input)
            if native:
                protocol["refined_native_calls"] = (refined.get("solver_meta") or {}).get("native_calls", [])
            coarse_series, fine_series = result.get("series") or {}, refined.get("series") or {}
            coarse_curve = coarse_series.get("calculated_before")
            fine_curve = fine_series.get("calculated_before")
            if native:
                angles = coarse_series.get("angles_deg")
                if not (
                    coarse_curve
                    and fine_curve
                    and angles
                    and len(coarse_curve) == len(fine_curve) == len(angles)
                    and angles == fine_series.get("angles_deg")
                    and coarse_series.get("observable") == fine_series.get("observable")
                    and all(math.isfinite(x) for values in (angles, coarse_curve, fine_curve) for x in values)
                    and (result.get("validation_before") or {}).get("ok")
                    and (refined.get("validation_before") or {}).get("ok")
                ):
                    raise ValueError("Invalid or incomparable OpticMod curves in the grid check.")
            change = _curve_relative_change(coarse_curve, fine_curve)
            if native:
                protocol.update(opticmod_grid_check(change), refined_step_fm=refined_step)
                result["numerical_protocol"] = protocol
                return result
            converged = bool(change is not None and change < 0.01)
            protocol.update(
                {
                    "convergence_checked": True,
                    "refined_step_fm": refined_step,
                    "maximum_relative_curve_change": change,
                    "threshold": 0.01,
                    "converged": converged,
                    "decision": (
                        "The integration grid is converged; if the fit is poor, change the optical-potential physics rather than h or Rmax."
                        if converged
                        else "The h/2 check changed the curve by at least 1%; retain the refined grid before judging the potential."
                    ),
                }
            )
            if not converged:
                result = refined
        except InterruptedError:
            raise
        except Exception as exc:
            protocol.update(
                {
                    "convergence_checked": True,
                    "converged": False,
                    "refined_step_fm": refined_step,
                    "convergence_error": str(exc),
                    "decision": "The h/2 convergence check failed and requires manual review.",
                }
            )
    result["numerical_protocol"] = protocol
    return result


def _baseline_input(projectile, target, energy_mev, energy_frame, dataset, payload, solver_mode):
    controls = dict(payload)
    if bool(controls.get("auto_integration_grid", True)):
        defaults = recommended_integration_parameters(
            projectile,
            target,
            energy_mev,
            energy_frame=energy_frame,
            solver_mode=solver_mode,
            **_parameter_fields(controls),
        )
        controls.setdefault("radial_step", defaults.get("radial_step_fm"))
        controls.setdefault("rmax", defaults.get("rmax_fm"))
        controls.setdefault("lmax", defaults.get("lmax"))
    return OpticalModelInput(
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        energy_frame=energy_frame,
        solver_mode=solver_mode,
        experimental_points=(dataset or {}).get("points"),
        experimental_angle_frame=(dataset or {}).get("angle_frame") or "cm",
        experimental_value_frame=(dataset or {}).get("value_frame") or None,
        dataset_frame_id=(dataset or {}).get("id"),
        experimental_observable=(dataset or {}).get("observable"),
        cross_section_scale=float(controls.get("cross_section_scale") or 1.0),
        fit=False,
        **_parameter_fields(controls),
    )


def _baseline(
    projectile: str,
    target: str,
    energy_mev: float,
    energy_frame: str,
    dataset: dict[str, Any] | None,
    payload: dict[str, Any],
    solver_mode: str,
) -> dict[str, Any]:
    inp = _baseline_input(projectile, target, energy_mev, energy_frame, dataset, payload, solver_mode)
    result = _calculate_with_numerical_protocol(inp, check_convergence=True)
    result["quality_before"] = physical_fit_decision.quality(result)
    return result


def _state_inputs(**kwargs: Any) -> dict[str, Any]:
    excluded = {
        "workflow_id",
        "resume",
        "interventions",
        "resume_from_stage",
        "save_state",
        "trace_level",
        "progress_callback",
        "cancel_callback",
        "emit",
        "check_cancelled",
        "confirmed",
        "_native_measurement",
        "_external_experiment",
        "_initial_state",
    }
    # В locals() остаются несериализуемые обработчики
    return {key: value for key, value in kwargs.items() if key not in excluded and not callable(value)}


def _apply_interventions(
    state: dict[str, Any], interventions: dict[str, Any], resume_from_stage: str | None, locale: str
) -> str:
    if not interventions:
        if resume_from_stage:
            invalidate_from(state, resume_from_stage)
            return resume_from_stage
        current = state.get("current_stage")
        if current in STAGE_ORDER:
            index = STAGE_ORDER.index(current)
            return STAGE_ORDER[min(index + 1, len(STAGE_ORDER) - 1)]
        return "experiment"

    earliest = "fit"
    stage_by_field = {
        "projectile": "experiment",
        "target": "experiment",
        "energy_mev": "experiment",
        "energy_frame": "experiment",
        "dataset_id": "experiment",
        "dataset_series_ids": "experiment",
        "stitch_series": "experiment",
        "source_mode": "global_omp",
        "candidate_id": "global_omp",
        "manual_parameters": "global_omp",
        "candidate_limit": "global_omp",
        "solver_mode": "global_omp",
        "native_binary_sha256": "global_omp",
        "auto_fit": "fit",
        "fit_max_steps": "fit",
        "fit_stop_relative": "fit",
        "max_parameter_change": "fit",
        "fit_parameter_sets": "fit",
        "fit_profile_normalization": "fit",
        "limit_parameter_drift": "fit",
        "enforce_physical_bounds": "fit",
        "agent_parameter_control": "fit",
    }
    for key, value in interventions.items():
        state.setdefault("inputs", {})[key] = value
        stage = stage_by_field.get(key, "fit")
        if STAGE_ORDER.index(stage) < STAGE_ORDER.index(earliest):
            earliest = stage
    if resume_from_stage and STAGE_ORDER.index(resume_from_stage) < STAGE_ORDER.index(earliest):
        earliest = resume_from_stage
    invalidate_from(state, earliest)
    record_intervention(state, interventions, restart_from=earliest)
    state.setdefault("execution_trace", []).append(
        _trace(
            "intervention",
            "Researcher intervention",
            "done",
            tr("workflow.invalidated", locale, fields=", ".join(sorted(interventions))),
            decision_code="workflow.invalidated",
            decision_values={"fields": ", ".join(sorted(interventions))},
            locale=locale,
            inputs=interventions,
            output_summary={"restart_from": earliest, "revision": state.get("revision")},
            editable_fields=[],
        )
    )
    return earliest


def _pause_or_continue(
    state: dict[str, Any], stage: str, stop_after_stage: str | None, save_state: bool
) -> bool:
    state["current_stage"] = stage
    if stop_after_stage == stage:
        state["status"] = "paused"
        state["paused_after"] = stage
        if save_state:
            save_workflow(state)
        return True
    state["paused_after"] = None
    if save_state:
        save_workflow(state)
    return False


def _measure_native_calls(workflow):
    @wraps(workflow)
    def measured(*args, **kwargs):
        from nrv_opticmod.runner import native_call_observer

        calls = []
        started = time.monotonic()
        token = native_call_observer.set(calls.append)
        try:
            return workflow(*args, **kwargs, _native_measurement=(started, calls))
        finally:
            native_call_observer.reset(token)

    return measured


from app.services import fit_core


def _record_resume(
    state, artifacts_before, previous_stage, start_stage, resume_from_stage, interventions, locale
) -> None:
    artifacts_after_invalidation = set((state.get("artifacts") or {}).keys())
    invalidated = [
        name for name in STAGE_ORDER if name in artifacts_before and name not in artifacts_after_invalidation
    ]
    resume_index = len(STAGE_ORDER) if start_stage == "complete" else STAGE_ORDER.index(start_stage)
    reused = [
        name
        for index, name in enumerate(STAGE_ORDER)
        if name in artifacts_after_invalidation and index < resume_index
    ]
    resume_event = {
        "timestamp": time.time(),
        "previous_stage": previous_stage,
        "restart_from": start_stage,
        "reused_stages": reused,
        "invalidated_stages": invalidated,
        "intervention_fields": sorted((interventions or {}).keys()),
        "revision": state.get("revision"),
    }
    state["last_resume"] = resume_event
    state.setdefault("resume_history", []).append(resume_event)
    state.setdefault("execution_trace", []).append(
        _trace(
            "resume",
            "Workflow resume",
            "done",
            f"Resumed from {start_stage}; reused: {', '.join(reused) if reused else 'none'}.",
            locale=locale,
            inputs={"resume_from_stage": resume_from_stage, "interventions": interventions or {}},
            output_summary={
                "restart_from": start_stage,
                "reused_stages": reused,
                "invalidated_stages": invalidated,
                "revision": state.get("revision"),
            },
            evidence=["persisted workflow state", "stage dependency graph"],
            editable_fields=[],
        )
    )


@fit_core.session
@_measure_native_calls
def run_adaptive_optical_workflow(
    *,
    projectile: str,
    target: str,
    energy_mev: float,
    energy_frame: str = "lab",
    dataset_id: str | None = None,
    dataset_series_ids: list[str] | None = None,
    stitch_series: bool | None = None,
    source_mode: str = "auto",
    candidate_id: str | None = None,
    manual_parameters: dict[str, Any] | None = None,
    external_calculator: dict[str, Any] | None = None,
    solver_mode: str | None = None,
    candidate_limit: int = 4,
    auto_fit: bool = True,
    fit_engine: FitEngine | None = None,
    fit_strategy=None,
    fit_kernel=None,
    fit_data=None,
    fit_budget_calls=None,
    fit_policy=None,
    fit_model_version=None,
    uncertainty_policy=None,
    uncertainty_relative=None,
    legacy_fit_steps: int | None = None,
    legacy_fit_accuracy: float | None = None,
    fit_parameter_sets: list[list[str]] | None = None,
    fit_max_steps: int = 50,
    fit_stop_relative: float = DEFAULT_FIT_TOLERANCE,
    max_parameter_change: float = 1.0,
    fit_profile_normalization: bool = False,
    limit_parameter_drift: bool | None = None,
    enforce_physical_bounds: bool = True,
    agent_parameter_control: bool = True,
    stop_after_stage: str | None = None,
    locale: str = "en",
    workflow_id: str | None = None,
    resume: bool = False,
    interventions: dict[str, Any] | None = None,
    resume_from_stage: str | None = None,
    save_state: bool = True,
    trace_level: str = "full",
    progress_callback: Any | None = None,
    cancel_callback: Any | None = None,
    confirmed: ConfirmedOpticalInputs | None = None,
    _initial_state=None,
    _native_measurement=None,
    _external_experiment=None,
) -> dict[str, Any]:
    if solver_mode == "external" and external_calculator is None and not workflow_id:
        raise ValueError("An external solver selection is required")
    if confirmed is not None and not isinstance(confirmed, ConfirmedOpticalInputs):
        raise ValueError("Invalid confirmed optical inputs.")
    locale = normalize_locale(locale)
    fit_profile_normalization = False

    def emit(progress: float, stage: str, message: str, **preview: Any) -> None:
        if progress_callback:
            progress_callback({"progress": float(progress), "stage": stage, "message": message, **preview})

    def check_cancelled() -> None:
        if cancel_callback and cancel_callback():
            raise InterruptedError(
                "The optical workflow was stopped by the user. / Оптический workflow остановлен пользователем."
            )

    if limit_parameter_drift is None:
        limit_parameter_drift = solver_mode not in (None, "nrv_original") or external_calculator is not None
    call_inputs = _state_inputs(**locals())
    from nrv_opticmod.runner import status as native_status

    if workflow_id:
        state = _initial_state if _initial_state is not None else load_workflow(workflow_id)
        if not resume and not interventions:
            return state
        if state.get("hub_checkpoint") and (confirmed is None or not confirmed.resumable):
            raise WorkflowStateError("Resume this workflow through its confirmed chat calculation.")
        previous_stage = state.get("current_stage")
        previous_revision = int(state.get("revision") or 0)
        artifacts_before = set((state.get("artifacts") or {}).keys())
        previous_solver = state["inputs"].get("solver_mode") or "numerov"
        changes = dict(interventions or {})
        saved_external = state["inputs"].get("external_calculator")
        if saved_external and not (
            set(changes) & {"dataset_id", "projectile", "target", "energy_mev", "energy_frame"}
        ):
            experiment = state.get("artifacts", {}).get("experiment")
            if experiment is not None:
                _external_experiment = {
                    "id": state["inputs"].get("dataset_id"),
                    "dataset": experiment.get("dataset"),
                    "exfor": experiment.get("exfor"),
                }
        if saved_external:
            pin_external_selection(saved_external)
            if set(changes) & {"external_calculator", "solver_mode", "fit_engine", "native_binary_sha256"}:
                raise ValueError("A resumed external workflow keeps its pinned solver and fitting engine")
            call_inputs["external_calculator"] = saved_external
            call_inputs["fit_engine"] = state["inputs"].get("fit_engine") or "nrv_ai"
            call_inputs["solver_mode"] = "external"
            for field in changes:
                call_inputs.pop(field, None)
            fit_engine, solver_mode = None, None
        elif external_calculator or "external_calculator" in changes:
            raise ValueError("Use a new workflow to change the calculation backend")
        state["inputs"].setdefault("fit_engine", "nrv_ai")
        for field, value in (
            ("fit_engine", fit_engine),
            ("legacy_fit_steps", legacy_fit_steps),
            ("legacy_fit_accuracy", legacy_fit_accuracy),
        ):
            if value is not None and value != state["inputs"].get(field):
                changes.setdefault(field, value)
            if field in changes:
                call_inputs[field] = changes[field]
        if "solver_mode" not in changes and solver_mode is not None and solver_mode != previous_solver:
            changes["solver_mode"] = solver_mode
        if "solver_mode" in changes:
            call_inputs["solver_mode"] = changes["solver_mode"]
        effective_solver = changes.get("solver_mode") or previous_solver
        if not saved_external and effective_solver == "nrv_original":
            fingerprint = native_status().get("binary_sha256")
            call_inputs["native_binary_sha256"] = fingerprint
            if state["inputs"].get("native_binary_sha256") != fingerprint:
                changes["native_binary_sha256"] = fingerprint
        if (
            confirmed
            and confirmed.resumable
            and state.get("paused_after") == "fit"
            and not changes
            and not resume_from_stage
        ):
            start_stage = "complete"
        else:
            start_stage = _apply_interventions(state, changes, resume_from_stage, locale)
        if int(state.get("revision") or 0) <= previous_revision:
            state["revision"] = previous_revision + 1
        state["locale"] = locale
        if not (confirmed and confirmed.resumable):
            state["inputs"].update(
                {
                    key: value
                    for key, value in call_inputs.items()
                    if value is not None and key not in {"stop_after_stage", "locale"}
                }
            )
        _record_resume(
            state, artifacts_before, previous_stage, start_stage, resume_from_stage, interventions, locale
        )
    else:
        call_inputs["solver_mode"] = solver_mode or "nrv_original"
        call_inputs["fit_engine"] = fit_engine or DEFAULT_FIT_ENGINE
        if external_calculator is not None:
            call_inputs["external_calculator"] = pin_external_selection(external_calculator)
            call_inputs["fit_engine"] = fit_engine or "nrv_ai"
            call_inputs["solver_mode"] = "external"
        if call_inputs["solver_mode"] == "nrv_original":
            call_inputs["native_binary_sha256"] = native_status().get("binary_sha256")
        state = new_workflow(call_inputs, locale=locale)
        if confirmed and confirmed.resumable:
            state["hub_checkpoint"] = True
        if external_calculator is not None and save_state:
            save_workflow(state)
        start_stage = "experiment"
    emit(1.0, "preparation", "Preparing the optical workflow", workflow_id=state.get("workflow_id"))
    check_cancelled()
    inputs = state["inputs"]
    external = inputs.get("external_calculator")
    projectile = str(inputs.get("projectile") or projectile)
    target = str(inputs.get("target") or target)
    energy_mev = float(inputs.get("energy_mev") or energy_mev)
    energy_frame = str(inputs.get("energy_frame") or energy_frame)
    dataset_id = inputs.get("dataset_id")
    omp_energy = (
        confirmed.omp_energy_lab if confirmed and confirmed.omp_energy_lab is not None else energy_mev
    )
    omp_radius_change = confirmed.omp_radius_change if confirmed else None
    source_mode = str(inputs.get("source_mode") or source_mode)
    candidate_id = inputs.get("candidate_id")
    manual_parameters = dict(inputs.get("manual_parameters") or manual_parameters or {})
    solver_mode = str(inputs.get("solver_mode") or "numerov")
    candidate_limit = int(inputs.get("candidate_limit") or candidate_limit)
    auto_fit = bool(inputs.get("auto_fit") if "auto_fit" in inputs else auto_fit)
    fit_engine = inputs["fit_engine"]
    if fit_engine not in {"nrv_ai", "nrv_legacy"}:
        raise ValueError("Unknown optical fitting module.")
    if auto_fit and not external and fit_engine == "nrv_legacy" and solver_mode != "nrv_original":
        raise ValueError("NRV Legacy requires the NRV1 (OpticMod) solver. Choose NRV1 or select NRV-AI.")
    fit_parameter_sets = _normalise_fit_parameter_sets(inputs.get("fit_parameter_sets", fit_parameter_sets))
    inputs["fit_parameter_sets"] = fit_parameter_sets
    smart = inputs.get("fit_strategy") == "smart"
    fit_max_steps = int(inputs.get("fit_max_steps") or fit_max_steps)
    fit_stop_relative = max(
        DEFAULT_FIT_TOLERANCE, float(inputs.get("fit_stop_relative") or fit_stop_relative)
    )
    max_parameter_change = (
        float(inputs["max_parameter_change"])
        if "max_parameter_change" in inputs
        else float(max_parameter_change)
    )
    if confirmed and confirmed.resumable:
        limit_parameter_drift = bool(inputs.get("limit_parameter_drift", limit_parameter_drift))
        agent_parameter_control = bool(inputs.get("agent_parameter_control", agent_parameter_control))

    artifacts = state.setdefault("artifacts", {})
    trace = state.setdefault("execution_trace", [])
    start_index = (
        len(STAGE_ORDER)
        if start_stage == "complete"
        else STAGE_ORDER.index(start_stage)
        if start_stage in STAGE_ORDER
        else 0
    )

    return _OpticalStages(
        reaction=_Reaction(
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            energy_frame=energy_frame,
            dataset_id=dataset_id,
            omp_energy=omp_energy,
            omp_radius_change=omp_radius_change,
        ),
        settings=_FitSettings(
            auto_fit=auto_fit,
            fit_engine=fit_engine,
            fit_max_steps=fit_max_steps,
            fit_parameter_sets=fit_parameter_sets,
            fit_profile_normalization=fit_profile_normalization,
            fit_stop_relative=fit_stop_relative,
            enforce_physical_bounds=enforce_physical_bounds,
            limit_parameter_drift=limit_parameter_drift,
            max_parameter_change=max_parameter_change,
            agent_parameter_control=agent_parameter_control,
            smart=smart,
            solver_mode=solver_mode,
            candidate_limit=candidate_limit,
            candidate_id=candidate_id,
            manual_parameters=manual_parameters,
            source_mode=source_mode,
        ),
        progress=_StageProgress(
            state=state,
            artifacts=artifacts,
            trace=trace,
            inputs=inputs,
            start_index=start_index,
            stop_after_stage=stop_after_stage,
            save_state=save_state,
            interventions=interventions,
            locale=locale,
        ),
        source=_ExperimentSource(
            external_experiment=_external_experiment,
            native_measurement=_native_measurement,
            confirmed=confirmed,
            external=external,
        ),
        hooks=_StageHooks(
            emit=emit,
            check_cancelled=check_cancelled,
            cancel_callback=cancel_callback,
        ),
    ).run()


@dataclass(kw_only=True)
class _Reaction:
    projectile: str
    target: str
    energy_mev: float
    energy_frame: str
    dataset_id: str | None
    omp_energy: float
    omp_radius_change: float | None


@dataclass(kw_only=True)
class _FitSettings:
    auto_fit: bool
    fit_engine: FitEngine | None
    fit_max_steps: int
    fit_parameter_sets: list[list[str]] | None
    fit_profile_normalization: bool
    fit_stop_relative: float
    enforce_physical_bounds: bool
    limit_parameter_drift: bool | None
    max_parameter_change: float
    agent_parameter_control: bool
    smart: bool
    solver_mode: str | None
    candidate_limit: int
    candidate_id: str | None
    manual_parameters: dict[str, Any] | None
    source_mode: str


@dataclass(kw_only=True)
class _StageProgress:
    state: dict
    artifacts: dict
    trace: list[dict]
    inputs: dict
    start_index: int
    stop_after_stage: str | None
    save_state: bool
    interventions: dict[str, Any] | None
    locale: str


@dataclass(kw_only=True)
class _ExperimentSource:
    external_experiment: dict | None
    native_measurement: tuple
    confirmed: ConfirmedOpticalInputs | None
    external: dict | None


@dataclass(kw_only=True)
class _StageHooks:
    emit: Callable[..., None]
    check_cancelled: Callable[[], None]
    cancel_callback: Any | None


@dataclass
class _CandidateFit:
    data: dict
    parameters: dict = dataclass_field(init=False)
    baseline: dict = dataclass_field(init=False)
    diagnosis: dict = dataclass_field(init=False)
    policy: PhysicalFitPolicy = dataclass_field(init=False)
    attempts: int = 0


@dataclass
class _FitAttempt:
    stage: dict
    inputs: dict = dataclass_field(init=False)
    drift_bounds: dict | None = dataclass_field(init=False)
    candidate_id: str = dataclass_field(init=False)
    fit: dict = dataclass_field(init=False)
    comparison: dict = dataclass_field(init=False)
    quality: dict = dataclass_field(init=False)
    statistical: dict = dataclass_field(init=False)
    validation: dict = dataclass_field(init=False)
    physical: dict = dataclass_field(init=False)
    stable: bool = dataclass_field(init=False)
    record: dict = dataclass_field(init=False)


@dataclass(kw_only=True)
class _OpticalStages:
    reaction: _Reaction
    settings: _FitSettings
    progress: _StageProgress
    source: _ExperimentSource
    hooks: _StageHooks

    # Лимит попыток общий для всех вариантов одного потенциала
    potential: _CandidateFit = dataclass_field(init=False)
    attempt: _FitAttempt = dataclass_field(init=False)

    def run(self):
        if self.progress.start_index <= 0 and self._experiment():
            return self.progress.state
        self.dataset = (self.progress.artifacts.get("experiment") or {}).get("dataset")
        self.requested_energy, self.requested_frame = self.reaction.energy_mev, self.reaction.energy_frame
        if self.settings.fit_engine == "nrv_ai" and not self.source.external:
            system = parse_system(self.reaction.projectile, self.reaction.target)
            requested_lab = _energy_frames(self.reaction.energy_mev, self.reaction.energy_frame, system)[
                "energy_lab_mev"
            ]
            self.reaction.omp_energy = requested_lab
            if (
                self.settings.auto_fit
                and self.dataset
                and self.dataset.get("energy_mev")
                and self.dataset.get("energy_frame") in {"lab", "cm", "per_nucleon"}
            ):
                self.reaction.energy_mev, self.reaction.energy_frame = (
                    float(self.dataset["energy_mev"]),
                    self.dataset["energy_frame"],
                )
                self.reaction.omp_energy = _energy_frames(
                    self.reaction.energy_mev, self.reaction.energy_frame, system
                )["energy_lab_mev"]
        if self.source.external:
            if run_profile_stages(
                self.progress.state,
                self.progress.start_index,
                self.progress.stop_after_stage,
                self.progress.save_state,
                self.hooks.emit,
                self.hooks.cancel_callback,
                pause=_pause_or_continue,
                trace_event=_trace,
                rank=rank_omp_baselines,
            ):
                return self.progress.state
            return _finish_optical_workflow(self.progress.state, self.progress.save_state, self.hooks.emit)

        baseline_started, baseline_calls = time.monotonic(), len(self.source.native_measurement[1])
        if self.progress.start_index <= 1 and self._global_omp():
            return self.progress.state
        self.global_artifact = self.progress.artifacts.get("global_omp") or {}
        self.candidates = self.global_artifact.get("candidates") or []
        self.chosen_ids = self.global_artifact.get("chosen_ids", ["manual"])
        if self.progress.start_index <= 2 and self._baseline():
            return self.progress.state
        self.baseline_artifact = self.progress.artifacts.get("baseline") or {}
        if self.progress.start_index <= 2 and self.settings.fit_engine == "nrv_ai":
            self.baseline_artifact["measurement"] = {
                "seconds": time.monotonic() - baseline_started,
                "native_calls": len(self.source.native_measurement[1]) - baseline_calls,
            }
        self.screened = self.baseline_artifact.get("screening") or []
        self.winner = self.baseline_artifact.get("selected") or {}
        if self.progress.start_index <= 3 and self._fit():
            return self.progress.state
        return _finish_optical_workflow(self.progress.state, self.progress.save_state, self.hooks.emit)

    def _experiment(self):
        started = time.time()
        exfor_audit = None
        identity_changed = bool(
            set(self.progress.interventions or {})
            & {"projectile", "target", "energy_mev", "energy_frame", "dataset_id"}
        )
        if self.progress.inputs.get("fit_kernel") == "smart_fit_rc":
            data = self.progress.inputs.get("fit_data")
            if not data or identity_changed:
                raise ValueError("Select the experimental data again")
            grouped = bool(self.progress.inputs.get("dataset_series_ids"))
            self.dataset = dict(
                id=data["dataset_frame_id"],
                energy_mev=data["experimental_energy_mev"],
                energy_frame="lab",
                angle_frame="cm",
                value_frame="cm",
                observable=data["experimental_observable"],
                points=data["experimental_points"],
                metadata={"series": data["fit_series"]},
                y_unit="mb/sr",
                projectile=self.reaction.projectile,
                target=self.reaction.target,
                source="working_series" if grouped else data["fit_series"][0]["source"],
            )
            ranked = []
        elif self.progress.inputs.get("dataset_series_ids"):
            from app.services.dataset_catalog import working_dataset

            self.dataset = working_dataset(
                self.progress.inputs["dataset_series_ids"],
                projectile=self.reaction.projectile,
                target=self.reaction.target,
                energy_mev=self.progress.inputs["energy_mev"],
                energy_frame=self.progress.inputs["energy_frame"],
                locale=self.progress.locale,
                stitch_series=bool(self.progress.inputs.get("stitch_series")),
            )
            ranked = []
        elif self.source.external and not self.reaction.dataset_id:
            if self.source.external_experiment and "exfor" in self.source.external_experiment:
                self.dataset, ranked, exfor_audit = (
                    self.source.external_experiment["dataset"],
                    [],
                    self.source.external_experiment["exfor"],
                )
            else:
                from app.services.profile_optical_workflow import (
                    search_profile_experiment,
                )

                self.hooks.emit(
                    4.0,
                    "experiment",
                    "Поиск опубликованных точек в EXFOR"
                    if self.progress.locale == "ru"
                    else "Searching EXFOR for published points",
                )
                backend = ProfileCurves(
                    self.source.external, self.progress.inputs, self.hooks.cancel_callback, []
                )
                self.dataset, ranked, exfor_audit = search_profile_experiment(
                    backend, self.hooks.cancel_callback
                )
                self.hooks.check_cancelled()
        elif self.source.confirmed is not None and not identity_changed:
            self.dataset = self.source.confirmed.dataset
            ranked = []
        else:
            ranking_energy = (
                _energy_frames(
                    self.reaction.energy_mev,
                    self.reaction.energy_frame,
                    parse_system(self.reaction.projectile, self.reaction.target),
                )["energy_lab_mev"]
                if self.source.external
                else self.reaction.energy_mev
            )
            self.dataset, ranked = _rank_datasets(
                self.reaction.projectile, self.reaction.target, ranking_energy, self.reaction.dataset_id
            )
            if self.source.external:
                if (
                    self.source.external_experiment
                    and self.source.external_experiment["id"] == self.reaction.dataset_id
                ):
                    self.dataset = self.source.external_experiment["dataset"]
                elif self.reaction.dataset_id and (
                    not self.dataset or str(self.dataset.get("id")) != str(self.reaction.dataset_id)
                ):
                    self.dataset = next(
                        (
                            frame
                            for frame in read_dataset_frames(5000)
                            if str(frame.get("id")) == str(self.reaction.dataset_id)
                        ),
                        None,
                    )
        if self.dataset and self.settings.auto_fit and self.progress.inputs.get("fit_strategy"):
            self.dataset = self.dataset | {
                "points": fit_core.checked_points(self.dataset.get("points"), self.progress.inputs)
            }
        event = _tool_event(
            "exfor.search" if exfor_audit else "dataset_catalog.rank",
            started,
            inputs={
                "projectile": self.reaction.projectile,
                "target": self.reaction.target,
                "energy_mev": self.reaction.energy_mev,
                "requested_dataset_id": self.reaction.dataset_id,
            },
            output=exfor_audit or ranked,
        )
        artifact = {"dataset": self.dataset, "ranked_datasets": ranked}
        if exfor_audit:
            artifact["exfor"] = exfor_audit
        if self.source.external:
            artifact["binding"] = bind_experiment(self.dataset) | {"requested_id": self.reaction.dataset_id}
            self.progress.state["experiment_binding"] = artifact["binding"]
        self.progress.artifacts["experiment"] = artifact
        self.progress.state["dataset"] = self.dataset
        self.progress.state["dataset_candidates"] = ranked
        decision_code = "experiment.selected" if self.dataset else "experiment.not_found"
        decision_values = {"dataset_id": (self.dataset or {}).get("id")}
        self.progress.trace.append(
            _trace(
                "experiment",
                "Experimental data selection",
                "done" if self.dataset else "not_found",
                (exfor_audit or {}).get("reason")
                or tr(decision_code, self.progress.locale, **decision_values),
                decision_code=decision_code,
                decision_values=decision_values,
                locale=self.progress.locale,
                inputs={
                    "projectile": self.reaction.projectile,
                    "target": self.reaction.target,
                    "energy_mev": self.reaction.energy_mev,
                    "energy_frame": self.reaction.energy_frame,
                    "requested_dataset_id": self.reaction.dataset_id,
                },
                output_summary={
                    "dataset_id": (self.dataset or {}).get("id"),
                    "points": len((self.dataset or {}).get("points") or []),
                    "ranking_score": ranked[0]["score"] if ranked else None,
                },
                alternatives=[
                    {"dataset_id": row["dataset_id"], "score": row["score"], "reasons": row["reasons"]}
                    for row in ranked[:12]
                ],
                evidence=[
                    "reaction identity",
                    "energy proximity",
                    "uncertainty coverage",
                    "angular coverage",
                    "observable compatibility",
                    "provenance",
                ],
                editable_fields=["dataset_id"],
                tool_events=[event],
            )
        )
        self.hooks.emit(
            8.0,
            "experiment",
            "Experimental dataset selected",
            workflow_id=self.progress.state.get("workflow_id"),
            dataset_id=(self.dataset or {}).get("id"),
            points=len((self.dataset or {}).get("points") or []),
        )
        if _pause_or_continue(
            self.progress.state, "experiment", self.progress.stop_after_stage, self.progress.save_state
        ):
            return self.progress.state

    def _global_omp(self):
        started = time.time()
        candidate_response = (
            list_global_omp_candidates(
                self.reaction.projectile, self.reaction.target, self.reaction.omp_energy, limit=100
            )
            if self.settings.source_mode != "manual"
            else {"items": []}
        )
        catalog = {row["id"]: row for row in candidate_response["items"]}
        self.candidates, exclusions = shortlist(
            catalog.values(),
            self.reaction.target,
            self.reaction.omp_energy,
            self.settings.source_mode,
            self.settings.candidate_limit,
        )
        unavailable = []
        if self.settings.source_mode == "manual":
            self.chosen_ids = ["manual"]
        elif self.source.confirmed and self.source.confirmed.omp_shortlist is not None:
            eligible = self.candidates
            self.candidates = self.source.confirmed.omp_shortlist
            self.chosen_ids = [
                row["id"]
                for row in self.candidates
                if not self.settings.candidate_id or row["id"] == self.settings.candidate_id
            ][: self.settings.candidate_limit]
            unavailable = [
                cid
                for cid in self.chosen_ids
                if cid not in catalog or exclusion(catalog[cid], self.settings.source_mode)
            ]
            confirmed_ids = {row["id"] for row in self.candidates}
            exclusions = [item for item in exclusions if item["candidate_id"] not in confirmed_ids]
            exclusions.extend(
                excluded(row, "not_in_confirmed_shortlist")
                for row in eligible
                if row["id"] not in confirmed_ids
            )
            exclusions.extend(
                excluded(row, "single_omp_selected" if self.settings.candidate_id else "screening_limit")
                for row in self.candidates
                if row["id"] not in self.chosen_ids
            )
        elif self.settings.candidate_id:
            self.chosen_ids = [
                self.settings.candidate_id,
                *[row["id"] for row in self.candidates if row["id"] != self.settings.candidate_id],
            ][: self.settings.candidate_limit]
            exclusions = [item for item in exclusions if item["candidate_id"] not in self.chosen_ids]
        else:
            self.chosen_ids = [row["id"] for row in self.candidates]
        event = _tool_event(
            "global_omp.list_candidates",
            started,
            inputs={
                "projectile": self.reaction.projectile,
                "target": self.reaction.target,
                "energy_mev": self.reaction.omp_energy,
                "source_mode": self.settings.source_mode,
            },
            output=candidate_response,
            source={"registry": "RIPL-4 + NRV verified catalog"},
        )
        artifact = {
            "candidates": self.candidates,
            "chosen_ids": self.chosen_ids,
            "selection_policy": candidate_response.get("selection_policy"),
            "exclusions": exclusions,
            "unavailable": unavailable,
            "single_reason": (
                "only_eligible_omp"
                if len(self.chosen_ids) == len(self.candidates) == 1
                and self.settings.source_mode != "manual"
                and (self.source.confirmed or not self.settings.candidate_id)
                else "single_omp_selected"
                if self.settings.candidate_id and len(self.chosen_ids) == 1
                else None
            ),
        }
        self.progress.artifacts["global_omp"] = artifact
        self.progress.state["candidates"] = self.candidates
        self.progress.state["candidate_ids"] = self.chosen_ids
        values = {"count": len(self.chosen_ids)}
        self.progress.trace.append(
            _trace(
                "global_omp",
                "Global OMP candidate search",
                "done",
                tr("omp.prepared", self.progress.locale, **values),
                decision_code="omp.prepared",
                decision_values=values,
                locale=self.progress.locale,
                inputs={
                    "source_mode": self.settings.source_mode,
                    "requested_candidate_id": self.settings.candidate_id,
                    "candidate_limit": self.settings.candidate_limit,
                },
                output_summary={
                    "candidate_ids": self.chosen_ids,
                    "selection_policy": candidate_response.get("selection_policy"),
                },
                alternatives=self.candidates[:20],
                evidence=[
                    "published applicability range",
                    "physical projectile identity",
                    "target and energy range",
                    "adapter fidelity",
                    "experimental validation during screening",
                ],
                editable_fields=["source_mode", "candidate_id", "manual_parameters"],
                tool_events=[event],
            )
        )
        self.hooks.emit(
            12.0,
            "global_omp",
            "Global OMP candidates prepared",
            workflow_id=self.progress.state.get("workflow_id"),
            candidate_ids=self.chosen_ids,
        )
        if _pause_or_continue(
            self.progress.state, "global_omp", self.progress.stop_after_stage, self.progress.save_state
        ):
            return self.progress.state

    def _baseline(self) -> dict | None:
        self._screen_potentials()
        valid = rank_omp_baselines(self.screened)
        if not valid:
            self._baseline_failed()
            return self.progress.state
        self._select_baseline(valid)
        if _pause_or_continue(
            self.progress.state, "baseline", self.progress.stop_after_stage, self.progress.save_state
        ):
            return self.progress.state

    def _screen_potentials(self) -> None:
        self.screened: list[dict[str, Any]] = []
        self.stage_events: list[dict[str, Any]] = []
        candidate_lookup = {str(item.get("id")): item for item in self.candidates}
        calculated_inputs = {}
        native_screening = {}
        native_origins = {}
        for rank, cid in enumerate(self.chosen_ids):
            self.hooks.check_cancelled()
            started = time.time()
            try:
                if cid in self.global_artifact.get("unavailable", ()):
                    raise ValueError("This confirmed OMP is unavailable in the current catalog.")
                if cid == "manual":
                    self.payload = dict(self.settings.manual_parameters or {})
                    evaluated = {
                        "candidate": {"id": "manual", "name": "Manual parameters", "source": "manual"},
                        "payload": self.payload,
                        "warnings": [],
                    }
                else:
                    self.payload, evaluated = _candidate_payload(
                        cid, self.reaction.projectile, self.reaction.target, self.reaction.omp_energy
                    )
                    self.payload = _with_researcher_controls(self.payload, self.settings.manual_parameters)
                    if self.reaction.omp_radius_change:
                        field, delta = self.reaction.omp_radius_change
                        radius = self.payload.get(field) or self.payload.get("r0")
                        if radius is None or not 0.6 <= radius + delta <= 2.0:
                            raise ValueError("The requested radius change is outside the supported bounds.")
                        self.payload[field] = radius + delta
                # На упрощённой модели почти не видно разницы между потенциалами с разной диффузностью
                screening_solver = self.settings.solver_mode
                cache_key = (
                    _baseline_input(
                        self.reaction.projectile,
                        self.reaction.target,
                        self.reaction.energy_mev,
                        self.reaction.energy_frame,
                        self.dataset,
                        self.payload,
                        screening_solver,
                    ).model_dump_json()
                    if self.settings.fit_engine == "nrv_ai"
                    else None
                )
                reused = calculated_inputs.get(cache_key) if cache_key is not None else None
                token = screening_cache.set(
                    native_screening if self.settings.fit_engine == "nrv_ai" else None
                )
                try:
                    baseline = (
                        dict(reused[0])
                        if reused
                        else _baseline(
                            self.reaction.projectile,
                            self.reaction.target,
                            self.reaction.energy_mev,
                            self.reaction.energy_frame,
                            self.dataset,
                            self.payload,
                            screening_solver,
                        )
                    )
                finally:
                    screening_cache.reset(token)
                if cache_key is not None and reused is None:
                    calculated_inputs[cache_key] = (baseline, cid)
                native_signature = tuple(
                    call.get("effective_input_sha256")
                    for call in (baseline.get("solver_meta") or {}).get("native_calls", [])
                )
                reused_origin = reused[1] if reused else None
                if self.settings.fit_engine == "nrv_ai" and native_signature and all(native_signature):
                    origin = native_origins.setdefault(native_signature, cid)
                    if origin != cid:
                        reused_origin = origin
                candidate_meta = candidate_lookup.get(cid) or {}
                applicability = {
                    **(evaluated.get("applicability") or {}),
                    **{key: candidate_meta[key] for key in SCOPE_FIELDS if key in candidate_meta},
                }
                source_meta = {
                    **(evaluated.get("candidate") or {}),
                    **{
                        key: candidate_meta[key]
                        for key in ("name", "source", "reference")
                        if candidate_meta.get(key)
                    },
                }
                omp_selection = _selection_summary(
                    cid, {**evaluated, "candidate": source_meta, "applicability": applicability}, self.payload
                )
                baseline["omp_selection"] = omp_selection
                quality = baseline.get("quality_before") or {}
                item = {
                    "candidate_id": cid,
                    "rank_from_registry": rank + 1,
                    "candidate": evaluated.get("candidate"),
                    "omp_selection": omp_selection,
                    "applicability": applicability,
                    "formula": evaluated.get("formula"),
                    "warnings": evaluated.get("warnings") or [],
                    "scope_penalty": float(applicability.get("scope_penalty") or 0.0),
                    "requires_experimental_validation": bool(
                        applicability.get("requires_experimental_validation")
                    ),
                    "parameters": self.payload,
                    "starting_parameters": dict(self.payload),
                    "screening_solver": screening_solver,
                    "quality": quality,
                    "validation": baseline.get("validation_before"),
                    "calculation": baseline,
                    "reused_calculation_from": reused_origin,
                }
                self.screened.append(item)
                self.progress.state["screening"] = self.screened
                self.progress.artifacts.setdefault("baseline", {})["screening"] = self.screened
                if self.progress.save_state:
                    save_workflow(self.progress.state)
                self.hooks.emit(
                    12.0 + 30.0 * (rank + 1) / max(len(self.chosen_ids), 1),
                    "baseline",
                    f"Calculated baseline {rank + 1}/{len(self.chosen_ids)}: {cid}",
                    workflow_id=self.progress.state.get("workflow_id"),
                    trial_kind="baseline",
                    trial=item,
                    completed=rank + 1,
                    total=len(self.chosen_ids),
                )
                self.stage_events.append(
                    _tool_event(
                        "optical.calculate_baseline",
                        started,
                        inputs={"candidate_id": cid, "solver_mode": screening_solver},
                        output={
                            "candidate_id": cid,
                            "quality": quality,
                            "validation": baseline.get("validation_before"),
                        },
                    )
                )
            except InterruptedError:
                raise
            except Exception as exc:
                candidate_meta = candidate_lookup.get(str(cid)) or {
                    "id": cid,
                    "name": cid,
                    "source": "unknown",
                }
                failed_trial = {
                    "candidate_id": cid,
                    "candidate": candidate_meta,
                    "omp_selection": {
                        "candidate_id": cid,
                        "name": candidate_meta.get("name") or cid,
                        "source": candidate_meta.get("source") or "unknown",
                        "reference": candidate_meta.get("reference"),
                    },
                    "applicability": {
                        key: candidate_meta[key] for key in SCOPE_FIELDS if key in candidate_meta
                    },
                    "failure_code": "omp_catalog_changed"
                    if cid in self.global_artifact.get("unavailable", ())
                    else "solver_failed",
                    "warnings": [candidate_meta.get("reason")] if candidate_meta.get("reason") else [],
                    "error": str(exc),
                    "quality": {"available": False, "robust_score": float("inf")},
                }
                self.screened.append(failed_trial)
                self.hooks.emit(
                    12.0 + 30.0 * (rank + 1) / max(len(self.chosen_ids), 1),
                    "baseline",
                    f"Baseline failed: {cid}",
                    workflow_id=self.progress.state.get("workflow_id"),
                    trial_kind="baseline",
                    trial=failed_trial,
                    completed=rank + 1,
                    total=len(self.chosen_ids),
                )
                self.stage_events.append(
                    _tool_event(
                        "optical.calculate_baseline", started, inputs={"candidate_id": cid}, error=str(exc)
                    )
                )

    def _baseline_failed(self) -> None:
        self.progress.trace.append(
            _trace(
                "baseline",
                "No-fit baseline comparison",
                "failed",
                tr("baseline.failed", self.progress.locale),
                decision_code="baseline.failed",
                locale=self.progress.locale,
                output_summary={"trials": self.screened},
                tool_events=self.stage_events,
            )
        )
        self.progress.state.update({"status": "failed", "current_stage": "baseline", "paused_after": None})
        self.progress.artifacts["baseline"] = {"screening": self.screened}
        if self.progress.save_state:
            save_workflow(self.progress.state)

    def _select_baseline(self, valid: list[dict]) -> None:
        self.winner = valid[0]
        omp_decision = None
        if self.settings.fit_engine == "nrv_ai" or not any(
            (row.get("quality") or {}).get("available") for row in valid
        ):
            ranked_ids = {row["candidate_id"] for row in valid}
            self.winner, omp_decision = physical_fit_decision.choose_baseline(
                [*valid, *(row for row in self.screened if row["candidate_id"] not in ranked_ids)],
                self.settings.candidate_id,
            )
        winner_payload = dict(self.winner["parameters"])
        started = time.time()
        winner_baseline = (
            dict(self.winner["calculation"])
            if omp_decision
            else _baseline(
                self.reaction.projectile,
                self.reaction.target,
                self.reaction.energy_mev,
                self.reaction.energy_frame,
                self.dataset,
                winner_payload,
                self.settings.solver_mode,
            )
        )
        winner_baseline["omp_selection"] = self.winner.get("omp_selection") or _selection_summary(
            self.winner["candidate_id"],
            {
                "candidate": self.winner.get("candidate"),
                "formula": self.winner.get("formula"),
                "warnings": self.winner.get("warnings"),
            },
            winner_payload,
        )
        if omp_decision:
            winner_baseline["physical_omp_decision"] = omp_decision
        self.stage_events.append(
            _tool_event(
                "optical.recalculate_winner",
                started,
                inputs={
                    "candidate_id": self.winner["candidate_id"],
                    "solver_mode": self.settings.solver_mode,
                },
                output={
                    "quality": winner_baseline.get("quality_before"),
                    "validation": winner_baseline.get("validation_before"),
                },
            )
        )
        self.winner = {
            **self.winner,
            "calculation": winner_baseline,
            "quality": winner_baseline.get("quality_before") or {},
            "validation": winner_baseline.get("validation_before"),
        }
        self.progress.artifacts["baseline"] = {
            "screening": self.screened,
            "selected": self.winner,
            "physical_omp_decision": omp_decision,
        }
        self.progress.state["screening"] = self.screened
        self.progress.state["selected"] = self.winner
        self.progress.state["provisional_calculation"] = self.winner.get("calculation")
        values = {"candidate_id": self.winner["candidate_id"]}
        self.progress.trace.append(
            _trace(
                "baseline",
                "No-fit baseline comparison",
                "done",
                tr("baseline.selected", self.progress.locale, **values),
                decision_code="baseline.selected",
                decision_values=values,
                locale=self.progress.locale,
                inputs={"solver_mode": self.settings.solver_mode, "fitting": False},
                output_summary={
                    "selected_candidate_id": self.winner["candidate_id"],
                    "quality": self.winner["quality"],
                    "validation": self.winner.get("validation"),
                    "all_candidate_scores": [
                        {
                            "candidate_id": x.get("candidate_id"),
                            "robust_score": (x.get("quality") or {}).get("robust_score"),
                            "validation_score": (x.get("validation") or {}).get("score"),
                            "error": x.get("error"),
                        }
                        for x in self.screened
                    ],
                },
                alternatives=[
                    {
                        "candidate_id": x.get("candidate_id"),
                        "quality": x.get("quality"),
                        "validation": x.get("validation"),
                        "error": x.get("error"),
                    }
                    for x in self.screened
                ],
                evidence=[
                    "weighted χ²",
                    "point and angular-band residuals",
                    "contiguous bad regions",
                    "curve shape",
                    "S-matrix and integration diagnostics",
                ],
                editable_fields=["candidate_id", "manual_parameters", "solver_mode"],
                tool_events=self.stage_events,
            )
        )

    def _fit(self):
        self.fit_started, self.fit_calls = time.monotonic(), len(self.source.native_measurement[1])
        self.fit_trials: list[dict[str, Any]] = []
        self.accepted_fit: dict[str, Any] | None = None
        self.stage_events: list[dict[str, Any]] = []
        if self.settings.auto_fit and self.progress.inputs.get("fit_kernel") == "smart_fit_rc":
            self._fit_selected_opticmod()
            self._record_fit(None)
            return _pause_or_continue(
                self.progress.state, "fit", self.progress.stop_after_stage, self.progress.save_state
            )
        if self.settings.auto_fit and self.dataset and len(self.dataset.get("points") or []) >= 4:
            valid = [x for x in self.screened if not x.get("error")]
            valid = rank_omp_baselines(valid)
            if self.settings.fit_engine == "nrv_ai" and self.winner:
                valid = [
                    self.winner,
                    *(
                        row
                        for row in valid
                        if row["candidate_id"] != self.winner["candidate_id"]
                        and not row.get("reused_calculation_from")
                    ),
                ]
            self.fit_candidates = valid[:1] if self.settings.smart else valid[:5]
            if self.settings.smart:
                self.settings.agent_parameter_control = False
            self.custom_sets = self.settings.fit_parameter_sets
            self._screen_candidates()
        self._verify_fit()
        if _pause_or_continue(
            self.progress.state, "fit", self.progress.stop_after_stage, self.progress.save_state
        ):
            return self.progress.state

    def _fit_selected_opticmod(self):
        # Сравнение ОМП определяет единственный старт. Ветвями управляет координатор.
        inputs = self.progress.inputs
        baseline = self.winner["calculation"]
        if not physical_fit_decision.baseline_usable(self.winner):
            raise ValueError("Selected potential was not verified")
        start = baseline["input"]
        manual = inputs.get("manual_parameters") or {}
        settings = {
            key: manual[key]
            for key in ("fit_parameters", "fit_fixed", "fit_allowed", "fit_required", "fit_bounds")
            if key in manual
        }
        request = dict(
            start | inputs["fit_data"] | settings,
            fit=True,
            fit_kernel="smart_fit_rc",
            fit_strategy=inputs["fit_strategy"],
            fit_engine=inputs["fit_engine"],
            legacy_fit_steps=inputs["legacy_fit_steps"],
            legacy_fit_accuracy=inputs["legacy_fit_accuracy"],
            fit_limit_parameter_drift=inputs["limit_parameter_drift"],
            dataset_series_ids=inputs.get("dataset_series_ids") or [],
        )
        self.hooks.check_cancelled()
        protocol = baseline["numerical_protocol"]
        self.hooks.emit(
            45.0,
            "fit",
            "Fitting the selected potential",
            selected_grid={
                "candidate_id": self.winner["candidate_id"],
                "name": (self.winner.get("omp_selection") or {}).get("name"),
                "protocol": protocol,
            },
        )
        calc = calculate_elastic_scattering(OpticalModelInput(**request), cancel=self.hooks.cancel_callback)
        self.hooks.check_cancelled()
        fit = calc["fit"]
        trial = dict(
            candidate_id=self.winner["candidate_id"],
            omp_selection=self.winner.get("omp_selection"),
            stage=dict(id="fit", name="Smart Fit" if self.settings.smart else "Standard"),
            starting_parameters=start,
            fitted_parameters=self.winner["parameters"] | fit["parameters"],
            selected_parameters=fit["selected_parameters"],
            before_quality=self.winner.get("quality"),
            after_quality=calc["quality_after"],
            validation_after=calc["validation_after"],
            comparison={"accepted": True},
            fit_success=True,
            numerical_protocol={"baseline_convergence": protocol},
            calculation=calc,
        )
        self.fit_trials.append(trial)
        self.accepted_fit = trial

    def _screen_candidates(self):
        for index, candidate in enumerate(self.fit_candidates):
            self._fit_candidate(candidate)
            if (
                index >= 1
                and self.accepted_fit
                and (self.accepted_fit.get("after_quality") or {}).get("acceptable")
            ):
                break
            if len(self.fit_trials) >= 18:
                break

    def _fit_candidate(self, candidate: dict) -> None:
        self.potential = _CandidateFit(candidate)
        self.potential.parameters = dict(self.potential.data.get("parameters") or {})
        self.potential.baseline = (
            self.potential.data["calculation"]
            if self.settings.fit_engine == "nrv_ai"
            else _baseline(
                self.reaction.projectile,
                self.reaction.target,
                self.reaction.energy_mev,
                self.reaction.energy_frame,
                self.dataset,
                self.potential.parameters,
                self.settings.solver_mode,
            )
        )
        self.potential.diagnosis = diagnose_curve_mismatch(self.potential.baseline)
        if self.settings.fit_engine == "nrv_ai":
            self.potential.diagnosis = {
                **self.potential.diagnosis,
                "recommended_actions": [
                    action
                    for action in self.potential.diagnosis.get("recommended_actions", [])
                    if action.get("reason") != "overall cross-section level mismatch"
                ],
            }
        self.potential.policy = build_physical_fit_policy(
            self.reaction.projectile,
            self.reaction.target,
            self.reaction.energy_mev,
            protocol_hint="nrv1"
            if self.settings.solver_mode == "nrv_original"
            else str(self.potential.data.get("candidate_id") or "auto"),
        )
        variants = (
            build_form_variants(
                self.potential.parameters, self.potential.policy.family, self.potential.policy
            )
            if self.settings.agent_parameter_control
            else [
                {
                    "id": "selected-forms",
                    "payload": self.potential.parameters,
                    "changes": [],
                    "reason": "Agent parameter control disabled by the researcher.",
                }
            ]
        )
        if self.settings.agent_parameter_control and self.potential.diagnosis.get("available"):
            seed_payload, seed_actions = propose_diagnostic_seed(
                self.potential.parameters, self.potential.diagnosis, self.potential.policy
            )
            if seed_actions:
                variants.insert(
                    1,
                    {
                        "id": "diagnostic-seed",
                        "payload": seed_payload,
                        "changes": seed_actions,
                        "reason": "Apply the curve-diagnosis seed before the bounded hierarchical fit.",
                    },
                )
        screened_variants: list[dict[str, Any]] = []
        for raw_variant in variants[:10]:
            variant_payload = dict(raw_variant.get("payload") or self.potential.parameters)
            try:
                self.variant_baseline = (
                    self.potential.baseline
                    if raw_variant.get("id") == "selected-forms"
                    else _baseline(
                        self.reaction.projectile,
                        self.reaction.target,
                        self.reaction.energy_mev,
                        self.reaction.energy_frame,
                        self.dataset,
                        variant_payload,
                        self.settings.solver_mode,
                    )
                )
                if self.settings.solver_mode == "nrv_original" and not physical_fit_decision.baseline_usable(
                    {
                        "calculation": self.variant_baseline,
                        "validation": self.variant_baseline.get("validation_before"),
                    }
                ):
                    continue
                variant_quality = self.variant_baseline.get("quality_before") or {}
                variant_score = float(variant_quality.get("robust_score", math.inf))
                screened_variants.append(
                    {
                        **raw_variant,
                        "baseline": self.variant_baseline,
                        "baseline_quality": variant_quality,
                        "baseline_score": variant_score,
                    }
                )
            except InterruptedError:
                raise
            except Exception as exc:
                screened_variants.append(
                    {**raw_variant, "baseline_error": str(exc), "baseline_score": math.inf}
                )
        screened_variants.sort(
            key=lambda item: (
                float(item.get("baseline_score", math.inf)),
                0 if item.get("id") == "selected-forms" else 1,
            )
        )
        variants = screened_variants[:2]
        self.progress.artifacts.setdefault("fit_form_screening", {})[self.potential.data["candidate_id"]] = [
            {
                "variant": item.get("id"),
                "reason": item.get("reason"),
                "real_form": (item.get("payload") or {}).get("real_form"),
                "imaginary_form": (item.get("payload") or {}).get("imaginary_form"),
                "quality": item.get("baseline_quality"),
                "error": item.get("baseline_error"),
            }
            for item in screened_variants
        ]
        for index, variant in enumerate(variants):
            self.hooks.check_cancelled()
            if len(self.fit_trials) >= 18:
                break
            self._fit_variant(index, variant)
            if self.accepted_fit and (self.accepted_fit.get("after_quality") or {}).get("acceptable"):
                break
            if self.potential.attempts >= 10:
                break

    def _fit_variant(self, variant_index: int, variant: dict) -> None:
        self.variant = variant
        self.payload = dict(self.variant.get("payload") or self.potential.parameters)
        self.working_payload = dict(self.payload)
        self.chain_parameters = set()
        self.fixed_parameters: set[str] = set(self.potential.policy.fixed_parameters)
        self.variant_baseline = self.variant.get("baseline") or _baseline(
            self.reaction.projectile,
            self.reaction.target,
            self.reaction.energy_mev,
            self.reaction.energy_frame,
            self.dataset,
            self.working_payload,
            self.settings.solver_mode,
        )
        if self.settings.fit_engine == "nrv_ai":
            effective = self.variant_baseline.get("input") or {}
            grid_fields = physical_fit_decision.GRID_FIELDS
            self.working_payload.update({key: effective[key] for key in grid_fields if key in effective})
            angle_range = (self.variant_baseline.get("data_card") or {}).get("output_angle_range_deg")
            if angle_range:
                self.working_payload.update(
                    output_angle_min_deg=angle_range[0], output_angle_max_deg=angle_range[1]
                )
            self.working_payload["auto_integration_grid"] = False
        self.before_quality = self.variant_baseline.get("quality_before") or {}
        stages = self._plan_stages(variant_index)
        self._run_stages(stages)

    def _plan_stages(self, variant_index: int) -> list[dict]:
        self.sensitivity = None
        if self.settings.smart:
            from app.services.fit_strategy import active_fit_parameters

            self.params = (
                list(dict.fromkeys(k for group in self.custom_sets for k in group))
                if self.custom_sets
                else active_fit_parameters(self.working_payload)
            )
            stages = [
                dict(
                    id="smart",
                    name="Smart Fit",
                    parameters=self.params,
                    hierarchy="smart",
                    reason="Bounded residual forecast",
                )
            ]
        else:
            started = time.time()
            try:
                self.sensitivity = analyse_parameter_sensitivity(
                    projectile=self.reaction.projectile,
                    target=self.reaction.target,
                    energy_mev=self.reaction.energy_mev,
                    energy_frame=self.reaction.energy_frame,
                    dataset=self.dataset,
                    payload=self.working_payload,
                    solver_mode=self.settings.solver_mode,
                    max_parameters=12,
                )
                self.stage_events.append(
                    _tool_event(
                        "fit.analyse_sensitivity",
                        started,
                        inputs={
                            "candidate_id": self.potential.data["candidate_id"],
                            "variant": self.variant.get("id"),
                            "solver_mode": self.settings.solver_mode,
                        },
                        output=self.sensitivity,
                    )
                )
            except InterruptedError:
                raise
            except Exception as exc:
                self.stage_events.append(
                    _tool_event(
                        "fit.analyse_sensitivity",
                        started,
                        inputs={
                            "candidate_id": self.potential.data["candidate_id"],
                            "variant": self.variant.get("id"),
                        },
                        error=str(exc),
                    )
                )
            stages = build_fit_stages(
                self.working_payload,
                self.sensitivity,
                projectile=self.reaction.projectile,
                target=self.reaction.target,
                energy_mev=self.reaction.energy_mev,
                protocol_hint=self.potential.policy.id,
            )
            if isinstance(self.custom_sets, list) and self.custom_sets and variant_index == 0:
                stages = [
                    {
                        "id": f"researcher-{i + 1}",
                        "name": f"Researcher parameter set {i + 1}",
                        "parameters": list(params)[:5],
                        "hierarchy": "researcher",
                        "reason": "Explicitly selected by the researcher.",
                        "physical_policy": self.potential.policy.id,
                    }
                    for i, params in enumerate(self.custom_sets)
                    if isinstance(params, list)
                ] + stages
        seen: set[tuple[str, ...]] = set()
        stages = [
            stage
            for stage in stages
            if not (tuple(stage["parameters"]) in seen or seen.add(tuple(stage["parameters"])))
        ]
        return stages

    def _run_stages(self, stages: list[dict]) -> None:
        for stage in stages[:8]:
            self.attempt = _FitAttempt(stage)
            self.hooks.check_cancelled()
            if len(self.fit_trials) >= 18 or self.potential.attempts >= 10:
                break
            self.params = [
                p
                for p in self.attempt.stage["parameters"]
                if p in OpticalModelInput.model_fields and p not in self.fixed_parameters
            ]
            if not self.settings.smart:
                self.params = self.params[:5]
            if (
                self.settings.fit_engine == "nrv_legacy"
                and self.attempt.stage.get("hierarchy") != "researcher"
            ):
                self.params = [name for name in self.params if name in FIT_CODES]
            if not self.params:
                continue
            self.attempt.inputs = dict(self.working_payload)
            self.attempt.drift_bounds = None
            if self.settings.limit_parameter_drift and self.settings.max_parameter_change > 0:
                self.attempt.drift_bounds = {}
                for parameter in self.params:
                    try:
                        origin = float(self.potential.parameters[parameter])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if abs(origin) <= 1e-12:
                        continue
                    delta = abs(origin) * float(self.settings.max_parameter_change)
                    self.attempt.drift_bounds[parameter] = [origin - delta, origin + delta]
                self.attempt.drift_bounds = self.attempt.drift_bounds or None
            from app.services.fit_core import history

            if not self.settings.smart:
                history.select(
                    self.attempt.inputs,
                    self.params,
                    "workflow",
                    candidate=self.potential.data["candidate_id"],
                    stage=self.attempt.stage.get("id"),
                )
            started = time.time()
            try:
                self._calculate_stage()

                self.hooks.emit(
                    min(96.0, 45.0 + 50.0 * len(self.fit_trials) / 18.0),
                    "fit",
                    f"Fit attempt {len(self.fit_trials)}: {self.attempt.candidate_id} / {self.variant.get('id')} / {self.attempt.stage['id']}",
                    workflow_id=self.progress.state.get("workflow_id"),
                    trial_kind="fit",
                    trial=self.attempt.record,
                    completed=len(self.fit_trials),
                    total=18,
                )
                self.stage_events.append(
                    _tool_event(
                        "optical.fit",
                        started,
                        inputs={
                            "candidate_id": self.attempt.candidate_id,
                            "base_candidate_id": self.potential.data["candidate_id"],
                            "variant": self.variant.get("id"),
                            "stage": self.attempt.stage["id"],
                            "parameters": self.params,
                            "drift_limit_enabled": self.settings.limit_parameter_drift,
                        },
                        output={
                            "quality": self.attempt.quality,
                            "accepted": self.attempt.comparison.get("accepted"),
                            "statistics": self.attempt.statistical,
                            "validation": self.attempt.validation,
                            "physical": self.attempt.physical,
                        },
                    )
                )
                if self.attempt.fit.get("success") and self.attempt.comparison.get("accepted"):
                    if self.accepted_fit is None or float(
                        self.attempt.quality.get("robust_score", math.inf)
                    ) < float((self.accepted_fit.get("after_quality") or {}).get("robust_score", math.inf)):
                        self.accepted_fit = self.attempt.record
                    if self.attempt.quality.get("acceptable") and self.attempt.stable:
                        break
                if self.potential.attempts >= 10:
                    break
            except InterruptedError:
                raise
            except Exception as exc:
                failed = {
                    "attempt_id": len(self.fit_trials) + 1,
                    "candidate_id": self.potential.data["candidate_id"],
                    "stage": self.attempt.stage,
                    "omp_selection": self.potential.data.get("omp_selection"),
                    "free_parameters": list(self.params),
                    "agent_variant": self.variant.get("id"),
                    "agent_actions": self.variant.get("changes") or [],
                    "physical_policy": self.potential.policy.as_dict(),
                    "error": str(exc),
                }
                self._save_trial(failed)
                self.hooks.emit(
                    min(96.0, 45.0 + 50.0 * len(self.fit_trials) / 18.0),
                    "fit",
                    f"Fit attempt failed: {self.potential.data['candidate_id']} / {self.variant.get('id')} / {self.attempt.stage['id']}",
                    workflow_id=self.progress.state.get("workflow_id"),
                    trial_kind="fit",
                    trial=failed,
                    completed=len(self.fit_trials),
                    total=18,
                )
                self.stage_events.append(
                    _tool_event(
                        "optical.fit",
                        started,
                        inputs={
                            "candidate_id": self.potential.data["candidate_id"],
                            "variant": self.variant.get("id"),
                            "stage": self.attempt.stage["id"],
                            "parameters": self.params,
                        },
                        error=str(exc),
                    )
                )

    def _stage_input(self) -> OpticalModelInput:
        return OpticalModelInput(
            projectile=self.reaction.projectile,
            target=self.reaction.target,
            energy_mev=self.reaction.energy_mev,
            energy_frame=self.reaction.energy_frame,
            solver_mode=self.settings.solver_mode,
            experimental_points=self.dataset.get("points"),
            dataset_frame_id=self.dataset.get("id"),
            experimental_angle_frame=self.dataset.get("angle_frame") or "cm",
            experimental_value_frame=self.dataset.get("value_frame") or None,
            experimental_observable=self.dataset.get("observable"),
            cross_section_scale=float(self.payload.get("cross_section_scale") or 1.0),
            fit=True,
            fit_parameters=self.params,
            fit_engine=self.settings.fit_engine,
            fit_strategy="smart" if self.settings.smart else None,
            legacy_fit_steps=self.progress.inputs.get("legacy_fit_steps") or 50,
            legacy_fit_accuracy=self.progress.inputs.get("legacy_fit_accuracy") or 0.001,
            experimental_energy_mev=self.dataset.get("energy_mev"),
            experimental_energy_frame=self.dataset.get("energy_frame"),
            fit_max_nfev=min(50, max(1, self.settings.fit_max_steps)),
            fit_relative_tolerance=self.settings.fit_stop_relative,
            fit_max_relative_change=max(0.0, self.settings.max_parameter_change),
            fit_limit_parameter_drift=bool(self.settings.limit_parameter_drift),
            fit_profile_normalization=bool(self.settings.fit_profile_normalization),
            fit_enforce_physical_bounds=bool(self.settings.enforce_physical_bounds),
            fit_protocol=self.potential.policy.id,
            fit_bounds=self.attempt.drift_bounds,
            **_parameter_fields(self.attempt.inputs),
        )

    def _calculate_stage(self) -> None:
        fit_input = self._stage_input()
        calculation = _calculate_with_numerical_protocol(fit_input, check_convergence=False)
        selection_override = (
            self.variant.get("selection_override")
            if isinstance(self.variant.get("selection_override"), dict)
            else None
        )
        omp_selection = (
            selection_override
            or self.potential.data.get("omp_selection")
            or _selection_summary(
                self.potential.data["candidate_id"],
                {
                    "candidate": self.potential.data.get("candidate"),
                    "formula": self.potential.data.get("formula"),
                    "warnings": self.potential.data.get("warnings"),
                },
                self.attempt.inputs,
            )
        )
        omp_selection = {
            **omp_selection,
            "candidate_id": (omp_selection.get("candidate_id") or self.potential.data["candidate_id"]),
            "real_form": self.attempt.inputs.get("real_form") or omp_selection.get("real_form"),
            "imaginary_form": self.attempt.inputs.get("imaginary_form")
            or omp_selection.get("imaginary_form"),
        }
        calculation["omp_selection"] = omp_selection
        self.attempt.fit = calculation.get("fit") or {}
        fitted = self.attempt.fit.get("parameters") or {}
        physical_fitted = {key: value for key, value in fitted.items() if key != "normalization"}
        cumulative_parameters = {**self.attempt.inputs, **physical_fitted}
        stage_changes = parameter_relative_changes(self.attempt.inputs, physical_fitted)
        changes = parameter_relative_changes(self.potential.parameters, cumulative_parameters)
        drift_assessment = assess_parameter_drift(
            changes,
            limit_enabled=bool(self.settings.limit_parameter_drift),
            limit=float(self.settings.max_parameter_change),
        )
        self.attempt.fit["parameter_drift_assessment"] = drift_assessment
        calculation.setdefault("fit", {})["parameter_drift_assessment"] = drift_assessment
        current_before_quality = calculation.get("quality_before") or self.before_quality
        self.attempt.quality = calculation.get("quality_after") or _quality_from_result(
            calculation,
            after=True,
            fitted_parameter_count=len(
                self.attempt.fit.get("selected_physical_parameters")
                or self.attempt.fit.get("selected_parameters")
                or []
            ),
            parameter_changes=changes,
        )
        self.attempt.comparison = calculation.get("fit_comparison") or compare_fit_quality(
            current_before_quality,
            self.attempt.quality,
            max_allowed_parameter_change=(
                self.settings.max_parameter_change
                if self.settings.limit_parameter_drift and self.settings.max_parameter_change > 0
                else None
            ),
        )
        if drift_assessment.get("limit_exceeded"):
            self.attempt.comparison = {
                **self.attempt.comparison,
                "accepted": False,
                "reason": (
                    (self.attempt.comparison.get("reason") + "; ")
                    if self.attempt.comparison.get("reason")
                    else ""
                )
                + "the enabled cumulative parameter-drift limit was exceeded",
            }
        self.attempt.statistical = self.attempt.fit.get("statistical_diagnostics") or {}
        self.attempt.validation = (
            calculation.get("validation_after") or calculation.get("validation_before") or {}
        )
        self.attempt.physical = self.attempt.fit.get("physical_assessment") or {}
        self.attempt.stable = (
            not self.attempt.statistical.get("rank_deficient")
            and not self.attempt.statistical.get("ill_conditioned")
            and self.attempt.validation.get("ok", True)
            and (
                self.attempt.physical.get("ok", True)
                or (self.settings.fit_engine != "nrv_ai" and not self.settings.enforce_physical_bounds)
            )
        )
        if (
            self.settings.fit_engine == "nrv_ai" or self.attempt.statistical.get("available")
        ) and not self.attempt.stable:
            self.attempt.comparison = {
                **self.attempt.comparison,
                "accepted": False,
                "reason": (
                    self.attempt.comparison.get("reason") + "; "
                    if self.attempt.comparison.get("reason")
                    else ""
                )
                + "fit parameters are rank-deficient, ill-conditioned, or physically inconsistent",
            }
        fit_actions = []
        for parameter, after_value in physical_fitted.items():
            before_value = self.attempt.inputs.get(parameter)
            try:
                changed = not math.isclose(
                    float(before_value), float(after_value), rel_tol=1e-10, abs_tol=1e-12
                )
            except (TypeError, ValueError):
                changed = before_value != after_value
            if changed:
                fit_actions.append(
                    {
                        "parameter": parameter,
                        "before": before_value,
                        "after": after_value,
                        "reason": self.attempt.stage.get("reason") or "hierarchical fit stage",
                    }
                )
        self.attempt.candidate_id = str(
            omp_selection.get("candidate_id") or self.potential.data["candidate_id"]
        )
        self.attempt.record = {
            "attempt_id": len(self.fit_trials) + 1,
            "free_parameters": sorted(
                self.chain_parameters
                | set(self.attempt.fit.get("selected_physical_parameters") or self.params)
            ),
            "candidate_starting_parameters": self.potential.parameters,
            "candidate_id": self.attempt.candidate_id,
            "base_candidate_id": self.potential.data["candidate_id"],
            "candidate": self.potential.data.get("candidate"),
            "omp_selection": omp_selection,
            "stage": self.attempt.stage,
            "sensitivity": self.sensitivity,
            "agent_variant": self.variant.get("id"),
            "agent_variant_reason": self.variant.get("reason"),
            "agent_actions": [*(self.variant.get("changes") or []), *fit_actions],
            "curve_diagnosis": self.potential.diagnosis,
            "physical_policy": self.potential.policy.as_dict(),
            "selected_parameters": self.attempt.fit.get("selected_parameters") or [],
            "ignored_parameters": self.attempt.fit.get("ignored_parameters") or {},
            "fit_success": bool(self.attempt.fit.get("success")),
            "before_quality": current_before_quality,
            "after_quality": self.attempt.quality,
            "comparison": self.attempt.comparison,
            "fitted_parameters": cumulative_parameters,
            "stage_fitted_parameters": fitted,
            "stage_input_parameters": self.attempt.inputs,
            "starting_parameters": dict(self.attempt.inputs),
            "numerical_protocol": {
                "fit_attempt": calculation.get("numerical_protocol") or {},
                "baseline_convergence": self.variant_baseline.get("numerical_protocol")
                or self.potential.baseline.get("numerical_protocol")
                or {},
            },
            "parameter_relative_changes": changes,
            "stage_parameter_relative_changes": stage_changes,
            "parameter_drift_assessment": drift_assessment,
            "physical_assessment": self.attempt.physical,
            "statistical_diagnostics": self.attempt.statistical,
            "validation_after": self.attempt.validation,
            "calculation": calculation,
        }
        bound_hits = [
            name
            for name, hit in (self.attempt.statistical.get("bound_hits") or {}).items()
            if hit and name != "normalization"
        ]
        constraint_hits = [
            str(item.get("parameter"))
            for item in (self.attempt.fit.get("constraint_adjustments") or [])
            if item.get("parameter") and item.get("parameter") != "normalization"
        ]
        self.fixed_parameters.update([*bound_hits, *constraint_hits])
        self.attempt.record["parameters_fixed_at_bounds"] = sorted(set([*bound_hits, *constraint_hits]))
        self.attempt.record["fixed_parameters_after_stage"] = sorted(self.fixed_parameters)
        before_score = float(current_before_quality.get("robust_score", math.inf))
        after_score = float(self.attempt.quality.get("robust_score", math.inf))
        stage_improved = bool(
            self.attempt.fit.get("success")
            and self.attempt.stable
            and math.isfinite(after_score)
            and after_score < before_score - 1e-12
        )
        self.attempt.record["hierarchy_update_accepted"] = stage_improved
        if stage_improved and self.settings.fit_engine != "nrv_ai":
            self._check_convergence(fit_input, physical_fitted)
        if stage_improved:
            self.working_payload.update(physical_fitted)
            self.chain_parameters.update(self.attempt.record["free_parameters"])
            self.before_quality = self.attempt.quality
        self._save_trial(self.attempt.record)

    def _check_convergence(self, fit_input: OpticalModelInput, physical_fitted: dict) -> None:
        # Шаг h/2 отделяет ошибку сетки от невязки модели
        try:
            convergence_input = fit_input.model_copy(
                update={
                    **physical_fitted,
                    "fit": False,
                    "fit_parameters": [],
                    "fit_profile_normalization": False,
                    "cross_section_scale": float(
                        (self.attempt.fit.get("parameters") or {}).get(
                            "normalization", fit_input.cross_section_scale
                        )
                    ),
                }
            )
            convergence_result = _calculate_with_numerical_protocol(convergence_input, check_convergence=True)
            self.attempt.record.setdefault("numerical_protocol", {})["fitted_solution_convergence"] = (
                convergence_result.get("numerical_protocol") or {}
            )
        except InterruptedError:
            raise
        except Exception as convergence_exc:
            self.attempt.record.setdefault("numerical_protocol", {})["fitted_solution_convergence"] = {
                "convergence_checked": True,
                "converged": False,
                "convergence_error": str(convergence_exc),
                "decision": "The fitted-solution h/2 check failed and requires manual review.",
            }

    def _save_trial(self, trial: dict) -> None:
        from app.services.fit_core import history

        history.evaluated(trial)
        self.fit_trials.append(trial)
        self.potential.attempts += 1
        self.progress.state["fit_trials"] = self.fit_trials
        self.progress.artifacts["fit"] = {
            "trials": self.fit_trials,
            "accepted": self.accepted_fit,
            "in_progress": True,
        }
        if self.progress.save_state:
            save_workflow(self.progress.state)

    def _verify_fit(self):
        decision = None
        if self.settings.fit_engine == "nrv_ai":
            self.hooks.emit(96.0, "fit", "Checking final fit against the best baseline")
            verification_start, verification_calls = time.monotonic(), len(self.source.native_measurement[1])
            if self.settings.smart:
                fit_core.begin_verification()
            self.accepted_fit, decision = physical_fit_decision.final_decision(
                self.winner,
                self.fit_trials,
                self.dataset,
                calculate_elastic_scattering,
                self.hooks.check_cancelled,
                auto_fit=self.settings.auto_fit,
                drift_limit=self.settings.max_parameter_change
                if self.settings.limit_parameter_drift
                else None,
            )
            decision["requested"] = {
                "energy_mev": self.requested_energy,
                "energy_frame": self.requested_frame,
            }
            decision["measurement"] = {
                "energy_mev": (self.dataset or {}).get("energy_mev"),
                "energy_frame": (self.dataset or {}).get("energy_frame"),
            }
            if (
                self.settings.auto_fit
                and self.dataset
                and (self.requested_energy, self.requested_frame)
                != (self.reaction.energy_mev, self.reaction.energy_frame)
                and self.winner.get("parameters")
            ):
                try:
                    self.hooks.check_cancelled()
                    original = _baseline_input(
                        self.reaction.projectile,
                        self.reaction.target,
                        self.requested_energy,
                        self.requested_frame,
                        None,
                        self.winner["parameters"],
                        self.settings.solver_mode,
                    )
                    decision["requested_baseline"] = calculate_elastic_scattering(original)["series"]
                    if self.accepted_fit:
                        prediction = _baseline_input(
                            self.reaction.projectile,
                            self.reaction.target,
                            self.requested_energy,
                            self.requested_frame,
                            None,
                            self.accepted_fit["fitted_parameters"],
                            self.settings.solver_mode,
                        )
                        decision["prediction"] = {
                            "kind": "prediction_without_experiment",
                            "series": calculate_elastic_scattering(prediction)["series"],
                        }
                except InterruptedError:
                    raise
                except Exception as exc:
                    decision["prediction_error"] = str(exc)
            decision["stages"] = {
                "baseline": self.baseline_artifact.get("measurement"),
                "fit_search": {
                    "seconds": verification_start - self.fit_started,
                    "native_calls": verification_calls - self.fit_calls,
                },
                "verification": {
                    "seconds": time.monotonic() - verification_start,
                    "native_calls": len(self.source.native_measurement[1]) - verification_calls,
                },
            }
            decision["native_calls"] = len(self.source.native_measurement[1])
            decision["elapsed_seconds"] = time.monotonic() - self.source.native_measurement[0]
        self._record_fit(decision)

    def _record_fit(self, decision):
        if decision and decision["status"] == "review":
            code, fit_status, values = "fit.rejected", "review", {}
        elif not self.settings.auto_fit:
            code, fit_status, values = "fit.disabled", "skipped", {}
        elif not self.dataset:
            code, fit_status, values = "fit.no_dataset", "skipped", {}
        elif self.accepted_fit:
            code, fit_status = "fit.accepted", "done"
            values = {
                "stage_name": self.accepted_fit["stage"]["name"],
                "candidate_id": self.accepted_fit["candidate_id"],
            }
        else:
            code, fit_status, values = "fit.rejected", "rejected", {}
        fit_decision = tr(code, self.progress.locale, **values)
        if fit_status == "review":
            fit_decision = (
                "Нужен просмотр. См. протокол итоговой проверки."
                if self.progress.locale == "ru"
                else "Review required. See the final verification protocol."
            )
        if (
            fit_status == "rejected"
            and self.fit_trials
            and all(trial.get("error") for trial in self.fit_trials)
        ):
            fit_decision = f"{fit_decision} {self.fit_trials[0]['error']}"
        self.progress.artifacts["fit"] = {
            "trials": self.fit_trials,
            "accepted": self.accepted_fit,
            "physical_decision": decision,
        }
        self.progress.state["fit_trials"] = self.fit_trials
        self.progress.state["accepted_fit"] = self.accepted_fit
        self.progress.trace.append(
            _trace(
                "fit",
                "Fitting",
                fit_status,
                fit_decision,
                decision_code=code,
                decision_values=values,
                locale=self.progress.locale,
                inputs={
                    "fit_engine": self.settings.fit_engine,
                    "maximum_parameters_per_stage": 5,
                    "parameter_drift_limit_enabled": bool(self.settings.limit_parameter_drift),
                    "maximum_relative_parameter_change": max(0.0, self.settings.max_parameter_change),
                    "physical_bounds_enabled": bool(self.settings.enforce_physical_bounds),
                    "agent_parameter_control": bool(self.settings.agent_parameter_control),
                    "maximum_steps": (self.progress.inputs.get("legacy_fit_steps") or 50)
                    if self.settings.fit_engine == "nrv_legacy"
                    else min(50, self.settings.fit_max_steps),
                    **(
                        {"native_accuracy": self.progress.inputs.get("legacy_fit_accuracy") or 0.001}
                        if self.settings.fit_engine == "nrv_legacy"
                        else {"stop_relative": self.settings.fit_stop_relative}
                    ),
                    "researcher_parameter_sets": self.settings.fit_parameter_sets,
                    "strategy": "Smart Fit"
                    if self.settings.smart
                    else "geometry, amplitude, shape with diagnostic seeds, form variants and local depth re-minimisation",
                },
                output_summary={
                    "trial_count": len(self.fit_trials),
                    "accepted_candidate_id": (self.accepted_fit or {}).get("candidate_id"),
                    "accepted_stage": ((self.accepted_fit or {}).get("stage") or {}).get("id"),
                    "accepted_quality": (self.accepted_fit or {}).get("after_quality"),
                    "statistical_diagnostics": (self.accepted_fit or {}).get("statistical_diagnostics"),
                },
                alternatives=[
                    {
                        "candidate_id": trial.get("candidate_id"),
                        "stage": (trial.get("stage") or {}).get("id"),
                        "parameters": trial.get("selected_parameters"),
                        "accepted": (trial.get("comparison") or {}).get("accepted"),
                        "reason": (trial.get("comparison") or {}).get("reason"),
                        "quality": trial.get("after_quality"),
                        "error": trial.get("error"),
                    }
                    for trial in self.fit_trials
                ],
                evidence=[
                    "curve-shift diagnosis",
                    "geometry, amplitude, shape hierarchy",
                    "finite-difference sensitivity",
                    "parameter-correlation avoidance",
                    "χ² and AICc",
                    "parameter-drift assessment",
                    "solver-specific geometry and user bounds",
                    "covariance rank and condition",
                    "physical/numerical validation",
                ],
                editable_fields=[
                    "auto_fit",
                    "fit_engine",
                    "legacy_fit_steps",
                    "legacy_fit_accuracy",
                    "fit_parameter_sets",
                    "fit_max_steps",
                    "fit_stop_relative",
                    "limit_parameter_drift",
                    "max_parameter_change",
                    "enforce_physical_bounds",
                    "agent_parameter_control",
                    "candidate_id",
                ],
                tool_events=self.stage_events,
            )
        )


def _finish_optical_workflow(state, save_state, emit):
    artifacts = state["artifacts"]
    dataset = (artifacts.get("experiment") or {}).get("dataset")
    candidates = (artifacts.get("global_omp") or {}).get("candidates") or []
    baseline_artifact = artifacts.get("baseline") or {}
    screened = baseline_artifact.get("screening") or []
    winner = baseline_artifact.get("selected") or {}
    accepted_fit = (artifacts.get("fit") or {}).get("accepted")
    final_calculation = (
        (artifacts.get("fit") or {}).get("final_calculation")
        or (accepted_fit or {}).get("calculation")
        or winner.get("calculation")
    )
    final_parameters = (accepted_fit or {}).get("fitted_parameters") or winner.get("parameters")
    if final_calculation and final_calculation.get("external_result"):
        final_parameters = {"external_calculator": final_calculation["input"]["external_calculator"]}
    final_selection = (accepted_fit or {}).get("omp_selection") or winner.get("omp_selection") or {}
    if final_calculation is not None:
        final_calculation = dict(final_calculation)
        final_calculation["compare_omp"] = bool(dataset and dataset.get("source") == "working_series")
        if (
            dataset
            and dataset.get("source") == "working_series"
            and not final_calculation.get("external_result")
        ):
            final_calculation.update(
                experimental_series=dataset["metadata"]["series"], experimental_measurements=dataset["points"]
            )
        final_calculation["omp_selection"] = final_selection
        physical_decision = (artifacts.get("fit") or {}).get("physical_decision")
        if physical_decision:
            final_calculation["physical_fit_decision"] = physical_decision
            final_calculation["physical_omp_decision"] = baseline_artifact.get("physical_omp_decision")
        if accepted_fit:
            final_calculation["autofit_metadata"] = {
                "candidate_id": accepted_fit.get("candidate_id"),
                "stage": accepted_fit.get("stage"),
                "agent_variant": accepted_fit.get("agent_variant"),
                "agent_variant_reason": accepted_fit.get("agent_variant_reason"),
                "agent_actions": accepted_fit.get("agent_actions") or [],
                "parameter_drift_assessment": accepted_fit.get("parameter_drift_assessment") or {},
                "physical_policy": accepted_fit.get("physical_policy") or {},
                "physical_assessment": accepted_fit.get("physical_assessment") or {},
                "fixed_parameters": accepted_fit.get("fixed_parameters_after_stage") or [],
                "parameters_fixed_at_bounds": accepted_fit.get("parameters_fixed_at_bounds") or [],
            }
    final_choice = {
        "candidate_id": ((final_calculation or {}).get("external_analysis") or {}).get(
            "selected_candidate_id"
        )
        or (accepted_fit or {}).get("candidate_id")
        or winner.get("candidate_id"),
        "name": final_selection.get("name"),
        "source": final_selection.get("source"),
        "reference": final_selection.get("reference"),
        "real_form": final_selection.get("real_form"),
        "imaginary_form": final_selection.get("imaginary_form"),
        "used_fit": bool(accepted_fit),
        "fit_stage": ((accepted_fit or {}).get("stage") or {}).get("id"),
        "quality": (accepted_fit or {}).get("after_quality") or winner.get("quality"),
        "validation": (accepted_fit or {}).get("validation_after") or winner.get("validation"),
    }
    state.update(
        {
            "status": "completed",
            "current_stage": "fit",
            "paused_after": None,
            "final_calculation": final_calculation,
            "final_parameters": final_parameters,
            "final_choice": final_choice,
            "result": {
                "dataset": dataset,
                "candidates": candidates,
                "screening": screened,
                "selected": winner,
                "fit_trials": (artifacts.get("fit") or {}).get("trials") or [],
                "intermediate_results": {
                    "baseline_trials": screened,
                    "fit_trials": (artifacts.get("fit") or {}).get("trials") or [],
                },
                "accepted_fit": accepted_fit,
                "recommended_calculation": final_calculation,
                "recommended_parameters": final_parameters,
                "final_choice": final_choice,
            },
        }
    )
    if save_state:
        save_workflow(state)
    emit(
        100.0,
        "completed",
        "Optical workflow completed",
        workflow_id=state.get("workflow_id"),
        final_choice=state.get("final_choice"),
    )
    return state


def get_optical_workflow(workflow_id: str) -> dict[str, Any]:
    return load_workflow(workflow_id)
