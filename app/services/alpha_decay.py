from __future__ import annotations

import math
import json
import hashlib
import copy
import re
from functools import lru_cache
from typing import Any, Callable

import numpy as np
from numpy.polynomial.legendre import leggauss

HBARC_MEV_FM = 197.3269804
E2_MEV_FM = 1.4399645
U_MEV = 931.494102
C_FM_S = 2.99792458e23
YEAR_S = 3.1557e7
SECONDS_PER_YEAR = YEAR_S
LN2 = math.log(2.0)
M_ALPHA_U = 4.00260325413
MASS_EXCESS_HE4_KEV = 2424.9

# Значения для тех случаев, когда в локальной карточке нет измерения
REFERENCE: dict[str, dict[str, Any]] = {
    "U-238": {
        "q_mev": 4.26976,
        "exp_half_life_s": 4.468e9 * YEAR_S,
        "spin_parity": "0+",
        "alpha_branch_pct": 99.99,
        "levels": [
            {"energy_keV": 0.00, "jpi": "0+", "L": 0},
            {"energy_keV": 49.55, "jpi": "2+", "L": 2},
            {"energy_keV": 163.05, "jpi": "4+", "L": 4},
            {"energy_keV": 336.45, "jpi": "6+", "L": 6},
            {"energy_keV": 564.70, "jpi": "8+", "L": 8},
            {"energy_keV": 842.50, "jpi": "10+", "L": 10},
        ],
        "exp_lines_keV": [4198.00, 4151.00, 4038.00],
        "daughter": {"notation": "Th-234", "half_life_s": 24.10 * 86400.0, "alpha_branch_pct": 0.0},
    },
    "Fm-255": {
        "q_mev": 7.2406,
        "exp_half_life_s": 20.07 * 3600,
        "spin_parity": "7/2+",
        "daughter_spin_parity": "1/2+",
        "reference_source": "ENSDF 255Fm alpha decay, NNDC snapshot 2026-10-12",
    },
    "Cf-251": {
        "q_mev": 6.1770,
        "exp_half_life_s": 898 * YEAR_S,
        "spin_parity": "1/2+",
        "daughter_spin_parity": "9/2-",
        "reference_source": "ENSDF September 2022; alpha approximately 100%",
    },
    "Cm-247": {
        "q_mev": 5.354,
        "exp_half_life_s": 1.56e7 * YEAR_S,
        "spin_parity": "9/2-",
        "daughter_spin_parity": "7/2+",
        "alpha_branch_pct": 100.0,
        "reference_source": "ENSDF March 2014",
    },
    "Pu-243": {
        "exp_half_life_s": 4.956 * 3600,
        "spin_parity": "7/2+",
        "alpha_branch_pct": 0.0,
        "reference_source": "ENSDF September 2013: beta-minus 100%; alpha chain ends here",
    },
    "Th-232": {"q_mev": 4.0816, "exp_half_life_s": 1.405e10 * YEAR_S},
    "U-234": {"q_mev": 4.8577, "exp_half_life_s": 2.455e5 * YEAR_S},
    "Th-230": {"q_mev": 4.7697, "exp_half_life_s": 7.54e4 * YEAR_S},
    "Ra-226": {"q_mev": 4.8706, "exp_half_life_s": 1.600e3 * YEAR_S},
    "Pu-240": {"q_mev": 5.2558, "exp_half_life_s": 6.561e3 * YEAR_S},
    "Cm-244": {"q_mev": 5.9020, "exp_half_life_s": 18.10 * YEAR_S},
    "Cf-252": {"q_mev": 6.2170, "exp_half_life_s": 2.645 * YEAR_S},
    "Po-210": {"q_mev": 5.4074, "exp_half_life_s": 138.376 * 86400.0},
    "Nd-144": {
        "q_mev": 1.90642,
        "exp_half_life_s": 2.29e15 * YEAR_S,
        "spin_parity": "0+",
        "daughter_spin_parity": "0+",
    },
    "Bi-209": {
        "q_mev": 3.13730,
        "exp_half_life_s": 2.01e19 * YEAR_S,
        "spin_parity": "9/2-",
        "daughter_spin_parity": "1/2+",
    },
    "U-235": {
        "q_mev": 4.67821,
        "exp_half_life_s": 7.04e8 * YEAR_S,
        "spin_parity": "7/2-",
        "daughter_spin_parity": "5/2+",
    },
}

_SYMBOLS = [
    "n",
    "H",
    "He",
    "Li",
    "Be",
    "B",
    "C",
    "N",
    "O",
    "F",
    "Ne",
    "Na",
    "Mg",
    "Al",
    "Si",
    "P",
    "S",
    "Cl",
    "Ar",
    "K",
    "Ca",
    "Sc",
    "Ti",
    "V",
    "Cr",
    "Mn",
    "Fe",
    "Co",
    "Ni",
    "Cu",
    "Zn",
    "Ga",
    "Ge",
    "As",
    "Se",
    "Br",
    "Kr",
    "Rb",
    "Sr",
    "Y",
    "Zr",
    "Nb",
    "Mo",
    "Tc",
    "Ru",
    "Rh",
    "Pd",
    "Ag",
    "Cd",
    "In",
    "Sn",
    "Sb",
    "Te",
    "I",
    "Xe",
    "Cs",
    "Ba",
    "La",
    "Ce",
    "Pr",
    "Nd",
    "Pm",
    "Sm",
    "Eu",
    "Gd",
    "Tb",
    "Dy",
    "Ho",
    "Er",
    "Tm",
    "Yb",
    "Lu",
    "Hf",
    "Ta",
    "W",
    "Re",
    "Os",
    "Ir",
    "Pt",
    "Au",
    "Hg",
    "Tl",
    "Pb",
    "Bi",
    "Po",
    "At",
    "Rn",
    "Fr",
    "Ra",
    "Ac",
    "Th",
    "Pa",
    "U",
    "Np",
    "Pu",
    "Am",
    "Cm",
    "Bk",
    "Cf",
    "Es",
    "Fm",
    "Md",
    "No",
    "Lr",
    "Rf",
    "Db",
    "Sg",
    "Bh",
    "Hs",
    "Mt",
    "Ds",
    "Rg",
    "Cn",
    "Nh",
    "Fl",
    "Mc",
    "Lv",
    "Ts",
    "Og",
]
_Z_BY_SYMBOL = {symbol.lower(): z for z, symbol in enumerate(_SYMBOLS) if z > 0}

_GL_N = 192
_GL_X, _GL_W = leggauss(_GL_N)
_RESULT_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
_RESULT_CACHE_ORDER: list[tuple[Any, ...]] = []
_CACHE_LIMIT = 64


def parse_nuclide(notation: str) -> dict[str, Any]:
    text = str(notation or "").strip().replace(" ", "")
    m = re.fullmatch(r"([A-Za-z]{1,3})[-_]?([0-9]{1,3})", text)
    if not m:
        m = re.fullmatch(r"([0-9]{1,3})[-_]?([A-Za-z]{1,3})", text)
        if m:
            a, symbol = int(m.group(1)), m.group(2)
        else:
            raise ValueError("Use nuclide notation like U-238 or 238U.")
    else:
        symbol, a = m.group(1), int(m.group(2))
    symbol = symbol[0].upper() + symbol[1:].lower()
    z = _Z_BY_SYMBOL.get(symbol.lower())
    if not z:
        raise ValueError(f"Unknown chemical element: {symbol}")
    if a <= z:
        raise ValueError("Mass number A must be larger than Z for an alpha-decay nucleus.")
    return {"notation": f"{symbol}-{a}", "symbol": symbol, "A": a, "Z": z, "N": a - z}


