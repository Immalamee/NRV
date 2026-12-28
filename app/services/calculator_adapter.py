from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import time
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
from itertools import chain
from pathlib import Path
from typing import Annotated, Any, Callable, Literal
from uuid import uuid4

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.sessions import SERVER, private
from app.config import STORAGE_ROOT
from app.services.calculator_profile_sources import (
    ENERGY_KEYS,
    applies,
    check_effective_options,
    enforce_options,
    lookup,
    option_sources,
    package_path,
    read_examples,
    request_context,
    validate_scope,
)
from app.services.executable_sandbox import RUNS_ROOT
from app.services.process_lifecycle import owned_calculation

LIGHT_PROJECTILES = {"n": (0, 1), "p": (1, 1), "d": (1, 2), "t": (1, 3), "he3": (2, 3), "alpha": (2, 4)}
UNITS = {
    "eV": ("energy", 1e-6),
    "keV": ("energy", 1e-3),
    "MeV": ("energy", 1),
    "deg": ("angle", 1),
    "rad": ("angle", 180 / math.pi),
    "fm": ("length", 1),
    "pm": ("length", 1000),
}
FIELD = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}")
TYPES = {"string": (str,), "integer": (int,), "number": (int, float), "boolean": (bool,)}
PROFILE_ID = re.compile(r"[a-z][a-z0-9_]*")
OMIT = object()
MAX_OUTPUT_POINTS = 20_000


class CalculatorError(ValueError):
    pass


class CalculatorRunError(CalculatorError):
    def __init__(self, message, run_id, artifacts):
        super().__init__(message)
        self.run_id = run_id
        self.artifacts = artifacts


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Nuclide(RequestModel):
    z: int = Field(ge=0, le=118)
    a: int = Field(gt=0)

    @model_validator(mode="after")
    def check_mass(self):
        if self.z > self.a or (self.z == 0 and self.a != 1):
            raise ValueError("Invalid nuclide (Z, A)")
        return self


class Projectile(Nuclide):
    kind: Literal["n", "p", "d", "t", "he3", "alpha", "ion"]

    @model_validator(mode="after")
    def check_kind(self):
        if self.kind == "ion" and self.z == 0:
            raise ValueError("An ion must have positive Z")
        if self.kind != "ion" and LIGHT_PROJECTILES[self.kind] != (self.z, self.a):
            raise ValueError("Projectile kind and (Z, A) disagree")
        return self


class AngleGrid(RequestModel):
    start: float = Field(ge=0, le=180)
    stop: float = Field(ge=0, le=180)
    step: float = Field(gt=0, le=180)

    @model_validator(mode="after")
    def check_interval(self):
        if self.stop < self.start:
            raise ValueError("Angle grid stop precedes start")
        return self


class CalculatorSelection(RequestModel):
    calculator_id: str = Field(min_length=1)
    profile_revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    angles_cm_deg: AngleGrid | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class CalculatorRequest(CalculatorSelection):
    reaction: Literal["elastic_scattering"]
    projectile: Projectile
    target: Nuclide
    energy_lab_mev: float = Field(gt=0)


class ProfileFiles(RequestModel):
    input: str = Field(min_length=1)
    output: str = Field(min_length=1)
    timeout_seconds: float = Field(default=120, gt=0)


class RegistrySettings(RequestModel):
    executables: dict[str, Annotated[str, Field(min_length=1)]] = Field(default_factory=dict)
    profiles: list[ProfileFiles] = Field(default_factory=list)


