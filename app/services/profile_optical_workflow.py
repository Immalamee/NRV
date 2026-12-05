"""Profile-driven stages of the adaptive optical workflow."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

import numpy as np

from app.services.calculator_adapter import AngleGrid, CalculatorError, CalculatorRegistry, CalculatorSelection, PHYSICAL_OPTION_FIELDS
from app.services.coordinate_systems import canonicalize_angular_points, normalize_reference_frame
from app.services.dataset_frame import dataset_compatibility, normalize_dataset_observable
from app.services.fit_quality import compare_fit_quality, evaluate_fit_quality, solve_curve_fit
from app.services.optical_model import (
    OpticalModelInput, _calculate_external_elastic, _energy_frames, _resolved_point_uncertainty, parse_system,
)
from app.services.workflow_store import save_workflow
from app.services.ripl4 import RIPL4Error


def pin_external_selection(value) -> dict:
    selection = CalculatorSelection.model_validate(value)
    profile = CalculatorRegistry().get(selection.calculator_id, selection.profile_revision)
    revision = selection.profile_revision or profile.fingerprint()
    return selection.model_copy(update={"profile_revision": revision}).model_dump(exclude_none=True)


def _message(locale, english, russian):
    return russian if locale == "ru" else english


def _curve_quality(prediction, experiment, fitted=0, changes=None, drift=None):
    angles, values, errors = experiment
    return evaluate_fit_quality(angles, values, prediction, errors, fitted_parameter_count=fitted,
                                parameter_changes=changes, max_allowed_parameter_change=drift)


@dataclass
class Comparison:
    frame: str
    native_frame: str
    observable: str
    projectile: dict
    target: dict
    angles: np.ndarray
    values: np.ndarray
    errors: np.ndarray

    @classmethod
    def from_dataset(cls, dataset, profile, system, lab_energy):
        if not dataset:
            raise ValueError("No compatible experimental dataset")
        identity = dataset_compatibility(dataset, projectile=system["projectile"], target=system["target"])
        if not (identity["exact_projectile"] and identity["exact_target"] and identity["reaction_compatible"]):
            raise ValueError("The experimental reaction does not match the solver request")
        dataset = normalize_dataset_observable(dataset)
        output = profile.output
        observable = dataset["observable"]
        expected = ("differential_cross_section_ratio_to_rutherford"
                    if output["value"]["quantity"] == "rutherford_ratio" else "differential_cross_section")
        if observable != expected:
            raise ValueError(f"Incompatible observable: experiment {observable}, solver {expected}")
        absolute = expected == "differential_cross_section"
        yunit = str(dataset.get("y_unit") or "").lower().strip()
        scales = {"b/sr": 1000, "mb/sr": 1} if absolute else {"1": 1, "ratio": 1}
        if yunit not in scales:
            raise ValueError(f"Incompatible experimental unit: {yunit or 'unknown'}")
        scale = scales[yunit] / scales[output["value"]["unit"]]
        source_energy, energy_frame = dataset.get("energy_mev"), dataset.get("energy_frame")
        if source_energy is None or energy_frame not in {"lab", "cm", "per_nucleon"}:
            raise ValueError("Experimental energy or its reference frame is unknown")
        measured_energy = _energy_frames(float(source_energy), energy_frame, system)["energy_lab_mev"]
        if not math.isclose(lab_energy, measured_energy, rel_tol=0.005, abs_tol=0.025):
            raise ValueError(f"Different LAB energies: {lab_energy:g} and {measured_energy:g} MeV")
        native = output["angle"]["frame"].lower()
        angle_frame = normalize_reference_frame(dataset.get("angle_frame"))
        value_frame = normalize_reference_frame(dataset.get("value_frame"), default=angle_frame)
        angle_unit = str(dataset.get("x_unit") or "deg").lower()
        if angle_unit not in {"deg", "rad", "degrees", "degree"}:
            raise ValueError(f"Unknown experimental angle unit: {angle_unit}")
        if angle_frame not in {"lab", "cm"} or absolute and value_frame not in {"lab", "cm"}:
            raise ValueError("Experimental angular or cross section reference frame is unknown")
        common = native if angle_frame == native and (not absolute or value_frame == native) else "cm"
        points = []
        for point in dataset.get("points", []):
            value = float(point["value"])
            angle = float(point.get("angle_deg", point.get("angle")))
            if angle_unit == "rad":
                angle = math.degrees(angle)
            if not (math.isfinite(value) and value >= 0 and math.isfinite(angle) and 0 <= angle <= 180):
                continue
            err, _, _, _ = _resolved_point_uncertainty(point, value)
            if not math.isfinite(err):
                err = max(abs(value) * 0.08, 1e-8)
            points.append(dict(angle_deg=angle, value=value * scale, uncertainty=err * scale))
        if common == "cm" and (angle_frame == "lab" or value_frame == "lab"):
            points = cls.to_cm(points, system["projectile"], system["target"], angle_frame, value_frame, observable)
        if not points:
            raise ValueError("No usable experimental angular points")
        angles, values, errors = map(np.array, zip(*[(p["angle_deg"], p["value"], p["uncertainty"]) for p in points]))
        order = np.argsort(angles)
        return cls(common, native, observable, system["projectile"], system["target"],
                   angles[order], values[order], errors[order])

    @staticmethod
    def to_cm(points, projectile, target, angle_frame, value_frame, observable):
        converted, audit = canonicalize_angular_points(points, projectile=projectile, target=target,
                                                       angle_frame=angle_frame, value_frame=value_frame,
                                                       observable=observable)
        if audit["ambiguous_points"] or audit["failures"] or len(converted) != len(points):
            raise ValueError("LAB to CM conversion is ambiguous or incomplete")
        if any(not math.isfinite(row["value"]) for row in converted):
            raise ValueError("Angular conversion produced non-finite cross sections")
        return converted

    def theory(self, calculation):
        result = calculation["external_result"]
        points = [{"angle_deg": math.degrees(p["angle"]) if result["angle"]["unit"] == "rad" else p["angle"],
                   "value": p["value"]} for p in result["points"]]
        if self.native_frame != self.frame:
            points = self.to_cm(points, self.projectile, self.target,
                                self.native_frame, self.native_frame, self.observable)
        angles, values = (np.array(seq) for seq in zip(*[(p["angle_deg"], p["value"]) for p in points]))
        if len(angles) < 2 or np.any(np.diff(angles) <= 0):
            raise ValueError("The calculated curve has no unique increasing angular interval")
        return angles, values

    def restrict(self, low, high):
        mask = (self.angles >= low - 1e-9) & (self.angles <= high + 1e-9)
        self.angles, self.values, self.errors = (a[mask] for a in (self.angles, self.values, self.errors))

    def arrays(self):
        return self.angles, self.values, self.errors

    def predict(self, calculation):
        angles, values = self.theory(calculation)
        if self.angles.size and (self.angles[0] < angles[0] - 1e-9 or self.angles[-1] > angles[-1] + 1e-9):
            raise ValueError("The curve does not cover the fixed comparison interval")
        return np.interp(self.angles, angles, values)


class ProfileCurves:
    def __init__(self, selection, inputs, cancelled, journal):
        self.selection = CalculatorSelection.model_validate(selection)
        self.profile = CalculatorRegistry().get(self.selection.calculator_id, self.selection.profile_revision)
        self.request = OpticalModelInput(**{key: inputs[key] for key in ("projectile", "target", "energy_mev", "energy_frame")})
        self.system = parse_system(self.request.projectile, self.request.target)
        self.lab_energy = _energy_frames(self.request.energy_mev, self.request.energy_frame, self.system)["energy_lab_mev"]
        self.cancelled, self.journal = cancelled, journal
        self.cache = {}
        self.agent = self.profile.input.get("agent") or {}
        self.defaults = {name: spec["default"] for name, spec in self.profile.input["options"].items() if "default" in spec}
        self.base = self.defaults | self.selection.options
        if self.selection.angles_cm_deg is None and self.profile.input["capabilities"]["angle_grid"] == "requested":
            self.selection = CalculatorSelection.model_validate(
                self.selection.model_dump() | {"angles_cm_deg": {"start": 0.0, "stop": 180.0, "step": 2.0}}
            )

    def calculate(self, options, stage, candidate, *, force=False, grid=None):
        if self.cancelled and self.cancelled():
            raise InterruptedError("External optical workflow cancelled")
        selection = self.selection.model_copy(update={"options": self.defaults | options,
                                                      "angles_cm_deg": grid or self.selection.angles_cm_deg})
        key = selection.model_dump_json()
        key = json.dumps([self.request.projectile, self.request.target, self.request.energy_mev,
                          self.request.energy_frame, json.loads(key)], sort_keys=True)
        record = {"stage": stage, "candidate_id": candidate, "calculator_id": selection.calculator_id,
                  "profile_revision": selection.profile_revision, "options": selection.options,
                  "angles_cm_deg": selection.angles_cm_deg.model_dump() if selection.angles_cm_deg else None}
        reused = not force and key in self.cache
        try:
            result = self.cache[key] if reused else _calculate_external_elastic(self.request, selection, self.cancelled, self.profile)
        except (ValueError, InterruptedError) as exc:
            self.journal.append(record | {"status": "cancelled" if isinstance(exc, InterruptedError) else "failed",
                                          "reason": str(exc)})
            raise
        self.cache[key] = result
        curve = result["external_result"]
        self.journal.append(record | {"status": "cached" if reused else "completed", "run_id": curve["run_id"],
                                      "options": curve["input"]["options"], "observable": curve["value"],
                                      "artifacts": curve["artifacts"]})
        return result

    def candidates(self, inputs, catalog, evaluate, exclusions):
        starts = [{"id": item["id"], "name": item["label"], "source": "profile",
                   "options": self.base | item["options"]} for item in self.agent.get("starts", [])]
        if not starts:
            starts = [{"id": "profile", "name": self.profile.input["label"], "source": "profile", "options": self.base}]
        mapping = self.agent.get("physical") or {}
        if mapping and inputs["source_mode"] != "manual":
            for item in catalog():
                cid = item["id"]
                try:
                    payload = evaluate(cid)
                    if payload.get("potential_mode", "woods_saxon") != "woods_saxon":
                        raise ValueError("The catalog potential is not Woods–Saxon")
                    values = starts[0]["options"].copy()
                    for option, physical in mapping.items():
                        key, _ = PHYSICAL_OPTION_FIELDS[physical]
                        form = "imaginary_form" if "_absorption_" in physical else "real_form"
                        if payload.get(form, "superposition") not in {"volume", "superposition"}:
                            raise ValueError(f"{key} does not describe a volume Woods–Saxon component")
                        if key not in payload or payload[key] is None or payload[key] < 0:
                            raise ValueError(f"Missing compatible positive-convention value for {key}")
                        values[option] = payload[key]
                    starts.append({"id": "catalog:" + cid, "name": item.get("name", cid),
                                   "source": item.get("source", "catalog"), "options": values})
                except (ValueError, RIPL4Error) as exc:
                    exclusions.append({"id": cid, "reason": str(exc)})
        elif inputs["source_mode"] != "manual":
            exclusions.append({"source": "NRV catalog", "reason": "The profile does not declare physical parameter mappings"})
        return starts


def _bounds(rules, options, drift):
    names, low, high = [], [], []
    for key, rule in rules.items():
        value = options[key]
        lower, upper = rule["min"], rule["max"]
        if drift:
            delta = drift * abs(value)
            lower, upper = max(lower, value - delta), min(upper, value + delta)
        if lower <= value <= upper and lower < upper:
            names.append(key)
            low.append(lower)
            high.append(upper)
    return names, np.array(low), np.array(high)


def fit_profile(backend, comparison, winner, baseline_quality, inputs, emit):
    options = winner["parameters"]["external_calculator"]["options"]
    cid = winner["candidate_id"]
    rules = backend.agent.get("vary", {})
    drift = inputs["max_parameter_change"] if inputs.get("limit_parameter_drift") else None
    names, low, high = _bounds(rules, options, drift)
    tested = {}
    if not names or len(comparison.angles) < max(4, len(names) + 2):
        return None, tested, "Insufficient experimental points or movable parameters within the declared bounds"
    baseline = comparison.predict(winner["calculation"])
    active = []
    for i, key in enumerate(names):
        x = options[key]
        step = rules[key]["step"]
        delta = min(step, high[i] - x) if high[i] - x >= x - low[i] else -min(step, x - low[i])
        if delta == 0 or x + delta == x:
            tested[key] = {"status": "unavailable", "reason": "Probe step cannot change the value"}
            continue
        try:
            curve = backend.calculate(options | {key: x + delta}, "sensitivity", cid)
            varied = comparison.predict(curve)
        except ValueError as exc:
            tested[key] = {"status": "failed", "reason": str(exc)}
            continue
        changed = not np.allclose(baseline, varied, rtol=1e-8, atol=1e-12)
        tested[key] = {"status": "sensitive" if changed else "insensitive", "step": float(delta)}
        if changed:
            active.append(i)
    if not active:
        return None, tested, "The curve did not respond to any valid parameter perturbation"
    names = [names[i] for i in active]
    low, high = low[active], high[active]
    nfev = int(inputs.get("fit_max_steps") or 50)
    tolerance = float(inputs.get("fit_stop_relative") or 1e-5)
    attempts = 0

    def residual(x):
        nonlocal attempts
        attempts += 1
        trial = options | dict(zip(names, map(float, x)))
        emit(min(92, 48 + attempts), "fit", "Evaluating external solver fit probes")
        try:
            calculation = backend.calculate(trial, "fit", cid)
            prediction = comparison.predict(calculation)
        except ValueError as exc:
            if backend.journal[-1]["status"] != "failed":
                backend.journal[-1].update(status="rejected", reason=str(exc))
            return np.full(len(comparison.angles), 1e12)
        weighted = np.clip((prediction - comparison.values) / comparison.errors, -1e12, 1e12)
        backend.journal[-1]["chi2"] = float(np.dot(weighted, weighted))
        return weighted

    def jac(x):
        current = residual(x)
        columns = []
        for i, key in enumerate(names):
            step = rules[key]["step"]
            delta = min(step, high[i] - x[i]) if high[i] - x[i] >= x[i] - low[i] else -min(step, x[i] - low[i])
            changed = x.copy()
            changed[i] += delta
            columns.append((residual(changed) - current) / delta if delta and changed[i] != x[i] else np.zeros_like(current))
        return np.column_stack(columns)

    fit = solve_curve_fit(residual, x0=[options[name] for name in names], bounds=(low, high), jac=jac,
                          max_nfev=nfev, ftol=tolerance, xtol=tolerance, gtol=tolerance)
    fitted = options | dict(zip(names, map(float, fit.x)))
    changes = {key: (fitted[key] - options[key]) / abs(options[key]) if options[key] else 0.0 for key in names}
    try:
        optimum = backend.calculate(fitted, "fit", cid)
        quality = _curve_quality(comparison.predict(optimum), comparison.arrays(), len(names), changes, drift)
    except ValueError as exc:
        return None, tested, f"Fit did not return a usable optimum: {exc}"
    decision = compare_fit_quality(baseline_quality, quality, max_allowed_parameter_change=drift)
    trial = {"candidate_id": cid, "stage": {"id": "profile_fit", "name": "Profile parameter fit"},
             "free_parameters": names, "before_quality": baseline_quality, "after_quality": quality,
             "comparison": decision, "fitted_options": fitted, "evaluations": int(fit.nfev),
             "parameter_relative_changes": changes, "jacobian_rank": int(np.linalg.matrix_rank(fit.jac))}
    if trial["jacobian_rank"] < len(names):
        decision.update(accepted=False, reason="The fitted parameters are not independently identifiable")
    return trial, tested, decision["reason"]


def _check_grid(backend, final, candidate_id):
    grid = backend.selection.angles_cm_deg
    checks = backend.profile.output["checks"]
    if grid is None or checks.get("exact_rows"):
        return {"status": "skipped", "reason": "The profile fixes the output grid"}
    if (grid.stop - grid.start) / grid.step > 2000:
        return {"status": "skipped", "reason": "The finer angular grid would exceed the diagnostic point budget"}
    finer = AngleGrid(start=grid.start, stop=grid.stop, step=grid.step / 2)
    try:
        refined = backend.calculate(final["input"]["external_calculator"]["options"], "angular_grid", candidate_id, grid=finer)
        x, y = final["series"]["angles"], np.asarray(final["series"]["calculated"])
        rx, ry = refined["series"]["angles"], refined["series"]["calculated"]
        mask = (np.asarray(x) >= rx[0]) & (np.asarray(x) <= rx[-1])
        if len(rx) <= len(x) or np.count_nonzero(mask) < 2:
            return {"status": "skipped", "reason": "The finer request did not produce more usable angular points"}
        difference = np.abs(np.interp(np.asarray(x)[mask], rx, ry) - y[mask])
        return {"status": "checked", "step_deg": finer.step, "points": int(np.count_nonzero(mask)),
                "maximum_difference": float(np.max(difference)), "unit": final["external_result"]["value"]["unit"]}
    except ValueError as exc:
        return {"status": "unavailable", "reason": str(exc)}


def run_profile_stages(state, start_index, stop_after, save_state, emit, cancelled, *,
                       pause, trace_event, rank, catalog, evaluate):
    inputs, artifacts, journal_trace = state["inputs"], state["artifacts"], state["execution_trace"]
    locale = state["locale"]
    journal = state.setdefault("external_probes", [])
    dataset = (artifacts.get("experiment") or {}).get("dataset")
    stage = "global_omp"
    try:
        backend = ProfileCurves(inputs["external_calculator"], inputs, cancelled, journal)
        if start_index <= 1:
            exclusions = []
            starts = backend.candidates(inputs, lambda: catalog(backend), lambda cid: evaluate(cid, backend), exclusions)
            if inputs.get("candidate_id"):
                starts = [c for c in starts if c["id"] == inputs["candidate_id"]]
            starts = starts[:int(inputs.get("candidate_limit") or 4)]
            artifacts["global_omp"] = {"candidates": starts, "exclusions": exclusions}
            state["candidates"] = starts
            journal_trace.append(trace_event(stage, "Potential candidates", "done",
                _message(locale, f"Prepared {len(starts)} potential candidates.", f"Подготовлено кандидатов: {len(starts)}."),
                locale=locale, output_summary={"candidates": starts, "exclusions": exclusions},
                editable_fields=["candidate_id", "candidate_limit"]))
            emit(12, stage, "External solver candidates prepared")
            if pause(state, stage, stop_after, save_state):
                return True
        stage = "baseline"
        comparison, comparison_reason = None, None
        try:
            comparison = Comparison.from_dataset(dataset, backend.profile, backend.system, backend.lab_energy)
        except (ValueError, TypeError, KeyError) as exc:
            comparison_reason = str(exc)
        starts = artifacts["global_omp"]["candidates"]
        if start_index <= 2:
            screened = []
            for index, item in enumerate(starts):
                cid = item["id"]
                emit(15 + 25 * index / max(1, len(starts)), stage, f"Evaluating {item['name']}")
                row = {"candidate_id": cid, "candidate": item, "omp_selection":
                       {"candidate_id": cid, "name": item["name"], "source": item["source"]}}
                try:
                    calc = backend.calculate(item["options"], stage, cid)
                    params = {"external_calculator": calc["input"]["external_calculator"]}
                    row.update(calculation=calc, parameters=params, quality={})
                except ValueError as exc:
                    row["error"] = str(exc)
                screened.append(row)
            valid = [row for row in screened if "error" not in row]
            if comparison and valid:
                usable = []
                for row in valid:
                    try:
                        angles, _ = comparison.theory(row["calculation"])
                    except ValueError as exc:
                        row["comparison_error"] = str(exc)
                        continue
                    usable.append((row, angles[0], angles[-1]))
                if usable:
                    limits = [max(x[1] for x in usable), min(x[2] for x in usable)]
                    comparison.restrict(*limits)
                    if comparison.angles.size:
                        for row, _, _ in usable:
                            row["quality"] = _curve_quality(comparison.predict(row["calculation"]), comparison.arrays())
                        for entry in journal:
                            if entry["stage"] == stage:
                                matching = next((r for r in valid if r["candidate_id"] == entry["candidate_id"]), {})
                                if matching.get("quality"):
                                    entry["chi2"] = matching["quality"]["chi2"]
                    else:
                        comparison_reason = "No experimental points in the common angular interval"
                else:
                    comparison_reason = "No calculated curve can be converted to the experimental coordinates"
            ranked = rank(screened)
            winner = ranked[0] if ranked else None
            if comparison and winner and not winner["quality"]:
                comparison = None
                comparison_reason = comparison_reason or "No comparable experimental curve"
            artifacts["baseline"] = {"screening": screened, "selected": winner, "comparison_reason": comparison_reason,
                "interval": [float(comparison.angles[0]), float(comparison.angles[-1])] if comparison and comparison.angles.size else None}
            state.update(screening=screened, selected=winner,
                         provisional_calculation=(winner or {}).get("calculation"))
            journal_trace.append(trace_event(stage, "Potential comparison", "done" if winner else "failed",
                _message(locale, "External curves evaluated.", "Кривые внешнего решателя рассчитаны.") if winner else
                (screened[0].get("error") if screened else "No applicable potential candidates"),
                locale=locale, output_summary={"selected_candidate_id": (winner or {}).get("candidate_id"),
                                               "comparison_reason": comparison_reason},
                alternatives=[{"candidate_id": row["candidate_id"], "chi2": row.get("quality", {}).get("chi2"),
                               "error": row.get("error") or row.get("comparison_error")} for row in screened],
                tool_events=[{"service": "external.calculate", "inputs": entry, "status": entry["status"]}
                             for entry in journal if entry["stage"] == stage]))
            if not winner:
                raise CalculatorError(screened[0].get("error") if screened else "No applicable potential candidates")
            if pause(state, stage, stop_after, save_state):
                return True
        baseline = artifacts["baseline"]
        winner = baseline["selected"]
        stage = "fit"
        if start_index <= 3:
            limits = baseline["interval"]
            if comparison and limits:
                comparison.restrict(*limits)
            else:
                comparison = None
            trial, sensitivity, accepted = None, {}, None
            if not inputs.get("auto_fit"):
                reason = "Only potential comparison was requested"
            elif not comparison:
                reason = baseline["comparison_reason"] or "No comparable experimental curve"
            elif not backend.agent.get("vary"):
                reason = "The profile declares no numerical fitting parameters"
            else:
                trial, sensitivity, reason = fit_profile(backend, comparison, winner, winner["quality"], inputs, emit)
            if not trial:
                reason = {"The profile declares no numerical fitting parameters": _message(locale,
                          "The profile declares no numerical fitting parameters.", "Профиль не объявляет числовых параметров подгонки.")}.get(reason, reason)
            calc = winner["calculation"]
            fitted = trial and trial["comparison"]["accepted"]
            options = trial["fitted_options"] if fitted else winner["parameters"]["external_calculator"]["options"]
            emit(94, stage, "Recalculating the selected model on the external solver")
            try:
                final = backend.calculate(options, "final", winner["candidate_id"], force=True)
            except ValueError as exc:
                if not fitted:
                    raise
                reason = f"The fitted model failed its final recalculation: {exc}"
                trial["comparison"].update(accepted=False, reason=reason)
                fitted = False
                final = backend.calculate(calc["input"]["external_calculator"]["options"], "final", winner["candidate_id"], force=True)
            quality = winner["quality"]
            if comparison:
                quality = _curve_quality(comparison.predict(final), comparison.arrays(),
                                         len(trial["free_parameters"]) if fitted else 0,
                                         trial["parameter_relative_changes"] if fitted else None)
                if fitted:
                    decision = compare_fit_quality(winner["quality"], quality,
                        max_allowed_parameter_change=inputs["max_parameter_change"] if inputs.get("limit_parameter_drift") else None)
                    if not decision["accepted"]:
                        trial["comparison"] = decision
                        reason = decision["reason"]
                        fitted = False
                        final = backend.calculate(calc["input"]["external_calculator"]["options"], "final", winner["candidate_id"], force=True)
                        quality = _curve_quality(comparison.predict(final), comparison.arrays())
            grid_check = _check_grid(backend, final, winner["candidate_id"])
            if comparison:
                before_x, before_y = comparison.theory(calc)
                after_x, after_y = comparison.theory(final)
                final["series"] = final["series"] | {"angles": after_x.tolist(), "calculated": after_y.tolist(),
                    "before_angles": before_x.tolist(), "calculated_before": before_y.tolist(),
                    "angle_label": f"θ ({comparison.frame.upper()}), deg", "angle_unit": "deg",
                    "experimental_angles": comparison.angles.tolist(), "experimental": comparison.values.tolist(),
                    "experimental_uncertainty": comparison.errors.tolist()}
            if fitted:
                reason = _message(locale, reason, "Подгонка улучшила общее и локальное согласие с экспериментом.")
            final.update(quality_before=winner["quality"], quality_after=quality,
                fit_engine="nrv_ai", external_analysis={"reason": reason, "sensitivity": sensitivity,
                "fit_applied": bool(fitted), "available_comparison": bool(comparison), "angular_grid": grid_check,
                "limitations": ["The profile does not return S-matrix or radial integration diagnostics"]})
            next(entry for entry in reversed(journal) if entry["stage"] == "final")["chi2"] = quality.get("chi2")
            if trial:
                trial["calculation"] = final
                trial["omp_selection"] = winner["omp_selection"]
                trial["fitted_parameters"] = {"external_calculator": final["input"]["external_calculator"]}
                trial["after_quality"] = quality if fitted else trial["after_quality"]
                accepted = trial if fitted else None
            trials = [trial] if trial else []
            artifacts["fit"] = {"accepted": accepted, "trials": trials, "final_calculation": final}
            state.update(fit_trials=trials, accepted_fit=accepted)
            journal_trace.append(trace_event("fit", "Fitting", "done" if fitted else "skipped" if not trial else "rejected",
                reason, locale=locale, inputs={"fit_engine": "nrv_ai"},
                output_summary={"sensitivity": sensitivity, "quality_before": winner["quality"], "quality_after": quality,
                                "angular_grid": grid_check, "limitations": final["external_analysis"]["limitations"]},
                tool_events=[{"service":"external.calculate", "inputs": entry, "status": entry["status"]}
                             for entry in journal if entry["stage"] != "baseline"], editable_fields=["auto_fit", "fit_max_steps"]))
            if pause(state, stage, stop_after, save_state):
                return True
        return False
    except (ValueError, InterruptedError) as exc:
        status = "cancelled" if isinstance(exc, InterruptedError) else "failed"
        state.update(status=status, error=str(exc))
        # current_stage remains the last completed checkpoint.
        journal_trace.append(trace_event(stage, "External optical workflow", status, str(exc), locale=locale))
        if save_state:
            save_workflow(state)
        raise
