from __future__ import annotations

# В статьях радиус задан через A мишени, в NRV учитываются оба ядра


from pathlib import Path
from typing import Any, Callable
import math

from app.services.nuclear_utils import parse_nucleus
from app.services.rose_systematics import evaluate_kd

Evaluator = Callable[[str, str, float], dict[str, Any]]

_REFERENCE_ROOT = Path(__file__).resolve().parents[1] / "reference_data" / "omp_articles"
_REFERENCE_FILES = {
    "becchetti-greenlees-1969": _REFERENCE_ROOT / "Becchetti_Greenlees_1969.pdf",
    "koning-delaroche-2003": _REFERENCE_ROOT / "Koning_Delaroche_2003_proton.pdf",
    "varner-ch89-1991": _REFERENCE_ROOT / "Varner_CH89_1991.pdf",
}


def reference_article_path(article_id: str) -> Path | None:
    path = _REFERENCE_FILES.get(str(article_id or "").strip())
    if path and path.exists() and path.is_file():
        return path
    return None


def _system(projectile: str, target: str, *, projectile_kind: str) -> tuple[Any, Any, float]:
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        raise ValueError(f"Cannot parse collision system {projectile} + {target}")
    actual = "n" if (p.z, p.a) == (0, 1) else "p" if (p.z, p.a) == (1, 1) else "other"
    if actual != projectile_kind:
        label = "neutron" if projectile_kind == "n" else "proton"
        raise ValueError(f"This parameterization requires a {label} projectile")
    delta = (float(t.a) - 2.0 * float(t.z)) / max(float(t.a), 1.0)
    return p, t, delta


def _collision_r0_from_radius(radius_fm: float, projectile_a: int, target_a: int) -> float:
    scale = float(projectile_a) ** (1.0 / 3.0) + float(target_a) ** (1.0 / 3.0)
    return float(radius_fm) / max(scale, 1e-12)


def _target_radius(coefficient: float, target_a: int, offset_fm: float = 0.0) -> float:
    return float(coefficient) * float(target_a) ** (1.0 / 3.0) + float(offset_fm)


def _base_payload(
    *,
    p: Any,
    t: Any,
    vv: float,
    rv: float,
    av: float,
    wv: float,
    wd: float,
    rw: float,
    aw: float,
    vso: float,
    rso: float,
    aso: float,
    rc: float | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "potential_mode": "woods_saxon",
        "real_form": "volume",
        "imaginary_form": "superposition",
        "projectile_spin": 0.5,
        "v0": max(0.0, float(vv)),
        "r0": _collision_r0_from_radius(rv, p.a, t.a),
        "a": max(0.01, float(av)),
        "w0": max(0.0, float(wv)),
        "imag_r0": _collision_r0_from_radius(rw, p.a, t.a),
        "imag_a": max(0.01, float(aw)),
        "surface_v0": 0.0,
        "surface_w0": max(0.0, float(wd)),
        "surface_imag_r0": _collision_r0_from_radius(rw, p.a, t.a),
        "surface_imag_a": max(0.01, float(aw)),
        "spin_orbit_mode": "j_split",
        "spin_orbit_v0": float(vso),
        "spin_orbit_w0": 0.0,
        "spin_orbit_real_r0": _collision_r0_from_radius(rso, p.a, t.a),
        "spin_orbit_real_a": max(0.01, float(aso)),
    }
    if rc is not None:
        payload["coulomb_r0"] = _collision_r0_from_radius(rc, p.a, t.a)
    return payload


