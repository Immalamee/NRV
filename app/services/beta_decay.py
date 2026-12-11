"""Энергии в кэВ, время в секундах"""

from __future__ import annotations

import copy
import json
import math
import re
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Callable

from scipy.integrate import quad, IntegrationWarning
from scipy.special import loggamma, gammaln

ME_KEV = 510.99895
ALPHA = 1 / 137.035999084
YEAR_S = 365.2422 * 86400
SYMBOLS = (
    "n H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu "
    "Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba "
    "La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb "
    "Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs "
    "Mt Ds Rg Cn Nh Fl Mc Lv Ts Og"
).split()

# Тип перехода зависит от ΔI и смены чётности
CLASSES = {
    (0, False): ("Allowed unfavored", 5.7, 0, 1.1),
    (1, False): ("Allowed unfavored", 5.7, 0, 1.1),
    (0, True): ("First forbidden", 7.5, 0, 1.5),
    (1, True): ("First forbidden", 7.5, 0, 1.5),
    (2, True): ("Unique first forbidden", 8.5, 1, 0.7),
    (2, False): ("Second forbidden", 12.1, 0, 1.0),
    (3, False): ("Unique second forbidden", 11.7, 2, 0.9),
    (3, True): ("Third forbidden", 18.2, 0, 0.6),
    (4, True): ("Unique third forbidden", 15.2, 3, None),
    (4, False): ("Fourth forbidden", 22.7, 0, None),
}


def parse_nuclide(value: str) -> dict:
    s = str(value).strip().replace(" ", "")
    m = re.fullmatch(r"([A-Za-z]{1,3})[-_]?(\d{1,3})", s)
    if m:
        sym, a = m.group(1).capitalize(), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,3})[-_]?([A-Za-z]{1,3})", s)
        if not m:
            raise ValueError("Введите ядро, например Ti-51 или 51Ti.")
        a, sym = int(m.group(1)), m.group(2).capitalize()
    if sym not in SYMBOLS[1:]:
        raise ValueError("Неизвестный символ элемента.")
    z = SYMBOLS.index(sym)
    if a < z or a < 1:
        raise ValueError("A должно быть целым положительным числом и A ≥ Z.")
    return dict(notation=f"{sym}-{a}", symbol=sym, Z=z, A=a, N=a - z)


def parse_spin(value):
    # Неизвестный спин нельзя принимать за 0+
    s = (
        str(value or "")
        .strip()
        .replace("−", "-")
        .replace("⁺", "+")
        .replace("⁻", "-")
        .replace("(", "")
        .replace(")", "")
    )
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:/(\d+))?\s*([+-])", s)
    if not m:
        return None
    den = float(m.group(2) or 1)
    if den == 0:
        return None
    j = float(m.group(1)) / den
    if not math.isfinite(j) or abs(j * 2 - round(j * 2)) > 1e-10:
        return None
    return j, 1 if m.group(3) == "+" else -1


def classify_transition(parent_jpi, daughter_jpi):
    p, d = parse_spin(parent_jpi), parse_spin(daughter_jpi)
    if p is None or d is None:
        return dict(
            type="Не задан Jπ", alpha=None, n=0, delta_I=None, parity_change=None, status="missing_spin"
        )
    delta = abs(p[0] - d[0])
    flip = p[1] != d[1]
    entry = CLASSES.get((delta, flip))
    if entry is None:
        return dict(
            type="Задайте log(ft)", alpha=None, n=0, delta_I=delta, parity_change=flip, status="unclassified"
        )
    name, alpha, n, unc = entry
    return dict(
        type=name,
        alpha=alpha,
        n=n,
        delta_I=delta,
        parity_change=flip,
        status="classified",
        alpha_uncertainty=unc,
    )


def unique_shape(w0, n):
    if n == 0:
        return 1.0
    x = w0 * w0 - 1
    y = w0 - 1
    if n == 1:
        return (0.6 * x - 0.2 * y) / 12
    if n == 2:
        return ((3 / 7) * x * x - (26 / 105) * x * y - (2 / 105) * y * y) / 1080
    if n == 3:
        return (x**3 / 3 - (9 / 35) * x * x * y - (2 / 35) * x * y * y - (8 / 105) * y**3) / 362880
    raise ValueError("Порядок уникального перехода должен быть 0-3.")


def radius(A):
    return 1.2e-13 * A ** (1 / 3) / 3.8615926796e-11


