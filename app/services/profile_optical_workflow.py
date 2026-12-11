from __future__ import annotations

import logging
import hashlib
import itertools
import json
import math
from dataclasses import dataclass

import numpy as np
from app.config import EXFOR_ENERGY_ABS_TOL_MEV, EXFOR_ENERGY_REL_TOL

from app.services.calculator_adapter import (
    AngleGrid,
    CalculatorError,
    CalculatorRegistry,
    CalculatorRunError,
    CalculatorSelection,
    check_workspace_options,
    default_angle_grid,
    native_input_digest,
    numeric_rules,
    prepare_input,
    resolve_single_options,
    validate_profile_context,
)
from app.services.calculator_profile_sources import applies, catalog_option, option_sources
from app.services.coordinate_systems import canonicalize_angular_points, normalize_reference_frame
from app.services.dataset_frame import (
    angular_cross_section_scale,
    dataset_compatibility,
    normalize_dataset_observable,
    particle_text,
)
from app.services import fit_core
from app.services.standard_fit import solve_standard_fit
from app.services.fit_quality import compare_fit_quality, evaluate_fit_quality, solve_curve_fit
from app.services.optical_model import (
    HBARC,
    OpticalModelInput,
    _calculate_external_elastic,
    _coulomb_eta,
    _external_calculator_request,
    _energy_frames,
    _resolved_point_uncertainty,
    _rutherford,
    parse_system,
)
from app.services.workflow_store import save_workflow
from app.services.ripl4 import RIPL4Error


def pin_external_selection(value) -> dict:
    selection = CalculatorSelection.model_validate(value)
    profile = CalculatorRegistry().get(selection.calculator_id, selection.profile_revision)
    check_workspace_options(profile.input, selection.options)
    revision = selection.profile_revision or profile.fingerprint()
    return selection.model_copy(update={"profile_revision": revision}).model_dump(exclude_none=True)


