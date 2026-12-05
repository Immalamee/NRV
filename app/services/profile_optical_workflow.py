"""Profile-driven stages of the adaptive optical workflow."""
from __future__ import annotations

import hashlib
import itertools
import json
import math
from dataclasses import dataclass

import numpy as np

from app.services.calculator_adapter import (
    AngleGrid, CalculatorError, CalculatorRegistry, CalculatorRunError, CalculatorSelection, PHYSICAL_OPTION_FIELDS,
    default_angle_grid, prepare_input, validate_profile_context,
)
from app.services.calculator_profile_sources import applies, option_sources
from app.services.coordinate_systems import canonicalize_angular_points, normalize_reference_frame
from app.services.dataset_frame import dataset_compatibility, normalize_dataset_observable
from app.services.fit_quality import compare_fit_quality, evaluate_fit_quality, solve_curve_fit
from app.services.optical_model import (
    OpticalModelInput, _calculate_external_elastic, _external_calculator_request, _energy_frames, _resolved_point_uncertainty, parse_system,
)
from app.services.workflow_store import save_workflow
from app.services.ripl4 import RIPL4Error


def pin_external_selection(value) -> dict:
    selection = CalculatorSelection.model_validate(value)
    profile = CalculatorRegistry().get(selection.calculator_id, selection.profile_revision)
    revision = selection.profile_revision or profile.fingerprint()
    return selection.model_copy(update={"profile_revision": revision}).model_dump(exclude_none=True)


