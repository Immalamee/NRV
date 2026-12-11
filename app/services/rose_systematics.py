from __future__ import annotations

"""Small, auditable adapters for the published formulas exposed by ROSE.

NRV does not vendor or import ROSE.  The equations and mean coefficients below are
re-evaluated directly and converted to the NRV radius convention.  This keeps the
result reproducible on an offline workstation and avoids making the optical-model
calculator depend on the ROSE emulator package.

Sources:
- Koning-Delaroche adapter and coefficients:
  https://github.com/bandframework/rose/blob/main/src/rose/koning_delaroche.py
  https://github.com/bandframework/rose/blob/main/src/data/KD_default.json
- Whitehead-Lim-Holt adapter and mean coefficients:
  https://github.com/bandframework/rose/blob/main/src/rose/wlh.py
  https://github.com/bandframework/rose/blob/main/src/data/WLH_mean.json
"""

import math
from typing import Any, Callable

from app.services.nuclear_utils import parse_nucleus


_KD = {
    "hartree_fock": {
        "V1_0": 59.30,
        "V1_asymm": 21.0,
        "V1_A": 0.024,
        "V2_0_n": 0.007228,
        "V2_A_n": 1.48e-6,
        "V3_0_n": 1.994e-5,
        "V3_A_n": 2.0e-8,
        "V2_0_p": 0.007067,
        "V2_A_p": 4.23e-6,
        "V3_0_p": 1.729e-5,
        "V3_A_p": 1.136e-8,
        "V4_0": 7.0e-9,
        "r_0": 1.3039,
        "r_A": 0.4054,
        "a_0": 0.6778,
        "a_A": 1.487e-4,
    },
    "coulomb": {"r_C_0": 1.198, "r_C_A": 0.697, "r_C_A2": 12.994},
    "real_so": {"V1_0": 5.922, "V1_A": 0.0030, "V2_0": 0.0040, "r_0": 1.1854, "r_A": 0.647, "a_0": 0.59},
    "imag_so": {"W1_0": -3.1, "W2_0": 160.0},
    "imag_volume": {
        "W1_0_n": 12.195,
        "W1_A_n": 0.0167,
        "W1_0_p": 14.667,
        "W1_A_p": 0.009629,
        "W2_0": 73.55,
        "W2_A": 0.0795,
    },
    "imag_surface": {
        "D1_0": 16.0,
        "D1_asymm": 16.0,
        "D2_0": 0.0180,
        "D2_A": 0.003802,
        "D2_A2": 8.0,
        "D2_A3": 156.0,
        "D3_0": 11.5,
        "r_0": 1.3424,
        "r_A": 0.01585,
        "a_0_n": 0.5446,
        "a_A_n": 1.656e-4,
        "a_0_p": 0.5187,
        "a_A_p": 5.205e-4,
    },
}

_WLH = {
    "real": {
        "p": [
            53.6540319643,
            0.300042293,
            -0.0001192337,
            2.1471e-06,
            12.918410608,
            0.1330858829,
            0.0003328253,
            1.3041479419,
            0.2938537968,
            0.0008039876,
            6.8659e-06,
            0.779602661,
            0.0001182833,
            5.4588e-06,
            0.0445486378,
            0.5571679352,
        ],
        "n": [
            52.6912521913,
            0.2849592984,
            -0.0002654968,
            2.6234e-06,
            21.0895801061,
            0.2847889774,
            0.0010745253,
            1.2978610209,
            0.312492324,
            0.0008999731,
            8.6727e-06,
            0.741279032,
            0.0008329878,
            1.02475e-05,
            0.2792868326,
            0.8764603676,
        ],
    },
    "imag_volume": {
        "p": [
            4.3701953072,
            0.2267714208,
            0.000338132,
            11.4340928806,
            0.077068475,
            0.6541271675,
            46.0846969827,
            0.6099691135,
            58.2530624354,
            0.6418349689,
            1.5491e-06,
            0.5616542778,
            0.2708915659,
            14.3691362537,
            0.4184493049,
            0.0024314838,
        ],
        "n": [
            2.8722965665,
            0.2480075276,
            0.0004858014,
            8.7072302176,
            0.0246183387,
            0.5629863841,
            79.8221560535,
            0.7264601343,
            86.5142396423,
            0.9175065953,
            3.6419e-06,
            0.2391198977,
            0.5849807386,
            6.7877182692,
            0.0529392097,
            0.0005803378,
        ],
    },
    "imag_surface": {
        "p": [
            0.8982409214,
            0.0351390393,
            0.8135662888,
            0.1214099645,
            0.9505407272,
            0.4391797103,
            0.003947669,
            0.7649106373,
        ],
        "n": [
            1.6408748071,
            0.0395001751,
            2.355450576,
            0.1418364594,
            1.2882811754,
            1.4774733457,
            0.0030997663,
            0.8506076645,
        ],
    },
    "real_so": {
        "p": [9.6195980947, 0.0085112416, 1.276250854, 0.8685769478, 0.8032951951, 0.0003508356],
        "n": [9.6220335001, 0.0085454732, 1.2794000707, 0.8734769907, 0.8060570111, 0.0003509748],
    },
}


