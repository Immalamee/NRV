"""Для карты нужны только основные состояния из NUBASE2020"""

from functools import lru_cache
import hashlib
import json
import re
from app.config import STORAGE_ROOT

PREFERRED_SOURCE = STORAGE_ROOT / "external/nubase2020/nubase_4.mas20.txt"
SOURCE_PATH = PREFERRED_SOURCE
SCHEMA = 9
NRV1_MAP_PATH = SOURCE_PATH.parent.parent / "nrv1/decay_map.json"
ALIASES = {
    "A": "alpha",
    "ALPHA": "alpha",
    "B-": "beta-minus",
    "BETA-": "beta-minus",
    "B+": "beta-plus",
    "BETA+": "beta-plus",
    "EC": "beta-plus",
    "SF": "sf",
    "IT": "it",
    "T": "triton",
    "P": "proton",
    "2P": "two-proton",
    "N": "neutron",
    "2N": "two-neutron",
    "2B-": "other",
    "2B+": "other",
    "2EC": "other",
    "EC+B+": "beta-plus",
    "E+": "beta-plus",
    "3N": "other",
    "3P": "other",
}


def category(mode):
    token = str(mode).strip().upper().replace("Β", "B").replace("−", "-").replace("Α", "A")
    if token in ALIASES:
        return ALIASES[token]
    if re.fullmatch(r"\d+[A-Z][A-Z]?(?:\+\d+[A-Z][A-Z]?)?", token):
        return "other"
    return ALIASES.get(token, "unknown")


def parent_modes(modes):
    # Запаздывающие частицы уже учтены в доле β-распада
    return [m for m in modes if not m.get("secondary") and m.get("branch_pct") != 0]


def observed(mode):
    return not mode.get("possible", False)


def has_confirmed_fraction(mode):
    pct = mode.get("branch_pct")
    return not mode.get("estimated") and pct is not None and 0 < pct <= 100


def classify(stable, modes):
    if stable is True:
        conflicting = any(observed(m) for m in modes)
        return None, "stable", "conflicting_stability" if conflicting else None

    parent = [m for m in parent_modes(modes) if observed(m)]
    if not parent:
        return None, "unknown", "uncertain_decay" if modes else "missing_decay"
    if all(category(m["mode"]) == "unknown" for m in parent):
        return None, "unknown", "unrecognized_decay"

    ranked = sorted(
        (m for m in parent if has_confirmed_fraction(m)),
        key=lambda m: m["branch_pct"],
        reverse=True,
    )
    if (
        len(parent) == 1
        and parent[0].get("branch_pct") is None
        and (not parent[0].get("estimated") or parent[0].get("intensity_unknown"))
    ):
        primary = parent[0]
    elif len(ranked) == len(parent):
        if len(ranked) > 1 and ranked[0]["branch_pct"] == ranked[1]["branch_pct"]:
            return None, "unknown", "mixed_no_primary"
        primary = ranked[0]
    elif ranked and ranked[0]["branch_pct"] > 50 and sum(m["branch_pct"] for m in ranked) <= 100.1:
        # Если на ветвь приходится больше половины распадов, остальные доли можно не знать
        primary = ranked[0]
    else:
        uncertain = any(
            m.get("estimated") or m.get("branch_pct") is not None and not has_confirmed_fraction(m)
            for m in parent
        )
        return None, "unknown", "uncertain_decay" if uncertain else "mixed_no_primary"
    primary_category = category(primary["mode"])
    if primary_category == "unknown":
        return None, "unknown", "unrecognized_decay"
    return primary["mode"], primary_category, None


# При равных долях сохраняем порядок из map/index.php
DISPLAY_ORDER = [
    "stable",
    "proton",
    "two-proton",
    "alpha",
    "beta-plus",
    "sf",
    "beta-minus",
    "two-neutron",
    "neutron",
    "triton",
    "it",
    "unknown",
]
NRV1_MODE_COLORS = {"2B-": "beta-minus", "2B+": "beta-plus", "2EC": "beta-plus", "3N": "two-neutron"}


def display_segments(stable, modes, abundance=None):
    if stable is True:
        return dict(decay_segments=[dict(category="stable", weight=100)], decay_schematic=False)
    branches = []
    for mode in parent_modes(modes):
        if observed(mode):
            color = NRV1_MODE_COLORS.get(mode["mode"].upper(), category(mode["mode"]))
            if color in DISPLAY_ORDER and color != "unknown":
                branches.append((color, mode["branch_pct"] if has_confirmed_fraction(mode) else None))
    if not branches:
        return dict(decay_segments=[dict(category="unknown", weight=100)], decay_schematic=False)
    known_total = sum(pct for _, pct in branches if pct is not None)
    missing = sum(pct is None for _, pct in branches)
    unknown_weight = max(0, 100 - known_total) / missing if missing else 0
    groups = {}
    for color, pct in branches:
        groups[color] = groups.get(color, 0) + (unknown_weight if pct is None else pct)
    total = sum(groups.values())
    color_area = 50 if abundance is not None else 100
    segments = [dict(category="stable", weight=50)] if abundance is not None else []
    segments.extend(
        dict(category=color, weight=color_area * groups[color] / total)
        for color in DISPLAY_ORDER
        if groups.get(color, 0) > 0
    )
    return dict(decay_segments=segments, decay_schematic=len(groups) > 1 and bool(missing))