def bind_experiment(dataset) -> dict:
    if not dataset:
        return {"id": None, "revision": None}
    content = {key: value for key, value in dataset.items() if key != "catalog_status"}
    encoded = json.dumps(content, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return {"id": dataset["id"], "revision": hashlib.sha256(encoded).hexdigest(),
            "points": len(dataset.get("points", []))}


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
    native_value_frame: str
    observable: str
    projectile: dict
    target: dict
    angles: np.ndarray
    values: np.ndarray
    errors: np.ndarray
    retained: list[dict]
    excluded: list[dict]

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
        native_value = output["value"].get("frame", native).lower()
        angle_frame = normalize_reference_frame(dataset.get("angle_frame"))
        value_frame = normalize_reference_frame(dataset.get("value_frame") or angle_frame)
        angle_unit = str(dataset.get("x_unit") or "deg").lower()
        if angle_unit not in {"deg", "rad", "degrees", "degree"}:
            raise ValueError(f"Unknown experimental angle unit: {angle_unit}")
        if angle_frame not in {"lab", "cm"} or absolute and value_frame not in {"lab", "cm"}:
            raise ValueError("Experimental angular or cross section reference frame is unknown")
        common = native if angle_frame == native and (not absolute or native_value == value_frame == native) else "cm"
        coordinate_audit = (dataset.get("metadata") or {}).get("coordinate_conversion") or {}
        if coordinate_audit.get("ambiguous_points"):
            raise ValueError("The experimental LAB angles have ambiguous CM branches")
        points, excluded = [], []
        for i, point in enumerate(dataset.get("points", [])):
            ident = point.get("id") or f"{dataset.get('id', 'point')}:{i+1}"
            try:
                value = float(point["value"])
                angle = float(point.get("angle_deg", point.get("angle")))
            except (TypeError, ValueError, KeyError):
                excluded.append({"id": ident, "reason": "Missing or invalid angle or value"})
                continue
            if angle_unit == "rad":
                angle = math.degrees(angle)
            if not (math.isfinite(value) and value >= 0 and math.isfinite(angle) and 0 <= angle <= 180):
                excluded.append({"id": ident, "reason": "Angle or value outside the physical range"})
                continue
            err, _, origin, _ = _resolved_point_uncertainty(point, value)
            if not math.isfinite(err):
                err = max(abs(value) * 0.08, 1e-8)
                origin = "NRV 8% fallback with 1e-8 floor in experimental units"
            points.append(dict(id=ident, angle_deg=angle, value=value * scale,
                               uncertainty=err * scale, uncertainty_source=origin))
        if common == "cm" and (angle_frame == "lab" or value_frame == "lab"):
            points = cls.to_cm(points, system["projectile"], system["target"], angle_frame, value_frame, observable)
        if not points:
            raise ValueError("No usable experimental angular points")
        angles, values, errors = map(np.array, zip(*[(p["angle_deg"], p["value"], p["uncertainty"]) for p in points]))
        order = np.argsort(angles)
        return cls(common, native, native_value, observable, system["projectile"], system["target"],
                   angles[order], values[order], errors[order], [points[i] for i in order], excluded)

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
        if self.frame == "cm" and (self.native_frame == "lab" or self.native_value_frame == "lab"):
            points = self.to_cm(points, self.projectile, self.target,
                                self.native_frame, self.native_value_frame, self.observable)
        angles, values = (np.array(seq) for seq in zip(*[(p["angle_deg"], p["value"]) for p in points]))
        if len(angles) < 2 or np.any(np.diff(angles) <= 0):
            raise ValueError("The calculated curve has no unique increasing angular interval")
        return angles, values

    def restrict(self, low, high):
        mask = self.interval_mask(low, high)
        self.angles, self.values, self.errors = (a[mask] for a in (self.angles, self.values, self.errors))
        self.excluded.extend({"id": row["id"], "reason": "Outside the common angular interval"}
                             for row, keep in zip(self.retained, mask) if not keep)
        self.retained = [row for row, keep in zip(self.retained, mask) if keep]

    def audit(self):
        return {"rule": "Common interval of eligible curves; minimum two points and at least half the best angular coverage; no extrapolation",
                "frame": self.frame, "point_ids": [row["id"] for row in self.retained],
                "points": self.retained,
                "uncertainty": {row["id"]: row["uncertainty_source"] for row in self.retained},
                "excluded": self.excluded}

    def arrays(self):
        return self.angles, self.values, self.errors

    def predict(self, calculation):
        angles, values = self.theory(calculation)
        if self.angles.size and (self.angles[0] < angles[0] - 1e-9 or self.angles[-1] > angles[-1] + 1e-9):
            raise ValueError("The curve does not cover the fixed comparison interval")
        return np.interp(self.angles, angles, values)

    def interval_mask(self, low, high):
        return (self.angles >= low - 1e-9) & (self.angles <= high + 1e-9)


class ProfileCurves:
    def __init__(self, selection, inputs, cancelled, journal):
        self.selection = CalculatorSelection.model_validate(selection)
        self.profile = CalculatorRegistry().get(self.selection.calculator_id, self.selection.profile_revision)
        self.request = OpticalModelInput(**{key: inputs[key] for key in ("projectile", "target", "energy_mev", "energy_frame")})
        self.system = parse_system(self.request.projectile, self.request.target)
        self.lab_energy = _energy_frames(self.request.energy_mev, self.request.energy_frame, self.system)["energy_lab_mev"]
        self.cancelled, self.journal = cancelled, journal
        self.cache = {}
        self.origins = {}
        request = _external_calculator_request(self.request, self.selection, self.profile, self.system)
        self.context, self.agent = validate_profile_context(self.profile, request)
        self.base, self.base_sources = option_sources(
            self.profile.input["options"], self.agent, self.profile.examples or {}, self.context, self.selection.options)
        if self.selection.angles_cm_deg is None and self.profile.input["capabilities"]["angle_grid"] == "requested":
            self.selection = self.selection.model_copy(update={"angles_cm_deg": default_angle_grid(self.profile)})

    def prepare(self, options, grid=None):
        selection = self.selection.model_copy(update={"options": options,
                                                      "angles_cm_deg": grid or self.selection.angles_cm_deg})
        request = _external_calculator_request(self.request, selection, self.profile, self.system)
        return selection, prepare_input(self.profile, request)

    def calculate(self, options, stage, candidate, *, force=False, grid=None):
        if self.cancelled and self.cancelled():
            raise InterruptedError("External optical workflow cancelled")
        sources = self.origins.get(candidate, {})
        record = {"stage": stage, "candidate_id": candidate, "calculator_id": self.selection.calculator_id,
                  "profile_revision": self.selection.profile_revision, "options": options}
        try:
            selection, prepared = self.prepare(options, grid)
            actual, native = prepared
            native_digest = hashlib.sha256(native.encode()).hexdigest()
            identity = {k: v for k, v in actual.items() if k != "options"}
            key = (json.dumps(identity, sort_keys=True), native_digest)
            record.update(options=actual["options"], native_sha256=native_digest, conditions=identity,
                          native_input=native,
                          sources={name: "probe" if stage in {"fit", "sensitivity", "final"} and
                                   options.get(name) != sources.get(name, (None, None))[0] else
                                   sources.get(name, (None, "profile/default"))[1] for name in actual["options"]})
            reused = not force and key in self.cache
            result = self.cache[key] if reused else _calculate_external_elastic(
                self.request, selection, self.cancelled, self.profile, prepared=prepared)
        except (ValueError, InterruptedError) as exc:
            if isinstance(exc, CalculatorRunError):
                record.update(run_id=exc.run_id, artifacts=exc.artifacts)
            self.journal.append(record | {"status": "cancelled" if isinstance(exc, InterruptedError) else "failed",
                                          "reason": str(exc)})
            raise
        if self.cancelled and self.cancelled():
            raise InterruptedError("External optical workflow cancelled")
        self.cache[key] = result
        curve = result["external_result"]
        self.journal.append(record | {"status": "cached" if reused else "completed", "run_id": curve["run_id"],
                                      "options": curve["input"]["options"], "observable": curve["value"],
                                      "artifacts": curve["artifacts"],
                                      "curve": result["series"] if not reused else None})
        return result

    def candidates(self, inputs, catalog, evaluate, exclusions):
        starts = []
        declared = self.agent.get("starts", [])
        for item in declared:
            if not applies(item.get("when"), self.context):
                exclusions.append({"id": item["id"], "reason": "The declared start does not apply to this reaction"})
                continue
            starts.append({"id": item["id"], "name": item["label"], "source": "profile",
                           "options": self.base | item["options"],
                           "sources": self.base_sources | dict.fromkeys(item["options"], f"profile start:{item['id']}")})
        if not starts:
            if declared and self.agent.get("mode") in {"named", "fixed"} and not self.agent.get("discrete"):
                return []
            starts = [{"id": "profile", "name": self.profile.input["label"], "source": "profile",
                       "options": self.base, "sources": self.base_sources}]
        mapped = []
        mapping = self.agent.get("physical") or {}
        if mapping and inputs["source_mode"] != "manual":
            for item in catalog():
                cid = item["id"]
                try:
                    payload = evaluate(cid)
                    if payload.get("potential_mode", "woods_saxon") != "woods_saxon":
                        raise ValueError("The catalog potential is not Woods–Saxon")
                    values, origins = starts[0]["options"].copy(), starts[0]["sources"].copy()
                    for option, physical in mapping.items():
                        if self.base_sources.get(option, "").startswith("request:"):
                            raise ValueError(f"{option} is computed from the current reaction")
                        key, _ = PHYSICAL_OPTION_FIELDS[physical]
                        form = "imaginary_form" if "_absorption_" in physical else "real_form"
                        if payload.get(form, "superposition") not in {"volume", "superposition"}:
                            raise ValueError(f"{key} does not describe a volume Woods–Saxon component")
                        if key not in payload or payload[key] is None or payload[key] < 0:
                            raise ValueError(f"Missing compatible positive-convention value for {key}")
                        values[option] = payload[key]
                        origins[option] = f"catalog:{cid}/{key}"
                    mapped.append({"id": "catalog:" + cid, "name": item.get("name", cid),
                                   "source": item.get("source", "catalog"), "options": values, "sources": origins})
                except (ValueError, RIPL4Error) as exc:
                    exclusions.append({"id": cid, "reason": str(exc)})
        elif inputs["source_mode"] != "manual":
            exclusions.append({"source": "NRV catalog", "reason": "The profile does not declare physical parameter mappings"})

        # Interleave author and catalog starts so a small budget sees both sources.
        candidates = [row for pair in itertools.zip_longest(starts, mapped) for row in pair if row]
        discrete = self.agent.get("discrete", {})
        if discrete:
            variants = []
            for row in candidates:
                for index, values in enumerate(itertools.islice(itertools.product(*discrete.values()), 12), 1):
                    options = dict(zip(discrete, values))
                    variants.append(row | {"id": f"{row['id']}:variant:{index}",
                        "name": row["name"] + " (" + ", ".join(map(str, values)) + ")",
                        "options": row["options"] | options,
                        "sources": row["sources"] | dict.fromkeys(options, "declared discrete variant")})
            candidates = variants
        ready, signatures = [], set()

        def accept(row):
            try:
                _, (actual, native) = self.prepare(row["options"])
            except ValueError as exc:
                exclusions.append({"id": row["id"], "reason": str(exc)})
                return
            signature = hashlib.sha256(native.encode()).digest()
            if signature in signatures:
                exclusions.append({"id": row["id"], "reason": "Identical native input after conversion"})
                return
            signatures.add(signature)
            row["options"] = actual["options"]
            row["sources"] = {name: "fixed by profile" if name in self.agent.get("fixed", {}) else
                              self.base_sources[name] if self.base_sources.get(name, "").startswith("request:") else
                              row["sources"].get(name, "profile default") for name in row["options"]}
            ready.append(row)

        for row in candidates:
            accept(row)
        if len(ready) == 1:
            start = ready[0]
            for name, rule in self.agent.get("vary", {}).items():
                value = start["options"][name]
                displacement = max(rule["step"], (rule["max"] - rule["min"]) * 0.15)
                for direction, bound in ((-1, rule["min"]), (1, rule["max"])):
                    sliced = max(bound, value - displacement) if direction < 0 else min(bound, value + displacement)
                    for probe in dict.fromkeys((sliced, bound)):
                        if probe == value:
                            continue
                        count = len(ready)
                        accept(start | {"id": f"seed:{name}:{direction}:{probe:g}",
                            "name": f"{name} = {probe:g}", "source": "bounded search",
                            "options": start["options"] | {name: probe},
                            "sources": start["sources"] | {name: "bounded search seed"}})
                        if len(ready) > count:
                            break
        if mapping and inputs["source_mode"] != "manual" and not any(row["id"].startswith("catalog:") for row in ready):
            exclusions.append({"source": "NRV catalog", "reason": "No compatible mapped catalog candidates"})
        return ready


def prepare_candidates(backend, inputs):
    from app.services.adaptive_optical_workflow import _candidate_payload
    from app.services.global_omp import list_global_omp_candidates
    from app.services.omp_screening import shortlist

    projectile, target = inputs["projectile"], inputs["target"]
    limit = int(inputs.get("candidate_limit") or 4)

    def catalog():
        response = list_global_omp_candidates(projectile, target, backend.lab_energy, limit=100)
        return shortlist(response["items"], target, backend.lab_energy, inputs["source_mode"], limit)[0]

    exclusions = []
    starts = backend.candidates(inputs, catalog,
        lambda cid: _candidate_payload(cid, projectile, target, backend.lab_energy)[0], exclusions)
    if identifier := inputs.get("candidate_id"):
        starts = [row for row in starts if row["id"] == identifier]
        if not starts:
            exclusions.append({"id": identifier, "reason": "The requested candidate is unavailable for this reaction"})
    return starts[:limit], exclusions


def candidate_error(exclusions):
    reasons = list(dict.fromkeys(item["reason"] for item in exclusions if item.get("id")))
    return " ".join(reasons) or "No applicable potential candidates"


def profile_task_readiness(inputs):
    from app.services.adaptive_optical_workflow import _rank_datasets

    selection = pin_external_selection(inputs["external_calculator"])
    inputs = inputs | {"external_calculator": selection, "source_mode": inputs.get("source_mode", "auto")}
    backend = ProfileCurves(selection, inputs, None, [])
    starts, exclusions = prepare_candidates(backend, inputs)
    try:
        backend.prepare(backend.selection.options)
        single_reason = None
    except ValueError as exc:
        single_reason = str(exc)
    experiment_reason = None
    if starts:
        dataset_id = inputs.get("dataset_id")
        if dataset_id:
            series = [read_external_experiment(dataset_id)]
        else:
            dataset, ranked = _rank_datasets(inputs["projectile"], inputs["target"], backend.lab_energy, None)
            series = [item["dataset"] for item in ranked] or [dataset]
        for experiment in series:
            try:
                comparison = Comparison.from_dataset(experiment, backend.profile, backend.system, backend.lab_energy)
                if comparison.angles.size < 4:
                    raise ValueError("At least four compatible experimental points are required for fitting")
            except ValueError as exc:
                experiment_reason = str(exc)
            else:
                experiment_reason = None
                break
    fit_reason = experiment_reason
    if not starts:
        fit_reason = candidate_error(exclusions)
    elif not set(backend.agent.get("vary", {})) - {
            name for name, origin in backend.base_sources.items() if origin.startswith("request:")}:
        fit_reason = "The profile declares no numerical fitting parameters."
    return {"single": not single_reason, "single_reason": single_reason, "compare": bool(starts),
            "compare_reason": candidate_error(exclusions) if not starts else None, "fit": not fit_reason,
            "fit_reason": fit_reason, "experiment_reason": experiment_reason,
            "candidate_count": len(starts), "revision": selection["profile_revision"]}


def read_external_experiment(identifier):
    from app.services.kb_store import read_dataset_frames

    return next((frame for frame in read_dataset_frames(5000) if str(frame.get("id")) == str(identifier)), None)


def _bounds(rules, options, drift):
    names, low, high = [], [], []
    for key, rule in rules.items():
        value = options[key]
        lower, upper = rule["min"], rule["max"]
        if drift is not None:
            delta = drift * abs(value)
            lower, upper = max(lower, value - delta), min(upper, value + delta)
        if lower <= value <= upper and lower < upper:
            names.append(key)
            low.append(lower)
            high.append(upper)
    return names, np.array(low), np.array(high)


def fit_profile(backend, comparison, winner, baseline_quality, inputs, emit, budget):
    options = winner["parameters"]["external_calculator"]["options"]
    cid = winner["candidate_id"]
    rules = backend.agent.get("vary", {})
    drift = inputs["max_parameter_change"] if inputs.get("limit_parameter_drift") else None
    names, low, high = _bounds(rules, options, drift)
    tested = {}
    if not names or len(comparison.angles) < max(4, len(names) + 2):
        return None, tested, "Insufficient experimental points or movable parameters within the declared bounds"
    baseline = comparison.predict(winner["calculation"])
    baseline_run = winner["calculation"]["external_result"]["run_id"]
    baseline_input = next((entry["native_sha256"] for entry in backend.journal
                           if entry.get("run_id") == baseline_run), None)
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
        same_input = backend.journal[-1]["native_sha256"] == baseline_input
        if same_input:
            backend.journal[-1].update(status="skipped", reason=f"{key}: identical native input after rounding")
        changed = not same_input and not np.allclose(baseline, varied, rtol=1e-8, atol=1e-12)
        tested[key] = {"status": "identical_input" if same_input else "sensitive" if changed else "insensitive",
                       "step": float(delta)}
        if changed:
            active.append(i)
    if not active:
        return None, tested, "The curve did not respond to any valid parameter perturbation"
    names = [names[i] for i in active]
    low, high = low[active], high[active]
    tolerance = float(inputs.get("fit_stop_relative") or 1e-5)
    attempts = 0
    best = None

    def residual(x):
        nonlocal attempts, best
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
        score = float(np.dot(weighted, weighted))
        backend.journal[-1]["chi2"] = score
        if best is None or score < best[0]:
            best = (score, calculation, x.copy())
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

    x0 = np.array([options[name] for name in names])
    spans = np.array([rules[name].get("initial_span", np.inf) for name in names])
    hard_low, hard_high = low, high
    low, high = np.maximum(low, x0 - spans), np.minimum(high, x0 + spans)
    limited = np.any(low > hard_low) or np.any(high < hard_high)
    initial_budget = max(2, budget // 2) if limited and budget >= 5 else budget
    windows = []

    def optimize(seed, evaluations):
        windows.append({"min": dict(zip(names, low.tolist())), "max": dict(zip(names, high.tolist()))})
        return solve_curve_fit(residual, x0=seed, bounds=(low, high), jac=jac,
                               max_nfev=evaluations, ftol=tolerance, xtol=tolerance, gtol=tolerance)

    fit = optimize(x0, initial_budget)
    evaluations = fit.nfev
    tolerance_step = np.array([max(rules[name]["step"] * 0.1, 1e-8) for name in names])
    at_soft_limit = np.any(((fit.x - low) <= tolerance_step) & (low > hard_low)
                           | ((high - fit.x) <= tolerance_step) & (high < hard_high))
    if at_soft_limit and budget > evaluations:
        low, high = hard_low, hard_high
        fit = optimize(fit.x, budget - evaluations)
        evaluations += fit.nfev
    if best is None:
        return None, tested, "No valid numerical probe returned a comparable curve"
    _, optimum, best_x = best
    fitted = optimum["external_result"]["input"]["options"]
    changes = {key: (fitted[key] - options[key]) / abs(options[key]) if options[key] else 0.0 for key in names}
    quality = _curve_quality(comparison.predict(optimum), comparison.arrays(), len(names), changes, drift)
    at_hard_limit = [name for i, name in enumerate(names) if
                     min(abs(best_x[i]-hard_low[i]), abs(hard_high[i]-best_x[i])) <= tolerance_step[i]]
    decision = compare_fit_quality(baseline_quality, quality, max_allowed_parameter_change=drift)
    trial = {"candidate_id": cid, "stage": {"id": "profile_fit", "name": "Profile parameter fit"},
             "free_parameters": names, "before_quality": baseline_quality, "after_quality": quality,
             "comparison": decision, "fitted_options": fitted, "evaluations": int(evaluations),
             "calculation": optimum, "search_windows": windows, "parameters_fixed_at_bounds": at_hard_limit,
             "parameter_relative_changes": changes, "jacobian_rank": int(np.linalg.matrix_rank(fit.jac))}
    if trial["jacobian_rank"] < len(names):
        decision.update(accepted=False, reason="The fitted parameters are not independently identifiable")
    return trial, tested, decision["reason"]


def _check_grid(backend, final, candidate_id):
    grid = backend.selection.angles_cm_deg
    checks = backend.profile.output["checks"]
    if grid is None or checks.get("exact_rows"):
        return {"status": "skipped", "reason": "The profile fixes the output grid"}
    if (grid.stop - grid.start) / grid.step > 1000:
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
                       pause, trace_event, rank):
    inputs, artifacts, journal_trace = state["inputs"], state["artifacts"], state["execution_trace"]
    locale = state["locale"]
    journal = state.setdefault("external_probes", [])
    dataset = (artifacts.get("experiment") or {}).get("dataset")
    stage = "global_omp"
    try:
        backend = ProfileCurves(inputs["external_calculator"], inputs, cancelled, journal)
        if start_index <= 1:
            starts, exclusions = prepare_candidates(backend, inputs)
            artifacts["global_omp"] = {"candidates": starts, "exclusions": exclusions}
            if not starts:
                raise CalculatorError(candidate_error(exclusions))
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
        backend.origins = {row["id"]: {name: (value, row.get("sources", {}).get(name, "profile start"))
                           for name, value in row["options"].items()} for row in starts}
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
                        angles, values = comparison.theory(row["calculation"])
                    except ValueError as exc:
                        row["comparison_error"] = str(exc)
                        continue
                    lo, hi = angles[0], angles[-1]
                    usable.append((int(comparison.interval_mask(lo, hi).sum()), lo, hi))
                    row["_interval"] = (lo, hi)
                    row["comparison_curve"] = {"angles": angles.tolist(), "calculated": values.tolist()}
                if usable:
                    count, lo, hi = max(usable, key=lambda span: span[0])
                    minimum = max(2, math.ceil(count / 2))
                    eligible = []
                    for row in sorted((row for row in valid if "_interval" in row),
                                      key=lambda row: -comparison.interval_mask(*row["_interval"]).sum()):
                        left, right = row.pop("_interval")
                        start, stop = max(lo, left), min(hi, right)
                        if comparison.interval_mask(start, stop).sum() < minimum:
                            row["comparison_error"] = "Insufficient angular coverage of the common comparison interval"
                            continue
                        lo, hi = start, stop
                        eligible.append(row)
                    comparison.restrict(lo, hi)
                    if eligible:
                        for row in eligible:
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
                "comparison_audit": comparison.audit() if comparison else None, "interval": [float(comparison.angles[0]), float(comparison.angles[-1])] if comparison and comparison.angles.size else None}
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
                skipped = artifacts["global_omp"]["exclusions"]
                reason = screened[0].get("error") if screened else next(
                    (item["reason"] for item in skipped if item.get("id")), "No applicable potential candidates")
                raise CalculatorError(reason)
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
            trials = []
            calc = winner["calculation"]
            initial_quality = winner["quality"]
            if not inputs.get("auto_fit"):
                reason = baseline["comparison_reason"] or _message(locale, "Potential comparison complete.",
                                                                 "Сравнение потенциалов завершено.")
            elif not comparison:
                reason = baseline["comparison_reason"] or "No comparable experimental curve"
            elif not backend.agent.get("vary"):
                reason = _message(locale, "The profile declares no numerical fitting parameters.",
                                  "Профиль не объявляет числовых параметров подгонки.")
            else:
                reason = "No fit improved the best starting curve"
                budget = int(inputs.get("fit_max_steps") or 50)
                proposed = [row for row in rank(baseline["screening"]) if row.get("quality", {}).get("available")]
                count = min(len(proposed), max(1, min(2, budget // 8)))
                for index, row in enumerate(proposed[:count]):
                    share = budget if count == 1 else max(4, int(budget * (0.6 if index == 0 else 0.4)))
                    try:
                        attempt, checked, message = fit_profile(backend, comparison, row, initial_quality, inputs, emit, share)
                    except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
                        attempt, checked, message = None, {}, str(exc)
                    sensitivity[row["candidate_id"]] = checked
                    if attempt:
                        attempt["omp_selection"] = row["omp_selection"]
                        attempt["fitted_parameters"] = {"external_calculator": attempt["calculation"]["input"]["external_calculator"]}
                        trials.append(attempt)
                    else:
                        trials.append({"candidate_id": row["candidate_id"], "stage": {"id": "profile_fit"}, "error": message})
                        if len(trials) == 1:
                            reason = message
                for attempt in trials:
                    if not attempt.get("comparison", {}).get("accepted") and attempt.get("comparison"):
                        reason = attempt["comparison"]["reason"]
            selected_id = winner["candidate_id"]
            quality = initial_quality
            final = None
            ranked_fits = sorted((attempt for attempt in trials if attempt.get("comparison", {}).get("accepted")),
                                 key=lambda attempt: attempt["after_quality"]["robust_score"])
            drift_limit = inputs["max_parameter_change"] if inputs.get("limit_parameter_drift") else None
            for attempt in ranked_fits:
                emit(94, stage, "Recalculating the selected model on the external solver")
                try:
                    candidate = backend.calculate(attempt["fitted_options"], "final", attempt["candidate_id"], force=True)
                    evaluated = _curve_quality(comparison.predict(candidate), comparison.arrays(), len(attempt["free_parameters"]),
                                               attempt["parameter_relative_changes"], drift_limit)
                    decision = compare_fit_quality(initial_quality, evaluated, max_allowed_parameter_change=drift_limit)
                except ValueError as exc:
                    decision = {"accepted": False, "reason": f"Final recalculation failed: {exc}"}
                attempt["comparison"] = decision
                reason = decision["reason"]
                if decision["accepted"]:
                    trial = attempt
                    final, quality, selected_id = candidate, evaluated, attempt["candidate_id"]
                    break
            if final is None:
                emit(94, stage, "Recalculating the selected model on the external solver")
                for row in rank(baseline["screening"]):
                    if comparison and not row.get("quality"):
                        continue
                    try:
                        final = backend.calculate(row["parameters"]["external_calculator"]["options"], "final",
                                                  row["candidate_id"], force=True)
                        if comparison:
                            quality = _curve_quality(comparison.predict(final), comparison.arrays())
                    except ValueError:
                        final = None
                        continue
                    selected_id = row["candidate_id"]
                    break
                if final is None:
                    raise CalculatorError("None of the admissible starting models could be recalculated")
            fitted = trial is not None
            grid_check = _check_grid(backend, final, selected_id)
            if comparison:
                before_x, before_y = comparison.theory(calc)
                after_x, after_y = comparison.theory(final)
                final["series"] = final["series"] | {"angles": after_x.tolist(), "calculated": after_y.tolist(),
                    "before_angles": before_x.tolist(), "calculated_before": before_y.tolist(),
                    "angle_label": f"θ ({comparison.frame.upper()}), deg", "angle_unit": "deg",
                    "experimental_angles": comparison.angles.tolist(), "experimental": comparison.values.tolist(),
                    "experimental_uncertainty": comparison.errors.tolist()}
            if fitted:
                reason = _message(locale, reason, "Подгонка улучшила согласие с экспериментом.")
                if trial["parameters_fixed_at_bounds"]:
                    labels = ", ".join(trial["parameters_fixed_at_bounds"])
                    reason += _message(locale, f" Parameters at hard bounds: {labels}.", f" На границе допустимости: {labels}.")
            final.update(quality_before=winner["quality"], quality_after=quality,
                fit_engine="nrv_ai", external_analysis={"reason": reason, "sensitivity": sensitivity,
                "fit_applied": bool(fitted), "available_comparison": bool(comparison), "angular_grid": grid_check,
                "selected_candidate_id": selected_id, "comparison": comparison.audit() if comparison else None,
                "bound_parameters": trial["parameters_fixed_at_bounds"] if fitted else [],
                "limitations": ["The profile does not return S-matrix or radial integration diagnostics"]})
            next(entry for entry in reversed(journal) if entry["stage"] == "final")["chi2"] = quality.get("chi2")
            if trial:
                trial["calculation"] = final
                trial["after_quality"] = quality
                accepted = trial
            artifacts["fit"] = {"accepted": accepted, "trials": trials, "final_calculation": final}
            state.update(fit_trials=trials, accepted_fit=accepted)
            journal_trace.append(trace_event("fit", "Fitting", "done" if fitted else "rejected" if trials else "skipped",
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