def bind_experiment(dataset) -> dict:
    if not dataset:
        return {"id": None, "revision": None}
    content = {key: value for key, value in dataset.items() if key != "catalog_status"}
    encoded = json.dumps(content, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return {
        "id": dataset["id"],
        "revision": hashlib.sha256(encoded).hexdigest(),
        "points": len(dataset.get("points", [])),
    }


def _message(locale, english, russian):
    return russian if locale == "ru" else english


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
    normalization: dict | None = None

    @classmethod
    def from_dataset(
        cls, dataset, profile, system, lab_energy, *, for_display=False, allow_rutherford=False, exact=False
    ):
        if not dataset:
            raise ValueError("No compatible experimental dataset")
        exact = exact or dataset.get("source") == "working_series"
        identity = dataset_compatibility(dataset, projectile=system["projectile"], target=system["target"])
        if not (
            identity["exact_projectile"] and identity["exact_target"] and identity["reaction_compatible"]
        ):
            measured = " + ".join(particle_text(dataset.get(key)) for key in ("projectile", "target"))
            requested = " + ".join(particle_text(system[key]) for key in ("projectile", "target"))
            raise ValueError(
                f"The experimental reaction does not match the solver request ({measured} / {requested})"
            )
        if not exact:
            dataset = normalize_dataset_observable(dataset)
        output = profile.output
        observable = dataset["observable"]
        if observable in {"dsigma_domega", "absolute_mb_sr"}:
            observable = "differential_cross_section"
        ratio = "differential_cross_section_ratio_to_rutherford"
        expected = (
            "differential_cross_section_ratio_to_rutherford"
            if output["value"]["quantity"] == "rutherford_ratio"
            else "differential_cross_section"
        )
        convert_observable = (
            (exact or for_display or allow_rutherford)
            and system.get("charged")
            and observable != expected
            and {observable, expected} == {"differential_cross_section", ratio}
        )
        if observable != expected and not convert_observable:
            raise ValueError(f"Incompatible observable: experiment {observable}, solver {expected}")
        absolute = observable != ratio
        yunit = str(dataset.get("y_unit") or "").lower().replace(" ", "").replace("μ", "u").replace("µ", "u")
        scales = (
            {
                "b/sr": 1000,
                "mb/sr": 1,
                "ub/sr": 0.001,
                "nb/sr": 1e-6,
                "pb/sr": 1e-9,
                "fm2/sr": 10,
                "fm^2/sr": 10,
            }
            if absolute
            else dict.fromkeys(("1", "ratio", "dimensionless", "no-dim"), 1)
        )
        if yunit not in scales:
            raise ValueError(f"Incompatible experimental unit: {yunit or 'unknown'}")
        scale = scales[yunit] if convert_observable else scales[yunit] / scales[output["value"]["unit"]]
        source_energy, energy_frame = dataset.get("energy_mev"), dataset.get("energy_frame")
        if source_energy is None or energy_frame not in {"lab", "cm", "per_nucleon"}:
            raise ValueError("Experimental energy or its reference frame is unknown")
        measured_energy = _energy_frames(float(source_energy), energy_frame, system)["energy_lab_mev"]
        if not exact and not math.isclose(
            lab_energy, measured_energy, rel_tol=EXFOR_ENERGY_REL_TOL, abs_tol=EXFOR_ENERGY_ABS_TOL_MEV
        ):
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
        common = (
            native
            if not convert_observable
            and angle_frame == native
            and (not absolute or native_value == value_frame == native)
            else "cm"
        )
        coordinate_audit = (dataset.get("metadata") or {}).get("coordinate_conversion") or {}
        if coordinate_audit.get("ambiguous_points"):
            raise ValueError("The experimental LAB angles have ambiguous CM branches")
        points, excluded = [], []
        for i, point in enumerate(dataset.get("points", [])):
            ident = point.get("id") or f"{dataset.get('id', 'point')}:{i + 1}"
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
            if point.get("uncertainty_kind") == "absolute" and type(point.get("uncertainty")) in (float, int):
                err = float(point["uncertainty"])
                origin = point.get("uncertainty_source_mode") or "absolute"
            else:
                err, _, origin, _ = _resolved_point_uncertainty(point, value)
            if for_display and (not math.isfinite(err) or err <= 1e-12):
                err = math.nan
            elif (
                not exact
                and str(dataset.get("source", "")).startswith("exfor")
                and (not math.isfinite(err) or err <= 1e-12)
            ):
                excluded.append({"id": ident, "reason": "No positive published point uncertainty"})
                continue
            if not for_display and not math.isfinite(err):
                err = max(abs(value) * 0.08, 1e-8)
                origin = "NRV 8% fallback with 1e-8 floor in experimental units"
            err = max(err, 1e-12)
            row = dict(
                id=ident,
                angle_deg=angle,
                value=value * scale,
                uncertainty=err * scale,
                uncertainty_source=origin,
            )
            if series_id := point.get("series_id"):
                row["series_id"] = series_id
            points.append(row)
        if common == "cm" and (angle_frame == "lab" or value_frame == "lab"):
            points = cls.to_cm(
                points, system["projectile"], system["target"], angle_frame, value_frame, observable
            )
        if convert_observable:
            energy_cm = _energy_frames(measured_energy, "lab", system)["energy_cm_mev"]
            k = math.sqrt(2 * system["mu_mev"] * energy_cm) / HBARC
            defined = [row for row in points if row["angle_deg"] > 0]
            if exact and len(defined) != len(points):
                raise ValueError("The Rutherford reference is singular at 0°.")
            denominator = _rutherford(
                np.array([row["angle_deg"] for row in defined]), _coulomb_eta(system, k), k
            )
            factors = (
                1 / denominator
                if absolute
                else denominator / angular_cross_section_scale(output["value"]["unit"])
            )
            points = [
                row | {"value": row["value"] * factor, "uncertainty": row["uncertainty"] * factor}
                for row, factor in zip(defined, factors)
            ]
        if not points:
            raise ValueError("No usable experimental angular points")
        angles, values, errors = map(
            np.array, zip(*[(p["angle_deg"], p["value"], p["uncertainty"]) for p in points])
        )
        order = np.argsort(angles)
        normalization = (dataset.get("metadata") or {}).get("published_normalization")
        if not (
            str(dataset.get("source", "")).startswith("exfor")
            and isinstance(normalization, dict)
            and normalization.get("model") == "shared_multiplicative"
            and normalization.get("source")
            and type(normalization.get("relative_std")) in (float, int)
            and 0 < normalization["relative_std"] <= 1
        ):
            normalization = None
        return cls(
            common,
            native,
            native_value,
            expected,
            system["projectile"],
            system["target"],
            angles[order],
            values[order],
            errors[order],
            [points[i] for i in order],
            excluded,
            normalization,
        )

    @staticmethod
    def to_cm(points, projectile, target, angle_frame, value_frame, observable):
        converted, audit = canonicalize_angular_points(
            points,
            projectile=projectile,
            target=target,
            angle_frame=angle_frame,
            value_frame=value_frame,
            observable=observable,
        )
        if audit["ambiguous_points"] or audit["failures"] or len(converted) != len(points):
            raise ValueError("LAB to CM conversion is ambiguous or incomplete")
        if any(not math.isfinite(row["value"]) for row in converted):
            raise ValueError("Angular conversion produced non-finite cross sections")
        return converted

    def theory(self, calculation):
        result = calculation["external_result"]
        points = [
            {
                "angle_deg": math.degrees(p["angle"]) if result["angle"]["unit"] == "rad" else p["angle"],
                "value": p["value"],
            }
            for p in result["points"]
        ]
        if self.frame == "cm" and (self.native_frame == "lab" or self.native_value_frame == "lab"):
            points = self.to_cm(
                points,
                self.projectile,
                self.target,
                self.native_frame,
                self.native_value_frame,
                self.observable,
            )
        angles, values = (np.array(seq) for seq in zip(*[(p["angle_deg"], p["value"]) for p in points]))
        if len(angles) < 2 or np.any(np.diff(angles) <= 0):
            raise ValueError("The calculated curve has no unique increasing angular interval")
        return angles, values

    def restrict(self, low, high):
        mask = self.interval_mask(low, high)
        self.angles, self.values, self.errors = (a[mask] for a in (self.angles, self.values, self.errors))
        self.excluded.extend(
            {"id": row["id"], "reason": "Outside the common angular interval"}
            for row, keep in zip(self.retained, mask)
            if not keep
        )
        self.retained = [row for row, keep in zip(self.retained, mask) if keep]

    def audit(self):
        return {
            "rule": "Common interval of eligible curves; minimum two points and at least half the best angular coverage; no extrapolation",
            "frame": self.frame,
            "point_ids": [row["id"] for row in self.retained],
            "points": self.retained,
            "uncertainty": {row["id"]: row["uncertainty_source"] for row in self.retained},
            "excluded": self.excluded,
            "normalization": self.normalization,
        }

    def profile_normalization(self, prediction):
        if self.normalization is None:
            return 1.0, 0.0
        sigma = self.normalization["relative_std"]
        model = prediction / self.errors
        data = self.values / self.errors
        # У всей серии один коэффициент нормировки с центром в единице
        scale = max(
            0.0, float((1 + np.dot(sigma * model, sigma * data)) / (1 + np.dot(sigma * model, sigma * model)))
        )
        return scale, (scale - 1) / sigma

    def quality(self, calculation, fitted=0, changes=None, drift=None):
        prediction = self.predict(calculation)
        scale, pull = self.profile_normalization(prediction)
        series_ids = [point["series_id"] for point in self.retained if point.get("series_id")]
        quality = evaluate_fit_quality(
            self.angles,
            self.values,
            prediction * scale,
            self.errors,
            fitted_parameter_count=fitted,
            parameter_changes=changes,
            max_allowed_parameter_change=drift,
            normalization_penalty=pull**2,
            series_ids=series_ids or None,
        )
        if self.normalization:
            quality["normalization"] = self.normalization | {
                "scale": scale,
                "pull": pull,
                "chi2_penalty": pull**2,
            }
        return quality

    def predict(self, calculation):
        angles, values = self.theory(calculation)
        if self.angles.size and (self.angles[0] < angles[0] - 1e-9 or self.angles[-1] > angles[-1] + 1e-9):
            raise ValueError("The curve does not cover the fixed comparison interval")
        return np.interp(self.angles, angles, values)

    def interval_mask(self, low, high):
        return (self.angles >= low - 1e-9) & (self.angles <= high + 1e-9)


def attach_external_experiment(
    calculation, dataset, profile, system, lab_energy, *, baseline=None, quality=None, exact=False
):
    if not dataset:
        return
    if identifier := dataset.get("id"):
        calculation["input"]["dataset_frame_id"] = identifier
    try:
        plot = Comparison.from_dataset(dataset, profile, system, lab_energy, for_display=True, exact=exact)
        angles, values = plot.theory(calculation)
        before = plot.theory(baseline) if baseline else None
    except (ValueError, KeyError, TypeError) as exc:
        calculation["experimental_warning"] = str(exc)
        calculation["experimental_reference"] = {
            key: dataset.get(key)
            for key in (
                "id",
                "title",
                "projectile",
                "target",
                "energy_mev",
                "energy_frame",
                "points",
                "angle_frame",
                "value_frame",
                "x_unit",
                "y_unit",
                "observable",
            )
        }
        return
    scale = ((quality or {}).get("normalization") or {}).get("scale", 1)
    calculation["series"].update(
        angles=angles.tolist(),
        calculated=(values * scale).tolist(),
        angle_unit="deg",
        angle_label=f"θ ({plot.frame.upper()}), deg",
        experimental_angles=plot.angles.tolist(),
        experimental=plot.values.tolist(),
        experimental_uncertainty=[float(error) if math.isfinite(error) else None for error in plot.errors],
    )
    if dataset.get("source") == "working_series":
        calculation["experimental_series"] = dataset["metadata"]["series"]
        calculation["experimental_measurements"] = [
            {
                "id": row["id"],
                "series_id": row["series_id"],
                "angle_deg": row["angle_deg"],
                "value": row["value"],
                "uncertainty": row["uncertainty"] if math.isfinite(row["uncertainty"]) else None,
            }
            for row in plot.retained
        ]
    if before:
        before_scale = ((baseline.get("quality_before") or {}).get("normalization") or {}).get("scale", 1)
        calculation["series"].update(
            before_angles=before[0].tolist(), calculated_before=(before[1] * before_scale).tolist()
        )


class ProfileCurves:
    def __init__(self, selection, inputs, cancelled, journal):
        self.selection = CalculatorSelection.model_validate(selection)
        self.profile = CalculatorRegistry().get(self.selection.calculator_id, self.selection.profile_revision)
        self.request = OpticalModelInput(
            **{key: inputs[key] for key in ("projectile", "target", "energy_mev", "energy_frame")}
        )
        self.system = parse_system(self.request.projectile, self.request.target)
        self.lab_energy = _energy_frames(self.request.energy_mev, self.request.energy_frame, self.system)[
            "energy_lab_mev"
        ]
        self.cancelled, self.journal = cancelled, journal
        self.cache = {}
        self.origins = {}
        request = _external_calculator_request(self.request, self.selection, self.profile, self.system)
        self.context, self.agent = validate_profile_context(self.profile, request)
        self.base, self.base_sources = option_sources(
            self.profile.input["options"],
            self.agent,
            self.profile.examples or {},
            self.context,
            self.selection.options,
        )
        if (
            self.selection.angles_cm_deg is None
            and self.profile.input["capabilities"]["angle_grid"] == "requested"
        ):
            self.selection = self.selection.model_copy(
                update={"angles_cm_deg": default_angle_grid(self.profile)}
            )

    def fit_rules(self, options):
        if self.agent:
            return numeric_rules(self.agent, "fit")
        used = {binding["source"] for binding in self.profile.input["input"]["bindings"].values()}
        rules = {}
        for key, spec in self.profile.input["options"].items():
            if (
                key not in options
                or f"options.{key}" not in used
                or spec["type"] != "number"
                or "choices" in spec
            ):
                continue
            value = options[key]
            span = (abs(value) or 1.0) * 0.2
            lo, hi = spec.get("min", value - span), spec.get("max", value + span)
            if lo <= value <= hi and hi > lo:
                rules[key] = {"min": lo, "max": hi, "step": min(span / 10, hi - lo)}
        return rules

    def prepare(self, options, grid=None):
        selection = self.selection.model_copy(
            update={"options": options, "angles_cm_deg": grid or self.selection.angles_cm_deg}
        )
        request = _external_calculator_request(self.request, selection, self.profile, self.system)
        return selection, prepare_input(self.profile, request)

    def calculate(self, options, stage, candidate, *, force=False, grid=None):
        if self.cancelled and self.cancelled():
            raise InterruptedError("External optical workflow cancelled")
        sources = self.origins.get(candidate, {})
        record = {
            "stage": stage,
            "candidate_id": candidate,
            "calculator_id": self.selection.calculator_id,
            "profile_revision": self.selection.profile_revision,
            "options": options,
        }
        try:
            selection, prepared = self.prepare(options, grid)
            actual, native = prepared
            native_digest = native_input_digest(actual, native)
            identity = {
                k: v
                for k, v in actual.items()
                if k not in {"options", "native_arguments", "option_provenance", "native_fields"}
            }
            key = (json.dumps(identity, sort_keys=True), native_digest)
            record.update(
                options=actual["options"],
                native_sha256=native_digest,
                conditions=identity,
                native_input=native,
                native_arguments=actual.get("native_arguments", []),
                supplied_options=options,
                option_provenance=actual.get("option_provenance"),
                sources={
                    name: "probe"
                    if stage in {"fit", "sensitivity", "final"}
                    and options.get(name) != sources.get(name, (None, None))[0]
                    else sources.get(name, (None, "profile/default"))[1]
                    for name in actual["options"]
                },
            )
            reused = not force and key in self.cache
            result = fit_core.predict(
                self.cache,
                key,
                lambda: _calculate_external_elastic(
                    self.request, selection, self.cancelled, self.profile, prepared=prepared
                ),
                force=force,
                cancel=self.cancelled,
            )
        except (ValueError, InterruptedError) as exc:
            if isinstance(exc, CalculatorRunError):
                record.update(run_id=exc.run_id, artifacts=exc.artifacts)
            self.journal.append(
                record
                | {
                    "status": "cancelled" if isinstance(exc, InterruptedError) else "failed",
                    "reason": str(exc),
                }
            )
            raise
        if self.cancelled and self.cancelled():
            raise InterruptedError("External optical workflow cancelled")
        curve = result["external_result"]
        self.journal.append(
            record
            | {
                "status": "cached" if reused else "completed",
                "run_id": curve["run_id"],
                "options": curve["input"]["options"],
                "observable": curve["value"],
                "artifacts": curve["artifacts"],
                "curve": result["series"] if not reused else None,
            }
        )
        return result

    def candidates(self, inputs, catalog, evaluate, exclusions):
        starts = []
        declared = self.agent.get("starts", [])
        for item in declared:
            if not applies(item.get("when"), self.context):
                exclusions.append(
                    {"id": item["id"], "reason": "The declared start does not apply to this reaction"}
                )
                continue
            starts.append(
                {
                    "id": item["id"],
                    "name": item["label"],
                    "source": "profile",
                    "options": self.base | item["options"],
                    "sources": self.base_sources
                    | dict.fromkeys(item["options"], f"profile start:{item['id']}"),
                }
            )
        if not starts:
            if declared and self.agent.get("mode") in {"named", "fixed"} and not self.agent.get("discrete"):
                return []
            starts = [
                {
                    "id": "profile",
                    "name": self.profile.input["label"],
                    "source": "profile",
                    "options": self.base,
                    "sources": self.base_sources,
                }
            ]
        mapped = []
        mapping = self.agent.get("physical") or {}
        if mapping and inputs["source_mode"] != "manual":
            for item in catalog():
                cid = item["id"]
                try:
                    payload = evaluate(cid)
                    values, origins = starts[0]["options"].copy(), starts[0]["sources"].copy()
                    remaining = (
                        values.keys()
                        - mapping.keys()
                        - self.agent.get("fixed", {}).keys()
                        - {key for key, source in origins.items() if source.startswith("request:")}
                    )
                    if (
                        remaining
                        and self.profile.input["schema_version"] == "1.1"
                        and not self.agent.get("allow_mixed_catalog")
                    ):
                        raise ValueError(
                            f"Partial catalog transfer requires allow_mixed_catalog: {', '.join(sorted(remaining))}"
                        )
                    for option, physical in mapping.items():
                        if self.base_sources.get(option, "").startswith("request:"):
                            raise ValueError(f"{option} is computed from the current reaction")
                        values[option], key = catalog_option(
                            physical, self.profile.input["options"][option], payload, self.context
                        )
                        origins[option] = f"catalog:{cid}/{key}"
                    mapped.append(
                        {
                            "id": "catalog:" + cid,
                            "name": item.get("name", cid),
                            "source": item.get("source", "catalog"),
                            "options": values,
                            "sources": origins,
                        }
                    )
                except (ValueError, RIPL4Error) as exc:
                    exclusions.append({"id": cid, "reason": str(exc)})
        elif inputs["source_mode"] != "manual":
            exclusions.append(
                {
                    "source": "NRV catalog",
                    "reason": "The profile does not declare physical parameter mappings",
                }
            )

        # Чередуем стартовые точки, чтобы при малом лимите успеть проверить оба источника
        candidates = [row for pair in itertools.zip_longest(starts, mapped) for row in pair if row]
        if self.selection.options and self.profile.input["schema_version"] == "1.1":
            manual = starts[0]
            candidates.insert(
                0,
                {
                    "id": "workspace",
                    "name": _message(inputs.get("locale"), "Manual start", "Ручной старт"),
                    "source": "manual",
                    "options": manual["options"] | self.selection.options,
                    "sources": manual["sources"] | dict.fromkeys(self.selection.options, "workspace"),
                },
            )
        discrete = self.agent.get("discrete", {})
        if discrete:
            variants = []
            for row in candidates:
                if row["source"] == "manual" and discrete.keys() <= self.selection.options.keys():
                    variants.append(row)
                    continue
                choices = [
                    (
                        [self.selection.options[key]]
                        if row["source"] == "manual" and key in self.selection.options
                        else values
                    )
                    for key, values in discrete.items()
                ]
                for index, values in enumerate(itertools.islice(itertools.product(*choices), 12), 1):
                    options = dict(zip(discrete, values))
                    variants.append(
                        row
                        | {
                            "id": f"{row['id']}:variant:{index}",
                            "name": row["name"] + " (" + ", ".join(map(str, values)) + ")",
                            "options": row["options"] | options,
                            "sources": row["sources"] | dict.fromkeys(options, "declared discrete variant"),
                        }
                    )
            candidates = variants
        ready, signatures = [], set()

        def accept(row):
            try:
                _, (actual, native) = self.prepare(row["options"])
            except ValueError as exc:
                exclusions.append({"id": row["id"], "reason": str(exc)})
                return
            signature = native_input_digest(actual, native)
            if signature in signatures:
                exclusions.append({"id": row["id"], "reason": "Identical native input after conversion"})
                return
            signatures.add(signature)
            row["options"] = actual["options"]
            row["sources"] = {
                name: "fixed by profile"
                if name in self.agent.get("fixed", {})
                else self.base_sources[name]
                if self.base_sources.get(name, "").startswith("request:")
                else row["sources"].get(name, "profile default")
                for name in row["options"]
            }
            ready.append(row)

        for row in candidates:
            accept(row)
        if len(ready) == 1:
            start = ready[0]
            for name, rule in numeric_rules(self.agent, "scan").items():
                value = start["options"][name]
                displacement = max(rule["step"], (rule["max"] - rule["min"]) * 0.15)
                for direction, bound in ((-1, rule["min"]), (1, rule["max"])):
                    sliced = (
                        max(bound, value - displacement)
                        if direction < 0
                        else min(bound, value + displacement)
                    )
                    for probe in dict.fromkeys((sliced, bound)):
                        if probe == value:
                            continue
                        count = len(ready)
                        accept(
                            start
                            | {
                                "id": f"seed:{name}:{direction}:{probe:g}",
                                "name": f"{name} = {probe:g}",
                                "source": "bounded search",
                                "options": start["options"] | {name: probe},
                                "sources": start["sources"] | {name: "bounded search seed"},
                            }
                        )
                        if len(ready) > count:
                            break
        if (
            mapping
            and inputs["source_mode"] != "manual"
            and not any(row["id"].startswith("catalog:") for row in ready)
        ):
            exclusions.append({"source": "NRV catalog", "reason": "No compatible mapped catalog candidates"})
        return ready


def prepare_candidates(backend, inputs, *, allow_extrapolation=True):
    from app.services.global_omp import evaluate_global_omp, list_global_omp_candidates
    from app.services.omp_screening import shortlist

    projectile, target = inputs["projectile"], inputs["target"]
    limit = int(inputs.get("candidate_limit") or 4)

    def catalog():
        response = list_global_omp_candidates(projectile, target, backend.lab_energy, limit=100)
        rows = shortlist(response["items"], target, backend.lab_energy, inputs["source_mode"], limit)[0]
        if allow_extrapolation:
            return rows
        return [row for row in rows if not row["requires_experimental_validation"] and not row["outside"]]

    exclusions = []
    starts = backend.candidates(
        inputs,
        catalog,
        lambda cid: evaluate_global_omp(cid, projectile, target, backend.lab_energy, preview_points=0)[
            "payload"
        ],
        exclusions,
    )
    if identifier := inputs.get("candidate_id"):
        starts = [row for row in starts if row["id"] == identifier]
        if not starts:
            exclusions.append(
                {"id": identifier, "reason": "The requested candidate is unavailable for this reaction"}
            )
    return starts[:limit], exclusions


def candidate_error(exclusions):
    reasons = list(dict.fromkeys(item["reason"] for item in exclusions if item.get("id")))
    return " ".join(reasons) or "No applicable potential candidates"


def profile_task_readiness(inputs):
    selection = pin_external_selection(inputs["external_calculator"])
    inputs = inputs | {"external_calculator": selection, "source_mode": inputs.get("source_mode", "auto")}
    backend = ProfileCurves(selection, inputs, None, [])
    starts, exclusions = prepare_candidates(backend, inputs)
    preview = {}
    sources = {}
    try:
        request = _external_calculator_request(
            backend.request, backend.selection, backend.profile, backend.system
        )
        preview, sources = resolve_single_options(backend.profile, request)
        prepared, _ = prepare_input(backend.profile, request, resolved=(preview, sources))
        preview = prepared["options"]
        sources = sources | {
            key: info.get("source") for key, info in prepared.get("option_provenance", {}).items()
        }
        single_reason = None
    except ValueError as exc:
        single_reason = str(exc)
    experiment_reason = fit_experiment_reason = None
    dataset_id = inputs.get("dataset_id")
    series_ids = inputs.get("dataset_series_ids")
    if starts and (dataset_id or series_ids):
        try:
            if series_ids:
                from app.services.dataset_catalog import working_dataset

                dataset = working_dataset(
                    series_ids,
                    projectile=inputs["projectile"],
                    target=inputs["target"],
                    energy_mev=inputs["energy_mev"],
                    energy_frame=inputs["energy_frame"],
                    locale=inputs.get("locale"),
                    stitch_series=inputs.get("stitch_series"),
                )
            else:
                dataset = read_external_experiment(dataset_id)
            comparison = Comparison.from_dataset(
                dataset, backend.profile, backend.system, backend.lab_energy, allow_rutherford=True
            )
            if comparison.angles.size < 4:
                fit_experiment_reason = (
                    "At least four compatible experimental points are required for fitting"
                )
        except ValueError as exc:
            experiment_reason = str(exc)
    fit_reason = experiment_reason or fit_experiment_reason
    if not starts:
        fit_reason = candidate_error(exclusions)
    elif not any(backend.fit_rules(row["options"]) for row in starts):
        fit_reason = fit_reason or "The profile declares no numerical fitting parameters."
    return {
        "single": not single_reason,
        "single_reason": single_reason,
        "compare": bool(starts),
        "compare_reason": candidate_error(exclusions) if not starts else None,
        "fit": not fit_reason,
        "fit_reason": fit_reason,
        "experiment_reason": experiment_reason,
        "experiment_status": "search_pending"
        if not (dataset_id or series_ids)
        else "incompatible"
        if experiment_reason
        else "pinned",
        "candidate_count": len(starts),
        "revision": selection["profile_revision"],
        "option_values": preview,
        "option_sources": sources,
    }


def search_profile_experiment(backend, cancelled=None):
    from app.services.exfor import ExforClient, ExforError, format_exfor_subentry
    from app.services.kb_store import append_dataset_frame
    from requests import RequestException

    projectile, target = backend.request.projectile, backend.request.target
    quantity = backend.profile.output["value"]["quantity"]
    query = {
        "projectile": projectile,
        "target": target,
        "channel": "elastic",
        "energy_mev": backend.lab_energy,
        "energy_frame": "lab",
        "observable": quantity,
        "cache": False,
    }
    audit = {
        "query": query,
        "energy_tolerance": {"absolute_mev": EXFOR_ENERGY_ABS_TOL_MEV, "relative": EXFOR_ENERGY_REL_TOL},
        "attempts": [],
        "rejected": [],
    }
    client = ExforClient()
    try:
        report = client.search_angular_distribution(
            projectile=projectile,
            target=target,
            energy_mev=backend.lab_energy,
            channel="elastic",
            use_cache=False,
            require_confirmed_energy=True,
            strict_live=True,
            cancelled=cancelled,
            max_datasets=6,
            observable="DA",
        )
    except (ExforError, RequestException) as exc:
        return None, [], audit | {"status": "unavailable", "reason": f"EXFOR unavailable: {exc}"}
    finally:
        client.session.close()
    listing = report["list_result"]
    mirror = report.get("mirror_fallback") or {}
    audit["attempts"] = listing.get("attempts", [])
    audit["errors"] = listing.get("errors", []) + mirror.get("errors", [])
    audit["mirror"] = {
        key: mirror.get(key) for key in ("connector", "path", "listing_available", "listing_url")
    }
    audit["downloads"] = [
        {k: row.get(k) for k in ("dataset_id", "format", "points", "errors")}
        for row in report.get("downloads", [])
    ]
    audit["rejected"] = [
        {"dataset_id": meta.get("dataset_id"), "reason": reason}
        for meta, reason in report.get("excluded_datasets", [])
    ] + mirror.get("rejected", [])
    ranked = []
    for frame in report.get("dataset_frames", []):
        metadata = frame.get("metadata") or {}
        identifier = frame.get("source_id")
        audit_row = {
            "dataset_id": identifier,
            "energy_mev": frame.get("energy_mev"),
            "observable": frame.get("observable"),
            "source_url": frame.get("source_url"),
            "raw_sha256": metadata.get("raw_sha256"),
            "points": len(frame.get("points", [])),
        }
        try:
            if not audit_row["raw_sha256"] or metadata.get("cache_status") != "remote":
                raise ValueError("No verifiable live EXFOR provenance")
            comparison = Comparison.from_dataset(frame, backend.profile, backend.system, backend.lab_energy)
            if comparison.angles.size < 2:
                raise ValueError("Insufficient published points with uncertainties")
        except (ValueError, KeyError, TypeError) as exc:
            audit["rejected"].append(audit_row | {"reason": str(exc)})
            continue
        coverage = float(np.ptp(comparison.angles))
        energy_lab = _energy_frames(frame["energy_mev"], frame["energy_frame"], backend.system)[
            "energy_lab_mev"
        ]
        score = (
            int(comparison.angles.size >= 4),
            coverage,
            int(comparison.angles.size),
            -abs(energy_lab - backend.lab_energy),
        )
        ranked.append(
            {
                "dataset": frame,
                "dataset_id": frame["id"],
                "score": score,
                "reasons": ["Compatible published data", "Ordered by fit eligibility and angular coverage"],
                "audit": audit_row
                | {
                    "weighted_points": int(comparison.angles.size),
                    "coverage_deg": coverage,
                    "raw_url": metadata.get("raw_url"),
                    "version": metadata.get("version"),
                    "retrieved_at": metadata.get("retrieved_at"),
                },
            }
        )
    ranked.sort(key=lambda item: item["score"], reverse=True)
    if ranked:
        selected = ranked[0]["dataset"]
        audit["alternatives"] = [row["audit"] for row in ranked[1:]]
        audit["selected"] = ranked[0]["audit"] | {
            "subentry": format_exfor_subentry(selected.get("source_id")),
            "reason": "Exact reaction and observable, LAB energy within tolerance, ranked by angular coverage",
        }
        # При изменении самих данных должна измениться и ссылка на выбранную серию
        revision = audit["selected"]["raw_sha256"]
        selected = append_dataset_frame(
            selected | {"id": f"{selected['id']}-{revision[:16]}"}, source="exfor_api"
        )["record"]
        return selected, ranked, audit | {"status": "selected"}
    reached = bool(audit["attempts"] or mirror.get("listing_available"))
    incomplete = any(
        row["reason"] in {"download_unavailable", "no_points", "energy_unconfirmed"}
        for row in audit["rejected"]
    ) or bool(mirror.get("errors") or mirror.get("error"))
    status = "unavailable" if not reached else "partial" if incomplete else "no_match"
    reason = {
        "unavailable": "EXFOR unavailable",
        "partial": "EXFOR returned no usable published series (partial response)",
        "no_match": "EXFOR found no compatible published series",
    }[status]
    return None, [], audit | {"status": status, "reason": reason}


def read_external_experiment(identifier):
    from app.services.kb_store import read_dataset_frames

    return next(
        (frame for frame in read_dataset_frames(5000) if str(frame.get("id")) == str(identifier)), None
    )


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


def _smart_profile(
    backend, comparison, winner, baseline_quality, inputs, budget, names, low, high, rules, drift
):
    from app.services.fit_core.smart import optimize

    cid = winner["candidate_id"]
    options = winner["parameters"]["external_calculator"]["options"]
    x0 = np.array([options[k] for k in names], dtype=float)
    results = {x0.tobytes(): winner["calculation"]}

    def values(x):
        return options | dict(zip(names, x.tolist()))

    def effective(x):
        _, (request, body) = backend.prepare(values(x))
        return native_input_digest(request, body)

    def residual(x, force=False):
        fit_core.count("residuals")
        key = x.tobytes()
        if force or key not in results:
            results[key] = backend.calculate(values(x), "verification" if force else "fit", cid, force=force)
        prediction = comparison.predict(results[key])
        scale, pull = comparison.profile_normalization(prediction)
        weighted = (prediction * scale - comparison.values) / comparison.errors
        return np.append(weighted, pull) if comparison.normalization else weighted

    limit = min(len(names) if backend.agent else 3, len(comparison.angles) - 2)
    fit = optimize(
        residual,
        names,
        x0,
        (low, high),
        [rules[k]["step"] for k in names],
        budget,
        float(inputs.get("fit_stop_relative") or 1e-5),
        limit=limit,
        effective=effective,
        verify=lambda x: residual(x, True),
        record=True,
    )
    tested = {"groups": fit.trace, "skipped": fit.skipped}
    if not fit.success:
        return None, tested, fit.message
    calculation = results[fit.x.tobytes()]
    fitted = calculation["external_result"]["input"]["options"]
    free = sorted({k for row in fit.trace if row["accepted"] for k in row["group"]})
    changes = {k: (fitted[k] - options[k]) / abs(options[k]) if options[k] else 0.0 for k in free}
    quality = comparison.quality(calculation, len(free), changes, drift)
    decision = compare_fit_quality(baseline_quality, quality, max_allowed_parameter_change=drift)
    trial = dict(
        candidate_id=cid,
        fit_engine="nrv_ai",
        fit_kernel="scipy_trf",
        free_parameters=free,
        stage={"id": "smart", "name": "Smart Fit"},
        stage_input_parameters=options,
        comparison=decision,
        before_quality=baseline_quality,
        after_quality=quality,
        fitted_options=fitted,
        calculation=calculation,
        evaluations=fit.nfev,
        stop={"message": fit.message, "status": fit.status},
        parameter_relative_changes=changes,
        parameters_fixed_at_bounds=[
            k
            for i, k in enumerate(names)
            if k in free and min(abs(fit.x[i] - low[i]), abs(fit.x[i] - high[i])) <= rules[k]["step"] * 0.1
        ],
    )
    return trial, tested, decision["reason"]


def fit_profile(backend, comparison, winner, baseline_quality, inputs, emit, budget):
    options = winner["parameters"]["external_calculator"]["options"]
    cid = winner["candidate_id"]
    rules = backend.fit_rules(options)
    drift = inputs["max_parameter_change"] if inputs.get("limit_parameter_drift") else None
    names, low, high = _bounds(rules, options, drift)
    tested = {}
    if not names or len(comparison.angles) < 4:
        return (
            None,
            tested,
            "Insufficient experimental points or movable parameters within the declared bounds",
        )
    if inputs.get("fit_strategy") == "smart":
        return _smart_profile(
            backend, comparison, winner, baseline_quality, inputs, budget, names, low, high, rules, drift
        )
    baseline = comparison.predict(winner["calculation"])
    baseline_run = winner["calculation"]["external_result"]["run_id"]
    baseline_input = next(
        (entry["native_sha256"] for entry in backend.journal if entry.get("run_id") == baseline_run), None
    )
    active, directions, probe_steps = [], [], {}
    for i, key in enumerate(names):
        x = options[key]
        step = rules[key]["step"]
        tested[key] = {"status": "identical_input", "reason": "No distinct valid input after rounding"}
        varied = None
        limits = sorted((low[i] - x, high[i] - x), key=abs, reverse=True)
        for bound in limits:
            for size in dict.fromkeys([min(step * 2**k, abs(bound)) for k in range(12)] + [abs(bound)]):
                delta = math.copysign(size, bound)
                if x + delta == x:
                    continue
                trial_options = options | {key: x + delta}
                try:
                    _, (native_request, native_body) = backend.prepare(trial_options)
                except ValueError as exc:
                    tested[key] = {"status": "failed", "reason": str(exc)}
                    continue
                if native_input_digest(native_request, native_body) != baseline_input:
                    try:
                        varied = comparison.predict(backend.calculate(trial_options, "sensitivity", cid))
                    except ValueError as exc:
                        tested[key] = {"status": "failed", "reason": str(exc)}
                        if backend.journal[-1]["status"] != "failed":
                            backend.journal[-1].update(status="rejected", reason=str(exc))
                    break
                backend.journal.append(
                    {
                        "stage": "sensitivity",
                        "candidate_id": cid,
                        "status": "skipped",
                        "profile_revision": backend.selection.profile_revision,
                        "options": native_request["options"],
                        "native_sha256": baseline_input,
                        "reason": f"{key}: identical native input after rounding",
                    }
                )
            if varied is not None:
                break
        if varied is None:
            continue
        tested[key] = {"status": "insensitive", "step": float(delta)}
        if np.allclose(baseline, varied, rtol=1e-8, atol=1e-12):
            continue
        response = (varied - baseline) / comparison.errors
        response /= np.linalg.norm(response)
        for direction in directions:
            response -= np.dot(response, direction) * direction
        magnitude = np.linalg.norm(response)
        if magnitude <= 1e-6:
            tested[key].update(status="dependent", reason="Response duplicates another parameter direction")
            continue
        if len(active) >= len(comparison.angles) - 2:
            tested[key].update(
                status="unavailable", reason="Too few published points for another fit parameter"
            )
            continue
        if not backend.agent and len(active) >= 3:
            tested[key].update(
                status="unavailable", reason="Local fit uses up to three independent directions"
            )
            continue
        directions.append(response / magnitude)
        tested[key]["status"] = "sensitive"
        probe_steps[key] = abs(delta)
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
        fit_core.count("residuals")
        trial = options | dict(zip(names, map(float, x)))
        emit(min(92, 48 + attempts), "fit", "Evaluating external solver fit probes")
        try:
            calculation = backend.calculate(trial, "fit", cid)
            prediction = comparison.predict(calculation)
        except ValueError as exc:
            if backend.journal[-1]["status"] != "failed":
                backend.journal[-1].update(status="rejected", reason=str(exc))
            return np.full(len(comparison.angles) + bool(comparison.normalization), 1e12)
        scale, pull = comparison.profile_normalization(prediction)
        weighted = np.clip((scale * prediction - comparison.values) / comparison.errors, -1e12, 1e12)
        if comparison.normalization:
            weighted = np.append(weighted, pull)
        score = float(np.dot(weighted, weighted))
        backend.journal[-1]["chi2"] = score
        if best is None or score < best[0]:
            best = (score, calculation, x.copy())
        return weighted

    def jac(x):
        current = residual(x)
        columns = []
        for i, key in enumerate(names):
            step = probe_steps[key]
            delta = (
                min(step, high[i] - x[i]) if high[i] - x[i] >= x[i] - low[i] else -min(step, x[i] - low[i])
            )
            changed = x.copy()
            changed[i] += delta
            columns.append(
                (residual(changed) - current) / delta
                if delta and changed[i] != x[i]
                else np.zeros_like(current)
            )
        return np.column_stack(columns)

    x0 = np.array([options[name] for name in names])
    spans = np.array([rules[name].get("initial_span", np.inf) for name in names])
    hard_low, hard_high = low, high
    low, high = np.maximum(low, x0 - spans), np.minimum(high, x0 + spans)
    limited = np.any(low > hard_low) or np.any(high < hard_high)
    initial_budget = max(2, budget // 2) if limited and budget >= 5 else budget
    windows = []

    def effective(x):
        _, (actual, body) = backend.prepare(options | dict(zip(names, x.tolist())))
        return native_input_digest(actual, body)

    def optimize(seed, evaluations):
        windows.append({"min": dict(zip(names, low.tolist())), "max": dict(zip(names, high.tolist()))})
        if inputs.get("fit_engine") == "nrv_legacy":
            return solve_standard_fit(
                residual,
                x0=seed,
                effective=effective,
                bounds=(low, high),
                resolution=[probe_steps[key] for key in names],
                max_steps=evaluations,
                tolerance=tolerance,
            )
        return solve_curve_fit(
            residual,
            x0=seed,
            bounds=(low, high),
            jac=jac,
            max_nfev=evaluations,
            ftol=tolerance,
            xtol=tolerance,
            gtol=tolerance,
        )

    fit = optimize(x0, initial_budget)
    evaluations = fit.nfev
    fit_core.count("iterations", int(evaluations))
    tolerance_step = np.array([max(rules[name]["step"] * 0.1, 1e-8) for name in names])
    at_soft_limit = np.any(
        ((fit.x - low) <= tolerance_step) & (low > hard_low)
        | ((high - fit.x) <= tolerance_step) & (high < hard_high)
    )
    if at_soft_limit and budget > evaluations:
        low, high = hard_low, hard_high
        fit = optimize(fit.x, budget - evaluations)
        evaluations += fit.nfev
        fit_core.count("iterations", int(fit.nfev))
    if best is None:
        return None, tested, "No valid numerical probe returned a comparable curve"
    _, optimum, best_x = best
    fitted = optimum["external_result"]["input"]["options"]
    changes = {
        key: (fitted[key] - options[key]) / abs(options[key]) if options[key] else 0.0 for key in names
    }
    quality = comparison.quality(optimum, len(names), changes, drift)
    at_hard_limit = [
        name
        for i, name in enumerate(names)
        if min(abs(best_x[i] - hard_low[i]), abs(hard_high[i] - best_x[i])) <= tolerance_step[i]
    ]
    decision = compare_fit_quality(baseline_quality, quality, max_allowed_parameter_change=drift)
    trial = {
        "fit_engine": inputs.get("fit_engine", "nrv_ai"),
        "residual_evaluations": attempts,
        "stage_input_parameters": dict(options),
        "candidate_id": cid,
        "stage": {"id": "profile_fit", "name": "Profile parameter fit"},
        "free_parameters": names,
        "before_quality": baseline_quality,
        "after_quality": quality,
        "comparison": decision,
        "fitted_options": fitted,
        "evaluations": int(evaluations),
        "stop": {"status": int(fit.status), "message": str(fit.message), "relative_tolerance": tolerance},
        "calculation": optimum,
        "search_windows": windows,
        "parameters_fixed_at_bounds": at_hard_limit,
        "parameter_relative_changes": changes,
        "jacobian_rank": int(np.linalg.matrix_rank(fit.jac)),
    }
    if "jac_x" in fit:
        trial["fit_kernel"] = "portable_standard"
        trial["jacobian_at"] = None if fit.jac_x is None else dict(zip(names, fit.jac_x.tolist()))
        trial["unavailable_directions"] = [names[i] for i in fit.unavailable]
    if trial["jacobian_rank"] < len(names):
        decision.update(accepted=False, reason="The fitted parameters are not independently identifiable")
    return trial, tested, decision["reason"]


def _cover_measurements(backend, comparison):
    profile = backend.profile.input["capabilities"].get("requested_grid")
    grid = backend.selection.angles_cm_deg
    if grid is None or not profile or comparison.frame != "cm":
        return
    lo, hi = float(comparison.angles[0]), float(comparison.angles[-1])
    if grid.start <= lo and hi <= grid.stop:
        return
    start, stop = min(lo, grid.start), max(hi, grid.stop)
    if start < profile["min_angle"] or stop > profile["max_angle"]:
        raise ValueError(f"The measured interval {lo:g}-{hi:g}° is outside the solver's angular domain.")
    if profile.get("exclusive_edges") and (start == profile["min_angle"] or stop == profile["max_angle"]):
        raise ValueError(f"The measured interval {lo:g}-{hi:g}° includes an excluded solver endpoint.")
    span = stop - start
    min_intervals = max(1, math.ceil(span / profile["max_step"] - 1e-9))
    max_intervals = min(profile["max_points"] - 1, math.floor(span / profile["min_step"] + 1e-9))
    if min_intervals > max_intervals:
        raise ValueError(f"The solver grid cannot cover the measured interval {lo:g}-{hi:g}°.")
    intervals = min(max_intervals, max(min_intervals, round(span / grid.step)))
    backend.selection = backend.selection.model_copy(
        update={
            "angles_cm_deg": AngleGrid(start=start, stop=stop, step=span / intervals),
        }
    )


def calculate_profile_series(inp, dataset, cancel):
    selection = inp.external_calculator
    backend = ProfileCurves(selection.model_dump(), inp.model_dump(), cancel, [])
    if dataset and inp.fit and inp.fit_strategy:
        dataset = dataset | {"points": fit_core.checked_points(dataset.get("points"), inp.model_dump())}
    exact = bool(inp.dataset_series_ids)
    if not dataset:
        raise ValueError("Select an available experimental series before running Fit.")
    if exact:
        display = Comparison.from_dataset(
            dataset, backend.profile, backend.system, backend.lab_energy, for_display=True, exact=True
        )
        _cover_measurements(backend, display)
    comparison = None
    if inp.fit or exact:
        comparison = Comparison.from_dataset(
            dataset, backend.profile, backend.system, backend.lab_energy, exact=exact
        )
        if inp.fit and exact and comparison.excluded:
            item = comparison.excluded[0]
            raise ValueError(f"{item['id']}: {item['reason']}")
    request = _external_calculator_request(
        backend.request, backend.selection, backend.profile, backend.system
    )
    options, _ = resolve_single_options(backend.profile, request)
    if inp.fit_strategy and inp.fit and not backend.fit_rules(options):
        raise ValueError("No numerical fit parameters in this profile")
    baseline = backend.calculate(options, "baseline", "manual")
    if exact:
        display.predict(baseline)
    quality_before = comparison.quality(baseline) if comparison is not None else None
    final = baseline
    quality = quality_before
    trial = sensitivity = reason = None
    if inp.fit:
        engine = inp.fit_engine if "fit_engine" in inp.model_fields_set else "nrv_ai"
        settings = {
            "fit_strategy": inp.fit_strategy,
            "fit_engine": engine,
            "limit_parameter_drift": inp.fit_limit_parameter_drift,
            "max_parameter_change": inp.fit_max_relative_change,
            "fit_stop_relative": inp.fit_relative_tolerance,
        }
        winner = {"candidate_id": "manual", "calculation": baseline, "parameters": baseline["input"]}
        trial, sensitivity, reason = fit_profile(
            backend, comparison, winner, quality_before, settings, lambda *_: None, inp.fit_max_nfev
        )
        if inp.fit_strategy == "smart":
            fit_core.manual_verification()
        if trial and ((exact and inp.fit_strategy != "smart") or trial["comparison"]["accepted"]):
            final, quality = trial["calculation"], trial["after_quality"]
    result = {**final, "input": final["input"].copy(), "series": final["series"].copy()}
    attach_external_experiment(
        result,
        dataset,
        backend.profile,
        backend.system,
        backend.lab_energy,
        baseline={**baseline, "quality_before": quality_before} if final is not baseline else None,
        quality=quality,
        exact=exact,
    )
    if exact:
        result["input"].update(dataset_series_ids=inp.dataset_series_ids, stitch_series=inp.stitch_series)
    result.update(quality_before=quality_before, quality_after=quality if final is not baseline else None)
    if inp.fit:
        result["fit_engine"] = engine
        result["input"]["fit_engine"] = engine
        result["fit"] = {
            "fit_engine": engine,
            "trial": {k: v for k, v in (trial or {}).items() if k != "calculation"},
            "success": trial is not None,
            "accepted": bool(trial and trial["comparison"]["accepted"]),
            "parameters": trial["fitted_options"] if trial else {},
            "message": reason,
        }
        result["external_analysis"] = {
            "reason": reason,
            "sensitivity": sensitivity,
            "fit_applied": final is not baseline,
            "comparison": comparison.audit(),
        }
    return result


def _check_grid(backend, final, candidate_id):
    grid = backend.selection.angles_cm_deg
    checks = backend.profile.output["checks"]
    if grid is None or checks.get("exact_rows"):
        return {"status": "skipped", "reason": "The profile fixes the output grid"}
    if (grid.stop - grid.start) / grid.step > 1000:
        return {
            "status": "skipped",
            "reason": "The finer angular grid would exceed the diagnostic point budget",
        }
    finer = AngleGrid(start=grid.start, stop=grid.stop, step=grid.step / 2)
    try:
        refined = backend.calculate(
            final["input"]["external_calculator"]["options"], "angular_grid", candidate_id, grid=finer
        )
        x, y = final["series"]["angles"], np.asarray(final["series"]["calculated"])
        rx, ry = refined["series"]["angles"], refined["series"]["calculated"]
        mask = (np.asarray(x) >= rx[0]) & (np.asarray(x) <= rx[-1])
        if len(rx) <= len(x) or np.count_nonzero(mask) < 2:
            return {
                "status": "skipped",
                "reason": "The finer request did not produce more usable angular points",
            }
        difference = np.abs(np.interp(np.asarray(x)[mask], rx, ry) - y[mask])
        return {
            "status": "checked",
            "step_deg": finer.step,
            "points": int(np.count_nonzero(mask)),
            "maximum_difference": float(np.max(difference)),
            "unit": final["external_result"]["value"]["unit"],
        }
    except fit_core.BudgetLimit:
        return {"status": "unavailable", "reason": "No remaining verification budget"}
    except ValueError as exc:
        return {"status": "unavailable", "reason": str(exc)}


def _screen_profiles(state, backend, comparison, comparison_reason, emit, rank, trace_event):
    stage = "baseline"

    artifacts, journal_trace = state["artifacts"], state["execution_trace"]
    journal, locale = state["external_probes"], state["locale"]
    dataset = (artifacts.get("experiment") or {}).get("dataset")

    starts = artifacts["global_omp"]["candidates"]
    grouped = bool(dataset and dataset.get("source") == "working_series")
    screened = []
    for index, item in enumerate(starts):
        cid = item["id"]
        emit(15 + 25 * index / max(1, len(starts)), stage, f"Evaluating {item['name']}")
        row = {
            "candidate_id": cid,
            "candidate": item,
            "omp_selection": {"candidate_id": cid, "name": item["name"], "source": item["source"]},
        }
        try:
            calc = backend.calculate(item["options"], stage, cid)
            params = {"external_calculator": calc["input"]["external_calculator"]}
            row.update(calculation=calc, parameters=params, quality={})
        except ValueError as exc:
            row["error"] = str(exc)
        screened.append(row)
    valid = [row for row in screened if "error" not in row]
    if dataset and valid and comparison is None:
        try:
            plot = Comparison.from_dataset(
                dataset, backend.profile, backend.system, backend.lab_energy, for_display=True
            )
            for row in valid:
                angles, values = plot.theory(row["calculation"])
                row["comparison_curve"] = {"angles": angles.tolist(), "calculated": values.tolist()}
        except (ValueError, KeyError, TypeError):
            logging.getLogger(__name__).debug("Кривая сравнения", exc_info=True)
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
            minimum = len(comparison.angles) if grouped else max(2, math.ceil(count / 2))
            eligible = []
            for row in sorted(
                (row for row in valid if "_interval" in row),
                key=lambda row: -comparison.interval_mask(*row["_interval"]).sum(),
            ):
                left, right = row.pop("_interval")
                start, stop = max(lo, left), min(hi, right)
                if comparison.interval_mask(start, stop).sum() < minimum:
                    row["comparison_error"] = (
                        "Insufficient angular coverage of the common comparison interval"
                    )
                    continue
                lo, hi = start, stop
                eligible.append(row)
            comparison.restrict(lo, hi)
            if eligible:
                for row in eligible:
                    row["quality"] = comparison.quality(row["calculation"])
                    if normalization := row["quality"].get("normalization"):
                        row["comparison_curve"]["calculated"] = [
                            value * normalization["scale"] for value in row["comparison_curve"]["calculated"]
                        ]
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
        if grouped:
            raise ValueError("The external solver does not cover the full measured angular range.")
        comparison = None
        comparison_reason = comparison_reason or "No comparable experimental curve"
    artifacts["baseline"] = {
        "screening": screened,
        "selected": winner,
        "comparison_reason": comparison_reason,
        "comparison_audit": comparison.audit() if comparison else None,
        "interval": [float(comparison.angles[0]), float(comparison.angles[-1])]
        if comparison and comparison.angles.size
        else None,
    }
    state.update(
        screening=screened, selected=winner, provisional_calculation=(winner or {}).get("calculation")
    )
    journal_trace.append(
        trace_event(
            stage,
            "Potential comparison",
            "done" if winner else "failed",
            _message(locale, "External curves evaluated.", "Кривые внешнего решателя рассчитаны.")
            if winner
            else (screened[0].get("error") if screened else "No applicable potential candidates"),
            locale=locale,
            output_summary={
                "selected_candidate_id": (winner or {}).get("candidate_id"),
                "comparison_reason": comparison_reason,
            },
            alternatives=[
                {
                    "candidate_id": row["candidate_id"],
                    "chi2": row.get("quality", {}).get("chi2"),
                    "error": row.get("error") or row.get("comparison_error"),
                }
                for row in screened
            ],
            tool_events=[
                {"service": "external.calculate", "inputs": entry, "status": entry["status"]}
                for entry in journal
                if entry["stage"] == stage
            ],
        )
    )
    if not winner:
        skipped = artifacts["global_omp"]["exclusions"]
        reason = (
            screened[0].get("error")
            if screened
            else next(
                (item["reason"] for item in skipped if item.get("id")), "No applicable potential candidates"
            )
        )
        raise CalculatorError(reason)

    return comparison


def _fit_profile_candidates(state, backend, comparison, emit, rank, trace_event):
    stage = "fit"

    inputs, artifacts, journal_trace = state["inputs"], state["artifacts"], state["execution_trace"]
    journal, locale = state["external_probes"], state["locale"]
    dataset = (artifacts.get("experiment") or {}).get("dataset")

    baseline = artifacts["baseline"]
    winner = baseline["selected"]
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
        reason = baseline["comparison_reason"] or _message(
            locale, "Potential comparison complete.", "Сравнение потенциалов завершено."
        )
    elif not comparison:
        reason = baseline["comparison_reason"] or "No comparable experimental curve"
    elif not backend.fit_rules(winner["parameters"]["external_calculator"]["options"]):
        reason = _message(
            locale,
            "The profile declares no numerical fitting parameters.",
            "Профиль не объявляет числовых параметров подгонки.",
        )
    else:
        reason = "No fit improved the best starting curve"
        budget = int(inputs.get("fit_max_steps") or 50)
        proposed = [row for row in rank(baseline["screening"]) if row.get("quality", {}).get("available")]
        count = min(len(proposed), max(1, min(2, budget // 8)))
        for index, row in enumerate(proposed[:count]):
            share = budget if count == 1 else max(4, int(budget * (0.6 if index == 0 else 0.4)))
            from app.services.fit_core import history

            starting = row["parameters"]["external_calculator"]["options"]
            if inputs.get("fit_strategy") != "smart":
                history.select(
                    starting, list(backend.fit_rules(starting)), "profile", candidate=row["candidate_id"]
                )
            try:
                attempt, checked, message = fit_profile(
                    backend, comparison, row, initial_quality, inputs, emit, share
                )
            except fit_core.BudgetLimit:
                reason = "Fit budget exhausted"
                history.evaluated(None, reason)
                break
            except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
                attempt, checked, message = None, {}, str(exc)
            history.evaluated(attempt, message)
            sensitivity[row["candidate_id"]] = checked
            if attempt:
                attempt["omp_selection"] = row["omp_selection"]
                attempt["fitted_parameters"] = {
                    "external_calculator": attempt["calculation"]["input"]["external_calculator"]
                }
                trials.append(attempt)
            else:
                trials.append(
                    {"candidate_id": row["candidate_id"], "stage": {"id": "profile_fit"}, "error": message}
                )
                if len(trials) == 1:
                    reason = message
        for attempt in trials:
            if not attempt.get("comparison", {}).get("accepted") and attempt.get("comparison"):
                reason = attempt["comparison"]["reason"]
    selected_id = winner["candidate_id"]
    quality = initial_quality
    final = None
    fit_core.begin_verification()
    ranked_fits = sorted(
        (attempt for attempt in trials if attempt.get("comparison", {}).get("accepted")),
        key=lambda attempt: attempt["after_quality"]["robust_score"],
    )
    drift_limit = inputs["max_parameter_change"] if inputs.get("limit_parameter_drift") else None
    for attempt in ranked_fits:
        emit(94, stage, "Recalculating the selected model on the external solver")
        try:
            candidate = backend.calculate(
                attempt["fitted_options"], "final", attempt["candidate_id"], force=True
            )
            evaluated = comparison.quality(
                candidate, len(attempt["free_parameters"]), attempt["parameter_relative_changes"], drift_limit
            )
            decision = compare_fit_quality(
                initial_quality, evaluated, max_allowed_parameter_change=drift_limit
            )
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
                final = backend.calculate(
                    row["parameters"]["external_calculator"]["options"],
                    "final",
                    row["candidate_id"],
                    force=True,
                )
                if comparison:
                    quality = comparison.quality(final)
            except ValueError:
                final = None
                continue
            selected_id = row["candidate_id"]
            break
        if final is None:
            raise CalculatorError("None of the admissible starting models could be recalculated")
    fitted = trial is not None
    grid_check = _check_grid(backend, final, selected_id)
    # На графике остаются и точки, исключённые из χ²
    final = {**final, "input": final["input"].copy(), "series": final["series"].copy()}
    attach_external_experiment(
        final,
        dataset,
        backend.profile,
        backend.system,
        backend.lab_energy,
        baseline={**calc, "quality_before": winner["quality"]} if fitted else None,
        quality=quality,
    )
    if fitted:
        reason = _message(locale, reason, "Подгонка улучшила согласие с экспериментом.")
        if trial["parameters_fixed_at_bounds"]:
            labels = ", ".join(trial["parameters_fixed_at_bounds"])
            reason += _message(
                locale, f" Parameters at hard bounds: {labels}.", f" На границе допустимости: {labels}."
            )
    final.update(
        quality_before=winner["quality"],
        quality_after=quality,
        fit_engine=inputs["fit_engine"],
        external_analysis={
            "reason": reason,
            "sensitivity": sensitivity,
            "fit_applied": bool(fitted),
            "available_comparison": bool(comparison),
            "angular_grid": grid_check,
            "selected_candidate_id": selected_id,
            "comparison": comparison.audit() if comparison else None,
            "bound_parameters": trial["parameters_fixed_at_bounds"] if fitted else [],
            "limitations": ["The profile does not return S-matrix or radial integration diagnostics"],
        },
    )
    next(entry for entry in reversed(journal) if entry["stage"] == "final")["chi2"] = quality.get("chi2")
    if trial:
        trial["calculation"] = final
        trial["after_quality"] = quality
        accepted = trial
    artifacts["fit"] = {"accepted": accepted, "trials": trials, "final_calculation": final}
    state.update(fit_trials=trials, accepted_fit=accepted)
    journal_trace.append(
        trace_event(
            "fit",
            "Fitting",
            "done" if fitted else "rejected" if trials else "skipped",
            reason,
            locale=locale,
            inputs={"fit_engine": inputs["fit_engine"]},
            output_summary={
                "sensitivity": sensitivity,
                "quality_before": winner["quality"],
                "quality_after": quality,
                "angular_grid": grid_check,
                "limitations": final["external_analysis"]["limitations"],
            },
            tool_events=[
                {"service": "external.calculate", "inputs": entry, "status": entry["status"]}
                for entry in journal
                if entry["stage"] != "baseline"
            ],
            editable_fields=["auto_fit", "fit_max_steps"],
        )
    )


def run_profile_stages(
    state, start_index, stop_after, save_state, emit, cancelled, *, pause, trace_event, rank
):
    inputs, artifacts, journal_trace = state["inputs"], state["artifacts"], state["execution_trace"]
    locale = state["locale"]
    journal = state.setdefault("external_probes", [])
    dataset = (artifacts.get("experiment") or {}).get("dataset")
    grouped = bool(dataset and dataset.get("source") == "working_series")
    stage = "global_omp"
    try:
        backend = ProfileCurves(inputs["external_calculator"], inputs, cancelled, journal)
        comparison, comparison_reason = None, None
        try:
            comparison = Comparison.from_dataset(
                dataset,
                backend.profile,
                backend.system,
                backend.lab_energy,
                allow_rutherford=bool(inputs.get("dataset_id")),
            )
        except (ValueError, TypeError, KeyError) as exc:
            if grouped:
                raise
            comparison_reason = (artifacts.get("experiment", {}).get("exfor") or {}).get("reason") or str(exc)
        if grouped:
            _cover_measurements(backend, comparison)
        if start_index <= 1:
            starts, exclusions = prepare_candidates(
                backend, inputs, allow_extrapolation=comparison is not None
            )
            artifacts["global_omp"] = {"candidates": starts, "exclusions": exclusions}
            if not starts:
                raise CalculatorError(candidate_error(exclusions))
            state["candidates"] = starts
            journal_trace.append(
                trace_event(
                    stage,
                    "Potential candidates",
                    "done",
                    _message(
                        locale,
                        f"Prepared {len(starts)} potential candidates.",
                        f"Подготовлено кандидатов: {len(starts)}.",
                    ),
                    locale=locale,
                    output_summary={"candidates": starts, "exclusions": exclusions},
                    editable_fields=["candidate_id", "candidate_limit"],
                )
            )
            emit(12, stage, "External solver candidates prepared")
            if pause(state, stage, stop_after, save_state):
                return True
        stage = "baseline"
        starts = artifacts["global_omp"]["candidates"]
        if (
            inputs.get("fit_strategy")
            and inputs.get("auto_fit")
            and not any(backend.fit_rules(row["options"]) for row in starts)
        ):
            raise ValueError("No numerical fit parameters in this profile")
        backend.origins = {
            row["id"]: {
                name: (value, row.get("sources", {}).get(name, "profile start"))
                for name, value in row["options"].items()
            }
            for row in starts
        }
        if start_index <= 2:
            comparison = _screen_profiles(
                state, backend, comparison, comparison_reason, emit, rank, trace_event
            )
            if pause(state, stage, stop_after, save_state):
                return True
        stage = "fit"
        if start_index <= 3:
            _fit_profile_candidates(state, backend, comparison, emit, rank, trace_event)
            if pause(state, stage, stop_after, save_state):
                return True
        return False
    except (ValueError, InterruptedError) as exc:
        status = "cancelled" if isinstance(exc, InterruptedError) else "failed"
        state.update(status=status, error=str(exc))
        # Здесь хранится последний завершённый этап
        journal_trace.append(trace_event(stage, "External optical workflow", status, str(exc), locale=locale))
        if save_state:
            save_workflow(state)
        raise
