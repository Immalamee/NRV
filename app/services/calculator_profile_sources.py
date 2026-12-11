"""Источники параметров и константы задаются в описании пакета"""

from __future__ import annotations

import math
import operator
import re
from pathlib import Path

OPERATORS = {
    "lt": operator.lt,
    "le": operator.le,
    "eq": operator.eq,
    "ne": operator.ne,
    "ge": operator.ge,
    "gt": operator.gt,
}
ENERGY_KEYS = ("energy_lab_mev", "energy_cm_mev", "energy_per_nucleon_mev")
DERIVATIONS = {
    "sum": operator.add,
    "difference": operator.sub,
    "product": operator.mul,
    "quotient": operator.truediv,
    "min": min,
    "max": max,
}


def catalog_option(mapping, option, payload, context):
    from app.services.calculator_adapter import PHYSICAL_OPTION_FIELDS, UNITS

    rule = mapping if isinstance(mapping, dict) else {"field": mapping}
    field = rule["field"]
    key, unit = PHYSICAL_OPTION_FIELDS[field]
    if payload.get("potential_mode", "woods_saxon") != "woods_saxon":
        raise ValueError("The catalog potential is not Woods-Saxon")
    if "_volume_" in field:
        form = "imaginary_form" if "_absorption_" in field else "real_form"
        if payload.get(form, "superposition") not in {"volume", "superposition"}:
            raise ValueError(f"{key} does not describe a volume Woods-Saxon component")
    elif "_surface_" in field and "_depth_" in field:
        form = "imaginary_form" if "_absorption_" in field else "real_form"
        if payload.get(form, "superposition") not in {"surface", "superposition"}:
            raise ValueError(f"{key} does not describe a surface Woods-Saxon component")
    value = payload.get(key)
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"Missing compatible positive-convention value for {key}")
    radius = rule.get("radius", "reduced")
    if radius in {"target", "sum"}:
        factor = context["target"]["a"] ** (1 / 3)
        if radius == "sum":
            factor += context["projectile"]["a"] ** (1 / 3)
        value *= factor
    if option["unit"] != unit:
        value *= UNITS[unit][1] / UNITS[option["unit"]][1]
    return value * rule.get("sign", 1), key


def request_context(request) -> dict:
    projectile = request.projectile.model_dump()
    target = request.target.model_dump()
    for particle in (projectile, target):
        particle["n"] = particle["a"] - particle["z"]
    lab = request.energy_lab_mev
    return {
        "projectile": projectile,
        "target": target,
        "energy_lab_mev": lab,
        "energy_cm_mev": lab * target["a"] / (target["a"] + projectile["a"]),
        "energy_per_nucleon_mev": lab / projectile["a"],
    }


def lookup(value, field):
    for part in field.split("."):
        value = value[part]
    return value


def applies(scope, context) -> bool:
    scope = scope or {}
    energy = context["energy_lab_mev"]
    return (
        ("projectile" not in scope or scope["projectile"] == context["projectile"]["kind"])
        and (
            "target" not in scope
            or all(context["target"][key] == value for key, value in scope["target"].items())
        )
        and ("energy_lab_mev" not in scope or math.isclose(energy, scope["energy_lab_mev"], abs_tol=0.005))
        and scope.get("energy_lab_min_mev", 0) <= energy <= scope.get("energy_lab_max_mev", math.inf)
    )


def validate_scope(scope) -> None:
    from app.services.calculator_adapter import CalculatorError, Nuclide

    if "target" in scope:
        Nuclide.model_validate(scope["target"])
    lo, hi = scope.get("energy_lab_min_mev", 0), scope.get("energy_lab_max_mev", math.inf)
    if lo > hi or any(
        scope.get(field, 1) <= 0 for field in ENERGY_KEYS[:1] + ("energy_lab_min_mev", "energy_lab_max_mev")
    ):
        raise CalculatorError("Invalid reaction energy scope")
    if "energy_lab_mev" in scope and not lo <= scope["energy_lab_mev"] <= hi:
        raise CalculatorError("Exact energy is outside its reaction scope")