def daughter_of(nucleus: dict[str, Any]) -> dict[str, Any]:
    z, a = int(nucleus["Z"]) - 2, int(nucleus["A"]) - 4
    if z <= 0 or a <= 0 or z >= len(_SYMBOLS):
        raise ValueError("Alpha-decay daughter is outside the supported nuclide table.")
    symbol = _SYMBOLS[z]
    return {"notation": f"{symbol}-{a}", "symbol": symbol, "A": a, "Z": z, "N": a - z}


def _walk_values(obj: Any, depth: int = 0):
    if depth > 6:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key), value
            yield from _walk_values(value, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for value in obj[:200]:
            yield from _walk_values(value, depth + 1)


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v if math.isfinite(v) else None
    if isinstance(value, dict):
        for key in (
            "value",
            "val",
            "number",
            "energy",
            "energy_keV",
            "mass_excess_kev",
            "branching",
            "branch_pct",
        ):
            if key in value:
                out = _number(value[key])
                if out is not None:
                    return out
    if isinstance(value, str):
        m = re.search(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?", value.replace("−", "-"))
        if m:
            try:
                return float(m.group(0).replace(",", "."))
            except ValueError:
                return None
    return None


def _find_numeric(card: dict[str, Any], names: tuple[str, ...]) -> float | None:
    wanted = {re.sub(r"[^a-z0-9]", "", name.lower()) for name in names}
    for key, value in _walk_values(card):
        norm = re.sub(r"[^a-z0-9]", "", key.lower())
        if norm in wanted:
            out = _number(value)
            if out is not None:
                return out
    return None


def _find_text(card: dict[str, Any], names: tuple[str, ...]) -> str | None:
    wanted = {re.sub(r"[^a-z0-9]", "", name.lower()) for name in names}
    for key, value in _walk_values(card):
        norm = re.sub(r"[^a-z0-9]", "", key.lower())
        if norm in wanted and value not in (None, "", [], {}):
            if isinstance(value, dict):
                for inner in ("display", "text", "label", "value"):
                    if value.get(inner) not in (None, ""):
                        return str(value[inner])
            elif not isinstance(value, (list, tuple)):
                return str(value)
    return None


def _mass_excess_kev(card: dict[str, Any]) -> float | None:
    return _find_numeric(
        card, ("mass_excess_kev", "massExcessKev", "mass_excess", "massexcess", "mass excess keV")
    )


def _spin_parity(card: dict[str, Any]) -> str | None:
    return _find_text(card, ("jpi", "spin_parity", "spinParity", "spin parity", "jp"))


def _parse_half_life_seconds(value: Any) -> float | None:
    """Для периода полураспада в словаре нужна единица измерения, результат возвращается в секундах"""
    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("seconds", "T_s", "half_life_s", "half_life_seconds", "t12_s"):
            if key in value:
                n = _number(value[key])
                if n is not None and n > 0:
                    return n
        for key in ("display", "text", "label", "half_life", "halfLife"):
            if value.get(key) not in (None, ""):
                parsed = _parse_half_life_seconds(value[key])
                if parsed is not None:
                    return parsed
        if "value" in value:
            unit = str(value.get("unit") or value.get("units") or "").strip()
            if unit:
                return _parse_half_life_seconds(f"{value['value']} {unit}")
        return None
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        n = float(value)
        return n if math.isfinite(n) and n > 0 else None
    raw = str(value).strip().lower().replace("−", "-").replace("\u2014", "-").replace("∞", "stable")
    if any(x in raw for x in ("stable", "стабил")):
        return math.inf
    trans = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
    raw = raw.translate(trans).replace("×", "*").replace("·", "*")
    # В источниках встречаются 4.47 × 10⁹ лет, 4.47 x 10+9 y и 4.47e9 yr
    raw = re.sub(r"(\d[\d.,]*)\s*\*\s*10\s*\^?\s*([+-]?\d+)", r"\1e\2", raw)
    raw = re.sub(r"(\d[\d.,]*)\s+x\s*10\s*\^?\s*([+-]?\d+)", r"\1e\2", raw)
    raw = re.sub(r"(?<=\d)\(\d+\)", "", raw)
    match = re.search(r"([-+]?\d+(?:[.,]\d+)?(?:e[-+]?\d+)?)\s*(?:\d+\s+)?([a-zа-яµμ]+)?", raw)
    if not match:
        return None
    number = float(match.group(1).replace(",", "."))
    unit = (match.group(2) or "").lower().rstrip(".")
    factors = {
        "s": 1,
        "sec": 1,
        "second": 1,
        "seconds": 1,
        "с": 1,
        "сек": 1,
        "ms": 1e-3,
        "мс": 1e-3,
        "us": 1e-6,
        "µs": 1e-6,
        "μs": 1e-6,
        "мкс": 1e-6,
        "ns": 1e-9,
        "нс": 1e-9,
        "m": 60,
        "min": 60,
        "minute": 60,
        "мин": 60,
        "h": 3600,
        "hr": 3600,
        "hour": 3600,
        "ч": 3600,
        "d": 86400,
        "day": 86400,
        "days": 86400,
        "сут": 86400,
        "суток": 86400,
        "дней": 86400,
        "y": YEAR_S,
        "yr": YEAR_S,
        "year": YEAR_S,
        "years": YEAR_S,
        "лет": YEAR_S,
        "год": YEAR_S,
        "года": YEAR_S,
        "г": YEAR_S,
    }
    if unit not in factors:
        return None
    t = number * factors[unit]
    return t if math.isfinite(t) and t > 0 else None


def _half_life_from_card(card: dict[str, Any]) -> float | None:
    if not isinstance(card, dict):
        return None
    scopes = [card] + [
        card[k] for k in ("nucleus", "ground_state", "summary", "properties") if isinstance(card.get(k), dict)
    ]
    for scope in scopes:
        for key in ("half_life_s", "half_life_seconds", "t12_s", "T_s"):
            if key in scope:
                v = _parse_half_life_seconds(scope[key])
                if v is not None:
                    return v
        for key in ("half_life", "halfLife", "t12", "T12", "half_life_text", "halfLifeText", "t_half"):
            if key in scope:
                v = _parse_half_life_seconds(scope[key])
                if v is not None:
                    return v
    return None


def _format_spin_jpi(spin: float, parity: int) -> str:
    twospin = round(2.0 * spin)
    if abs(twospin / 2 - spin) > 1e-8 or twospin < 0:
        raise ValueError("I (nuclear spin) must be a non-negative integer or half-integer.")
    if parity not in (-1, 1):
        raise ValueError("P (parity) must be +1 or -1.")
    term = str(twospin // 2) if twospin % 2 == 0 else f"{twospin}/2"
    return f"{term}{'+' if parity > 0 else '-'}"


def _extract_levels(card: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[Any] = []
    for key in ("excited_states", "levels"):
        value = card.get(key)
        if isinstance(value, list):
            candidates.extend(value)
    nucleus = card.get("nucleus") if isinstance(card.get("nucleus"), dict) else {}
    for key in ("excited_states", "levels"):
        value = nucleus.get(key)
        if isinstance(value, list):
            candidates.extend(value)
    levels: list[dict[str, Any]] = []
    for item in candidates[:80]:
        if not isinstance(item, dict):
            continue
        energy = None
        for key in ("energy_keV", "energy_kev", "E_keV", "excitation_keV", "energy"):
            if key in item:
                energy = _number(item[key])
                if energy is not None:
                    if key == "energy" and str(item.get("unit", "")).lower().startswith("mev"):
                        energy *= 1000.0
                    break
        if energy is None or energy < -1e-6:
            continue
        jpi = None
        for key in ("jpi", "spin_parity", "spinParity", "Jpi"):
            if item.get(key) not in (None, ""):
                jpi = str(item[key])
                break
        levels.append({"energy_keV": float(energy), "jpi": jpi})
    dedup: dict[int, dict[str, Any]] = {}
    for level in levels:
        dedup.setdefault(round(level["energy_keV"] * 1000), level)
    return sorted(dedup.values(), key=lambda x: x["energy_keV"])


def _parse_spin(jpi: str | None) -> tuple[float, int] | None:
    if not jpi:
        return None
    text = str(jpi).strip().replace("−", "-").replace("⁺", "+").replace("⁻", "-")
    m = re.fullmatch(r"\(?\s*(\d+(?:\.\d+)?)(?:\s*/\s*(\d+))?\s*([+-])\s*\)?", text)
    if not m:
        return None
    num = float(m.group(1))
    den = int(m.group(2) or 1)
    if not den or abs(2 * num / den - round(2 * num / den)) > 1e-10:
        return None
    return num / den, -1 if m.group(3) == "-" else 1


def allowed_angular_momenta(parent_jpi: str | None, daughter_jpi: str | None) -> list[int] | None:
    """None означает, что спин неизвестен, а пустой список - что переход запрещён"""
    p = _parse_spin(parent_jpi)
    d = _parse_spin(daughter_jpi)
    if not p or not d:
        return None
    ip, pp = p
    id_, pd = d
    lo = int(math.ceil(abs(ip - id_) - 1e-12))
    hi = int(math.floor(ip + id_ + 1e-12))
    return [L for L in range(max(0, lo), hi + 1) if pp == pd * ((-1) ** L)]


def _minimum_L(parent_jpi: str | None, daughter_jpi: str | None) -> int | None:
    allowed = allowed_angular_momenta(parent_jpi, daughter_jpi)
    return allowed[0] if allowed else None


def _reference_levels(notation: str) -> list[dict[str, Any]]:
    return [dict(item) for item in (REFERENCE.get(notation, {}).get("levels") or [])]


def _safe_card(provider: Callable[[str], dict[str, Any]] | None, notation: str) -> dict[str, Any]:
    if provider is None:
        return {}
    try:
        value = provider(notation)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _q_from_cards(parent: dict[str, Any], daughter: dict[str, Any], alpha: dict[str, Any]) -> float | None:
    dp, dd, da = _mass_excess_kev(parent), _mass_excess_kev(daughter), _mass_excess_kev(alpha)
    if da is None:
        da = MASS_EXCESS_HE4_KEV
    if dp is None or dd is None:
        return None
    return (dp - dd - da) / 1000.0


def _q_from_card_qvalues(card: dict[str, Any]) -> float | None:
    qvalues = card.get("q_values") or card.get("qvalues") or card.get("decay_q_values")
    values = qvalues if isinstance(qvalues, list) else ([qvalues] if isinstance(qvalues, dict) else [])
    for item in values:
        if not isinstance(item, dict):
            continue
        text = " ".join(str(item.get(k, "")) for k in ("mode", "decay", "channel", "name", "type")).lower()
        if "alpha" not in text and "α" not in text and " a " not in f" {text} ":
            continue
        for key in ("q_mev", "Q_MeV", "value_mev", "q", "value"):
            if key in item:
                q = _number(item[key])
                if q is not None:
                    unit = str(item.get("unit") or item.get("units") or "MeV").lower()
                    if "kev" in unit:
                        q /= 1000.0
                    return q
    return None


def _reduced_mass_mev(A: int) -> float:
    daughter_u = max(1.0, float(A - 4))
    mu_u = M_ALPHA_U * daughter_u / (M_ALPHA_U + daughter_u)
    return mu_u * U_MEV


def _safe_exp_array(x: np.ndarray) -> np.ndarray:
    return np.exp(np.clip(x, -700.0, 700.0))


def potential_array(
    r: np.ndarray, Z: int, A: int, V0: float, r0: float, a: float, L: int, mu_mev: float
) -> np.ndarray:
    r = np.asarray(r, dtype=float)
    rr = np.maximum(r, 1e-9)
    R0 = r0 * (A - 4) ** (1.0 / 3.0)
    x = (rr - R0) / a
    vn = np.where(x > 700.0, 0.0, V0 / (1.0 + _safe_exp_array(x)))
    zd = Z - 2
    vc = np.where(rr > R0, 2.0 * zd * E2_MEV_FM / rr, zd * E2_MEV_FM * (3.0 - (rr / R0) ** 2) / R0)
    if L > 0:
        vcent = HBARC_MEV_FM**2 * L * (L + 1) / (2.0 * mu_mev * rr**2)
    else:
        vcent = np.zeros_like(rr)
    return vn + vc + vcent


def potential_value(r: float, Z: int, A: int, V0: float, r0: float, a: float, L: int, mu_mev: float) -> float:
    return float(potential_array(np.asarray([r], dtype=float), Z, A, V0, r0, a, L, mu_mev)[0])


def _find_roots(
    Z: int, A: int, Q: float, V0: float, r0: float, a: float, L: int, mu_mev: float, *, step: float = 0.02
) -> list[float]:
    coulomb_guess = 2.0 * max(1, Z - 2) * E2_MEV_FM / max(Q, 1e-6)
    rmax = max(120.0, min(600.0, coulomb_guess * 1.35 + 20.0))
    grid = np.arange(1e-4, rmax + step, step, dtype=float)
    f = potential_array(grid, Z, A, V0, r0, a, L, mu_mev) - Q
    indices = np.where((f[:-1] == 0.0) | (f[:-1] * f[1:] < 0.0))[0]
    roots: list[float] = []
    for idx in indices.tolist():
        lo, hi = float(grid[idx]), float(grid[idx + 1])
        flo = potential_value(lo, Z, A, V0, r0, a, L, mu_mev) - Q
        for _ in range(55):
            mid = 0.5 * (lo + hi)
            fm = potential_value(mid, Z, A, V0, r0, a, L, mu_mev) - Q
            if flo == 0.0 or flo * fm <= 0.0:
                hi = mid
            else:
                lo = mid
                flo = fm
        roots.append(0.5 * (lo + hi))
    # Корень на узле сетки попадает сразу в два соседних интервала
    dedup: list[float] = []
    for root in roots:
        if not dedup or abs(root - dedup[-1]) > 1e-5:
            dedup.append(root)
    return dedup


def _turning_points(roots: list[float], L: int) -> tuple[float, float]:
    if len(roots) < 2:
        raise ValueError(
            (
                "Fewer than two turning points found in the radial search window (up to 600 "
                "fm); the selected Q/potential may be outside this method's numerical range."
            )
        )
    # При L > 0 центробежный член даёт лишний корень у нуля, поэтому берём два внешних
    return float(roots[-2]), float(roots[-1])


def _gl_integral(func: Callable[[np.ndarray], np.ndarray], left: float, right: float) -> float:
    if right <= left:
        return 0.0
    r = 0.5 * (right - left) * _GL_X + 0.5 * (right + left)
    values = np.asarray(func(r), dtype=float)
    return float(0.5 * (right - left) * np.dot(_GL_W, values))


def _wkb_for_q(
    Z: int, A: int, Q: float, V0: float, r0: float, a: float, L: int, *, rmin_fm: float = 2.0
) -> dict[str, Any]:
    if Q <= 0.0:
        raise ValueError("Qα must be positive for alpha decay.")
    mu = _reduced_mass_mev(A)
    roots = _find_roots(Z, A, Q, V0, r0, a, L, mu)
    r2, r3 = _turning_points(roots, L)
    barrier_action = _gl_integral(
        lambda r: np.sqrt(np.maximum(0.0, 2.0 * mu * (potential_array(r, Z, A, V0, r0, a, L, mu) - Q))),
        r2,
        r3,
    )
    G = (2.0 / HBARC_MEV_FM) * barrier_action
    # Подстановка через sin² убирает особенности на границах ямы
    inner_left = float(roots[-3]) if len(roots) >= 3 else 0.0
    span = r2 - inner_left
    dsdq = 0.5 * _gl_integral(
        lambda t: (
            2
            * span
            * np.sin(t)
            * np.cos(t)
            * np.sqrt(
                2.0
                * mu
                / np.maximum(
                    1e-15, Q - potential_array(inner_left + span * np.sin(t) ** 2, Z, A, V0, r0, a, L, mu)
                )
            )
        ),
        0.0,
        math.pi / 2,
    )
    if not math.isfinite(dsdq) or dsdq <= 0.0:
        raise ValueError("Could not evaluate the assault frequency inside the potential well.")
    assault = C_FM_S / (2.0 * dsdq)
    log10_t_s = math.log10(LN2) - math.log10(assault) + G / math.log(10.0)
    log10_p = -G / math.log(10.0)
    return {
        "r2_fm": r2,
        "r1_fm": inner_left,
        "r3_fm": r3,
        "G": G,
        "log10_P": log10_p,
        "P": math.exp(-G) if G < 700.0 else None,
        "P_status": "finite" if G < 700.0 else "nonzero_probability_below_float_range; use log10_P",
        "assault_frequency_s_inv": assault,
        "log10T_s": log10_t_s,
        "T_s": 10.0**log10_t_s if -300.0 < log10_t_s < 300.0 else None,
        "roots_fm": roots,
    }


def _flattened_potential(
    grid: np.ndarray,
    Z: int,
    A: int,
    V0: float,
    r0: float,
    a: float,
    L: int,
    mu: float,
    rmin: float,
    rmax: float,
) -> np.ndarray:
    v = potential_array(grid, Z, A, V0, r0, a, L, mu)
    vmin = potential_value(rmin, Z, A, V0, r0, a, L, mu)
    vmax = potential_value(rmax, Z, A, V0, r0, a, L, mu)
    return np.where(grid <= rmin, vmin, np.where(grid >= rmax, vmax, v))


def _numerov_transmission_and_profile(
    Z: int,
    A: int,
    Q: float,
    V0: float,
    r0: float,
    a: float,
    L: int,
    *,
    rmin_fm: float = 2.0,
    rmax_fm: float = 100.0,
    h_fm: float = 0.005,
) -> dict[str, Any]:
    mu = _reduced_mass_mev(A)
    if rmax_fm / h_fm > 250000:
        raise ValueError(
            "Numerov grid is too large for this Q; choose a higher Q or a smaller matching range."
        )
    log_scale = 0.0
    grid = np.arange(1e-4, rmax_fm + h_fm * 0.5, h_fm, dtype=float)
    v = _flattened_potential(grid, Z, A, V0, r0, a, L, mu, rmin_fm, rmax_fm)
    vmin = potential_value(rmin_fm, Z, A, V0, r0, a, L, mu)
    vmax = potential_value(rmax_fm, Z, A, V0, r0, a, L, mu)
    if Q <= vmin or Q <= vmax:
        raise ValueError("Numerov matching regions are not classically allowed for the selected parameters.")
    f = 2.0 * mu * (Q - v) / (HBARC_MEV_FM**2)
    k3 = math.sqrt(max(1e-18, 2.0 * mu * (Q - vmax))) / HBARC_MEV_FM
    psi = np.zeros(grid.size, dtype=np.complex128)
    psi[-1] = np.exp(1j * k3 * grid[-1])
    psi[-2] = np.exp(1j * k3 * grid[-2])
    hh12 = h_fm * h_fm / 12.0
    for n in range(grid.size - 2, 0, -1):
        denominator = 1.0 + hh12 * f[n - 1]
        psi[n - 1] = (
            2.0 * psi[n] * (1.0 - 5.0 * hh12 * f[n]) - psi[n + 1] * (1.0 + hh12 * f[n + 1])
        ) / denominator
        if abs(psi[n - 1]) > 1e150:
            psi[n - 1 :] /= 1e100
            log_scale += 100.0
    idx = int(np.argmin(np.abs(grid - rmin_fm)))
    derivative = (psi[idx - 2] - 8 * psi[idx - 1] + 8 * psi[idx + 1] - psi[idx + 2]) / (12 * h_fm)
    k1 = math.sqrt(max(1e-18, 2.0 * mu * (Q - vmin))) / HBARC_MEV_FM
    A1 = 0.5 * (psi[idx] + derivative / (1j * k1)) * np.exp(-1j * k1 * grid[idx])
    log10_p = min(0.0, math.log10(k3 / k1) - 2 * math.log10(max(abs(A1), 1e-300)) - 2 * log_scale)
    transmission = 10**log10_p if log10_p > -300 else None
    density = np.abs(psi) ** 2
    norm_region = density[grid <= max(rmin_fm + 1.0, min(15.0, rmax_fm * 0.2))]
    norm = float(np.max(norm_region)) if norm_region.size else float(np.max(density))
    wave_log10 = np.log10(np.maximum(density / max(norm, 1e-300), 1e-45))
    # Фаза исходящей волны произвольна, поэтому перед проверкой u(0) её нужно убрать
    origin = psi[idx] * math.cos(k1 * grid[idx]) - derivative / k1 * math.sin(k1 * grid[idx])
    phase_index = int(np.argmin(np.abs(grid - max(rmin_fm + 1.0, 0.5 * 2 * (Z - 2) * E2_MEV_FM / Q))))
    phase = psi[phase_index] / max(abs(psi[phase_index]), 1e-300)
    origin_residual = float((origin * phase.conjugate()).real / max(math.sqrt(norm), 1e-300))
    return {
        "P": transmission,
        "P_status": "finite"
        if transmission is not None
        else "nonzero_probability_below_float_range; use log10_P",
        "log10_P": log10_p,
        "r_fm": grid,
        "potential_mev": v,
        "wave_log10": wave_log10,
        "h_fm": h_fm,
        "rmin_fm": rmin_fm,
        "rmax_fm": rmax_fm,
        "origin_residual": origin_residual,
    }


def _hindrance(Z: int, A: int) -> float:
    N = A - Z
    if Z % 2 == 0 and N % 2 == 0:
        return 0.0
    if Z % 2 == 1 and N % 2 == 0:
        return 0.772
    if Z % 2 == 0 and N % 2 == 1:
        return 1.066
    return 1.114


def _ei_mev(Z: int, A: int) -> float:
    N = A - Z
    if Z % 2 == 0 and N % 2 == 0:
        return 0.0
    if Z % 2 == 1 and N % 2 == 0:
        return 0.113
    if Z % 2 == 0 and N % 2 == 1:
        return 0.171
    return 0.284


def empirical_log10_seconds(Z: int, A: int, Q: float, method: str) -> float | None:
    if Q <= 0.0:
        return None
    if method == "vs_2":
        aa, b, c, d = 1.787, -21.40, -0.2549, -28.42
        return (aa * Z + b) / math.sqrt(Q) + c * Z + d + _hindrance(Z, A)
    if method == "vs_3":
        aa, b, c, d = 1.66175, -8.5166, -0.20228, -33.9069
        return (aa * Z + b) / math.sqrt(Q) + c * Z + d + _hindrance(Z, A)
    if method == "sob":
        e = _ei_mev(Z, A)
        if Q <= e:
            return None
        return 1.5372 * Z / math.sqrt(Q - e) - 0.1607 * Z - 36.573
    raise ValueError(f"Unknown empirical method: {method}")


def viola_seaborg_log10_seconds(Z: int, A: int, Q: float, method: str = "vs_2") -> float | None:
    if method not in {"vs_2", "vs_3"}:
        raise ValueError("Expected vs_2 or vs_3")
    return empirical_log10_seconds(Z, A, Q, method)


def sobiczewski_log10_seconds(Z: int, A: int, Q: float) -> float | None:
    return empirical_log10_seconds(Z, A, Q, "sob")


def _initial_v0_formula(Z: int, A: int) -> float:
    return -227.0 + 10.0 * (Z - 2) / ((A - 4) ** (1.0 / 3.0))


def _default_v0(Z: int, A: int, notation: str) -> tuple[float, str]:
    # Начальная глубина по формуле из AlphaDecay.pdf, стр. 4
    return _initial_v0_formula(Z, A), "AlphaDecay.pdf p.4 starting potential (not node-adjusted)"


@lru_cache(maxsize=128)
def _node_adjusted_v0(Z: int, A: int, Q: float, r0: float, a: float, L: int) -> tuple[float, float]:
    """Углубляем яму до первого решения с u(0) = 0 по методике из AlphaDecay.pdf, стр. 4-5
    Измеренный период полураспада в подборе глубины не участвует
    """
    from scipy.optimize import brentq

    rmax = max(100.0, 2 * (Z - 2) * E2_MEV_FM / Q * 1.25)

    def residual(value):
        return _numerov_transmission_and_profile(Z, A, Q, value, r0, a, L, rmax_fm=rmax)["origin_residual"]

    start = _initial_v0_formula(Z, A)
    previous = None
    for index in range(161):
        depth = start - 0.5 * index
        try:
            value = residual(depth)
        except ValueError:
            previous = None
            continue
        if abs(value) < 1e-8:
            return depth, value
        if previous is not None and value * previous[1] < 0:
            solution = brentq(residual, depth, previous[0], xtol=1e-9)
            error = residual(solution)
            if abs(error) > 1e-5:
                raise ValueError("Numerov origin regularity did not converge for this alpha potential.")
            return float(solution), error
        previous = (depth, value)
    raise ValueError(
        "No regular alpha wave found within 80 MeV below the published initial potential. Specify a manual potential."
    )


def _isospin_asymmetry(Z: int, A: int) -> float:
    # Асимметрия ядра I = (N − Z) / A
    return (float(A - Z) - float(Z)) / float(A)


def _isospin_tz(Z: int, A: int) -> float:
    return 0.5 * float((A - Z) - Z)


def _source_levels(
    notation: str, daughter_card: dict[str, Any], parent_jpi: str | None, Q_mev: float
) -> tuple[list[dict[str, Any]], str]:
    local = _extract_levels(daughter_card)
    if local:
        levels: list[dict[str, Any]] = []
        for item in local:
            e = float(item["energy_keV"])
            if e < 0.0 or e >= Q_mev * 1000.0:
                continue
            item = dict(item)
            item["L"] = _minimum_L(parent_jpi, item.get("jpi"))
            levels.append(item)
        if not any(abs(item["energy_keV"]) < 1e-6 for item in levels):
            levels.insert(
                0,
                {
                    "energy_keV": 0.0,
                    "jpi": _spin_parity(daughter_card),
                    "L": _minimum_L(parent_jpi, _spin_parity(daughter_card)),
                },
            )
        if levels:
            return levels[:16], "NRV_LOCAL"
    ref = _reference_levels(notation)
    if ref:
        return ref, "acceptance_reference"
    return [{"energy_keV": 0.0, "jpi": _spin_parity(daughter_card), "L": 0}], "ground_state_only"


def _line_table(
    Z: int, A: int, q_mev: float, V0: float, r0: float, a: float, levels: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    calculated: list[dict[str, Any]] = []
    for level in levels:
        e_kev = float(level.get("energy_keV") or 0.0)
        qi = q_mev - e_kev / 1000.0
        if qi <= 0.0:
            continue
        if level.get("L") is None:
            continue
        L = int(level["L"])
        try:
            wkb = _wkb_for_q(Z, A, qi, V0, r0, a, L)
            log_weight = math.log(wkb["assault_frequency_s_inv"]) - float(wkb["G"])
        except Exception:
            continue
        calculated.append(
            {
                "E_level_keV": e_kev,
                "jpi": level.get("jpi"),
                "L": L,
                "allowed_l": level.get("allowed_l"),
                "spin_assumed": level.get("spin_assumed", False),
                "selection_rule": "minimum allowed l; other partial-wave amplitudes are not modelled",
                "E_cm_keV": qi * 1000.0,
                "E_lab_keV": qi * 1000.0 * (A - 4) / A,
                "G": float(wkb["G"]),
                "log_weight": log_weight,
            }
        )
    if not calculated:
        return []
    top = max(item["log_weight"] for item in calculated)
    weights = [math.exp(max(-745.0, item["log_weight"] - top)) for item in calculated]
    total = sum(weights) or 1.0
    for item, weight in zip(calculated, weights):
        item["intensity_pct"] = weight / total * 100.0
        item.pop("log_weight", None)
    return calculated


def _alpha_branch_from_card(card: dict[str, Any]) -> tuple[float | None, bool]:
    """Для известного канала доля распадов может оставаться неизвестной"""
    nucleus = card.get("nucleus") if isinstance(card.get("nucleus"), dict) else {}
    decays = card.get("decays") or card.get("known_decays") or nucleus.get("decays") or []
    if isinstance(decays, dict):
        decays = [decays]
    for item in decays if isinstance(decays, list) else []:
        if not isinstance(item, dict):
            continue
        mode = " ".join(
            str(item.get(k, "")) for k in ("mode", "type", "decay", "channel", "name", "decay_mode")
        ).lower()
        if not any(k in mode for k in ("alpha", "α", "a-decay", "a decay")):
            continue
        for field in (
            "branch_pct",
            "branching_pct",
            "branching_ratio_percent",
            "intensity_pct",
            "probability_pct",
            "branching",
            "branch",
        ):
            if field not in item:
                continue
            raw = item[field]
            number = _number(raw)
            if number is None:
                continue
            units = str(item.get("unit") or item.get("branch_unit") or "").lower()
            if isinstance(raw, str) and "%" in raw or "%" in units:
                return min(100.0, max(0.0, number)), True
            if field in ("branching", "branch") and 0 <= number <= 1:
                return number * 100, True
            return min(100.0, max(0.0, number)), True
        return None, True
    mode = str(card.get("decay_mode") or nucleus.get("decay_mode") or "").lower()
    return None, any(x in mode for x in ("alpha", "α", "a-decay"))


def _decay_chain(
    nucleus: dict[str, Any],
    parent_half_s: float | None,
    parent_branch: float | None,
    provider: Callable[[str], dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    chain: list[dict[str, Any]] = []
    current = dict(nucleus)
    visited: set[str] = set()
    for index in range(20):
        notation = current["notation"]
        if notation in visited:
            break
        visited.add(notation)
        ref = REFERENCE.get(notation, {})
        card = _safe_card(provider, notation)
        half = _half_life_from_card(card)
        if half is None:
            half = ref.get("exp_half_life_s")
        branch, alpha_exists = _alpha_branch_from_card(card)
        if branch is None:
            branch = ref.get("alpha_branch_pct")
        # По одному Qα нельзя определить долю распадов по этому каналу
        if ref.get("q_mev") is not None:
            alpha_exists = True
        if index == 0:
            half = parent_half_s if parent_half_s is not None else half
            branch = branch if branch is not None else parent_branch
            alpha_exists = True
        if branch is not None and branch <= 0:
            alpha_exists = False
        chain.append(
            {
                "notation": notation,
                "label": notation,
                "Z": current["Z"],
                "A": current["A"],
                "T_s": half,
                "alpha_branch_pct": branch,
                "alpha_channel_known": alpha_exists,
                "stop_reason": None,
            }
        )
        if not alpha_exists:
            chain[-1]["stop_reason"] = (
                "stable" if half is not None and math.isinf(half) else "alpha_branch_zero_or_not_documented"
            )
            break
        try:
            daughter = daughter_of(current)
        except ValueError:
            chain[-1]["stop_reason"] = "no_daughter"
            break
        dref = ref.get("daughter") if isinstance(ref.get("daughter"), dict) else None
        if dref and dref.get("notation") == daughter["notation"]:
            chain.append(
                {
                    "notation": daughter["notation"],
                    "label": daughter["notation"],
                    "Z": daughter["Z"],
                    "A": daughter["A"],
                    "T_s": dref.get("half_life_s"),
                    "alpha_branch_pct": dref.get("alpha_branch_pct"),
                    "alpha_channel_known": False,
                    "stop_reason": "alpha_branch_zero_or_not_documented",
                }
            )
            break
        current = daughter
    return chain


def _half_life_payload(log10_s: float | None) -> dict[str, Any]:
    if log10_s is None or not math.isfinite(log10_s):
        return {"available": False, "T_s": None, "log10T": None}
    return {
        "available": True,
        "log10T": float(log10_s),
        "T_s": 10.0**log10_s if -300.0 < log10_s < 300.0 else None,
        "representation": "seconds" if -300.0 < log10_s < 300.0 else "log10_seconds",
        "log10_years": float(log10_s - math.log10(YEAR_S)),
    }


def _half_life_curve(Z: int, A: int, q0: float, V0: float, r0: float, a: float, L: int) -> dict[str, Any]:
    qmin = max(0.05, q0 - 0.5)
    qmax = q0 + 0.5
    q_values = np.linspace(qmin, qmax, 101)
    curves = {"wkb": [], "vs_2": [], "vs_3": [], "sob": []}
    for q in q_values.tolist():
        try:
            w = _wkb_for_q(Z, A, float(q), V0, r0, a, L)
            curves["wkb"].append(float(w["log10T_s"] - math.log10(YEAR_S)))
        except Exception:
            curves["wkb"].append(None)
        for method in ("vs_2", "vs_3", "sob"):
            value = empirical_log10_seconds(Z, A, float(q), method)
            curves[method].append(None if value is None else float(value - math.log10(YEAR_S)))
    return {"q_mev": [float(x) for x in q_values], "log10_years": curves, "current_q_mev": q0}


def _potential_profile(
    Z: int, A: int, q: float, V0: float, r0: float, a: float, L: int, r2: float, r3: float, numerov=None
) -> dict[str, Any]:
    rmax = max(100.0, min(160.0, r3 * 1.25))
    if numerov is None:
        numerov = _numerov_transmission_and_profile(
            Z, A, q, V0, r0, a, L, rmin_fm=2.0, rmax_fm=rmax, h_fm=0.005
        )
    total = len(numerov["r_fm"])
    stride = max(1, int(math.ceil(total / 650)))
    r = numerov["r_fm"][::stride]
    v = numerov["potential_mev"][::stride]
    wave = numerov["wave_log10"][::stride]
    vmax = float(np.max(v))
    return {
        "r_fm": [float(x) for x in r],
        "Veff_MeV": [float(x) for x in v],
        "Veff_WKB_MeV": potential_array(r, Z, A, V0, r0, a, L, _reduced_mass_mev(A)).tolist(),
        "wave_log10": [float(x) for x in wave],
        "Q_MeV": q,
        "r2_fm": r2,
        "r3_fm": r3,
        "barrier_height_MeV": vmax - q,
        "barrier_top_MeV": vmax,
        "numerov_P": numerov["P"],
        "numerov_log10_P": numerov["log10_P"],
        "numerov_h_fm": numerov["h_fm"],
        "rmin_fm": numerov["rmin_fm"],
        "rmax_fm": numerov["rmax_fm"],
    }


def _cache_get(key: tuple[Any, ...]) -> dict[str, Any] | None:
    value = _RESULT_CACHE.get(key)
    return copy.deepcopy(value) if value is not None else None


def _cache_put(key: tuple[Any, ...], value: dict[str, Any]) -> dict[str, Any]:
    if key not in _RESULT_CACHE:
        _RESULT_CACHE_ORDER.append(key)
    _RESULT_CACHE[key] = copy.deepcopy(value)
    while len(_RESULT_CACHE_ORDER) > _CACHE_LIMIT:
        old = _RESULT_CACHE_ORDER.pop(0)
        _RESULT_CACHE.pop(old, None)
    return value


def calculate_alpha_decay(
    notation: str | dict[str, Any],
    *,
    q_alpha_mev: float | None = None,
    V0_mev: float | None = None,
    r0_fm: float | None = None,
    a_fm: float | None = None,
    L: int | None = None,
    card_provider: Callable[[str], dict[str, Any]] | None = None,
    include_curves: bool = True,
    I: float | None = None,
    P: int | None = None,
) -> dict[str, Any]:
    if isinstance(notation, dict):
        data = notation
        name = data.get("notation") or data.get("nucleus")
        if not isinstance(name, str):
            try:
                name = f"{_SYMBOLS[int(data['Z'])]}-{int(data['A'])}"
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise ValueError("Use a nuclide name or valid Z and A") from exc
        return calculate_alpha_decay(
            name,
            q_alpha_mev=q_alpha_mev if q_alpha_mev is not None else data.get("Q_alpha_MeV"),
            V0_mev=V0_mev if V0_mev is not None else data.get("V0_MeV"),
            r0_fm=r0_fm if r0_fm is not None else data.get("r0_fm"),
            a_fm=a_fm if a_fm is not None else data.get("a_fm"),
            L=L if L is not None else data.get("L"),
            I=I if I is not None else data.get("I"),
            P=P if P is not None else data.get("P"),
            card_provider=card_provider,
            include_curves=include_curves,
        )
    nucleus = parse_nuclide(notation)
    daughter = daughter_of(nucleus)
    Z, A = nucleus["Z"], nucleus["A"]
    for name, val in (
        ("Q", q_alpha_mev),
        ("V0", V0_mev),
        ("r0", r0_fm),
        ("a", a_fm),
        ("I", I),
        ("P", P),
        ("L", L),
    ):
        if val is not None and not math.isfinite(float(val)):
            raise ValueError(f"{name} must be finite.")
    if V0_mev is not None and V0_mev >= 0.0:
        raise ValueError("V0 must be negative for an attractive Woods-Saxon nuclear well.")

    parent_card = _safe_card(card_provider, nucleus["notation"])
    daughter_card = _safe_card(card_provider, daughter["notation"])
    alpha_card = _safe_card(card_provider, "He-4")
    reference = REFERENCE.get(nucleus["notation"], {})

    # При смене ядра глубину и L нужно вычислить заново
    r0_eff = 1.27 if r0_fm is None else float(r0_fm)
    a_eff = 0.65 if a_fm is None else float(a_fm)
    if r0_eff <= 0.0 or a_eff <= 0.0:
        raise ValueError("r0 and a must be positive.")

    measured_parent_jpi = _spin_parity(parent_card) or reference.get("spin_parity")
    measured_daughter_jpi = _spin_parity(daughter_card) or reference.get("daughter_spin_parity")
    parent_assumed = _parse_spin(measured_parent_jpi) is None
    daughter_assumed = _parse_spin(measured_daughter_jpi) is None
    parent_jpi = measured_parent_jpi if not parent_assumed else ("0+" if A % 2 == 0 else "1/2+")
    daughter_jpi = measured_daughter_jpi if not daughter_assumed else ("0+" if A % 2 == 0 else "1/2+")
    if I is not None or P is not None:
        parsed_spin = _parse_spin(parent_jpi) or (0.0, 1)
        parent_jpi = _format_spin_jpi(
            parsed_spin[0] if I is None else float(I),
            parsed_spin[1] if P is None else int(P),
        )
    auto_L = _minimum_L(parent_jpi, daughter_jpi)
    if auto_L is None:
        raise ValueError(
            "Ground-state alpha transition forbidden by the spin/parity triangle and parity rules."
        )
    L_eff = auto_L if L is None else int(L)
    if L_eff < 0 or (L is not None and int(L) != L):
        raise ValueError("L must be a non-negative integer.")
    if L_eff not in allowed_angular_momenta(parent_jpi, daughter_jpi):
        raise ValueError("Selected L violates the spin/parity selection rules for this transition.")
    L_source = "selection_rules" if L is None else "user"

    q_source = "user"
    q = float(q_alpha_mev) if q_alpha_mev is not None else None
    if q is None:
        q = _q_from_cards(parent_card, daughter_card, alpha_card)
        q_source = "NRV_LOCAL_MASS_EXCESS" if q is not None else q_source
    if q is None:
        q = _q_from_card_qvalues(parent_card)
        q_source = "NRV_LOCAL_QVALUE" if q is not None else q_source
    if q is None and reference.get("q_mev") is not None:
        q = float(reference["q_mev"])
        q_source = "acceptance_reference"
    if q is None:
        raise ValueError(
            "No Qα or compatible parent/daughter mass-excess values are available for this nuclide."
        )
    if q <= 0.0:
        return {
            "ok": True,
            "allowed": False,
            "nucleus": nucleus,
            "daughter": daughter,
            "Q_alpha_MeV": q,
            "q_source": q_source,
            "message": "Alpha decay is energetically forbidden because Qα ≤ 0.",
        }

    default_v0, v0_source = _default_v0(Z, A, nucleus["notation"])
    V0 = float(V0_mev) if V0_mev is not None else default_v0
    node_residual = None
    if V0_mev is not None:
        v0_source = "user"
    else:
        V0, node_residual = _node_adjusted_v0(Z, A, q, r0_eff, a_eff, L_eff)
        v0_source = "Numerov u(0)=0: first deeper regular solution from AlphaDecay.pdf p.4 starting depth"
    v0_initial = _initial_v0_formula(Z, A)

    chain_for_cache = _decay_chain(
        nucleus,
        _half_life_from_card(parent_card) or reference.get("exp_half_life_s"),
        reference.get("alpha_branch_pct"),
        card_provider,
    )
    key = (
        json.dumps(chain_for_cache, sort_keys=True, default=str),
        nucleus["notation"],
        round(q, 8),
        round(V0, 6),
        round(r0_eff, 6),
        round(a_eff, 6),
        int(L_eff),
        bool(include_curves),
        # После загрузки локальных данных старый ответ из справочника уже не подходит
        bool(parent_card),
        bool(daughter_card),
        bool(alpha_card),
        parent_jpi,
        hashlib.sha256(
            json.dumps(
                [parent_card, daughter_card, alpha_card], sort_keys=True, default=str, ensure_ascii=False
            ).encode()
        ).hexdigest(),
        _half_life_from_card(parent_card),
        _mass_excess_kev(parent_card),
        _mass_excess_kev(daughter_card),
    )
    hit = _cache_get(key)
    if hit is not None:
        return hit

    levels, levels_source = _source_levels(nucleus["notation"], daughter_card, parent_jpi, q)
    wkb = _wkb_for_q(Z, A, q, V0, r0_eff, a_eff, L_eff)
    numerov = _numerov_transmission_and_profile(
        Z, A, q, V0, r0_eff, a_eff, L_eff, rmin_fm=2.0, rmax_fm=max(100.0, wkb["r3_fm"] * 1.25), h_fm=0.005
    )
    log10_t_num = math.log10(LN2) - math.log10(wkb["assault_frequency_s_inv"]) - numerov["log10_P"]

    half_exp = _half_life_from_card(parent_card)
    exp_source = "NRV_LOCAL" if half_exp is not None else None
    if half_exp is None and reference.get("exp_half_life_s") is not None:
        half_exp = float(reference["exp_half_life_s"])
        exp_source = "acceptance_reference"

    half_lives = {
        "exp": {
            "available": half_exp is not None and math.isfinite(half_exp),
            "T_s": half_exp if half_exp is not None and math.isfinite(half_exp) else None,
            "log10T": math.log10(half_exp) if half_exp is not None and math.isfinite(half_exp) else None,
            "source": exp_source,
        },
        "wkb": _half_life_payload(float(wkb["log10T_s"])),
        "vs_2": _half_life_payload(empirical_log10_seconds(Z, A, q, "vs_2")),
        "vs_3": _half_life_payload(empirical_log10_seconds(Z, A, q, "vs_3")),
        "sob": _half_life_payload(empirical_log10_seconds(Z, A, q, "sob")),
        "schrodinger_numerov": _half_life_payload(log10_t_num),
    }

    line_levels = []
    for level in levels:
        item = dict(level)
        assumed = _parse_spin(item.get("jpi")) is None
        if assumed:
            item["jpi"] = "0+" if A % 2 == 0 else "1/2+"
        item["spin_assumed"] = assumed or parent_assumed
        item["allowed_l"] = allowed_angular_momenta(parent_jpi, item.get("jpi"))
        item["L"] = _minimum_L(parent_jpi, item.get("jpi"))
        line_levels.append(item)
    lines = _line_table(Z, A, q, V0, r0_eff, a_eff, line_levels)
    exp_lines = reference.get("exp_lines_keV") or []

    chain = chain_for_cache
    R0 = r0_eff * (A - 4) ** (1.0 / 3.0)
    profile = _potential_profile(
        Z, A, q, V0, r0_eff, a_eff, L_eff, wkb["r2_fm"], wkb["r3_fm"], numerov=numerov
    )

    warnings: list[str] = []
    if any(c.get("mass_estimated", False) for c in (parent_card, daughter_card, alpha_card)):
        warnings.append(
            "At least one AME2020 mass is extrapolated, not an experimental measurement; Q and half-lives inherit this uncertainty."
        )
    if parent_assumed or daughter_assumed:
        warnings.append(
            (
                "Spin/parity unavailable or ambiguous: minimum spin and positive parity "
                "assumed. Alpha branching predictions are conditional on this assumption."
            )
        )
    warnings.append(
        (
            "WKB uses Sα=1 and minimum allowed l. Automatic V0 is the first deeper Numerov "
            "solution with u(0)=0; no isotope-specific half-life calibration is applied. "
            "Other allowed partial-wave amplitudes and preformation hindrance are not "
            "modelled."
        )
    )
    if half_exp is None:
        warnings.append(
            "Experimental half-life is not available from the local NRV card or the embedded reference. The theoretical values are not measurements."
        )
    if q_source == "acceptance_reference":
        warnings.append(
            "Qα is using the embedded NRV acceptance reference because compatible local mass data were not available."
        )
    if (
        half_exp is not None
        and wkb.get("log10T_s") is not None
        and abs(math.log10(half_exp) - float(wkb["log10T_s"])) > 1.0
    ):
        warnings.append(
            (
                "WKB differs from the experimental half-life by more than one order of "
                "magnitude. This can reflect the potential/preformation approximation; the "
                "displayed WKB value is NOT an experimental measurement or a unit conversion of "
                "it."
            )
        )
    if levels_source == "ground_state_only":
        warnings.append("No daughter-level scheme was found; only the ground-state transition is shown.")
    if v0_source == "legacy_nrv1_regression":
        warnings.append(
            "V0 uses an NRV1 compatibility calibration for this acceptance nucleus; the original formula value is shown separately."
        )
    if not (84 <= Z <= 111 and 128 <= (A - Z) <= 161):
        warnings.append("Empirical [4] estimate is an extrapolation outside its fitted Z/N region.")
    ratio = None
    if half_lives["wkb"]["T_s"] and half_lives["schrodinger_numerov"]["T_s"]:
        ratio = max(half_lives["wkb"]["T_s"], half_lives["schrodinger_numerov"]["T_s"]) / min(
            half_lives["wkb"]["T_s"], half_lives["schrodinger_numerov"]["T_s"]
        )
        if ratio > 10.0:
            warnings.append(
                "WKB and Numerov penetration estimates differ by more than a factor of 10; check the potential and matching boundaries."
            )

    result = {
        "ok": True,
        "allowed": True,
        "nucleus": nucleus,
        "daughter": daughter,
        "process": f"{A}{nucleus['symbol']} -> {A - 4}{daughter['symbol']} + α",
        "Q_alpha_MeV": q,
        "empirical_extrapolation": not (84 <= Z <= 111 and 128 <= (A - Z) <= 161),
        "Q_alpha_keV": q * 1000.0,
        "q_source": q_source,
        "spin_parity": {
            "parent": parent_jpi,
            "daughter_ground": daughter_jpi,
            "source": "user"
            if I is not None or P is not None
            else ("NRV_LOCAL" if _spin_parity(parent_card) else "fallback"),
        },
        "half_lives": half_lives,
        "potential": {
            "V0_MeV": V0,
            "V0_source": v0_source,
            "V0_node_residual": node_residual,
            "V0_node_grid_fm": 0.005 if node_residual is not None else None,
            "V0_initial_formula_MeV": v0_initial,
            "r0_fm": r0_eff,
            "r0_source": "legacy_constant" if r0_fm is None else "user",
            "a_fm": a_eff,
            "a_source": "legacy_constant" if a_fm is None else "user",
            "R0_fm": R0,
            "I": _parse_spin(parent_jpi)[0] if _parse_spin(parent_jpi) else None,
            "P": _parse_spin(parent_jpi)[1] if _parse_spin(parent_jpi) else None,
            "isospin_asymmetry": _isospin_asymmetry(Z, A),
            "Tz": _isospin_tz(Z, A),
            "L": L_eff,
            "L_source": L_source,
            "r2_fm": float(wkb["r2_fm"]),
            "r3_fm": float(wkb["r3_fm"]),
            "barrier_height_MeV": profile["barrier_height_MeV"],
        },
        "wkb": {k: v for k, v in wkb.items() if k != "roots_fm"},
        "numerov": {
            "available": half_lives["schrodinger_numerov"]["available"],
            "wkb_consistency_factor": ratio,
            "P": profile["numerov_P"],
            "log10_P": profile["numerov_log10_P"],
            "h_fm": profile["numerov_h_fm"],
            "T_s": half_lives["schrodinger_numerov"]["T_s"],
            "log10T": half_lives["schrodinger_numerov"]["log10T"],
            "wkb_ratio": ratio,
        },
        "lines": lines,
        "levels_source": levels_source,
        "exp_lines_keV": [float(x) for x in exp_lines],
        "chain": chain,
        "potential_profile": profile,
        "half_life_curve": _half_life_curve(Z, A, q, V0, r0_eff, a_eff, L_eff) if include_curves else None,
        "warnings": warnings,
        "source_audit": {
            "evaluated_sources": [
                parent_card.get("source_audit"),
                daughter_card.get("source_audit"),
                alpha_card.get("source_audit"),
            ],
            "mass_estimated": any(
                c.get("mass_estimated", False) for c in (parent_card, daughter_card, alpha_card)
            ),
            "mass_convention": "neutral atomic mass excesses; He-4 neutral atom, electron counts balance",
            "parent_mass_excess_keV": _mass_excess_kev(parent_card),
            "daughter_mass_excess_keV": _mass_excess_kev(daughter_card),
            "alpha_mass_excess_keV": _mass_excess_kev(alpha_card) or MASS_EXCESS_HE4_KEV,
            "parent_spin_assumed": parent_assumed,
            "daughter_spin_assumed": daughter_assumed,
            "allowed_ground_l": allowed_angular_momenta(parent_jpi, daughter_jpi),
            "parent_card": bool(parent_card),
            "daughter_card": bool(daughter_card),
            "alpha_card": bool(alpha_card),
            "reference_source": reference.get("reference_source"),
            "q": q_source,
            "levels": levels_source,
            "experimental_half_life": exp_source,
            "V0": v0_source,
            "L": L_source,
            "r0": "legacy_constant" if r0_fm is None else "user",
            "a": "legacy_constant" if a_fm is None else "user",
        },
    }
    return _cache_put(key, result)
