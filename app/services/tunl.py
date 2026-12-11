"""Если ядра нет в локальной выборке TUNL, это ещё не означает, что у него нет уровней"""

import hashlib
import json
import math
from urllib.parse import urlparse

from app.config import APP_ROOT, STORAGE_ROOT
from app.services.nuclear_utils import parse_nucleus

IMPORT_ROOT = STORAGE_ROOT / "external" / "tunl"


def validate_import(payload: dict) -> dict:
    nucleus = parse_nucleus(str(payload.get("notation", "")))
    if not nucleus or not 2 <= nucleus.a <= 20:
        raise ValueError("TUNL import requires a light nuclide with 2 <= A <= 20")
    if (
        not payload.get("version")
        or urlparse(str(payload.get("source_url", ""))).hostname != "nucldata.tunl.duke.edu"
    ):
        raise ValueError("TUNL version and official source URL are required")
    levels = payload.get("levels")
    if not isinstance(levels, list) or not 1 <= len(levels) <= 10000:
        raise ValueError("Expected 1..10000 explicitly evaluated levels")
    for row in levels:
        energy = row.get("energy_keV")
        if not isinstance(energy, (float, int)) or not math.isfinite(energy) or energy < 0:
            raise ValueError("Level energy must be finite nonnegative keV")
        if row.get("uncertainty_keV") is not None and (
            not math.isfinite(float(row["uncertainty_keV"])) or float(row["uncertainty_keV"]) < 0
        ):
            raise ValueError("Invalid level uncertainty")
    result = dict(payload, notation=nucleus.normalized, source="TUNL")
    result["sha256"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return result


def import_evaluation(payload: dict) -> dict:
    result = validate_import(payload)
    IMPORT_ROOT.mkdir(parents=True, exist_ok=True)
    path = IMPORT_ROOT / f"{result['notation']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)
    return result


def bundle(notation: str) -> dict:
    nucleus = parse_nucleus(notation)
    if not nucleus:
        raise ValueError("Unknown nuclide")
    paths = [IMPORT_ROOT / f"{nucleus.normalized}.json"]
    if nucleus.normalized == "C-12":
        paths.append(APP_ROOT / "reference_data" / "tunl_c12_2017.json")
    for path in paths:
        if path.is_file():
            result = validate_import(json.loads(path.read_text(encoding="utf8")))
            result.update(available=True, cache_status="local-import")
            return result
    return {
        "source": "TUNL",
        "notation": nucleus.normalized,
        "available": False,
        "levels": [],
        "reason": "No versioned local evaluation imported for this nuclide",
    }