def evaluate_becchetti_greenlees(
    projectile: str, target: str, energy_mev: float, *, kind: str
) -> dict[str, Any]:
    p, t, delta = _system(projectile, target, projectile_kind=kind)
    e = float(energy_mev)
    at13 = float(t.a) ** (1.0 / 3.0)
    if kind == "p":
        vv = 54.0 + 24.0 * delta - 0.32 * e + 0.4 * float(t.z) / max(at13, 1e-12)
        wv = 0.22 * e - 2.7
        wd = 11.8 - 0.25 * e + 12.0 * delta
        rw, aw = 1.32 * at13, 0.51 + 0.7 * delta
        rc = 1.32 * at13
    else:
        vv = 56.3 - 24.0 * delta - 0.32 * e
        wv = max(0.0, 0.22 * e - 1.56)
        wd = max(0.0, 13.0 - 0.25 * e - 12.0 * delta)
        rw, aw = 1.26 * at13, 0.58
        rc = None
    rv, av = 1.17 * at13, 0.75
    vso, rso, aso = 6.2, 1.01 * at13, 0.75
    payload = _base_payload(
        p=p, t=t, vv=vv, rv=rv, av=av, wv=wv, wd=wd, rw=rw, aw=aw, vso=vso, rso=rso, aso=aso, rc=rc
    )
    warnings: list[str] = []
    if t.a <= 40 or e > 50.0:
        warnings.append("Becchetti-Greenlees is evaluated outside its published A > 40, E <= 50 MeV domain.")
    if kind == "p" and (wv < 0.0 or wd < 0.0):
        warnings.append(
            "A published proton absorptive depth is negative at this energy; NRV disables that component at zero rather than using gain."
        )
    return {
        "payload": payload,
        "formula": {
            "kind": "published_becchetti_greenlees_1969",
            "projectile": "proton" if kind == "p" else "neutron",
            "variables": {"A": t.a, "Z": t.z, "N": t.n, "delta": delta, "energy_lab_mev": e},
            "evaluated": {"Vv": vv, "Wv": max(0.0, wv), "Wd": max(0.0, wd)},
            "radius_conversion": "Published target-only radii converted to NRV collision-radius coefficients without changing physical radii.",
            "article_id": "becchetti-greenlees-1969",
        },
        "warnings": warnings,
    }