def package_path(root: Path, value: str, *, label: str) -> Path:
    from app.services.calculator_adapter import CalculatorError

    parts = value.split("/")
    if (
        any(not piece or piece in {".", ".."} or re.search(r'[<>:"\\|?*\x00-\x1f]', piece) for piece in parts)
        or not (path := root.joinpath(*parts).resolve()).is_relative_to(root.resolve())
        or not path.is_file()
    ):
        raise CalculatorError(f"Missing or invalid {label}: {value}")
    return path


def read_examples(agent, options, root: Path | None, allowed_files=()) -> dict:
    from app.services.calculator_adapter import CalculatorError, _check_option, _read_json

    result, cache = {}, {}
    file_options = dict(allowed_files)
    for option, rules in agent.get("sources", {}).items():
        for index, rule in enumerate(rules):
            if "example" not in rule:
                continue
            if root is None:
                raise CalculatorError(f"agent.sources.{option}: example requires a package location")
            source = rule["example"]
            if not source["portable"] and not rule.get("when"):
                raise CalculatorError(
                    f"agent.sources.{option}: a non-portable example needs a reaction scope"
                )
            relative, pointer = source["file"], source["pointer"]
            if relative not in cache:
                path = package_path(root, relative, label=f"example for {option}")
                if path.stat().st_size > 1 << 20:
                    raise CalculatorError(f"agent.sources.{option}: example exceeds the metadata size limit")
                cache[relative] = _read_json(path)
            value = cache[relative]
            try:
                for part in pointer[1:].split("/"):
                    part = part.replace("~1", "/").replace("~0", "~")
                    if isinstance(value, list) and not re.fullmatch(r"0|[1-9][0-9]*", part):
                        raise ValueError(part)
                    value = value[int(part)] if isinstance(value, list) else value[part]
            except (KeyError, ValueError, TypeError, IndexError) as exc:
                raise CalculatorError(
                    f"agent.sources.{option}: missing example value {relative}{pointer}"
                ) from exc
            _check_option(option, options[option], value)
            limits = agent.get("vary", {}).get(option)
            if limits and not limits["min"] <= value <= limits["max"]:
                raise CalculatorError(f"agent.sources.{option}: example value is outside fit bounds")
            if option in file_options:
                package_path(root, value, label=f"potential file for {option}")
            result[f"{option}:{index}"] = value
    if root is not None:
        for option, values in file_options.items():
            for value in values:
                package_path(root, value, label=f"potential file for {option}")
    return result


def reference_options(options, agent, context, missing):
    from app.services.calculator_adapter import _check_option
    from app.services.global_omp import evaluate_global_omp, list_global_omp_candidates
    from app.services.nuclear_utils import SYMBOL_BY_Z
    from app.services.ripl4 import RIPL4Error

    projectile, target = (
        "n" if p["z"] == 0 else f"{SYMBOL_BY_Z[p['z']]}-{p['a']}"
        for p in (context["projectile"], context["target"])
    )
    energy = context["energy_lab_mev"]
    catalog = list_global_omp_candidates(projectile, target, energy, limit=30, include_external=False)
    best = {}
    for entry in catalog["items"]:
        if (
            entry.get("hard_incompatible")
            or entry.get("projectile_match") is False
            or entry.get("applicability_match") == "projectile_analogue"
            or entry.get("adapter_status") not in {"native", "adapted"}
            or not str(entry.get("calculation_kind", "")).startswith(("published", "verified_reference"))
        ):
            continue
        try:
            result = evaluate_global_omp(entry["id"], projectile, target, energy, preview_points=0)
        except (ValueError, RIPL4Error):
            continue
        compatible = {}
        for name in sorted(missing):
            try:
                value, key = catalog_option(
                    agent["physical"][name], options[name], result["payload"], context
                )
                _check_option(name, options[name], value)
                vary = agent.get("vary", {}).get(name)
                if vary and not vary["min"] <= value <= vary["max"]:
                    continue
            except ValueError:
                continue
            compatible[name] = (value, f"catalog:{entry['id']}/{key}", entry["name"])
        if len(compatible) > len(best):
            best = compatible
            if best.keys() == missing:
                break
    return best