def _log_fermi(w, z, A, sign):
    p = math.sqrt((w - 1) * (w + 1))
    g = math.sqrt(1 - (ALPHA * z) ** 2)
    y = sign * ALPHA * z * w / p
    return (
        math.log(2 * (g + 1))
        + 2 * (g - 1) * math.log(2 * p * radius(A))
        + math.pi * y
        + 2 * float(loggamma(complex(g, y)).real)
        - 2 * float(gammaln(2 * g + 1))
    )


def spectrum_integrand(w, w0, z, A, channel):
    if w <= 1 or w >= w0:
        return 0.0
    p = math.sqrt((w - 1) * (w + 1))
    if channel == "beta_minus":
        correction = 1 + 0.5 * ALPHA * z * radius(A) * w / p
        logv = _log_fermi(w, z, A, 1) + math.log(p * w) + math.log(correction)
    elif channel == "beta_plus":
        v0 = 1.81 * ALPHA**2 * z ** (4 / 3)
        ws = w + v0
        ps = math.sqrt((ws - 1) * (ws + 1))
        # Множитель p(W)W сокращается со знаменателем поправки на экранирование
        logv = _log_fermi(ws, z, A, -1) + math.log(ps * ws)
    else:
        raise ValueError("Неизвестный β-канал.")
    return math.exp(logv) * ((w0 - w) ** 2)


@lru_cache(maxsize=4096)
def phase_space(z: int, A: int, Q_keV: float, channel: str, n: int = 0):
    if Q_keV <= 0:
        return 0.0, 0.0
    if not math.isfinite(Q_keV) or z < 0 or z >= 137 or A < 1:
        raise ValueError("Недопустимые параметры интеграла Ферми.")
    width = Q_keV / ME_KEV
    w0 = 1 + width

    def transformed(t):
        if t == 0:
            return 0.0
        w = 1 + width * t * t
        return spectrum_integrand(w, w0, z, A, channel) * 2 * width * t

    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always", IntegrationWarning)
        f, err = quad(transformed, 0, 1, epsabs=0, epsrel=1e-8, limit=200)
    if seen or not math.isfinite(f) or f <= 0 or err > 1e-6 * f:
        raise ValueError("Интеграл Ферми не сошёлся; переход исключён.")
    c = unique_shape(w0, n)
    if c <= 0 or not math.isfinite(c):
        raise ValueError("Недопустимый форм-фактор.")
    return f * c, err * c


def ec_phase_space(z, A, Q_atomic_keV, Ef_keV, n=0, bindings=None):
    b = dict(K=0.0136 * z * z, L_I=0.0136 * z * z / 8, L_II=0.0136 * z * z / 8)
    if bindings:
        for key in b:
            if key in bindings:
                v = float(bindings[key])
                if not math.isfinite(v) or v < 0:
                    raise ValueError("Энергия связи оболочки должна быть конечной и неотрицательной.")
                b[key] = v
    result = {}
    r = radius(A)
    for shell in ("K", "L_I", "L_II"):
        qkev = Q_atomic_keV - Ef_keV - b[shell]
        q = qkev / ME_KEV
        ze = z - (0.35 if shell == "K" else 4.15)
        item = dict(
            Q_keV=qkev,
            q=q,
            B_keV=b[shell],
            f=0.0,
            binding_source="table" if bindings and shell in bindings else "approximation",
        )
        if q > 0 and ze > 0:
            az = ALPHA * ze
            g = math.sqrt(1 - az * az)
            logcommon = (2 * g - 2) * math.log(2 * az * r) + 3 * math.log(az) - float(gammaln(2 * g + 1))
            if shell == "K":
                density = math.exp(logcommon) * 4 * (1 + g)
            else:
                root = math.sqrt(2 * g + 2)
                density = math.exp(logcommon) * (root + 2) * (2 * g + 1) / ((root + 1) * (2 * g + 2) ** g)
                if shell == "L_II":
                    density *= 3 / 16 * az * az
            c = 1.0 if n == 0 else q ** (2 * n) / {1: 12, 2: 1080, 3: 362880}[n]
            item["f"] = math.pi / 2 * q * q * density * c
        result[shell] = item
    return sum(x["f"] for x in result.values()), result


@lru_cache(maxsize=1)
def _snapshot():
    path = Path(__file__).resolve().parents[1] / "reference_data" / "beta_snapshot_v1.json"
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot_info():
    s = _snapshot()
    return dict(
        version=s["version"], sources=s["sources"], nuclides=sorted(s["nuclides"]), coverage=s["coverage"]
    )