def parse_line(line):
    if line.startswith("#") or len(line) < 119 or line[7:8] != "0":
        return None
    try:
        a, z = int(line[:3]), int(line[4:7])
    except ValueError:
        return None
    half = line[69:78].strip()
    raw = line[119:].strip()
    modes = []
    abundance = None
    for part in raw.split(";"):
        part = part.strip()
        if not part:
            continue
        if part.startswith("IS="):
            match = re.fullmatch(r"IS=(\d+(?:\.\d+)?)(?:\s+(\d+))?", part)
            if match:
                value, uncertainty = match.groups()
                decimals = len(value.partition(".")[2])
                abundance = dict(
                    value=float(value),
                    unit="%",
                    precision=decimals,
                    uncertainty=int(uncertainty) / 10**decimals if uncertainty else None,
                )
            continue
        match = re.match(r"^([A-Za-z0-9+\-]+)\s*([=<>~?]*)(.*)$", part)
        if not match:
            modes.append(dict(mode=part, branch_pct=None, estimated=True, raw=part))
            continue
        mode, operator, value = match.groups()
        number = re.match(r"([0-9]+(?:\.[0-9]*)?(?:[eE][+\-]?[0-9]+)?)", value)
        pct = float(number[1]) if number and operator == "=" and "#" not in value else None
        modes.append(
            dict(
                mode=mode,
                branch_pct=pct,
                estimated="#" in part or "?" in part,
                possible=operator == "?",
                intensity_unknown=operator == "=?",
                secondary=bool(re.fullmatch(r"B[-+](?:[1-4]?[NPA]|SF|T|D|PA)", mode.upper()))
                or (mode.upper() in {"EC", "E+"} and "B+=" in raw),
                raw=part,
            )
        )
    stable = True if half == "stbl" else False if half and "#" not in half else None
    primary, cat, diagnostic = classify(stable, modes)
    return (z, a), dict(
        stable=stable,
        decay_modes=modes,
        primary_decay=primary,
        **({"abundance": abundance} if abundance else {}),
        decay_category=cat,
        decay_diagnostic=diagnostic,
        decay_estimated=any(m.get("estimated") for m in modes),
        spin=line[88:102].strip().rstrip("*"),
        half_life=(half + " " + line[78:80].strip() + " " + line[81:88].strip()).strip(),
        **display_segments(stable, modes, abundance),
    )


def index():
    paths = (
        (SOURCE_PATH, SOURCE_PATH.with_name("nubase_3.mas20.txt"))
        if SOURCE_PATH == PREFERRED_SOURCE
        else (SOURCE_PATH,)
    )
    for path in paths:
        try:
            stamp = path.stat()
            return _read_index(path, stamp.st_mtime_ns, stamp.st_size)
        except (OSError, UnicodeError, ValueError):
            continue
    return {}, {"name": "NUBASE2020", "available": False, "version": "missing"}


@lru_cache(maxsize=2)
def _read_index(path, _modified, _size):
    content = path.read_bytes()
    source = dict(
        name="NUBASE2020",
        version=hashlib.sha256(content).hexdigest(),
        available=True,
        url=f"https://www-nds.iaea.org/amdc/ame2020/{path.name}",
    )
    rows = {}
    for line in content.decode("utf-8").splitlines():
        parsed = parse_line(line)
        if parsed:
            key, row = parsed
            row["decay_modes"] = [_card_mode(mode) for mode in row["decay_modes"]]
            rows[key] = row
    if not rows:
        raise ValueError("The local NUBASE table has no readable records")
    return rows, source


def metadata():
    return {"schema": SCHEMA, "decay_source": index()[1]}


@lru_cache(maxsize=1)
def nrv1_map():
    try:
        content = NRV1_MAP_PATH.read_bytes()
    except FileNotFoundError:
        return None, {"name": "NUBASE2020 fallback", "available": False, "version": "missing"}
    bands = json.loads(content)
    return bands, {"name": "NRV1 + NRV2 reference", "version": hashlib.sha256(content).hexdigest()}


def enrich(z, a, *, local_index=None):
    rows, source = local_index if local_index is not None else index()
    row = rows.get(
        (z, a),
        dict(
            stable=None,
            decay_modes=[],
            primary_decay=None,
            decay_category="unknown",
            decay_diagnostic="missing_record",
            decay_estimated=False,
        ),
    )
    return {**row, "decay_source": source}


def _card_mode(mode):
    symbol = mode["mode"]
    color = NRV1_MODE_COLORS.get(symbol.upper(), category(symbol))
    raw = mode.get("raw", "")
    if mode.get("possible"):
        status = "possible"
    elif "<" in raw or ">" in raw:
        status = "limit"
    elif mode.get("intensity_unknown"):
        status = "unknown"
    elif mode.get("estimated") or "~" in raw:
        status = "estimated"
    else:
        status = "confirmed" if mode.get("branch_pct") is not None else "unknown"
    return {**mode, "category": color, "status": status}


def card_branches(nuclide, *, z=None, a=None):
    palette, _ = nrv1_map()
    bands = (palette or {}).get(f"{z}:{a}")
    segments = (
        [dict(category=color, weight=weight) for color, weight in bands]
        if bands
        else nuclide.get("decay_segments", [])
    )
    modes = [mode if "status" in mode else _card_mode(mode) for mode in nuclide.get("decay_modes", [])]
    source = nuclide.get("decay_source", {})
    return {
        "modes": modes,
        "segments": segments,
        "source": source.get("name", "NUBASE2020"),
        "available": source.get("available", False),
    }