def _projectile_tag(projectile: str) -> str | None:
    nucleus = parse_nucleus(projectile)
    if not nucleus:
        return None
    if nucleus.z == 0 and nucleus.a == 1:
        return "n"
    if nucleus.z == 1 and nucleus.a == 1:
        return "p"
    return None


def _converted_r0(radius_coefficient: float, projectile_a: int, target_a: int) -> float:
    """В исходной формуле R = r₀ Aₜ^(1/3), в NRV коэффициент относится к сумме радиусов"""
    target_scale = target_a ** (1.0 / 3.0)
    collision_scale = projectile_a ** (1.0 / 3.0) + target_scale
    return radius_coefficient * target_scale / max(collision_scale, 1e-12)


def _geometry_diagnostics(payload: dict[str, Any]) -> dict[str, Any]:
    active = {
        "r0": payload.get("r0"),
        "a": payload.get("a"),
        "imag_r0": payload.get("imag_r0"),
        "imag_a": payload.get("imag_a"),
        "surface_imag_r0": payload.get("surface_imag_r0"),
        "surface_imag_a": payload.get("surface_imag_a"),
        "spin_orbit_real_r0": payload.get("spin_orbit_real_r0"),
        "spin_orbit_real_a": payload.get("spin_orbit_real_a"),
        "coulomb_r0": payload.get("coulomb_r0"),
    }
    invalid: dict[str, Any] = {}
    for key, value in active.items():
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            invalid[key] = value
            continue
        if not math.isfinite(numeric) or numeric <= 0.0:
            invalid[key] = numeric
    return {
        "ok": not invalid,
        "invalid_fields": invalid,
        "checked_fields": active,
        "policy": "reject_nonphysical_geometry_without_clamping",
    }


def _system(projectile: str, target: str) -> tuple[str, Any, Any]:
    tag = _projectile_tag(projectile)
    p, t = parse_nucleus(projectile), parse_nucleus(target)
    if tag is None or not p or not t:
        raise ValueError("ROSE KD/WLH adapters are available only for neutron or proton projectiles")
    return tag, p, t