def _mass(card):
    # Электронную массу вычитаем только из атомной
    if card.get("mass_excess_kev") is not None:
        v = float(card["mass_excess_kev"])
    elif card.get("mass_excess_keV") is not None:
        v = float(card["mass_excess_keV"])
    elif card.get("mass_excess_mev") is not None:
        v = float(card["mass_excess_mev"]) * 1000
    elif card.get("atomic_mass_u") is not None and card.get("A") is not None:
        v = (float(card["atomic_mass_u"]) - int(card["A"])) * 931494.10242
    elif card.get("atomic_mass_kev") is not None and card.get("A") is not None:
        v = float(card["atomic_mass_kev"]) - int(card["A"]) * 931494.10242
    else:
        return None
    return v if math.isfinite(v) else None


def recalculate_rates(result, alpha_overrides=None):
    result = copy.deepcopy(result)
    overrides = alpha_overrides or {}
    known = {row["id"] for row in result["transitions"]}
    if set(overrides) - known:
        raise ValueError("Поправка log(ft) относится к другому ядру или отсутствующему уровню.")
    for row in result["transitions"]:
        if row["id"] in overrides:
            v = overrides[row["id"]]
            a = None if v is None else float(v)
            if a is not None and (not math.isfinite(a) or not -20 <= a <= 100):
                raise ValueError("log(ft) должен быть конечным числом от −20 до 100.")
            row["alpha"] = a
            row["alpha_source"] = "classification" if v is None else "user"
        row.update(T_s=None, intensity_pct=None, rate=None)
        if row["status"] in ("unclassified", "calculated", "alpha_required"):
            if row.get("alpha") is None:
                row["status"] = "alpha_required"
            elif row.get("f") is not None and row["f"] > 0:
                row["T_s"] = 10 ** row["alpha"] / row["f"]
                row["rate"] = 1 / row["T_s"]
                row["status"] = "calculated"
    total = math.fsum(row["rate"] or 0.0 for row in result["transitions"])
    result["T_s"] = 1 / total if total > 0 else None
    for row in result["transitions"]:
        if row["rate"] is not None:
            row["intensity_pct"] = 100 * row["rate"] / total
    for name, ch in result["channels"].items():
        rate = math.fsum(row["rate"] or 0.0 for row in result["transitions"] if row["channel"] == name)
        ch["T_s"] = 1 / rate if rate > 0 else None
        ch["branch_pct"] = 100 * rate / total if total > 0 else None
    exp = result.get("exp_T_s")
    result["theory_exp_ratio"] = result["T_s"] / exp if exp and result["T_s"] is not None else None
    result["calculated"] = total > 0
    result["message"] = (
        None
        if total > 0
        else "Нет рассчитанных переходов: проверьте массы, доступность уровней, Jπ и log(ft)."
    )
    return result