def option_sources(options, agent, examples, context, supplied, *, start=None) -> tuple[dict, dict]:
    values, origins = {}, {}
    preset = None
    for name, spec in options.items():
        for index, rule in enumerate(agent.get("sources", {}).get(name, [])):
            if not applies(rule.get("when"), context):
                continue
            if "value" in rule:
                values[name], origins[name] = rule["value"], "reaction source"
            elif "request" in rule:
                values[name], origins[name] = lookup(context, rule["request"]), f"request:{rule['request']}"
            elif "model" in rule:
                from app.services.nuclear_utils import SYMBOL_BY_Z
                from app.services.omp_presets import choose_preset

                if preset is None:
                    particles = [
                        "n" if p["z"] == 0 else f"{SYMBOL_BY_Z[p['z']]}-{p['a']}"
                        for p in (context["projectile"], context["target"])
                    ]
                    preset = choose_preset(*particles, context["energy_lab_mev"])
                try:
                    value, key = catalog_option(agent["physical"][name], spec, preset, context)
                except ValueError:
                    continue
                values[name], origins[name] = value, f"NRV model:{preset['id']}/{key}"
            else:
                example = rule["example"]
                values[name] = examples[f"{name}:{index}"]
                origins[name] = f"example:{example['file']}#{example['pointer']}"
            break
        if name not in values and "default" in spec:
            values[name], origins[name] = spec["default"], "profile default"
    for name, value in supplied.items():
        if not origins.get(name, "").startswith("request:"):
            values[name], origins[name] = value, "workspace"
    if start:
        for name, value in start["options"].items():
            if name not in supplied and not origins.get(name, "").startswith("request:"):
                values[name], origins[name] = value, f"profile start:{start['id']}"
    missing = agent.get("physical", {}).keys() - values.keys()
    if missing:
        for name, (value, source, label) in reference_options(options, agent, context, missing).items():
            values[name], origins[name] = value, f"{source} ({label})"
    return values, origins


def enforce_options(values, options, agent, needed):
    from app.services.calculator_adapter import CalculatorError, _check_option, derived_option_order

    actual = values | agent.get("fixed", {})
    derived = agent.get("derived", {})
    operands = {name for rule in derived.values() for name in rule["operands"]}
    missing = (needed | operands) - actual.keys() - derived.keys()
    if missing:
        fields = ", ".join(sorted(missing))
        raise CalculatorError(
            f"Missing required option: {fields}. Declare options.<name>.default, agent.sources, agent.fixed or agent.starts."
        )
    for name, spec in options.items():
        if name not in actual or name in derived:
            continue
        _check_option(name, spec, actual[name])
        if "precision" in spec:
            value = float(actual[name]) if spec["type"] == "number" else actual[name]
            actual[name] = round(value, spec["precision"])
            if actual[name] == 0 and spec["type"] == "number":
                actual[name] = 0.0
    for name in derived_option_order(derived):
        rule, spec = derived[name], options[name]
        try:
            value = DERIVATIONS[rule["op"]](*(actual[key] for key in rule["operands"]))
            _check_option(name, spec, value)
        except (ValueError, ArithmeticError, TypeError) as exc:
            raise CalculatorError(f"agent.derived.{name}: {exc}") from exc
        actual[name] = round(value, spec["precision"]) if "precision" in spec else value
        if actual[name] == 0 and spec["type"] == "number" and "precision" in spec:
            actual[name] = 0.0
    check_effective_options(actual, options, agent)
    return actual


def check_effective_options(actual, options, agent):
    from app.services.calculator_adapter import CalculatorError, _check_option

    for name, spec in options.items():
        if name not in actual:
            continue
        _check_option(name, spec, actual[name])
        if name in agent.get("vary", {}):
            rule = agent["vary"][name]
            if not rule["min"] <= actual[name] <= rule["max"]:
                raise CalculatorError(f"options.{name}: outside the declared agent bounds")
    for condition in agent.get("constraints", []):
        lhs, rhs = condition["left"], condition["right"]
        right = actual[rhs] if isinstance(rhs, str) else rhs
        if not OPERATORS[condition["op"]](actual[lhs], right):
            raise CalculatorError(f"options.{lhs}: constraint {condition['op']} {rhs} is not satisfied")