def evaluate_bg_proton(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    return evaluate_becchetti_greenlees(projectile, target, energy_mev, kind="p")


def evaluate_bg_neutron(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    return evaluate_becchetti_greenlees(projectile, target, energy_mev, kind="n")


def evaluate_varner_ch89(projectile: str, target: str, energy_mev: float, *, kind: str) -> dict[str, Any]:
    p, t, delta = _system(projectile, target, projectile_kind=kind)
    e = float(energy_mev)
    at13 = float(t.a) ** (1.0 / 3.0)
    rc = 1.238 * at13 + 0.116
    ec = (1.73 * float(t.z) / max(rc, 1e-12)) if kind == "p" else 0.0
    effective_e = e - ec
    sign = 1.0 if kind == "p" else -1.0
    vv = 52.9 + sign * 13.1 * delta - 0.299 * effective_e
    wv = 7.8 / (1.0 + math.exp((35.0 - effective_e) / 16.0))
    wd = (10.0 + sign * 18.0 * delta) / (1.0 + math.exp((effective_e - 36.0) / 37.0))
    rv = 1.25 * at13 - 0.225
    rw = 1.33 * at13 - 0.42
    rso = 1.34 * at13 - 1.2
    payload = _base_payload(
        p=p,
        t=t,
        vv=vv,
        rv=rv,
        av=0.69,
        wv=wv,
        wd=wd,
        rw=rw,
        aw=0.69,
        vso=5.9,
        rso=rso,
        aso=0.63,
        rc=rc if kind == "p" else None,
    )
    in_energy = (16.0 <= e <= 65.0) if kind == "p" else (10.0 <= e <= 26.0)
    warnings: list[str] = []
    if not (40 <= t.a <= 209 and in_energy):
        warnings.append(
            "CH89/Varner is evaluated outside its published projectile-energy or target-mass domain."
        )
    return {
        "payload": payload,
        "formula": {
            "kind": "published_varner_ch89_1991",
            "projectile": "proton" if kind == "p" else "neutron",
            "variables": {
                "A": t.a,
                "Z": t.z,
                "N": t.n,
                "delta": delta,
                "energy_lab_mev": e,
                "coulomb_energy_mev": ec,
            },
            "evaluated": {"Vv": vv, "Wv": wv, "Wd": wd},
            "radius_conversion": "Published target-only radii, including offsets, converted to NRV collision-radius coefficients.",
            "article_id": "varner-ch89-1991",
        },
        "warnings": warnings,
    }


def evaluate_ch89_proton(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    return evaluate_varner_ch89(projectile, target, energy_mev, kind="p")


def evaluate_ch89_neutron(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    return evaluate_varner_ch89(projectile, target, energy_mev, kind="n")


def evaluate_koning_delaroche_proton(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    p, _, _ = _system(projectile, target, projectile_kind="p")
    if (p.z, p.a) != (1, 1):
        raise ValueError("Koning-Delaroche proton parameterization requires H-1/p")
    result = evaluate_kd(projectile, target, energy_mev)
    formula = dict(result.get("formula") or {})
    formula.update(
        {
            "kind": "published_koning_delaroche_2003_proton",
            "article_id": "koning-delaroche-2003",
            "implementation_note": "Direct offline evaluation of the coefficients reproduced in the attached proton parameterization PDF.",
        }
    )
    warnings = list(result.get("warnings") or [])
    return {**result, "formula": formula, "warnings": warnings}


PUBLISHED_NUCLEON_SYSTEMATICS: dict[str, dict[str, Any]] = {
    "becchetti-greenlees-1969-p": {
        "name": "Becchetti-Greenlees 1969 proton OMP",
        "family": "published_global_nucleon",
        "projectile_z": 1,
        "projectile_a_min": 1,
        "projectile_a_max": 1,
        "target_a_min": 41,
        "target_a_max": 300,
        "energy_min_mev": 0.001,
        "energy_max_mev": 50.0,
        "evaluator": evaluate_bg_proton,
        "reference": "F.D. Becchetti and G.W. Greenlees, Phys. Rev. 182 (1969) 1190",
        "source": "Bundled publication formula",
        "calculation_kind": "published_formula",
        "automatic_use_disabled": False,
        "reference_article_id": "becchetti-greenlees-1969",
    },
    "becchetti-greenlees-1969-n": {
        "name": "Becchetti-Greenlees 1969 neutron OMP",
        "family": "published_global_nucleon",
        "projectile_z": 0,
        "projectile_a_min": 1,
        "projectile_a_max": 1,
        "target_a_min": 41,
        "target_a_max": 300,
        "energy_min_mev": 0.001,
        "energy_max_mev": 50.0,
        "evaluator": evaluate_bg_neutron,
        "reference": "F.D. Becchetti and G.W. Greenlees, Phys. Rev. 182 (1969) 1190",
        "source": "Bundled publication formula",
        "calculation_kind": "published_formula",
        "automatic_use_disabled": False,
        "reference_article_id": "becchetti-greenlees-1969",
    },
    "koning-delaroche-2003-p": {
        "name": "Koning-Delaroche 2003 proton OMP",
        "family": "published_global_nucleon",
        "projectile_z": 1,
        "projectile_a_min": 1,
        "projectile_a_max": 1,
        "target_a_min": 24,
        "target_a_max": 209,
        "energy_min_mev": 0.001,
        "energy_max_mev": 200.0,
        "evaluator": evaluate_koning_delaroche_proton,
        "reference": "A.J. Koning and J.P. Delaroche, Nucl. Phys. A713 (2003) 231-310",
        "source": "Bundled publication formula",
        "calculation_kind": "published_formula",
        "automatic_use_disabled": False,
        "reference_article_id": "koning-delaroche-2003",
    },
    "varner-ch89-1991-p": {
        "name": "CH89 / Varner 1991 proton OMP",
        "family": "published_global_nucleon",
        "projectile_z": 1,
        "projectile_a_min": 1,
        "projectile_a_max": 1,
        "target_a_min": 40,
        "target_a_max": 209,
        "energy_min_mev": 16.0,
        "energy_max_mev": 65.0,
        "evaluator": evaluate_ch89_proton,
        "reference": "R.L. Varner et al., Phys. Rep. 201 (1991) 57-119",
        "source": "Bundled publication formula",
        "calculation_kind": "published_formula",
        "automatic_use_disabled": False,
        "reference_article_id": "varner-ch89-1991",
    },
    "varner-ch89-1991-n": {
        "name": "CH89 / Varner 1991 neutron OMP",
        "family": "published_global_nucleon",
        "projectile_z": 0,
        "projectile_a_min": 1,
        "projectile_a_max": 1,
        "target_a_min": 40,
        "target_a_max": 209,
        "energy_min_mev": 10.0,
        "energy_max_mev": 26.0,
        "evaluator": evaluate_ch89_neutron,
        "reference": "R.L. Varner et al., Phys. Rep. 201 (1991) 57-119",
        "source": "Bundled publication formula",
        "calculation_kind": "published_formula",
        "automatic_use_disabled": False,
        "reference_article_id": "varner-ch89-1991",
    },
}
