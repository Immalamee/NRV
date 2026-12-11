from __future__ import annotations

from typing import Any, Callable

import numpy as np

from app.services.nuclear_utils import parse_nucleus
from app.services.optical_model import OpticalModelInput, build_potential, parse_system
from app.services.ripl4 import RIPL4Error, RIPL4Library
from app.services.rose_systematics import evaluate_rose_candidate, rose_candidates
from app.services.published_nucleon_omps import PUBLISHED_NUCLEON_SYSTEMATICS
from app.services.sample_case import sample_profile
from app.services.systematic_selector import recommend_systematics

Evaluator = Callable[[str, str, float], dict[str, Any]]


def _sample_formula(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    profile = sample_profile()
    return {
        "payload": dict(profile["optical_parameters"]),
        "formula": {
            "kind": "legacy_reference_case",
            "expression": "Fixed parameter set reconstructed from the legacy NRV Sample workflow",
            "variables": {"projectile": projectile, "target": target, "energy_lab_mev": energy_mev},
        },
        "warnings": []
        if (projectile == "He-3" and target == "C-14" and abs(energy_mev - 72.0) < 1e-6)
        else ["This fixed Sample parameter set is calibrated only for 3He + 14C at 72 MeV."],
    }


def _nrv_heavy_ion_volume(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    p, t = parse_nucleus(projectile), parse_nucleus(target)
    if not p or not t:
        raise ValueError("Cannot parse collision partners")
    e_per_a = energy_mev / max(p.a, 1)
    charge_scale = (p.z * t.z) / max(p.a ** (1 / 3) + t.a ** (1 / 3), 1e-9)
    v0 = max(35.0, min(120.0, 75.0 - 0.65 * e_per_a + 0.06 * charge_scale))
    w0 = max(5.0, min(45.0, 10.0 + 0.32 * e_per_a + 0.018 * charge_scale))
    return {
        "payload": {
            "potential_mode": "woods_saxon",
            "real_form": "volume",
            "imaginary_form": "volume",
            "v0": v0,
            "r0": 1.17,
            "a": 0.63,
            "w0": w0,
            "imag_r0": 1.20,
            "imag_a": 0.70,
            "surface_v0": 0.0,
            "surface_w0": 0.0,
            # В этой параметризации спин-орбитальный член не задан
            "spin_orbit_mode": "off",
            "spin_orbit_v0": 0.0,
            "spin_orbit_w0": 0.0,
        },
        "formula": {
            "kind": "transparent_nrv_starting_formula",
            "expression": "V=clip(75-0.65*E/A_p+0.06*Z_p*Z_t/(A_p^(1/3)+A_t^(1/3)),35,120); W=clip(10+0.32*E/A_p+0.018*charge_scale,5,45)",
            "variables": {"energy_per_projectile_nucleon": e_per_a, "charge_scale": charge_scale},
        },
        "warnings": ["NRV built-in starting formula; validate against experiment before scientific use."],
    }


def _cook_reduced_radius(coefficient: float, projectile_a: int, target_a: int) -> float:
    """У Кука R = r₀ Aₜ^(1/3), в NRV в радиус входят массы обоих ядер"""
    at13 = float(target_a) ** (1.0 / 3.0)
    ap13 = float(projectile_a) ** (1.0 / 3.0)
    return float(coefficient) * at13 / max(ap13 + at13, 1e-12)


def _cook_lithium(projectile: str, target: str, energy_mev: float, *, isotope: int) -> dict[str, Any]:
    p_nucleus, t_nucleus = parse_nucleus(projectile), parse_nucleus(target)
    if not p_nucleus or not t_nucleus:
        raise ValueError("Cannot parse collision partners for Cook lithium OMP")
    if p_nucleus.z != 3 or p_nucleus.a != isotope:
        raise ValueError(f"Cook {isotope}Li OMP requires a {isotope}Li projectile")
    if isotope == 6:
        v0, real_coefficient, real_a = 109.5, 1.326, 0.811
        w0 = 58.16 - 0.328 * t_nucleus.a + 0.00075 * t_nucleus.a**2
        imag_coefficient, imag_a = 1.534, 0.884
        energy_range = [13.0, 156.0]
    else:
        v0, real_coefficient, real_a = 114.2, 1.286, 0.853
        w0 = 40.13 - 0.341 * t_nucleus.a + 0.00093 * t_nucleus.a**2
        imag_coefficient, imag_a = 1.739, 0.809
        energy_range = [28.0, 88.0]
    real_r0 = _cook_reduced_radius(real_coefficient, p_nucleus.a, t_nucleus.a)
    imag_r0 = _cook_reduced_radius(imag_coefficient, p_nucleus.a, t_nucleus.a)
    coulomb_r0 = _cook_reduced_radius(1.3, p_nucleus.a, t_nucleus.a)
    in_scope = 24 <= t_nucleus.a <= 208 and energy_range[0] <= float(energy_mev) <= energy_range[1]
    warnings = (
        []
        if in_scope
        else [
            f"Cook {isotope}Li formula is evaluated outside its published A/E range; experimental validation is required."
        ]
    )
    return {
        "payload": {
            "potential_mode": "woods_saxon",
            "real_form": "volume",
            "imaginary_form": "volume",
            "v0": v0,
            "r0": real_r0,
            "a": real_a,
            "w0": max(0.0, w0),
            "imag_r0": imag_r0,
            "imag_a": imag_a,
            "surface_v0": 0.0,
            "surface_w0": 0.0,
            "spin_orbit_mode": "off",
            "spin_orbit_v0": 0.0,
            "spin_orbit_w0": 0.0,
            "coulomb_r0": coulomb_r0,
        },
        "formula": {
            "kind": "published_cook_1982_parameterization",
            "projectile": f"{isotope}Li",
            "real_depth_mev": v0,
            "imaginary_depth_expression": (
                "58.16 - 0.328*A + 0.00075*A^2" if isotope == 6 else "40.13 - 0.341*A + 0.00093*A^2"
            ),
            "target_mass": t_nucleus.a,
            "energy_lab_mev": float(energy_mev),
            "published_energy_range_mev": energy_range,
            "published_target_mass_range": [24, 208],
            "radius_conversion": "Cook R_i=r_i*A_t^(1/3) converted to NRV r0 for R=r0*(A_p^(1/3)+A_t^(1/3))",
        },
        "warnings": warnings,
    }


def _cook_li6(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    return _cook_lithium(projectile, target, energy_mev, isotope=6)


def _cook_li7(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    return _cook_lithium(projectile, target, energy_mev, isotope=7)


def _nrv_heavy_ion_superposition(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    result = _nrv_heavy_ion_volume(projectile, target, energy_mev)
    p = parse_nucleus(projectile)
    e_per_a = energy_mev / max(p.a if p else 1, 1)
    payload = dict(result["payload"])
    payload.update(
        {
            "imaginary_form": "superposition",
            "surface_w0": max(2.0, min(18.0, 9.0 - 0.12 * e_per_a)),
            "surface_imag_r0": 0.72,
            "surface_imag_a": 0.48,
        }
    )
    result["payload"] = payload
    result["formula"] = {
        **result["formula"],
        "expression": result["formula"]["expression"] + "; Ws=clip(9-0.12*E/A_p,2,18)",
    }
    return result


_BUILTINS: dict[str, dict[str, Any]] = {
    "cook-1982-li6": {
        "name": "Cook 1982 global 6Li OMP",
        "family": "published_global_lithium",
        "projectile_z": 3,
        "projectile_a_min": 6,
        "projectile_a_max": 6,
        "target_a_min": 24,
        "target_a_max": 208,
        "energy_min_mev": 13.0,
        "energy_max_mev": 156.0,
        "evaluator": _cook_li6,
        "reference": "J. Cook, Nuclear Physics A388 (1982) 153-172",
        "source": "Published formula",
        "calculation_kind": "published_formula_adapted",
        "automatic_use_disabled": False,
    },
    "cook-1982-li7": {
        "name": "Cook 1982 global 7Li OMP",
        "family": "published_global_lithium",
        "projectile_z": 3,
        "projectile_a_min": 7,
        "projectile_a_max": 7,
        "target_a_min": 24,
        "target_a_max": 208,
        "energy_min_mev": 28.0,
        "energy_max_mev": 88.0,
        "evaluator": _cook_li7,
        "reference": "J. Cook, Nuclear Physics A388 (1982) 153-172",
        "source": "Published formula",
        "calculation_kind": "published_formula_adapted",
        "automatic_use_disabled": False,
    },
    "legacy-sample-he3-c14": {
        "name": "Legacy NRV Sample 3He + 14C",
        "family": "legacy_reference",
        "projectile_z": 2,
        "target_z": 6,
        "projectile_a_min": 3,
        "projectile_a_max": 3,
        "target_a_min": 14,
        "target_a_max": 14,
        "energy_min_mev": 72.0,
        "energy_max_mev": 72.0,
        "evaluator": _sample_formula,
        "reference": "Legacy NRV Sample screen",
        "calculation_kind": "verified_reference",
        "automatic_use_disabled": False,
    },
    "nrv-heavy-ion-volume-v1": {
        "name": "NRV experimental heavy-ion volume start",
        "family": "experimental_formula",
        "projectile_a_min": 3,
        "projectile_a_max": 300,
        "target_a_min": 6,
        "target_a_max": 300,
        "energy_min_mev": 1.0,
        "energy_max_mev": 1000.0,
        "evaluator": _nrv_heavy_ion_volume,
        "reference": "Unverified NRV exploratory formula; not a published global OMP",
        "calculation_kind": "experimental_formula",
        "automatic_use_disabled": True,
    },
    "nrv-heavy-ion-superposition-v1": {
        "name": "NRV experimental heavy-ion volume + surface start",
        "family": "experimental_formula",
        "projectile_a_min": 3,
        "projectile_a_max": 300,
        "target_a_min": 6,
        "target_a_max": 300,
        "energy_min_mev": 1.0,
        "energy_max_mev": 1000.0,
        "evaluator": _nrv_heavy_ion_superposition,
        "reference": "Unverified NRV exploratory formula; not a published global OMP",
        "calculation_kind": "experimental_formula",
        "automatic_use_disabled": True,
    },
}


_BUILTINS.update(PUBLISHED_NUCLEON_SYSTEMATICS)


def _builtin_score(
    meta: dict[str, Any], projectile: str, target: str, energy_mev: float
) -> tuple[float, list[str]]:
    p, t = parse_nucleus(projectile), parse_nucleus(target)
    if not p or not t:
        return -1e9, ["unparsed collision system"]
    reasons = []
    score = 0.0
    if meta["projectile_a_min"] <= p.a <= meta["projectile_a_max"]:
        score += 20
        reasons.append("projectile mass is in range")
    else:
        score -= 50
        reasons.append("projectile mass is outside the declared range")
    expected_z = meta.get("projectile_z")
    if expected_z is not None:
        if int(expected_z) == p.z:
            score += 20
            reasons.append("projectile charge is an exact match")
        else:
            score -= 100
            reasons.append("projectile element is outside the declared formula")
    if meta["target_a_min"] <= t.a <= meta["target_a_max"]:
        score += 20
        reasons.append("target mass is in range")
    else:
        score -= 50
        reasons.append("target mass is outside the declared range")
    if meta["energy_min_mev"] <= energy_mev <= meta["energy_max_mev"]:
        score += 20
        reasons.append("energy is in range")
    else:
        score -= 30
        reasons.append("energy is outside the declared range")
    if (
        meta["family"] == "legacy_reference"
        and projectile == "He-3"
        and target == "C-14"
        and abs(energy_mev - 72) < 1e-6
    ):
        score += 100
        reasons.insert(0, "exact legacy Sample match")
    return score, reasons


def _builtin_applicability(
    meta: dict[str, Any], projectile: str, target: str, energy_mev: float
) -> dict[str, Any]:
    p, t = parse_nucleus(projectile), parse_nucleus(target)
    if not p or not t:
        return {
            "projectile_match": False,
            "target_match": False,
            "energy_match": False,
            "hard_incompatible": True,
            "applicability_match": "unparsed_system",
            "requires_experimental_validation": False,
        }
    projectile_mass_match = int(meta["projectile_a_min"]) <= int(p.a) <= int(meta["projectile_a_max"])
    projectile_charge_match = meta.get("projectile_z") is None or int(meta["projectile_z"]) == int(p.z)
    target_mass_match = int(meta["target_a_min"]) <= int(t.a) <= int(meta["target_a_max"])
    target_charge_match = meta.get("target_z") is None or int(meta["target_z"]) == int(t.z)
    energy_match = float(meta["energy_min_mev"]) <= float(energy_mev) <= float(meta["energy_max_mev"])
    projectile_match = projectile_mass_match and projectile_charge_match
    target_match = target_mass_match and target_charge_match
    hard_incompatible = not projectile_match
    if hard_incompatible:
        match = "wrong_projectile"
    elif target_match and energy_match:
        match = "declared_range"
    else:
        match = "outside_declared_range"
    return {
        "projectile_match": projectile_match,
        "projectile_mass_match": projectile_mass_match,
        "projectile_charge_match": projectile_charge_match,
        "target_match": target_match,
        "target_mass_match": target_mass_match,
        "target_charge_match": target_charge_match,
        "energy_match": energy_match,
        "hard_incompatible": hard_incompatible,
        "applicability_match": match,
        "requires_experimental_validation": bool(
            not hard_incompatible and (not target_match or not energy_match)
        ),
    }


def list_global_omp_candidates(
    projectile: str, target: str, energy_mev: float, *, limit: int = 40, include_external: bool = True
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    diagnostics: list[str] = []
    try:
        recommendations = recommend_systematics(
            projectile, target, energy_mev, limit=max(limit, 20), include_external=include_external
        )
        published = list(recommendations.get("recommended") or [])
        nearby = list(recommendations.get("nearby_references") or [])
        analogues = list(recommendations.get("projectile_analogue_references") or [])
        for item in published + nearby + analogues:
            analogue = (
                item.get("applicability_match") == "projectile_analogue"
                or item.get("declared_validation_scope") == "outside_projectile_scope"
            )
            outside_scope = (
                analogue
                or item.get("applicability_match") == "nearby_reference"
                or item.get("declared_validation_scope") == "outside_declared_range"
            )
            candidate_prefix = "ripl-analogue" if analogue else "ripl"
            source_projectile = item.get("source_projectile") or item.get("projectile")
            suffix = (
                f" · {source_projectile} analogue"
                if analogue
                else " · nearby reference"
                if outside_scope
                else ""
            )
            rows.append(
                {
                    "id": f"{candidate_prefix}:{item['library_id']}",
                    "source": "RIPL-4",
                    "name": f"RIPL-4 #{item['library_id']} · {item.get('first_author') or item.get('parameter_author') or 'OMP'}"
                    + suffix,
                    "family": "ripl4_projectile_analogue"
                    if analogue
                    else "ripl4_nearby"
                    if outside_scope
                    else "ripl4",
                    "score": float(item.get("recommendation_score") or 0.0),
                    "reason": item.get("recommendation_reason") or "RIPL-4 applicability match",
                    "reasons": [item.get("recommendation_reason") or "RIPL-4 applicability match"],
                    "adapter_status": item.get("adapter_status"),
                    "energy_range_mev": [item.get("energy_min_mev"), item.get("energy_max_mev")],
                    "mass_range": [item.get("a_min"), item.get("a_max")],
                    "charge_range": [item.get("z_min"), item.get("z_max")],
                    "reference": item.get("reference"),
                    "summary": item.get("summary"),
                    "raw": item,
                    "calculation_kind": item.get("calculation_kind")
                    or ("published_formula_outside_scope" if outside_scope else "published_formula"),
                    # Потенциал для соседнего ядра годится как стартовое приближение
                    "automatic_use_disabled": item.get("adapter_status") not in {"native", "adapted"},
                    "requires_experimental_validation": bool(outside_scope),
                    "scope_penalty": 35.0 if analogue else 15.0 if outside_scope else 0.0,
                    "applicability_match": "projectile_analogue"
                    if analogue
                    else "nearby_reference"
                    if outside_scope
                    else "declared_range",
                    "distance": {
                        "target_z": item.get("target_z_distance"),
                        "target_a": item.get("target_a_distance"),
                        "energy_mev": item.get("energy_distance_mev"),
                    }
                    if outside_scope
                    else None,
                    "formula_audit": {
                        "library_id": item.get("library_id"),
                        "record_reference": item.get("reference"),
                        "adapter_status": item.get("adapter_status"),
                        "evaluation": (
                            "RIPL coefficient record evaluated as a projectile analogue and admitted to experiment-validated comparison"
                            if analogue
                            else "RIPL coefficient record evaluated outside its declared applicability and admitted to experiment-validated comparison"
                            if outside_scope
                            else "RIPL coefficient record evaluated for the requested projectile, target and energy"
                        ),
                        "source_projectile": source_projectile,
                        "requested_projectile": projectile,
                    },
                }
            )
        if not published:
            diagnostics.append("No RIPL-4 record exactly covers the requested projectile, target and energy.")
        if nearby:
            diagnostics.append(
                f"Added {len(nearby)} nearest same-projectile RIPL-4 reference record(s) for manual comparison."
            )
        if analogues:
            diagnostics.append(
                f"Added {len(analogues)} published RIPL-4 projectile-analogue record(s) for manual comparison."
            )
    except Exception as exc:
        diagnostics.append(f"RIPL-4 candidate search failed: {exc}")
    for candidate_id, meta in _BUILTINS.items():
        score, reasons = _builtin_score(meta, projectile, target, energy_mev)
        applicability = _builtin_applicability(meta, projectile, target, energy_mev)
        rows.append(
            {
                "id": f"builtin:{candidate_id}",
                "source": meta.get("source", "NRV built-in"),
                "name": meta["name"],
                "family": meta["family"],
                "score": score,
                "reason": "; ".join(reasons),
                "reasons": reasons,
                "adapter_status": "native",
                "energy_range_mev": [meta["energy_min_mev"], meta["energy_max_mev"]],
                "mass_range": [meta["target_a_min"], meta["target_a_max"]],
                "collision_class_model": bool(meta.get("collision_class_model"))
                and applicability["projectile_match"],
                "reference": meta["reference"],
                "reference_article_id": meta.get("reference_article_id"),
                "reference_article_url": (
                    f"/api/global-omp/reference-article/{meta['reference_article_id']}"
                    if meta.get("reference_article_id")
                    else None
                ),
                "calculation_kind": meta.get("calculation_kind", "experimental_formula"),
                "automatic_use_disabled": bool(
                    meta.get("automatic_use_disabled", meta.get("family") != "legacy_reference")
                )
                or applicability["hard_incompatible"],
                "hard_incompatible": applicability["hard_incompatible"],
                "projectile_match": applicability["projectile_match"],
                "target_match": applicability["target_match"],
                "energy_match": applicability["energy_match"],
                "applicability_match": applicability["applicability_match"],
                "requires_experimental_validation": applicability["requires_experimental_validation"],
                "applicability": applicability,
            }
        )
    p_nucleus = parse_nucleus(projectile)
    for item in rose_candidates(projectile, target, energy_mev):
        # Для протонов формула Koning-Delaroche уже есть в каталоге, иначе она появится в списке дважды
        if p_nucleus and (p_nucleus.z, p_nucleus.a) == (1, 1) and item.get("id") == "rose:rose-kd-global":
            continue
        rows.append(item)
    rows.sort(key=lambda item: float(item.get("score") or -1e9), reverse=True)
    return {
        "query": {"projectile": projectile, "target": target, "energy_mev": energy_mev},
        "items": [{**row, **_reference_links(row)} for row in rows[: max(1, limit)]],
        "selection_policy": [
            "exact reaction/energy benchmark",
            "published RIPL-4 applicability and native adapter support",
            "nearest same-projectile RIPL-4 records are compared outside scope and must win by experimental validation",
            "nearest supported-projectile RIPL-4 analogues may be screened and fitted, but retain an explicit scope penalty",
            "published Cook 1982 formulas for exact 6Li/7Li projectiles",
            "bundled Becchetti-Greenlees, Koning-Delaroche and CH89/Varner nucleon formulas",
            "published ROSE KD/WLH formulas for supported neutron/proton systems",
            "regional/global range match",
            "verified legacy reference cases",
            "experimental formulas remain visible for manual exploration but are excluded from automatic selection",
        ],
        "diagnostics": diagnostics,
    }


def initial_global_omp(projectile: str, target: str, energy_lab: float, source_mode: str) -> dict[str, Any]:
    """Стартовый потенциал выбирается по области применимости, без сравнения с экспериментом"""
    from app.services.omp_screening import shortlist

    catalog = list_global_omp_candidates(projectile, target, energy_lab, limit=100, include_external=False)
    rows = [
        row
        for row in catalog["items"]
        if str(row.get("calculation_kind", "")).startswith("published_formula")
    ]
    eligible, _ = shortlist(rows, target, energy_lab, source_mode, limit=len(rows))
    for row in eligible:
        if row["screening_level"] != 1:
            break
        if row["outside"] or row.get("evaluation_error"):
            continue
        try:
            evaluated = evaluate_global_omp(row["id"], projectile, target, energy_lab, preview_points=0)
            fields = evaluated["payload"]
            candidate = OpticalModelInput(
                projectile=projectile, target=target, energy_mev=energy_lab, **fields
            )
            values = candidate.model_dump()
            for field, fallback in {
                "imag_r0": "r0",
                "imag_a": "a",
                "surface_real_r0": "surface_r0",
                "surface_real_a": "surface_a",
                "surface_imag_r0": "surface_r0",
                "surface_imag_a": "surface_a",
                "spin_orbit_real_r0": "spin_orbit_r0",
                "spin_orbit_real_a": "spin_orbit_a",
            }.items():
                if values[field] is None:
                    values[field] = values[fallback]
            radii = (
                "r0",
                "a",
                "imag_r0",
                "imag_a",
                "surface_real_r0",
                "surface_real_a",
                "surface_imag_r0",
                "surface_imag_a",
                "spin_orbit_real_r0",
                "spin_orbit_real_a",
            )
            if not fields or not all(np.isfinite(values[key]) and values[key] > 0 for key in radii):
                continue
            potential = build_potential(candidate, parse_system(projectile, target))
            if not all(np.isfinite(potential[key]).all() for key in ("central", "spin_orbit")):
                continue
            keys = (
                "real_form",
                "imaginary_form",
                "v0",
                "w0",
                "surface_v0",
                "surface_w0",
                "spin_orbit_v0",
                "spin_orbit_w0",
                "projectile_spin",
            )
            payload = {key: values[key] for key in (*keys, *radii)}
            payload["coulomb_r0"] = potential["geometry"]["coulomb_r0"]
            return {"candidate": {"id": row["id"], "name": row["name"]}, "payload": payload}
        except (ValueError, RIPL4Error, ArithmeticError):
            continue
    return {"candidate": None, "payload": None}


_PUBLICATION_URLS = {
    "becchetti-greenlees-1969": "https://doi.org/10.1103/PhysRev.182.1190",
    "koning-delaroche-2003": "https://doi.org/10.1016/S0375-9474(02)01321-0",
    "varner-ch89-1991": "https://doi.org/10.1016/0370-1573(91)90039-O",
    "builtin:cook-1982-li6": "https://www.sciencedirect.com/science/article/pii/0375947482905139",
    "builtin:cook-1982-li7": "https://www.sciencedirect.com/science/article/pii/0375947482905139",
    "rose:rose-kd-global": "https://doi.org/10.1016/S0375-9474(02)01321-0",
    "rose:rose-wlh-global": "https://doi.org/10.1103/PhysRevLett.127.182502",
}
_RIPL_CATALOG_URL = "https://github.com/IAEA-NDS/RIPL-4/blob/main/optical/om-data/om-index.txt"


def _reference_links(candidate):
    if candidate["source"] == "RIPL-4":
        return {"reference_url": _RIPL_CATALOG_URL, "reference_kind": "catalog"}
    publication = _PUBLICATION_URLS.get(candidate.get("reference_article_id") or candidate["id"])
    return {"reference_url": publication, "reference_kind": "publication"} if publication else {}


def evaluate_global_omp(
    candidate_id: str, projectile: str, target: str, energy_mev: float, *, preview_points: int = 160
) -> dict[str, Any]:
    if candidate_id.startswith("ripl:") or candidate_id.startswith("ripl-analogue:"):
        analogue = candidate_id.startswith("ripl-analogue:")
        library_id = int(candidate_id.split(":", 1)[1])
        evaluated = RIPL4Library().evaluate(
            library_id, projectile=projectile, target=target, energy_mev=energy_mev
        )
        payload = dict(evaluated.get("payload") or {})
        source = {
            "id": candidate_id,
            "source": "RIPL-4",
            "name": f"RIPL-4 #{library_id}" + (" · projectile analogue" if analogue else ""),
            "reference": (evaluated.get("record") or {}).get("reference"),
            "record": evaluated.get("record"),
            "metadata": evaluated.get("metadata"),
        }
        formula = {
            "kind": "published_ripl4_parameterization",
            "library_id": library_id,
            "reference": (evaluated.get("record") or {}).get("reference"),
            "record": evaluated.get("record"),
            "metadata": evaluated.get("metadata"),
            "evaluated_components": evaluated.get("components"),
            "audit": "Coefficients from om-parameter-u.dat were evaluated at the requested energy and converted to the NRV component convention.",
        }
        calculation_kind = "published_formula_projectile_analogue" if analogue else "published_formula"
        adapter_status = str((evaluated.get("metadata") or {}).get("adapter_status") or "")
        automatic_use_disabled = adapter_status in {"external_solver_only", "unsupported", "registry_only"}
        warnings = list(evaluated.get("warnings") or [])
        if analogue:
            metadata_projectile = str(
                (evaluated.get("metadata") or {}).get("projectile") or "another projectile"
            )
            warnings.insert(
                0,
                f"Projectile analogue: RIPL record is declared for {metadata_projectile}, not {projectile}; automatic comparison requires experimental validation.",
            )
    elif candidate_id.startswith("rose:"):
        calculated = evaluate_rose_candidate(candidate_id, projectile, target, energy_mev)
        payload = dict(calculated.get("payload") or {})
        meta = calculated.get("candidate") or {}
        source = {
            "id": candidate_id,
            "source": "ROSE formula adapter",
            "name": meta.get("name") or candidate_id,
            "reference": meta.get("reference"),
        }
        formula = calculated.get("formula") or {}
        calculation_kind = (
            calculated.get("calculation_kind") or meta.get("calculation_kind") or "published_formula_adapted"
        )
        automatic_use_disabled = bool(
            calculated.get("automatic_use_disabled", meta.get("automatic_use_disabled", False))
        )
        warnings = list(calculated.get("warnings") or [])
    elif candidate_id.startswith("builtin:"):
        key = candidate_id.split(":", 1)[1]
        meta = _BUILTINS.get(key)
        if not meta:
            raise ValueError(f"Unknown built-in Global OMP {candidate_id}")
        calculated = meta["evaluator"](projectile, target, energy_mev)
        payload = dict(calculated.get("payload") or {})
        source = {
            "id": candidate_id,
            "source": meta.get("source", "NRV built-in"),
            "name": meta["name"],
            "reference": meta["reference"],
            "reference_article_id": meta.get("reference_article_id"),
            "reference_article_url": (
                f"/api/global-omp/reference-article/{meta['reference_article_id']}"
                if meta.get("reference_article_id")
                else None
            ),
        }
        formula = calculated.get("formula") or {}
        calculation_kind = meta.get("calculation_kind", "experimental_formula")
        automatic_use_disabled = bool(meta.get("automatic_use_disabled", False))
        warnings = calculated.get("warnings") or []
    else:
        raise ValueError("candidate_id must start with ripl:, ripl-analogue:, rose:, or builtin:")

    source.update(_reference_links(source))

    fields = {k: v for k, v in payload.items() if k in OpticalModelInput.model_fields}
    if preview_points == 0:
        return {"candidate": source, "payload": fields}
    inp = OpticalModelInput(projectile=projectile, target=target, energy_mev=energy_mev, **fields)
    system = parse_system(projectile, target)
    potential = build_potential(inp, system)
    radius = np.asarray(potential["r"])
    preview_rmax = min(float(radius[-1]), max(14.0, float(potential["interaction_radius_fm"]) + 8.0), 20.0)
    available = np.flatnonzero(radius <= preview_rmax)
    if not len(available):
        available = np.arange(len(radius))
    indices = available[np.linspace(0, len(available) - 1, min(preview_points, len(available)), dtype=int)]
    volume_real = np.asarray(potential["volume_real"])
    surface_real = np.asarray(potential["surface_real"])
    volume_imag = np.asarray(potential["volume_imag"])
    surface_imag = np.asarray(potential["surface_imag"])
    preview = {
        "r_fm": radius[indices].round(5).tolist(),
        # Кулоновская часть уже входит в V, второй раз её прибавлять не нужно
        "real_total": np.real(np.asarray(potential["central"]))[indices].round(7).tolist(),
        "nuclear_real_total": (volume_real + surface_real)[indices].round(7).tolist(),
        "imag_total": (volume_imag + surface_imag)[indices].round(7).tolist(),
        "volume_real": volume_real[indices].round(7).tolist(),
        "volume_imag": volume_imag[indices].round(7).tolist(),
        "surface_real": surface_real[indices].round(7).tolist(),
        "surface_imag": surface_imag[indices].round(7).tolist(),
    }
    return {
        "candidate": source,
        "payload": fields,
        "formula": formula,
        "calculation_kind": calculation_kind,
        "automatic_use_disabled": automatic_use_disabled,
        "warnings": warnings,
        "preview": preview,
        "forms": {"real": inp.real_form, "imaginary": inp.imaginary_form},
        "applicability": next(
            (
                item
                for item in list_global_omp_candidates(projectile, target, energy_mev, limit=100)["items"]
                if item["id"] == candidate_id
            ),
            None,
        ),
    }
