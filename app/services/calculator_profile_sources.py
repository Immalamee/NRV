"""Resolve declared potential inputs and package-scoped constants without inference."""
from __future__ import annotations

import math
import operator
import re
from pathlib import Path
from typing import Any

OPERATORS = {"lt":operator.lt, "le":operator.le, "eq":operator.eq, "ne":operator.ne,
             "ge":operator.ge, "gt":operator.gt}
ENERGY_KEYS = ("energy_lab_mev", "energy_cm_mev", "energy_per_nucleon_mev")


def request_context(request) -> dict:
    projectile = request.projectile.model_dump()
    target = request.target.model_dump()
    for particle in (projectile, target):
        particle["n"] = particle["a"] - particle["z"]
    lab = request.energy_lab_mev
    return {"projectile": projectile, "target": target, "energy_lab_mev": lab,
            "energy_cm_mev": lab * target["a"] / (target["a"] + projectile["a"]),
            "energy_per_nucleon_mev": lab / projectile["a"]}


def lookup(value, field):
    for part in field.split("."):
        value = value[part]
    return value


def applies(scope, context) -> bool:
    scope = scope or {}
    energy = context["energy_lab_mev"]
    return (("projectile" not in scope or scope["projectile"] == context["projectile"]["kind"])
            and ("target" not in scope or all(context["target"][key] == value for key, value in scope["target"].items()))
            and ("energy_lab_mev" not in scope or math.isclose(energy, scope["energy_lab_mev"], abs_tol=0.005))
            and scope.get("energy_lab_min_mev", 0) <= energy <= scope.get("energy_lab_max_mev", math.inf))


def validate_scope(scope) -> None:
    from app.services.calculator_adapter import CalculatorError, Nuclide
    if "target" in scope:
        Nuclide.model_validate(scope["target"])
    lo, hi = scope.get("energy_lab_min_mev", 0), scope.get("energy_lab_max_mev", math.inf)
    if lo > hi or any(scope.get(field, 1) <= 0 for field in ENERGY_KEYS[:1] + ("energy_lab_min_mev","energy_lab_max_mev")):
        raise CalculatorError("Invalid reaction energy scope")
    if "energy_lab_mev" in scope and not lo <= scope["energy_lab_mev"] <= hi:
        raise CalculatorError("Exact energy is outside its reaction scope")


def package_path(root: Path, value: str, *, label: str) -> Path:
    from app.services.calculator_adapter import CalculatorError
    parts = value.split("/")
    if (any(not piece or piece in {".", ".."} or re.search(r'[<>:"\\|?*\x00-\x1f]', piece) for piece in parts)
            or not (path := root.joinpath(*parts).resolve()).is_relative_to(root.resolve()) or not path.is_file()):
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
                raise CalculatorError(f"agent.sources.{option}: a non-portable example needs a reaction scope")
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
                raise CalculatorError(f"agent.sources.{option}: missing example value {relative}{pointer}") from exc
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


def option_sources(options, agent, examples, context, supplied) -> tuple[dict, dict]:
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
                from app.services.calculator_adapter import PHYSICAL_OPTION_FIELDS
                from app.services.nuclear_utils import SYMBOL_BY_Z
                from app.services.omp_presets import choose_preset

                if preset is None:
                    particles = ["n" if p["z"] == 0 else f"{SYMBOL_BY_Z[p['z']]}-{p['a']}"
                                 for p in (context["projectile"], context["target"])]
                    preset = choose_preset(*particles, context["energy_lab_mev"])
                key, _ = PHYSICAL_OPTION_FIELDS[agent["physical"][name]]
                if key not in preset:
                    continue
                values[name], origins[name] = preset[key], f"NRV model:{preset['id']}/{key}"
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
    return values, origins


def enforce_options(values, options, agent, needed):
    from app.services.calculator_adapter import CalculatorError, _check_option
    actual = values | agent.get("fixed", {})
    missing = needed - actual.keys()
    if missing:
        fields = ", ".join(sorted(missing))
        raise CalculatorError(f"Missing required option: {fields}. Declare options.<name>.default, agent.sources, agent.fixed or agent.starts.")
    for name, spec in options.items():
        if name not in actual:
            continue
        _check_option(name, spec, actual[name])
        if "precision" in spec:
            value = float(actual[name]) if spec["type"] == "number" else actual[name]
            actual[name] = round(value, spec["precision"])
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