@dataclass(frozen=True)
class Profile:
    input: dict
    output: dict
    executable: Path
    timeout: float
    package_root: Path | None = None
    revision: str | None = None
    architecture: str | None = None
    python_packages: tuple[str, ...] = ()

    resource_root: Path | None = None
    examples: dict | None = None
    compatibility: dict | None = None

    def effective_agent(self, context) -> dict:
        if self.compatibility and applies(self.compatibility["scope"], context):
            return self.compatibility["agent"]
        return self.input.get("agent") or {}

    def public(self) -> dict:
        data = {
            key: self.input[key]
            for key in ("id", "label", "capabilities", "options", "agent")
            if key in self.input
        }
        agent = self.input.get("agent") or (self.compatibility or {}).get("agent") or {}
        needed = required_options(self.input)
        manual_fields = (
            []
            if agent
            else sorted(needed - {name for name, spec in self.input["options"].items() if "default" in spec})
        )
        automatic = not manual_fields
        data["readiness"] = {
            "mode": agent.get("mode", "manual"),
            "automatic": automatic,
            "numeric_fit": bool(numeric_rules(agent, "fit")),
            "required_options": sorted(needed),
            "manual_fields": manual_fields,
            "scope": (self.compatibility or {}).get("scope"),
        }
        if self.input["schema_version"] == "1.1":
            data["readiness"]["locked_options"] = sorted(
                set(self.input["options"]) - editable_options(self.input, agent)
            )
        if self.input["capabilities"]["angle_grid"] == "requested":
            data["grid"] = {
                "default": default_angle_grid(self).model_dump(),
                "editable": "exact_rows" not in self.output["checks"],
            }
        return data

    def fingerprint(self) -> str:
        if self.revision:
            return self.revision
        if not self.executable.is_file():
            raise CalculatorError(f"Executable is missing: {self.input['launch']['executable_id']}")
        with self.executable.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256")
        digest.update(
            json.dumps(
                [self.input, self.output, str(self.executable), self.timeout],
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        )
        return digest.hexdigest()


def _unique_pairs(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CalculatorError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise CalculatorError(f"Non-finite number: {value}")
    return number


def _read_json(path: Path) -> dict:
    try:
        return json.loads(
            path.read_text(encoding="utf-8-sig"),
            object_pairs_hook=_unique_pairs,
            parse_float=_finite_float,
            parse_constant=_finite_float,
        )
    except (OSError, ValueError) as exc:
        raise CalculatorError(f"{path}: {exc}") from exc


@lru_cache(maxsize=2)
def _schema(kind: str) -> Draft202012Validator:
    return Draft202012Validator(
        _read_json(Path(__file__).with_name("calculator_schemas") / f"{kind}.schema.json")
    )


def _descriptor(path: Path, kind: str) -> dict:
    data = _read_json(path)
    version = data.get("schema_version") if isinstance(data, dict) else None
    versions = ("1.0", "1.1", "1.2") if kind == "output" else ("1.0", "1.1")
    if version not in versions:
        raise CalculatorError(f"{path}: unknown {kind} schema version {version!r}")
    if kind == "input" and isinstance(data.get("launch"), dict) and data["launch"].get("kind") != "cli":
        raise CalculatorError(f"{path}: unknown launch kind")
    error = next(_schema(kind).iter_errors(data), None)
    if error:
        raise CalculatorError(f"{path}: {error.json_path}: {error.message}")
    return data


def _check_option(name: str, spec: dict, value: Any, *, check_choices: bool = True) -> None:
    if type(value) not in TYPES[spec["type"]]:
        raise CalculatorError(f"options.{name}: expected {spec['type']}")
    if type(value) in (float, int):
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite or value < spec.get("min", -math.inf) or value > spec.get("max", math.inf):
            raise CalculatorError(f"options.{name}: non-finite value or outside the declared range")
    if check_choices and "choices" in spec and value not in spec["choices"]:
        raise CalculatorError(f"options.{name}: value is outside the declared choices")


def _substitute(spec: dict, get_field: Callable[[str], Any]) -> str:
    def fill(node):
        if isinstance(node, dict):
            if "$field" in node:
                return get_field(node["$field"])
            return {key: value for key, item in node.items() if (value := fill(item)) is not OMIT}
        if isinstance(node, list):
            return [value for item in node if (value := fill(item)) is not OMIT]
        return node

    if spec["format"] == "json":
        body = fill(spec["body"])
        if body is OMIT:
            raise CalculatorError("The complete JSON input cannot be omitted")
        return json.dumps(body, ensure_ascii=False, allow_nan=False)
    lines = []
    for line in spec["template"].splitlines(keepends=True):
        substitutions = {name: get_field(name) for name in FIELD.findall(line)}
        if OMIT not in substitutions.values():
            lines.append(FIELD.sub(lambda match: str(substitutions[match[1]]), line))
    return "".join(lines)


def _path_in(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path == root:
        raise CalculatorError(f"Path lies outside the run directory: {relative}")
    return path


def _safe_native_path(name: str) -> None:
    for part in name.split("/"):
        if part.endswith(".") or part.split(".")[0].upper() in {
            "CON",
            "PRN",
            "AUX",
            "NUL",
            *(f"{prefix}{i}" for prefix in ("COM", "LPT") for i in range(10)),
        }:
            raise CalculatorError(f"Unsupported native filename: {name}")


def _source_unit(source: str, options: dict) -> str | None:
    if source in ENERGY_KEYS:
        return "MeV"
    if source.startswith("angles_cm_deg."):
        return "deg"
    if source.startswith("options."):
        option = options[source.split(".")[1]]
        if option["type"] in ("integer", "number"):
            return option.get("unit")
    return None


PHYSICAL_OPTION_FIELDS = {
    "woods_saxon_volume_real_depth_mev": ("v0", "MeV"),
    "woods_saxon_volume_absorption_depth_mev": ("w0", "MeV"),
    "woods_saxon_volume_real_reduced_radius_fm": ("r0", "fm"),
    "woods_saxon_volume_absorption_reduced_radius_fm": ("imag_r0", "fm"),
    "woods_saxon_volume_real_diffuseness_fm": ("a", "fm"),
    "woods_saxon_volume_absorption_diffuseness_fm": ("imag_a", "fm"),
    "woods_saxon_surface_real_depth_mev": ("surface_v0", "MeV"),
    "woods_saxon_surface_absorption_depth_mev": ("surface_w0", "MeV"),
    "woods_saxon_surface_reduced_radius_fm": ("surface_r0", "fm"),
    "woods_saxon_surface_diffuseness_fm": ("surface_a", "fm"),
    "woods_saxon_spin_orbit_real_depth_mev": ("spin_orbit_v0", "MeV"),
    "woods_saxon_spin_orbit_reduced_radius_fm": ("spin_orbit_r0", "fm"),
    "woods_saxon_spin_orbit_diffuseness_fm": ("spin_orbit_a", "fm"),
    "uniform_charge_target_reduced_radius_fm": ("target_coulomb_r0", "fm"),
}


def derived_option_order(derived):
    dependencies = {key: set(rule["operands"]) & derived.keys() for key, rule in derived.items()}
    try:
        return tuple(TopologicalSorter(dependencies).static_order())
    except CycleError as exc:
        raise CalculatorError(f"agent.derived: cyclic dependency: {' -> '.join(exc.args[1])}") from exc


def numeric_rules(agent, operation):
    permissions = agent.get("operations", {})
    return {
        key: rule
        for key, rule in agent.get("vary", {}).items()
        if operation in permissions.get(key, ("scan", "fit"))
    }


def editable_options(profile, agent):
    locked = (
        agent.get("fixed", {}).keys()
        | agent.get("derived", {}).keys()
        | {key for key, rules in agent.get("sources", {}).items() if any("request" in rule for rule in rules)}
    )
    permissions = agent.get("operations", {})
    return {
        key
        for key in profile["options"].keys() - locked
        if "manual" in permissions.get(key, () if key in agent.get("physical", {}) else ("manual",))
    }


def check_workspace_options(profile, supplied):
    if profile["schema_version"] == "1.1":
        locked = (supplied.keys() & profile["options"].keys()) - editable_options(
            profile, profile.get("agent", {})
        )
        if locked:
            raise CalculatorError(f"Options are locked against manual changes: {', '.join(sorted(locked))}")


def required_options(inp):
    return {name for name, spec in inp["options"].items() if spec["required"]} | {
        binding["source"][8:]
        for binding in inp["input"]["bindings"].values()
        if binding["source"].startswith("options.") and not binding.get("omit_if_missing")
    }


def default_angle_grid(profile):
    policy = profile.input["capabilities"].get("requested_grid")
    fixed = profile.output["checks"].get("grid")
    if policy:
        return AngleGrid.model_validate(policy["default"])
    if fixed and profile.output["angle"]["frame"] == "CM":
        scale = UNITS[profile.output["angle"]["unit"]][1]
        start, step = fixed["start"] * scale, fixed["step"] * scale
        stop = start + step * (profile.output["checks"]["exact_rows"] - 1)
        return AngleGrid(start=start, stop=min(stop, 180), step=step)
    return AngleGrid(start=0, stop=180, step=2)


def requested_grid_count(grid, policy):
    start, stop, step = (grid[key] for key in ("start", "stop", "step"))
    lo, hi = policy["min_angle"], policy["max_angle"]
    if not (lo <= start < stop <= hi) or policy.get("exclusive_edges") and (start == lo or stop == hi):
        raise CalculatorError(
            f"angles_cm_deg: grid endpoints must be within {lo:g}-{hi:g}°"
            + (" (edges excluded)" if policy.get("exclusive_edges") else "")
        )
    if not policy["min_step"] <= step <= policy["max_step"]:
        raise CalculatorError(f"angles_cm_deg.step: expected {policy['min_step']:g}-{policy['max_step']:g}°")
    intervals = (stop - start) / step
    if not math.isfinite(intervals) or intervals > policy["max_points"]:
        raise CalculatorError(f"angles_cm_deg: grid must have 2-{policy['max_points']} points")
    on_grid = math.isclose(intervals, round(intervals), rel_tol=0, abs_tol=1e-8)
    if policy["end"] == "inclusive" and not on_grid:
        raise CalculatorError("angles_cm_deg: step must divide the interval and include both endpoints")
    count = (round(intervals) if on_grid else math.floor(intervals)) + 1
    if not 2 <= count <= policy["max_points"]:
        raise CalculatorError(f"angles_cm_deg: grid must have 2-{policy['max_points']} points")
    return count


def _check_agent(profile: dict, agent=None) -> None:
    agent = agent if agent is not None else profile.get("agent")
    if agent is None:
        return
    specs = profile["options"]
    used = {
        binding["source"][8:]
        for binding in profile["input"]["bindings"].values()
        if binding["source"].startswith("options.")
    }
    starts, vary, mapping = agent.get("starts", []), agent.get("vary", {}), agent.get("physical", {})
    fixed, sources, discrete = (agent.get(field, {}) for field in ("fixed", "sources", "discrete"))
    derived, operations = (agent.get(field, {}) for field in ("derived", "operations"))
    declared = set(fixed) | set(sources) | set(discrete) | set(vary) | set(mapping)
    if profile["schema_version"] == "1.0" and (
        derived
        or operations
        or "allow_mixed_catalog" in agent
        or any(isinstance(value, dict) for value in mapping.values())
    ):
        raise CalculatorError("Extended agent declarations require input schema 1.1")
    if unknown := (operations.keys() | declared | derived.keys()) - used:
        raise CalculatorError(f"Undeclared or unbound agent options: {', '.join(sorted(unknown))}")
    if derived.keys() & declared:
        raise CalculatorError("Computed agent.derived options cannot have another source or operation")
    derived_option_order(derived)
    numerical = {key for key, spec in specs.items() if spec["type"] in ("number", "integer")}
    for key, rule in derived.items():
        if not {key, *rule["operands"]} <= numerical:
            raise CalculatorError(f"agent.derived.{key}: operands must be declared numerical options")
    for key, permissions in operations.items():
        if bool({"fit", "scan"} & set(permissions)) != (key in vary) or ("discrete" in permissions) != (
            key in discrete
        ):
            raise CalculatorError(
                f"agent.operations.{key}: scan/fit and discrete require matching bounds or choices"
            )
        if key in (fixed.keys() | derived.keys()) and set(permissions) - {"read"}:
            raise CalculatorError(f"agent.operations.{key}: the option is locked")
    if set(fixed) & (set(vary) | set(discrete) | set(mapping)) or set(discrete) & set(vary):
        raise CalculatorError("Fixed, discrete and continuous option modes must be consistent")
    if agent["mode"] == "named" and not starts and not discrete:
        raise CalculatorError("Named potential mode requires agent.starts or agent.discrete")
    if agent["mode"] != "parameters" and vary:
        raise CalculatorError("agent.vary requires parameters mode")
    if agent["mode"] == "fixed" and (len(starts) > 1 or discrete):
        raise CalculatorError("Fixed potential mode allows at most one start and no discrete options")
    if len({item["id"] for item in starts}) != len(starts):
        raise CalculatorError("Duplicate agent start ID")
    for scope in [*agent.get("applicability", []), *(item["when"] for item in starts if "when" in item)]:
        validate_scope(scope)
    for name, value in fixed.items():
        _check_option(name, specs[name], value)
    for name, values in discrete.items():
        for value in values:
            _check_option(name, specs[name], value)
    for name, rules in sources.items():
        for rule in rules:
            if "when" in rule:
                validate_scope(rule["when"])
                if rule["when"].get("projectile") not in {None, *profile["capabilities"]["projectiles"]}:
                    raise CalculatorError(
                        f"agent.sources.{name}: source projectile is not supported by the profile"
                    )
            if "value" in rule:
                _check_option(name, specs[name], rule["value"])
            if "request" in rule:
                source = rule["request"]
                valid = (
                    {"string"}
                    if source.endswith(".kind")
                    else {"number"}
                    if source in ENERGY_KEYS
                    else {"integer", "number"}
                )
                if specs[name]["type"] not in valid:
                    raise CalculatorError(f"agent.sources.{name}: incompatible request field {source}")
                if name in vary or name in discrete or name in fixed:
                    raise CalculatorError(
                        f"agent.sources.{name}: a reaction-derived option cannot be varied or fixed"
                    )
            if "model" in rule and name not in mapping:
                raise CalculatorError(f"agent.sources.{name}: a model source requires agent.physical")
    needed = (
        (required_options(profile) | vary.keys())
        - fixed.keys()
        - sources.keys()
        - discrete.keys()
        - derived.keys()
        - mapping.keys()
        - {name for name, spec in specs.items() if "default" in spec}
    )
    for start in starts or [{"id": "default", "options": {}}]:
        values = start["options"]
        if extra := values.keys() - specs.keys():
            raise CalculatorError(f"agent.starts.{start['id']}: unknown options {', '.join(sorted(extra))}")
        if missing := needed - values.keys():
            raise CalculatorError(
                f"agent.starts.{start['id']}: missing required options {', '.join(sorted(missing))}. "
                "Declare options.<name>.default, agent.sources, agent.fixed or agent.starts."
            )
        for key, value in values.items():
            if key in derived:
                raise CalculatorError(f"agent.starts.{start['id']}: {key} is computed")
            _check_option(key, specs[key], value)
            if key in fixed and fixed[key] != value:
                raise CalculatorError(f"agent.starts.{start['id']}: {key} overrides a fixed option")
    for key, rule in vary.items():
        spec = specs[key]
        if "unit" not in spec or spec["type"] != "number" or "choices" in spec:
            raise CalculatorError(
                f"agent.vary.{key}: expected a bound numerical option with a unit and no choices"
            )
        lower, upper, step = rule["min"], rule["max"], rule["step"]
        if not (
            spec.get("min", -math.inf) <= lower < upper <= spec.get("max", math.inf) and step <= upper - lower
        ):
            raise CalculatorError(f"agent.vary.{key}: invalid bounds or probe step")
        seed_values = [start["options"][key] for start in starts if key in start["options"]]
        seed_values.extend(rule["value"] for rule in sources.get(key, []) if "value" in rule)
        if "default" in spec:
            seed_values.append(spec["default"])
        for value in seed_values:
            if not lower <= value <= upper:
                raise CalculatorError(f"agent.vary.{key}: starting value is outside fit bounds")
    for key, physical in mapping.items():
        spec = specs[key]
        mapping_rule = physical if isinstance(physical, dict) else {"field": physical}
        field = mapping_rule["field"]
        if field not in PHYSICAL_OPTION_FIELDS:
            raise CalculatorError(f"agent.physical.{key}: unknown physical field {field}")
        source_unit = PHYSICAL_OPTION_FIELDS[field][1]
        unit = spec.get("unit")
        if spec["type"] != "number" or (
            unit != source_unit
            and (
                not isinstance(physical, dict)
                or unit not in UNITS
                or source_unit not in UNITS
                or UNITS[unit][0] != UNITS[source_unit][0]
            )
        ):
            raise CalculatorError(f"agent.physical.{key}: incompatible type or unit")
        if "radius" in mapping_rule and not field.endswith("reduced_radius_fm"):
            raise CalculatorError(f"agent.physical.{key}: radius requires a reduced-radius field")
        if "sign" in mapping_rule and not field.endswith("depth_mev"):
            raise CalculatorError(f"agent.physical.{key}: sign requires a depth field")
        if profile["schema_version"] == "1.1" and key in vary and key not in operations:
            raise CalculatorError(f"agent.physical.{key}: declare explicit scan or fit permission")
    for condition in agent.get("constraints", []):
        lhs, rhs = condition["left"], condition["right"]
        fields = (lhs, rhs) if isinstance(rhs, str) else (lhs,)
        if any(name not in specs or specs[name]["type"] not in {"number", "integer"} for name in fields):
            raise CalculatorError(f"agent.constraints.{lhs}: expected declared numerical options")
        if not set(fields) <= required_options(profile) | fixed.keys():
            raise CalculatorError(f"agent.constraints.{lhs}: constrained options cannot be omitted")
    for target in agent.get("targets", []):
        Nuclide.model_validate(target)
    if agent.get("energy_lab_min_mev", 0) > agent.get("energy_lab_max_mev", math.inf):
        raise CalculatorError("agent: invalid LAB energy interval")


def _check_pair(inp: dict, out: dict) -> None:
    if (inp["id"], inp["tested_version"]) != (out["calculator_id"], out["tested_version"]):
        raise CalculatorError(
            "Input and output descriptors refer to different calculator IDs or tested versions"
        )
    spec, options = inp["input"], inp["options"]
    for name, option in options.items():
        if "min" in option or "max" in option:
            if option["type"] not in ("integer", "number") or option.get("min", -math.inf) > option.get(
                "max", math.inf
            ):
                raise CalculatorError(f"options.{name}: invalid numeric range")
        if "precision" in option and option["type"] not in {"number", "integer"}:
            raise CalculatorError(f"options.{name}: precision requires a numerical option")
        for value in option.get("choices", []):
            _check_option(name, option, value, check_choices=False)
        if "default" in option:
            _check_option(name, option, option["default"])
    _check_agent(inp)
    requested_grid = inp["capabilities"]["angle_grid"] == "requested"
    policy = inp["capabilities"].get("requested_grid")
    checks = out["checks"]
    if policy is not None or "requested_grid" in checks:
        if not requested_grid or not policy or "requested_grid" not in checks or checks.get("exact_rows"):
            raise CalculatorError(
                "A requested grid policy requires requested input and matching requested output checks"
            )
        if out["angle"]["frame"] != "CM":
            raise CalculatorError("Output verified against angles_cm_deg must declare CM angles")
        default = AngleGrid.model_validate(policy["default"])
        if requested_grid_count(default.model_dump(), policy) < checks.get("min_rows", 1):
            raise CalculatorError("The default requested grid has too few output points")
        if {binding["source"] for binding in spec["bindings"].values()} & {
            f"angles_cm_deg.{key}" for key in ("start", "stop", "step")
        } != {f"angles_cm_deg.{key}" for key in ("start", "stop", "step")}:
            raise CalculatorError("The requested grid must bind start, stop and step")
    for field, binding in spec["bindings"].items():
        source = binding["source"]
        if source.startswith("options.") and source.split(".")[1] not in options:
            raise CalculatorError(f"{field}: undeclared source {source}")
        if source.startswith("angles_cm_deg.") and not requested_grid:
            raise CalculatorError(f"{field}: calculator-defined grid cannot use {source}")
        if binding.get("omit_if_missing") and (
            not source.startswith("options.")
            or options[source[8:]]["required"]
            or spec["format"] == "text"
            and inp["schema_version"] == "1.0"
        ):
            raise CalculatorError(
                f"{field}: omit_if_missing requires an optional field (text needs input schema 1.1)"
            )
        if binding.get("package_file") and (
            not source.startswith("options.")
            or options[source[8:]]["type"] != "string"
            or any(k in binding for k in ("map", "unit", "precision"))
        ):
            raise CalculatorError(f"{field}: a package file must bind a string option")
        if (
            "precision" in binding
            and _source_unit(source, options) is None
            and (
                source == "projectile.kind"
                or source.startswith("options.")
                and options[source[8:]]["type"] not in {"integer", "number"}
            )
        ):
            raise CalculatorError(f"{field}: precision requires a numerical source")
        if "unit" in binding:
            base = _source_unit(source, options)
            if base not in UNITS or UNITS[base][0] != UNITS[binding["unit"]][0]:
                raise CalculatorError(f"{field}: incompatible unit {binding['unit']} for {source}")
    if any(checks.get(key, 1) > MAX_OUTPUT_POINTS for key in ("exact_rows", "min_rows")):
        raise CalculatorError(f"Output point count exceeds {MAX_OUTPUT_POINTS}")
    if grid := out["checks"].get("grid"):
        high = math.pi if out["angle"]["unit"] == "rad" else 180
        last = grid["start"] + (out["checks"]["exact_rows"] - 1) * grid["step"]
        if not (0 <= grid["start"] <= last <= high + grid["absolute_tolerance"]):
            raise CalculatorError("Declared output grid is outside the angle range")
    if out["angle"]["column"] == out["value"]["column"]:
        raise CalculatorError("The angle and value columns must be distinct")
    if out["table"]["format"] == "json" and (out["schema_version"] != "1.2" or out["table"]["header"]):
        raise CalculatorError("JSON output requires schema 1.2 and header false")
    if out["table"].keys() & {"path", "match", "rows_path"} and out["table"]["format"] != "json":
        raise CalculatorError("Output table path and match require JSON")
    if ("match" in out["table"]) != ("rows_path" in out["table"]):
        raise CalculatorError("A JSON block selection requires both match and rows_path")
    if additional := out.get("additional_tables"):
        if (
            out["schema_version"] != "1.2"
            or out["selection"]["mode"] != "whole"
            or out["table"]["format"] != "json"
        ):
            raise CalculatorError("Additional tables require a whole JSON document under output schema 1.2")
        if len({item["id"] for item in additional}) != len(additional):
            raise CalculatorError("Duplicate additional table ID")
        for item in additional:
            if len({col["field"] for col in item["columns"]}) != len(item["columns"]):
                raise CalculatorError(f"Duplicate additional table column in {item['id']}")

    def check_field(field: str) -> str:
        if field not in spec["bindings"]:
            raise CalculatorError(f"Undeclared input field: {field}")
        return ""

    rendered = _substitute(spec, check_field)
    if spec["format"] == "text" and not spec["template"] and inp["launch"]["delivery"] != "argv":
        raise CalculatorError("A text stream or input file requires a non-empty template")
    if inp["launch"]["delivery"] == "argv" and (
        inp["schema_version"] == "1.0"
        or not any(isinstance(arg, dict) and "field" in arg for arg in inp["launch"]["argv"])
    ):
        raise CalculatorError(
            "Arguments-only delivery requires input schema 1.1 and a bound positional argument"
        )
    for arg in inp["launch"]["argv"]:
        if isinstance(arg, dict) and "field" in arg:
            if inp["schema_version"] == "1.0":
                raise CalculatorError("launch.argv field bindings require input schema 1.1")
            check_field(arg["field"])
            if spec["bindings"][arg["field"]].get("omit_if_missing"):
                raise CalculatorError("launch.argv cannot omit a positional argument")
    if spec["format"] == "text" and ("{{" in rendered or "}}" in rendered):
        raise CalculatorError("Malformed text template placeholder")
    input_name = inp["launch"].get("filename")
    output_name = out["source"].get("path")
    for name in (input_name, output_name):
        if name:
            _safe_native_path(name)
    if input_name and output_name and input_name.lower() == output_name.split("/")[0].lower():
        raise CalculatorError("Native input path conflicts with the output path")


class CalculatorRegistry:
    def __init__(self, path: Path | None = None, *, include_imported: bool = True):
        configured = os.environ.get("NRV_CALCULATOR_REGISTRY")
        path = (path or Path(configured or STORAGE_ROOT / "calculators.json")).expanduser().resolve()
        self.profiles: dict[str, Profile] = {}
        if configured or path != STORAGE_ROOT / "calculators.json" or path.exists():
            self._read_settings(path)
        if include_imported:
            from app.services.calculator_packages import installed_profiles

            for profile in installed_profiles():
                self.profiles.setdefault(profile.input["id"], profile)

        if SERVER:
            allowed = set(os.getenv("NRV_ALLOWED_CALCULATORS", "").split(","))
            self.profiles = {k: v for k, v in self.profiles.items() if k in allowed}

    def _read_settings(self, path: Path) -> None:
        settings = RegistrySettings.model_validate(_read_json(path))
        executables = {}
        for identifier, filename in settings.executables.items():
            if not PROFILE_ID.fullmatch(identifier):
                raise CalculatorError(f"Invalid executable ID: {identifier}")
            executable = (path.parent / Path(filename).expanduser()).resolve()
            if os.name == "nt" and executable.suffix.lower() not in {".exe", ".com"}:
                raise CalculatorError(f"Register a direct executable for {identifier}")
            executables[identifier] = executable
        for files in settings.profiles:
            inp = _descriptor(path.parent / files.input, "input")
            out = _descriptor(path.parent / files.output, "output")
            _check_pair(inp, out)
            identifier = inp["id"]
            if identifier in self.profiles:
                raise CalculatorError(f"Duplicate calculator ID: {identifier}")
            executable_id = inp["launch"]["executable_id"]
            if executable_id not in executables:
                raise CalculatorError(f"{identifier}: unregistered executable ID {executable_id}")
            examples = read_examples(inp.get("agent", {}), inp["options"], (path.parent / files.input).parent)
            self.profiles[identifier] = Profile(
                inp,
                out,
                executables[executable_id],
                files.timeout_seconds,
                resource_root=(path.parent / files.input).parent,
                examples=examples,
            )

    def get(self, identifier: str, revision: str | None = None) -> Profile:
        if revision is not None:
            current = self.profiles.get(identifier)
            if current and (
                current.revision == revision or not current.revision and current.fingerprint() == revision
            ):
                if not current.executable.is_file():
                    raise CalculatorError(f"Unavailable installed revision {revision} for {identifier}")
                return current
            from app.services.calculator_packages import installed_profiles

            try:
                candidates = installed_profiles(identifier, revision)
            except CalculatorError as exc:
                raise CalculatorError(
                    f"Unavailable installed revision {revision} for {identifier}: {exc}"
                ) from exc
            if not candidates or not candidates[0].executable.is_file():
                raise CalculatorError(f"Unavailable installed revision {revision} for {identifier}")
            return candidates[0]
        try:
            return self.profiles[identifier]
        except KeyError:
            raise CalculatorError(f"Unknown calculator profile: {identifier}") from None

    def calculate(
        self, request: CalculatorRequest | dict, *, cancel: Callable[[], bool] | None = None
    ) -> dict:
        request = CalculatorRequest.model_validate(request)
        profile = self.get(request.calculator_id, request.profile_revision)
        actual, native_input = prepare_single_input(profile, request)
        return _run(profile, actual, native_input, cancel)


def validate_profile_context(profile: Profile, request: CalculatorRequest):
    inp = profile.input
    context = request_context(request)
    agent = profile.effective_agent(context)
    if agent.get("applicability") and not any(applies(scope, context) for scope in agent["applicability"]):
        raise CalculatorError("Reaction is outside the calculator profile domain")
    if profile.compatibility and not applies(profile.compatibility.get("fixed_model_domain"), context):
        raise CalculatorError("Reaction is outside the domain of the fixed model constants in this package")
    if agent.get("targets") and request.target.model_dump() not in agent["targets"]:
        raise CalculatorError("Target is outside the calculator profile domain")
    if (
        not agent.get("energy_lab_min_mev", 0)
        <= request.energy_lab_mev
        <= agent.get("energy_lab_max_mev", math.inf)
    ):
        raise CalculatorError("LAB energy is outside the calculator profile domain")
    if request.projectile.kind not in inp["capabilities"]["projectiles"]:
        raise CalculatorError(f"Unsupported projectile: {request.projectile.kind}")
    return context, agent


def resolve_single_options(profile: Profile, request: CalculatorRequest) -> tuple[dict, dict]:
    check_workspace_options(profile.input, request.options)
    context, agent = validate_profile_context(profile, request)
    start = next((item for item in agent.get("starts", []) if applies(item.get("when"), context)), None)
    return option_sources(
        profile.input["options"], agent, profile.examples or {}, context, request.options, start=start
    )


def prepare_single_input(profile: Profile, request: CalculatorRequest) -> tuple[dict, str]:
    return prepare_input(profile, request, resolved=resolve_single_options(profile, request))


def prepare_input(profile: Profile, request: CalculatorRequest, *, resolved=None) -> tuple[dict, str]:
    context, agent = validate_profile_context(profile, request)
    caps, options, spec = (profile.input[key] for key in ("capabilities", "options", "input"))
    if caps["angle_grid"] == "requested":
        grid = request.angles_cm_deg or default_angle_grid(profile)
        if policy := caps.get("requested_grid"):
            count = requested_grid_count(grid.model_dump(), policy)
            if count < profile.output["checks"].get("min_rows", 1):
                raise CalculatorError("angles_cm_deg: grid has too few output points")
        request = request.model_copy(update={"angles_cm_deg": grid})
    elif request.angles_cm_deg is not None:
        raise CalculatorError("Profile defines its own grid; omit angles_cm_deg")
    unknown = request.options.keys() - options.keys()
    if unknown:
        raise CalculatorError(f"Unknown options: {', '.join(sorted(unknown))}")
    actual = request.model_dump(exclude_none=True)
    configured, origins = (
        resolved
        if resolved is not None
        else option_sources(options, agent, profile.examples or {}, context, request.options)
    )
    actual["options"] = enforce_options(
        configured, options, agent, required_options(profile.input) | agent.get("vary", {}).keys()
    )
    if profile.input["schema_version"] != "1.0" or agent.get("physical"):
        actual["option_provenance"] = {
            key: {
                "source": "fixed by profile"
                if key in agent.get("fixed", {})
                else "derived"
                if key in agent.get("derived", {})
                else origins.get(key),
                "unit": options[key].get("unit"),
                "supplied": configured.get(key),
                "effective": value,
            }
            for key, value in actual["options"].items()
        }
    if caps.get("requested_grid"):
        actual["expected_grid_rows"] = count
    binding_context = actual | context
    values = {}
    rounded_options = []
    for field, binding in spec["bindings"].items():
        source = binding["source"]
        if binding.get("omit_if_missing") and source[8:] not in actual["options"]:
            values[field] = OMIT
            continue
        value = lookup(binding_context, source)
        scale = 1
        if binding.get("package_file"):
            if not profile.package_root or not profile.resource_root:
                raise CalculatorError(f"{field}: package_files require an imported ZIP")
            path = package_path(profile.resource_root, value, label=field)
            value = "/package/" + path.relative_to(profile.package_root.resolve()).as_posix()
        if "map" in binding:
            key = json.dumps(value, ensure_ascii=False) if isinstance(value, bool) else str(value)
            if key not in binding["map"]:
                raise CalculatorError(f"{field}: no mapped value for {source}={key}")
            value = binding["map"][key]
        if "unit" in binding:
            unit = _source_unit(source, options)
            if unit != binding["unit"]:
                scale = UNITS[unit][1] / UNITS[binding["unit"]][1]
                value *= scale
            if not math.isfinite(value):
                raise CalculatorError(f"{field}: unit conversion overflows")
        if "precision" in binding:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise CalculatorError(f"{field}: cannot round a non-numerical value")
            value = round(float(value), binding["precision"])
            if value == 0:
                value = 0.0
            if source.startswith("options.") and "map" not in binding:
                name = source[8:]
                effective = value / scale if scale != 1 else value
                if (
                    options[name]["type"] == "integer"
                    and isinstance(effective, float)
                    and effective.is_integer()
                ):
                    effective = int(effective)
                rounded_options.append((name, effective))
        values[field] = value
    if rounded_options:
        effective = actual["options"] | dict(rounded_options)
        for option, value in rounded_options:
            check_effective_options(effective | {option: value}, options, agent)
    if "option_provenance" in actual:
        actual["native_fields"] = {key: value for key, value in values.items() if value is not OMIT}

    def get_field(field):
        value = values[field]
        if spec["format"] == "text" and isinstance(value, str) and any(ch in value for ch in "\r\n\x00"):
            raise CalculatorError(f"{field}: a text substitution must fit on one line")
        return value

    arguments = []
    launch = profile.input["launch"]
    for arg in launch["argv"]:
        if isinstance(arg, dict) and "field" in arg:
            value = values[arg["field"]]
            arg = json.dumps(value, ensure_ascii=False) if isinstance(value, bool) else str(value)
        if isinstance(arg, str) and "\x00" in arg:
            raise CalculatorError("launch.argv cannot contain NUL")
        arguments.append(arg)
    if arguments:
        actual["native_arguments"] = arguments
    if launch["delivery"] == "argv":
        return actual, ""
    return actual, _substitute(spec, get_field)


def native_input_digest(request: dict, body: str) -> str:
    digest = hashlib.sha256(body.encode())
    if "native_arguments" in request:
        digest.update(b"\0")
        digest.update(json.dumps(request["native_arguments"], ensure_ascii=False).encode())
    return digest.hexdigest()


def parse_output(out: dict, text: str, request: dict, *, document=None) -> list[dict]:
    # Внутри кавычек перевод строки может быть частью ячейки
    lines = text.splitlines(keepends=True)
    selection = out["selection"]
    if selection["mode"] == "single_marked_block":
        marker = selection["marker"]
        matches = [
            i
            for i, line in enumerate(lines)
            if line.lstrip().startswith(marker["line_prefix"]) and marker["contains_token"] in line.split()
        ]
        if len(matches) != 1:
            raise CalculatorError(f"Expected one marked output block, found {len(matches)}")
        start = matches[0]
        if energy := selection.get("energy_lab_mev"):
            try:
                found = _table_number(lines[start].split()[energy["token_position"] - 1])
            except (ValueError, IndexError) as exc:
                raise CalculatorError("Cannot read the energy from the output marker") from exc
            if abs(found - request["energy_lab_mev"]) > energy["absolute_tolerance_mev"]:
                raise CalculatorError(f"Output energy {found} MeV differs from the request")
        stop = len(lines)
        if "end_line" in selection:
            ends = [i for i in range(start + 1, stop) if lines[i].strip() == selection["end_line"]]
            if len(ends) != 1:
                raise CalculatorError(f"Expected one output block terminator, found {len(ends)}")
            stop = ends[0]
        lines = lines[start + 1 : stop]

    table = out["table"]
    if table["format"] == "json":
        rows = _json_output_rows(
            document if document is not None else _read_output_json("".join(lines)), table.get("path", "")
        )
        if "match" in table:
            matches = [
                row
                for row in rows
                if isinstance(row, dict)
                and all(
                    _matches_output_value(row.get(field), rule, request)
                    for field, rule in table["match"].items()
                )
            ]
            if len(matches) != 1:
                raise CalculatorError(f"Expected one matching JSON output block, found {len(matches)}")
            rows = _json_output_rows(matches[0], table["rows_path"])
        columns = [out[axis]["column"] for axis in ("angle", "value")]
        keys = [column["name"] if "name" in column else column["position"] - 1 for column in columns]
        return _points(rows, *keys, out, request)
    rows = _table_rows(lines, table)
    try:
        header = [item.strip() for item in next(rows, [])] if table["header"] else []
        if len(set(header)) != len(header):
            raise CalculatorError("Duplicate output table column names")
        x, y = (_column(out[axis]["column"], header) for axis in ("angle", "value"))
        if x == y:
            raise CalculatorError("The angle and value columns must be distinct")
        return _points(rows, x, y, out, request)
    except csv.Error as exc:
        raise CalculatorError(f"Malformed CSV output: {exc}") from exc


def _table_rows(lines: list[str], table: dict):
    source = iter(lines)
    comment = table.get("comment_prefix")
    for line in source:
        if not line.strip() or (comment and line.lstrip().startswith(comment)):
            continue
        if table["format"] == "csv":
            yield next(csv.reader(chain((line,), source), delimiter=table["delimiter"], strict=True))
        else:
            yield line.split()


def _column(column: dict, header: list[str]) -> int:
    if "name" in column:
        if column["name"] not in header:
            raise CalculatorError(f"Missing output column: {column['name']}")
        return header.index(column["name"])
    index = column["position"] - 1
    if header and index >= len(header):
        raise CalculatorError(f"Missing output column at position {index + 1}")
    return index


def _read_output_json(text: str):
    try:
        return json.loads(
            text, object_pairs_hook=_unique_pairs, parse_float=_finite_float, parse_constant=_finite_float
        )
    except ValueError as exc:
        raise CalculatorError(f"Cannot decode JSON output: {exc}") from exc


def _matches_output_value(actual, rule, request):
    expected = lookup(request, rule["request"]) if "request" in rule else rule["value"]
    if type(expected) in (float, int):
        return type(actual) in (float, int) and math.isclose(
            actual, expected, rel_tol=0, abs_tol=rule.get("absolute_tolerance", 0)
        )
    return type(expected) is type(actual) and actual == expected


def _json_output_rows(rows, pointer: str):
    try:
        for token in pointer.split("/")[1:]:
            token = token.replace("~1", "/").replace("~0", "~")
            rows = (
                rows[int(token)]
                if isinstance(rows, list) and re.fullmatch(r"0|[1-9][0-9]*", token)
                else rows[token]
            )
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise CalculatorError(f"Cannot read JSON output table {pointer}: {exc}") from exc
    if not isinstance(rows, list):
        raise CalculatorError(f"JSON output table {pointer} must be an array of rows")
    return rows


def _additional_output_tables(out, document):
    tables = []
    for spec in out.get("additional_tables", []):
        rows = _json_output_rows(document, spec["path"])
        if not rows or len(rows) > 5000:
            raise CalculatorError(f"{spec['id']}: additional table must contain 1-5000 rows")
        try:
            values = [[_table_number(row[column["field"]]) for column in spec["columns"]] for row in rows]
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            raise CalculatorError(f"{spec['id']}: invalid additional table row: {exc}") from exc
        tables.append({key: spec[key] for key in ("id", "label", "columns")} | {"rows": values})
    return tables


def _table_number(value: str | float) -> float:
    if isinstance(value, str):
        value = value.replace("D", "E").replace("d", "e")
    if type(value) not in (str, float, int):
        raise ValueError("Expected a numeric table cell")
    return _finite_float(value)


def _points(rows, x: str | int, y: str | int, out: dict, request: dict) -> list[dict]:
    rules = out["checks"]
    fixed = rules.get("grid")
    expected_rows = rules.get("exact_rows")
    if tolerance := rules.get("requested_grid"):
        grid = request.get("angles_cm_deg")
        if not grid:
            raise CalculatorError("Missing accepted grid for requested output validation")
        scale = 1 / UNITS[out["angle"]["unit"]][1]
        expected_rows = request.get("expected_grid_rows")
        if expected_rows is None:
            expected_rows = math.floor((grid["stop"] - grid["start"]) / grid["step"] + 1e-8) + 1
        fixed = {
            "start": grid["start"] * scale,
            "step": grid["step"] * scale,
            "absolute_tolerance": tolerance["absolute_tolerance"],
        }
    high = math.pi if out["angle"]["unit"] == "rad" else 180
    points = []
    previous = -1
    for i, row in enumerate(rows):
        if i >= min(expected_rows if expected_rows is not None else MAX_OUTPUT_POINTS, MAX_OUTPUT_POINTS):
            raise CalculatorError("Unexpected output row count: too many points")
        try:
            angle, value = _table_number(row[x]), _table_number(row[y])
        except (ValueError, IndexError, KeyError, TypeError, OverflowError) as exc:
            raise CalculatorError(f"Cannot read angle and value in output row {i + 1}") from exc
        if not (0 <= angle <= high and angle > previous and value >= 0):
            raise CalculatorError(f"Invalid point in output row {i + 1}")
        if fixed and abs(angle - (fixed["start"] + i * fixed["step"])) > fixed["absolute_tolerance"]:
            raise CalculatorError(f"Output angle differs from the declared grid in row {i + 1}")
        points.append({"angle": angle, "value": value})
        previous = angle
    count = len(points)
    if count < rules.get("min_rows", 1) or expected_rows is not None and count != expected_rows:
        raise CalculatorError(
            f"Unexpected output row count: {count}"
            + (f"; expected {expected_rows}" if expected_rows is not None else "")
        )
    return points


def _run(profile: Profile, request: dict, native_input: str, cancel: Callable[[], bool] | None) -> dict:
    run_id = f"calculator-{uuid4().hex}"
    run_dir = private(RUNS_ROOT) / run_id
    work = run_dir / "work"
    launch, out = profile.input["launch"], profile.output
    executable_input = work / launch["filename"] if launch["delivery"] == "file" else run_dir / "stdin.txt"
    artifacts = dict(
        input=executable_input,
        request=run_dir / "request.json",
        stdout=run_dir / "stdout.txt",
        stderr=run_dir / "stderr.txt",
        exit_code=run_dir / "exit-code.txt",
    )

    def artifact_links():
        return {
            role: f"/api/modules/runs/{run_id}/files/{path.relative_to(run_dir).as_posix()}"
            for role, path in artifacts.items()
            if path.is_file()
        }

    try:
        if not profile.executable.is_file():
            raise CalculatorError(f"Executable is missing: {launch['executable_id']}")
        work.mkdir(parents=True)
        executable_input.write_bytes(native_input.encode("utf-8"))
        artifacts["request"].write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        if profile.package_root:
            from app.services.calculator_container import run_imported

            native_output = run_imported(
                profile, work, executable_input, request.get("native_arguments", []), cancel
            )
        else:
            args = [
                str(profile.executable),
                *(
                    str(executable_input) if isinstance(arg, dict) else arg
                    for arg in request.get("native_arguments", [])
                ),
            ]
            stdin = executable_input if launch["delivery"] == "stdin" else None
            _execute(args, work, stdin, profile.timeout, cancel)
            native_output = (
                _path_in(work.resolve(), out["source"]["path"])
                if out["source"]["kind"] == "file"
                else run_dir / "stdout.txt"
            )
        if not native_output.is_file():
            raise CalculatorError("Missing calculator output file")
        artifacts["output"] = native_output
        output_text = native_output.read_text(encoding="utf-8-sig")
        document = _read_output_json(output_text) if out.get("additional_tables") else None
        points = parse_output(out, output_text, request, document=document)
        extra = _additional_output_tables(out, document)
    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        suffix = f" (run {run_id})" if run_dir.exists() else ""
        raise CalculatorRunError(f"{exc}{suffix}", run_id if suffix else None, artifact_links()) from exc
    angle = {key: out["angle"][key] for key in ("unit", "frame")}
    value = {key: out["value"][key] for key in ("unit", "quantity", "frame") if key in out["value"]}
    return {
        "run_id": run_id,
        "calculator_id": request["calculator_id"],
        "label": profile.input["label"],
        "reaction": request["reaction"],
        "tested_version": profile.input["tested_version"],
        "input": request,
        "points": points,
        "angle": angle,
        "value": value,
        "artifacts": artifact_links(),
        "additional_tables": extra,
    }


def _execute(
    args: list[str],
    work: Path,
    stdin_path: Path | None,
    timeout: float,
    cancel: Callable[[], bool] | None,
    *,
    capture_dir: Path | None = None,
    capture_limits: tuple[int, int] | None = None,
) -> None:
    if cancel and cancel():
        raise InterruptedError("Calculator run cancelled")
    directory = capture_dir or work.parent
    input_stream = stdin_path.open("rb") if stdin_path else None
    try:
        with (directory / "stdout.txt").open("wb") as stdout, (directory / "stderr.txt").open("wb") as stderr:

            def check_capture_size():
                if capture_limits and any(
                    os.fstat(stream.fileno()).st_size > limit
                    for stream, limit in zip((stdout, stderr), capture_limits)
                ):
                    raise CalculatorError("Calculator runner output exceeds its capture limit")

            from app.services.fit_core import launch

            process = launch(
                subprocess.Popen,
                args,
                cwd=work,
                shell=False,
                stdin=input_stream or subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                start_new_session=os.name != "nt",
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            try:
                with owned_calculation(process):
                    deadline = time.monotonic() + timeout
                    while process.poll() is None:
                        check_capture_size()
                        if cancel and cancel():
                            raise InterruptedError("Calculator run cancelled")
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise CalculatorError(f"Calculator timed out after {timeout:g} seconds")
                        with suppress(subprocess.TimeoutExpired):
                            process.wait(
                                timeout=min(remaining, 0.1) if cancel or capture_limits else remaining
                            )
                    check_capture_size()
            finally:
                if os.name != "nt":
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                if process.poll() is None:
                    process.kill()
                process.wait()
                (directory / "exit-code.txt").write_text(f"{process.returncode}\n", encoding="ascii")
    finally:
        if input_stream:
            input_stream.close()
    if process.returncode:
        raise CalculatorError(f"Calculator exited with code {process.returncode}; see stderr.txt")