def evaluate_kd(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    tag, p, t = _system(projectile, target)
    a_number, z_number = float(t.a), float(t.z)
    delta = (a_number - 2.0 * z_number) / a_number
    factor = 1.0
    if tag == "p":
        delta *= -1.0
        factor = -1.0

    hf, iv, surf, rso, iso, coul = (
        _KD["hartree_fock"],
        _KD["imag_volume"],
        _KD["imag_surface"],
        _KD["real_so"],
        _KD["imag_so"],
        _KD["coulomb"],
    )
    ef = (-11.2814 + 0.02646 * a_number) if tag == "n" else (-8.4075 + 0.01378 * a_number)
    de = float(energy_mev) - ef
    v1 = hf["V1_0"] - hf["V1_asymm"] * delta - hf["V1_A"] * a_number
    v2 = hf[f"V2_0_{tag}"] - hf[f"V2_A_{tag}"] * a_number * factor
    v3 = hf[f"V3_0_{tag}"] - hf[f"V3_A_{tag}"] * a_number * factor
    v4 = hf["V4_0"]
    vv = v1 * (1.0 - v2 * de + v3 * de**2 - v4 * de**3)
    rv = hf["r_0"] - hf["r_A"] * a_number ** (-1.0 / 3.0)
    av = hf["a_0"] - hf["a_A"] * a_number

    w1 = iv[f"W1_0_{tag}"] + iv[f"W1_A_{tag}"] * a_number
    w2 = iv["W2_0"] + iv["W2_A"] * a_number
    wv = w1 * de**2 / max(de**2 + w2**2, 1e-12)

    d1 = surf["D1_0"] - surf["D1_asymm"] * delta
    d2 = surf["D2_0"] + surf["D2_A"] / (1.0 + math.exp((a_number - surf["D2_A3"]) / surf["D2_A2"]))
    wd = d1 * de**2 / max(de**2 + surf["D3_0"] ** 2, 1e-12) * math.exp(-d2 * de)
    rd = surf["r_0"] - surf["r_A"] * a_number ** (1.0 / 3.0)
    ad = surf[f"a_0_{tag}"] - surf[f"a_A_{tag}"] * a_number * factor

    vso1 = rso["V1_0"] + rso["V1_A"] * a_number
    vso = vso1 * math.exp(-rso["V2_0"] * de)
    wso = iso["W1_0"] * de**2 / max(de**2 + iso["W2_0"] ** 2, 1e-12)
    r_so = rso["r_0"] - rso["r_A"] * a_number ** (-1.0 / 3.0)

    rc0 = coul["r_C_0"] + coul["r_C_A"] * a_number ** (-2.0 / 3.0) + coul["r_C_A2"] * a_number ** (-5.0 / 3.0)
    if tag == "p":
        vc_bar = 1.73 / max(rc0, 1e-12) * z_number * a_number ** (-1.0 / 3.0)
        vv += v1 * vc_bar * (v2 - 2.0 * v3 * de + 3.0 * v4 * de**2)

    payload = {
        "potential_mode": "woods_saxon",
        "real_form": "volume",
        "imaginary_form": "superposition",
        "projectile_spin": 0.5,
        "v0": max(0.0, float(vv)),
        "r0": _converted_r0(rv, p.a, t.a),
        "a": max(0.01, float(av)),
        "w0": max(0.0, float(wv)),
        "imag_r0": _converted_r0(rv, p.a, t.a),
        "imag_a": max(0.01, float(av)),
        "surface_v0": 0.0,
        "surface_w0": max(0.0, float(wd)),
        "surface_imag_r0": _converted_r0(rd, p.a, t.a),
        "surface_imag_a": max(0.01, float(ad)),
        "spin_orbit_v0": float(vso),
        "spin_orbit_w0": float(wso),
        "spin_orbit_real_r0": _converted_r0(r_so, p.a, t.a),
        "spin_orbit_real_a": float(rso["a_0"]),
        "coulomb_r0": _converted_r0(rc0, p.a, t.a),
        "spin_orbit_mode": "j_split",
    }
    return {
        "payload": payload,
        "formula": {
            "kind": "published_formula_reimplemented_from_rose",
            "family": "Koning-Delaroche 2003",
            "source_adapter": "ROSE KDGlobal",
            "source_coefficients": "ROSE KD_default.json",
            "variables": {
                "A": t.a,
                "Z": t.z,
                "delta": delta,
                "fermi_energy_mev": ef,
                "energy_lab_mev": energy_mev,
            },
            "evaluated": {"Vv": vv, "Wv": wv, "Wd": wd, "Vso": vso, "Wso": wso},
        },
        "warnings": [
            "The ROSE/KD coefficients were converted from the target-radius convention to the NRV collision-radius convention.",
            "Use only inside the published neutron/proton applicability region and validate against the selected experiment.",
        ],
    }


def evaluate_wlh(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    tag, p, t = _system(projectile, target)
    a_number, z_number, energy = float(t.a), float(t.z), float(energy_mev)
    delta = (a_number - 2.0 * z_number) / a_number
    factor = -1.0 if tag == "n" else 1.0

    real = _WLH["real"][tag]
    uv0, uv1, uv2, uv3, uv4, uv5, uv6, rv0, rv1, rv2, rv3, av0, av1, av2, av3, av4 = real
    uv = (
        uv0
        - uv1 * energy
        + uv2 * energy**2
        + uv3 * energy**3
        + factor * (uv4 - uv5 * energy + uv6 * energy**2) * delta
    )
    rv = rv0 - rv1 * energy + rv2 * energy**2 - rv3 * a_number ** (-1.0 / 3.0)
    av = av0 - factor * av1 * energy - av2 * energy**2 - (av3 - av4 * delta) * delta

    iv = _WLH["imag_volume"][tag]
    uw0, uw1, uw2, uw3, uw4, rw0, rw1, rw2, rw3, rw4, rw5, aw0, aw1, aw2, aw3, aw4 = iv
    uw = uw0 + uw1 * energy - uw2 * energy**2 + (factor * uw3 - uw4 * energy) * delta
    rw = rw0 + (rw1 + rw2 * a_number) / max(rw3 + a_number + rw4 * energy, 1e-12) + rw5 * energy**2
    aw = aw0 - (aw1 * energy) / (-aw2 - energy) + (aw3 - aw4 * energy) * delta

    surf = _WLH["imag_surface"][tag]
    ud0, ud1, ud2, ud3, rd0, rd1, rd2, ad0 = surf
    ud = ud0 - ud1 * energy - (ud2 - ud3 * energy) * delta
    rd = rd0 - rd2 * energy - rd1 * a_number ** (-1.0 / 3.0)

    so = _WLH["real_so"][tag]
    uso0, uso1, rso0, rso1, aso0, aso1 = so
    uso = uso0 - uso1 * a_number
    r_so = rso0 - rso1 * a_number ** (-1.0 / 3.0)
    a_so = aso0 - aso1 * a_number

    payload = {
        "potential_mode": "woods_saxon",
        "real_form": "volume",
        "imaginary_form": "superposition",
        "projectile_spin": 0.5,
        "v0": max(0.0, float(uv)),
        "r0": _converted_r0(rv, p.a, t.a),
        "a": max(0.01, float(av)),
        "w0": max(0.0, float(uw)),
        "imag_r0": _converted_r0(rw, p.a, t.a),
        "imag_a": max(0.01, float(aw)),
        "surface_v0": 0.0,
        "surface_w0": max(0.0, float(ud)),
        "surface_imag_r0": _converted_r0(rd, p.a, t.a),
        "surface_imag_a": max(0.01, float(ad0)),
        "spin_orbit_v0": float(uso),
        "spin_orbit_w0": 0.0,
        "spin_orbit_real_r0": _converted_r0(r_so, p.a, t.a),
        "spin_orbit_real_a": max(0.01, float(a_so)),
        "coulomb_r0": _converted_r0(rv, p.a, t.a),
        "spin_orbit_mode": "j_split",
    }
    return {
        "payload": payload,
        "formula": {
            "kind": "published_formula_reimplemented_from_rose",
            "family": "Whitehead-Lim-Holt",
            "source_adapter": "ROSE WLHGlobal",
            "source_coefficients": "ROSE WLH_mean.json",
            "variables": {"A": t.a, "Z": t.z, "delta": delta, "energy_lab_mev": energy_mev},
            "evaluated": {"Vv": uv, "Wv": uw, "Wd": ud, "Vso": uso},
        },
        "warnings": [
            "WLH is a microscopic global nucleon potential; the ROSE mean coefficients are represented in NRV Woods-Saxon component form.",
            (
                "ROSE notes that its energized WLH emulator does not support Coulomb; NRV uses "
                "the evaluated real radius for the finite-size proton Coulomb radius."
            ),
            "Validate the adapted result against experiment before selection.",
        ],
    }


ROSE_SYSTEMATICS: dict[str, dict[str, Any]] = {
    "rose-kd-global": {
        "name": "ROSE / Koning-Delaroche global n,p OMP",
        "family": "rose_koning_delaroche",
        "evaluator": evaluate_kd,
        "projectile_tags": {"n", "p"},
        "target_a_min": 24,
        "target_a_max": 209,
        "energy_min_mev": 0.001,
        "energy_max_mev": 200.0,
        "reference": "A.J. Koning and J.P. Delaroche, Nucl. Phys. A713 (2003); ROSE KDGlobal adapter",
        "calculation_kind": "published_formula",
    },
    "rose-wlh-global": {
        "name": "ROSE / Whitehead-Lim-Holt mean n,p OMP",
        "family": "rose_whitehead_lim_holt",
        "evaluator": evaluate_wlh,
        "projectile_tags": {"n", "p"},
        "target_a_min": 16,
        "target_a_max": 240,
        "energy_min_mev": 1.0,
        "energy_max_mev": 200.0,
        "reference": "T.R. Whitehead, Y. Lim and J.W. Holt, Phys. Rev. Lett. 127, 182502 (2021); ROSE WLHGlobal mean coefficients",
        "calculation_kind": "published_formula_adapted_review_required",
        "automatic_use_disabled": True,
        "review_note": "WLH mean-coefficient geometry is kept research-only until the requested system and energy pass an explicit physical-geometry review.",
    },
}


def rose_candidates(projectile: str, target: str, energy_mev: float) -> list[dict[str, Any]]:
    tag = _projectile_tag(projectile)
    target_nucleus = parse_nucleus(target)
    if tag is None or not target_nucleus:
        return []
    rows: list[dict[str, Any]] = []
    for key, meta in ROSE_SYSTEMATICS.items():
        in_mass = meta["target_a_min"] <= target_nucleus.a <= meta["target_a_max"]
        in_energy = meta["energy_min_mev"] <= energy_mev <= meta["energy_max_mev"]
        score = 54.0 + (18.0 if in_mass else -25.0) + (18.0 if in_energy else -25.0)
        reasons = ["neutron/proton projectile supported by the ROSE global formula"]
        reasons.append(
            "target mass is inside the declared range"
            if in_mass
            else "target mass is outside the conservative declared range"
        )
        reasons.append(
            "energy is inside the declared range"
            if in_energy
            else "energy is outside the conservative declared range"
        )

        geometry: dict[str, Any] = {"ok": False, "invalid_fields": {}, "policy": "not_evaluated"}
        evaluation_error: str | None = None
        try:
            evaluated = meta["evaluator"](projectile, target, energy_mev)
            geometry = _geometry_diagnostics(evaluated.get("payload") or {})
            if not geometry["ok"]:
                evaluation_error = "Nonphysical ROSE geometry: " + ", ".join(
                    f"{name}={value}" for name, value in geometry["invalid_fields"].items()
                )
                reasons.append(evaluation_error)
                score -= 100.0
        except Exception as exc:
            evaluation_error = str(exc)
            reasons.append(f"formula evaluation failed: {evaluation_error}")
            score -= 100.0

        review_only = bool(meta.get("automatic_use_disabled", False))
        if review_only:
            reasons.append(str(meta.get("review_note") or "research review is required before calculation"))
        automatic_use_disabled = review_only or not in_mass or not in_energy or not geometry.get("ok", False)
        rows.append(
            {
                "id": f"rose:{key}",
                "source": "ROSE formula adapter",
                "name": meta["name"],
                "family": meta["family"],
                "score": score,
                "reason": "; ".join(reasons),
                "reasons": reasons,
                "adapter_status": "native" if key == "rose-kd-global" else "review_required",
                "energy_range_mev": [meta["energy_min_mev"], meta["energy_max_mev"]],
                "mass_range": [meta["target_a_min"], meta["target_a_max"]],
                "reference": meta["reference"],
                "calculation_kind": meta["calculation_kind"],
                "automatic_use_disabled": automatic_use_disabled,
                "requires_experimental_validation": True,
                "applicability_match": "declared_range"
                if in_mass and in_energy
                else "outside_declared_range",
                "geometry_diagnostics": geometry,
                "evaluation_error": evaluation_error,
            }
        )
    return rows


def evaluate_rose_candidate(
    candidate_id: str, projectile: str, target: str, energy_mev: float
) -> dict[str, Any]:
    key = candidate_id.split(":", 1)[1] if candidate_id.startswith("rose:") else candidate_id
    meta = ROSE_SYSTEMATICS.get(key)
    if not meta:
        raise ValueError(f"Unknown ROSE systematic {candidate_id}")
    evaluator: Callable[[str, str, float], dict[str, Any]] = meta["evaluator"]
    result = evaluator(projectile, target, energy_mev)
    geometry = _geometry_diagnostics(result.get("payload") or {})
    if not geometry["ok"]:
        details = ", ".join(f"{name}={value}" for name, value in geometry["invalid_fields"].items())
        raise ValueError(
            f"{meta['name']} produced nonphysical geometry for {projectile} + {target} at {energy_mev:g} MeV ({details}). "
            "NRV refuses to clamp published coefficients silently; keep this record for formula review instead."
        )
    automatic_use_disabled = bool(meta.get("automatic_use_disabled", False))
    return {
        **result,
        "candidate": {
            "id": f"rose:{key}",
            "source": "ROSE formula adapter",
            "name": meta["name"],
            "reference": meta["reference"],
            "calculation_kind": meta["calculation_kind"],
            "automatic_use_disabled": automatic_use_disabled,
        },
        "geometry_diagnostics": geometry,
        "calculation_kind": meta["calculation_kind"],
        "automatic_use_disabled": automatic_use_disabled,
    }