def calculate_beta_decay(notation, *, alpha_overrides=None, card_provider: Callable | None = None):
    nuc = parse_nuclide(notation)
    A, Z = nuc["A"], nuc["Z"]
    s = _snapshot()

    def card(name):
        return copy.deepcopy((card_provider(name) if card_provider else s["nuclides"].get(name)) or {})

    parent = card(nuc["notation"])
    pm = _mass(parent)
    result = dict(
        ok=True,
        nucleus=nuc,
        parent_jpi=parent.get("spin_parity"),
        transitions=[],
        channels={},
        exp_T_s=parent.get("half_life_s")
        if parent.get("half_life_s") is not None
        and math.isfinite(float(parent["half_life_s"]))
        and float(parent["half_life_s"]) > 0
        else None,
        warnings=[],
        data_version=s["version"] if card_provider is None else "provider",
        sources=s["sources"] if card_provider is None else [],
        approximation="Baseline TЗ: ae− approximation, β+ screening, Cn≈C̄n; EC K/L shells.",
    )
    result["source_audit"] = {
        nuc["notation"]: parent.get("source_audit", []) or parent.get("mass_source", "versioned snapshot")
    }
    if pm is None:
        result["warnings"].append("Нет оценённой атомной массы исходного ядра; расчёт Q недоступен.")
    for channel, zd in [("beta_minus", Z + 1), ("beta_plus", Z - 1), ("ec", Z - 1)]:
        if not 1 <= zd < len(SYMBOLS):
            continue
        daughter = f"{SYMBOLS[zd]}-{A}"
        dc = card(daughter)
        dm = _mass(dc)
        result["source_audit"][daughter] = dc.get("source_audit", []) or dc.get(
            "mass_source", "versioned snapshot"
        )
        if dc.get("mass_estimated") or parent.get("mass_estimated"):
            result["warnings"].append(
                f"{daughter}: AME2020 mass extrapolation; Q and half-life are estimates."
            )
        atomic_q = pm - dm if pm is not None and dm is not None else None
        q = None if atomic_q is None else atomic_q - (2 * ME_KEV if channel == "beta_plus" else 0.0)
        ch = dict(
            daughter=daughter,
            Q_keV=q,
            T_s=None,
            available=q is not None and q > 0,
            q_definition="atomic mass difference; shell binding subtracted per transition"
            if channel == "ec"
            else "kinetic endpoint to ground state",
        )
        if channel == "ec" and q is not None:
            _, ground_shells = ec_phase_space(Z, A, q, 0, bindings=parent.get("electron_bindings_keV"))
            ch["Q_shells_keV"] = {k: v["Q_keV"] for k, v in ground_shells.items()}
            ch["available"] = any(v["Q_keV"] > 0 for v in ground_shells.values())
        result["channels"][channel] = ch
        if q is None:
            result["warnings"].append(f"{channel}: нет массы {daughter}; канал не рассчитан.")
            continue
        # Уровни выше Q оставляем в таблице, хотя переход на них запрещён
        levels = dc.get("levels") or []
        if not levels and ch["available"]:
            result["warnings"].append(f"Нет схемы уровней {daughter}.")
        energies = set()
        for level in sorted(levels, key=lambda x: x["energy_keV"]):
            e = float(level["energy_keV"])
            if not math.isfinite(e) or e < 0:
                raise ValueError("Недопустимая энергия уровня.")
            if e in energies:
                continue
            energies.add(e)
            cls = classify_transition(parent.get("spin_parity"), level.get("jpi"))
            row = dict(
                id=f"{channel}:{e:.6f}",
                channel=channel,
                daughter=daughter,
                energy_keV=e,
                jpi=level.get("jpi"),
                Qf_keV=q - e,
                type=cls["type"],
                delta_I=cls["delta_I"],
                parity_change=cls["parity_change"],
                n=cls["n"],
                default_alpha=cls["alpha"],
                alpha=cls["alpha"],
                alpha_source="classification",
                alpha_uncertainty=cls.get("alpha_uncertainty"),
                f=None,
                integration_error=None,
                T_s=None,
                intensity_pct=None,
                status=cls["status"],
                exp_intensity_pct=parent.get("intensities", {}).get(f"{channel}:{e:.6f}"),
            )
            if channel == "ec":
                _, shells = ec_phase_space(Z, A, atomic_q, e, cls["n"], parent.get("electron_bindings_keV"))
                row["shells"] = shells
                accessible = any(v["Q_keV"] > 0 for v in shells.values())
            else:
                accessible = row["Qf_keV"] > 0
            if not accessible:
                row["status"] = "energy_forbidden"
            elif cls["status"] != "missing_spin":
                try:
                    if channel == "ec":
                        row["f"], row["shells"] = ec_phase_space(
                            Z, A, atomic_q, e, cls["n"], parent.get("electron_bindings_keV")
                        )
                    else:
                        row["f"], row["integration_error"] = phase_space(
                            zd, A, row["Qf_keV"], channel, cls["n"]
                        )
                    if row["f"] <= 0 or not math.isfinite(row["f"]):
                        raise ValueError("Недопустимый f.")
                    row["status"] = "calculated" if cls["alpha"] is not None else "alpha_required"
                except (ValueError, OverflowError, ZeroDivisionError) as exc:
                    row["status"] = "numerical_error"
                    row["f"] = None
                    result["warnings"].append(f"{daughter}, {e:g} кэВ: {exc}")
            result["transitions"].append(row)
        if levels and 0.0 not in energies:
            result["warnings"].append(f"{daughter}: основное состояние отсутствует в данных.")
    result["warnings"].append(
        (
            "Теория использует приближения Ферми и средние log(ft). Расхождения с "
            "экспериментом возможны из-за матричных элементов, gA, неполной схемы уровней и "
            "Jπ."
        )
    )
    return recalculate_rates(result, alpha_overrides)
