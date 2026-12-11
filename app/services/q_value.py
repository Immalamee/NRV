from __future__ import annotations

import math
from typing import Any

import numpy as np

from app.services.mass_table import AMU_MEV, q_from_atomic_masses, table_summary
from app.services.nuclides import binding_energy_mev
from app.services.nuclear_utils import Nucleus, compound_nucleus, parse_nucleus, SYMBOL_BY_Z
from app.services.input_resolver import resolve_reaction_input, resolve_nuclear_token

HBARC = 197.3269804
E2 = 1.4399764


def _parse_many(values: list[str]) -> tuple[list[Nucleus], list[str]]:
    nuclei: list[Nucleus] = []
    errors: list[str] = []
    for value in values:
        clean = str(value or "").strip()
        if not clean:
            continue
        nucleus = parse_nucleus(clean)
        if nucleus:
            nuclei.append(nucleus)
        else:
            errors.append(clean)
    return nuclei, errors


def _semi_empirical_q(left: list[Nucleus], right: list[Nucleus]) -> float:
    return sum(binding_energy_mev(item) for item in right if item.a > 0) - sum(
        binding_energy_mev(item) for item in left if item.a > 0
    )


def _threshold_energy_mev(
    reactant_records: list[dict[str, Any]],
    product_records: list[dict[str, Any]],
    projectile_index: int,
    q_value_mev: float,
) -> float | None:
    if q_value_mev >= 0 or len(reactant_records) != 2 or not product_records:
        return 0.0 if q_value_mev >= 0 else None
    projectile_index = 0 if projectile_index not in {0, 1} else projectile_index
    target_index = 1 - projectile_index
    projectile_mass = float(reactant_records[projectile_index].get("atomic_mass_u") or 0.0) * AMU_MEV
    target_mass = float(reactant_records[target_index].get("atomic_mass_u") or 0.0) * AMU_MEV
    product_mass = sum(float(item.get("atomic_mass_u") or 0.0) * AMU_MEV for item in product_records)
    if projectile_mass <= 0 or target_mass <= 0 or product_mass <= 0:
        return None
    # Для неподвижной мишени s = mₚ² + mₜ² + 2mₜ(mₚ + Tлаб)
    threshold = (product_mass * product_mass - (projectile_mass + target_mass) ** 2) / (2.0 * target_mass)
    return max(0.0, threshold)


def reaction_calculation(
    reactants: list[str],
    products: list[str],
    *,
    projectile_index: int = 0,
    beam_energy_mev: float | None = None,
) -> dict[str, Any]:
    left, left_errors = _parse_many(reactants)
    right, right_errors = _parse_many(products)
    if left_errors or right_errors or not left or not right:
        return {
            "ok": False,
            "error": "Could not recognize all reaction participants. / Не удалось распознать всех участников реакции.",
            "unparsed": left_errors + right_errors,
        }

    z_left, a_left = sum(item.z for item in left), sum(item.a for item in left)
    z_right, a_right = sum(item.z for item in right), sum(item.a for item in right)
    conservation = {
        "charge": z_left == z_right,
        "mass_number": a_left == a_right,
        "z_before": z_left,
        "z_after": z_right,
        "a_before": a_left,
        "a_after": a_right,
    }
    if not conservation["charge"] or not conservation["mass_number"]:
        return {
            "ok": False,
            "error": "Charge or mass-number conservation is violated. / Нарушено сохранение заряда или массового числа.",
            "reactants": [item.as_dict() for item in left],
            "products": [item.as_dict() for item in right],
            "conservation": conservation,
        }

    # У фотона A = Z = 0 и нет строки в таблице атомных масс
    exact = q_from_atomic_masses(
        [item.normalized for item in left if item.a > 0],
        [item.normalized for item in right if item.a > 0],
    )
    if exact:
        q_value = float(exact["q_value_mev"])
        uncertainty = float(exact["uncertainty_mev"])
        method = "AME2020 atomic masses"
        status = (
            "evaluated" if not exact["contains_estimated_mass"] else "evaluated_with_extrapolated_entries"
        )
        threshold = _threshold_energy_mev(
            exact["reactant_records"],
            exact["product_records"],
            projectile_index,
            q_value,
        )
        mass_details = exact
    else:
        q_value = _semi_empirical_q(left, right)
        uncertainty = None
        threshold = None if q_value < 0 else 0.0
        method = "semi_empirical_binding_energy_difference"
        status = "fallback_estimate"
        mass_details = None

    available_energy = None
    energetically_allowed = None
    if beam_energy_mev is not None:
        beam_energy = float(beam_energy_mev)
        available_energy = beam_energy + q_value
        energetically_allowed = threshold is None or beam_energy + 1e-12 >= threshold

    return {
        "ok": True,
        "reactants": [item.as_dict() for item in left],
        "products": [item.as_dict() for item in right],
        "reaction_notation": " + ".join(item.compact for item in left)
        + " -> "
        + " + ".join(item.compact for item in right),
        "conservation": conservation,
        "q_value_mev": q_value,
        "q_value_uncertainty_mev": uncertainty,
        "reaction_character": "exothermic"
        if q_value > 0
        else ("thermoneutral" if abs(q_value) < 1e-12 else "endothermic"),
        "threshold_lab_mev": threshold,
        "beam_energy_mev": beam_energy_mev,
        "available_energy_mev": available_energy,
        "energetically_allowed": energetically_allowed,
        "mass_details": mass_details,
        "provenance": {
            "method": method,
            "status": status,
            "mass_table": table_summary(),
        },
    }


def reaction_from_input(
    *,
    reactants: list[str] | None = None,
    products: list[str] | None = None,
    expression: str | None = None,
    projectile_index: int = 0,
    beam_energy_mev: float | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    resolved = resolve_reaction_input(
        reactants=reactants,
        products=products,
        expression=expression,
        use_llm=use_llm,
    )
    if resolved.get("issues"):
        return {
            "ok": False,
            "status": "needs_input",
            "error": "Clarify the reaction-participant notation. / Нужно уточнить обозначения участников реакции.",
            "input_resolution": resolved,
            "needs_isotope_selection": resolved.get("needs_isotope_selection") or [],
            "unparsed": [x.get("raw") for x in resolved.get("unrecognized") or []],
        }
    if not resolved.get("products"):
        return {
            "ok": False,
            "status": "products_missing",
            "error": "Reaction products were not specified; use the channel-discovery tool. / Продукты реакции не заданы; используйте поиск возможных каналов.",
            "input_resolution": resolved,
        }
    energy = beam_energy_mev if beam_energy_mev is not None else resolved.get("energy_mev")
    result = reaction_calculation(
        resolved["reactants"],
        resolved["products"],
        projectile_index=projectile_index,
        beam_energy_mev=energy,
    )
    result["input_resolution"] = resolved
    return result


def discover_reaction_channels(
    projectile: str,
    target: str,
    *,
    beam_energy_mev: float | None = None,
    max_channels: int = 20,
) -> dict[str, Any]:
    """Поиск возможных каналов реакции, когда в запросе указаны только снаряд и мишень"""
    p_resolved = resolve_nuclear_token(projectile, role="projectile")
    t_resolved = resolve_nuclear_token(target, role="target")
    if not p_resolved.get("ok") or not t_resolved.get("ok"):
        issues = [x for x in (p_resolved, t_resolved) if not x.get("ok")]
        return {
            "ok": False,
            "status": "needs_input",
            "error": "Select concrete isotopes for the reaction participants. / Необходимо выбрать конкретные изотопы участников реакции.",
            "issues": issues,
            "needs_isotope_selection": [x for x in issues if x.get("status") == "needs_isotope"],
        }
    p = parse_nucleus(p_resolved["normalized"])
    t = parse_nucleus(t_resolved["normalized"])
    if not p or not t:
        return {
            "ok": False,
            "error": "Could not recognize the projectile or target. / Не удалось распознать налетающую частицу или мишень.",
        }
    compound = compound_nucleus(p, t)
    if not compound:
        return {
            "ok": False,
            "error": "Could not construct the compound nucleus. / Не удалось построить составное ядро.",
        }

    candidates: list[dict[str, Any]] = []
    capture = reaction_calculation(
        [p.normalized, t.normalized],
        [compound.normalized, "gamma"],
        projectile_index=0,
        beam_energy_mev=beam_energy_mev,
    )
    if capture.get("ok"):
        # Поле channel по-прежнему читают старые клиенты, перевод лежит в channel_en
        candidates.append(
            {
                "channel": "радиационный захват",
                "channel_en": "radiative capture",
                "channel_ru": "радиационный захват",
                "notation": f"{p.compact} + {t.compact} -> {compound.compact} + γ",
                **capture,
            }
        )

    ejectile_sets = [
        (["n"], "neutron channel", "нейтронный канал"),
        (["p"], "proton channel", "протонный канал"),
        (["d"], "deuteron channel", "дейтронный канал"),
        (["t"], "triton channel", "тритонный канал"),
        (["alpha"], "alpha channel", "альфа-канал"),
        (["n", "n"], "2n channel", "канал 2n"),
        (["p", "p"], "2p channel", "канал 2p"),
        (["n", "p"], "np channel", "канал np"),
        (["n", "alpha"], "n-alpha channel", "канал nα"),
        (["p", "alpha"], "p-alpha channel", "канал pα"),
    ]
    for ejectile_texts, label, label_ru in ejectile_sets:
        ejectiles = [parse_nucleus(x) for x in ejectile_texts]
        if any(e is None for e in ejectiles):
            continue
        valid_ejectiles = [e for e in ejectiles if e is not None]
        rz = compound.z - sum(e.z for e in valid_ejectiles)
        ra = compound.a - sum(e.a for e in valid_ejectiles)
        symbol = SYMBOL_BY_Z.get(rz)
        if not symbol or ra < rz or ra <= 0:
            continue
        residual = f"{symbol}-{ra}"
        products = [e.normalized for e in valid_ejectiles] + [residual]
        calc = reaction_calculation(
            [p.normalized, t.normalized], products, projectile_index=0, beam_energy_mev=beam_energy_mev
        )
        if not calc.get("ok"):
            continue
        candidates.append(
            {
                "channel": label_ru,
                "channel_en": label,
                "channel_ru": label_ru,
                "notation": calc.get("reaction_notation"),
                **calc,
            }
        )

    def rank(item: dict[str, Any]):
        threshold = item.get("threshold_lab_mev")
        allowed = item.get("energetically_allowed")
        return (
            0 if allowed is True else 1 if allowed is None else 2,
            float(threshold) if threshold is not None else 1e12,
            -float(item.get("q_value_mev") or -1e9),
        )

    candidates.sort(key=rank)
    return {
        "ok": True,
        "projectile": p.as_dict(),
        "target": t.as_dict(),
        "compound_nucleus": compound.as_dict(),
        "beam_energy_mev": beam_energy_mev,
        "channels": candidates[: max(1, max_channels)],
        "note": (
            "The list contains common energetically accessible channels; it does not "
            "predict branching probabilities or replace cross-section calculations."
        ),
        "note_ru": "Список показывает энергетически возможные распространённые каналы; он не определяет вероятности и не заменяет расчёт сечений.",
    }


def q_value_estimate(reactants: list[str], products: list[str]) -> dict[str, Any]:
    result = reaction_calculation(reactants, products)
    if result.get("ok"):
        result["q_value_mev_estimate"] = result.get("q_value_mev")
    return result


def _hill_wheeler_transmission(energy_mev: float, barrier_mev: float, curvature_mev: float) -> float:
    x = 2.0 * math.pi * (barrier_mev - energy_mev) / max(curvature_mev, 1e-6)
    if x > 700:
        return 0.0
    if x < -700:
        return 1.0
    return 1.0 / (1.0 + math.exp(x))


def _capture_curve(
    *,
    ap: int,
    at: int,
    zp: int,
    zt: int,
    energies_cm: np.ndarray,
    barrier_radius_fm: float,
    barrier_mev: float,
    curvature_mev: float,
    lmax: int | None,
) -> dict[str, list[float]]:
    reduced_mass_mev = AMU_MEV * ap * at / max(ap + at, 1)
    wong_values: list[float] = []
    partial_values: list[float] = []
    effective_lmax: list[int] = []
    for energy in energies_cm:
        energy = max(float(energy), 1e-9)
        k = math.sqrt(2.0 * reduced_mass_mev * energy) / HBARC
        argument = 2.0 * math.pi * (energy - barrier_mev) / max(curvature_mev, 1e-6)
        if argument > 700:
            log_term = argument
        elif argument < -700:
            log_term = math.exp(argument)
        else:
            log_term = math.log1p(math.exp(argument))
        wong_fm2 = curvature_mev * barrier_radius_fm**2 / (2.0 * energy) * log_term
        wong_values.append(max(0.0, wong_fm2 * 10.0))

        automatic_lmax = int(max(10, math.ceil(k * barrier_radius_fm + 20)))
        used_lmax = max(0, min(int(lmax if lmax is not None else automatic_lmax), 300))
        sigma_fm2 = 0.0
        consecutive_small = 0
        final_l = used_lmax
        for ell in range(used_lmax + 1):
            centrifugal = HBARC**2 * ell * (ell + 1) / (2.0 * reduced_mass_mev * barrier_radius_fm**2)
            transmission = _hill_wheeler_transmission(energy, barrier_mev + centrifugal, curvature_mev)
            contribution = math.pi / (k * k) * (2 * ell + 1) * transmission
            sigma_fm2 += contribution
            if transmission < 1e-9 and ell > k * barrier_radius_fm:
                consecutive_small += 1
                if lmax is None and consecutive_small >= 6:
                    final_l = ell
                    break
            else:
                consecutive_small = 0
        partial_values.append(max(0.0, sigma_fm2 * 10.0))
        effective_lmax.append(final_l)
    return {
        "wong_capture_mb": wong_values,
        "partial_wave_capture_mb": partial_values,
        "effective_lmax": effective_lmax,
    }


def _fission_screening(compound: Nucleus, excitation_mev: float) -> dict[str, Any]:
    a = max(compound.a, 1)
    z = compound.z
    asymmetry = (compound.n - z) / a
    denominator = 50.88 * a * max(0.15, 1.0 - 1.7826 * asymmetry * asymmetry)
    fissility = z * z / denominator
    surface_energy = 17.8 * a ** (2.0 / 3.0)
    barrier_estimate = max(0.0, 0.36 * surface_energy * (1.0 - min(fissility, 1.2)) ** 2)
    competition_index = 1.0 / (1.0 + math.exp(-(excitation_mev - barrier_estimate) / 5.0))
    return {
        "fissility_parameter": fissility,
        "liquid_drop_fission_barrier_mev_estimate": barrier_estimate,
        "fission_competition_index": competition_index,
        "interpretation": (
            "Высокая ожидаемая конкуренция деления"
            if competition_index >= 0.7
            else "Умеренная ожидаемая конкуренция деления"
            if competition_index >= 0.35
            else "Низкая ожидаемая конкуренция деления по упрощённому индексу"
        ),
        "status": "qualitative_screening_only",
    }


def _compare_curve(
    energies: list[float], theory: list[float], experimental_points: list[dict[str, Any]] | None
) -> dict[str, Any] | None:
    if not experimental_points:
        return None
    exp_e: list[float] = []
    exp_y: list[float] = []
    exp_s: list[float] = []
    for point in experimental_points:
        try:
            energy = float(point.get("energy_mev", point.get("x")))
            value = float(point.get("value", point.get("y")))
        except (TypeError, ValueError):
            continue
        uncertainty = point.get("uncertainty", point.get("error"))
        try:
            sigma = float(uncertainty) if uncertainty not in (None, "") else max(0.1 * abs(value), 1e-6)
        except (TypeError, ValueError):
            sigma = max(0.1 * abs(value), 1e-6)
        exp_e.append(energy)
        exp_y.append(value)
        exp_s.append(max(abs(sigma), 1e-9))
    if not exp_e:
        return None
    prediction = np.interp(np.asarray(exp_e), np.asarray(energies), np.asarray(theory))
    residual = (prediction - np.asarray(exp_y)) / np.asarray(exp_s)
    return {
        "points": len(exp_e),
        "weighted_chi2_per_point": float(np.mean(residual**2)),
        "rmse_mb": float(np.sqrt(np.mean((prediction - np.asarray(exp_y)) ** 2))),
        "energies_mev": exp_e,
        "experimental_mb": exp_y,
        "calculated_mb": prediction.tolist(),
    }


def fusion_analysis(
    projectile: str,
    target: str,
    *,
    energy_lab_mev: float | None = None,
    energy_min_mev: float | None = None,
    energy_max_mev: float | None = None,
    energy_points: int = 60,
    radius_scale_fm: float = 1.2,
    barrier_curvature_mev: float = 4.0,
    lmax: int | None = None,
    experimental_points: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        return {
            "ok": False,
            "error": "Could not recognize the projectile nucleus or target. / Не удалось распознать налетающее ядро или мишень.",
        }
    compound = compound_nucleus(p, t)
    if not compound:
        return {
            "ok": False,
            "error": "The compound nucleus lies outside the supported element table. / Составное ядро выходит за поддерживаемую таблицу элементов.",
        }

    reaction = reaction_calculation([p.normalized, t.normalized], [compound.normalized])
    q_value = float(reaction.get("q_value_mev") or 0.0)
    radius = max(0.1, float(radius_scale_fm)) * (p.a ** (1.0 / 3.0) + t.a ** (1.0 / 3.0))
    barrier = E2 * p.z * t.z / max(radius, 1e-9)
    if energy_lab_mev is None:
        energy_lab_mev = barrier * (p.a + t.a) / max(t.a, 1)
    energy_lab_mev = float(energy_lab_mev)
    ecm_factor = t.a / max(p.a + t.a, 1)
    energy_cm = energy_lab_mev * ecm_factor

    if energy_min_mev is None:
        energy_min_mev = max(0.1, 0.65 * barrier / max(ecm_factor, 1e-12))
    if energy_max_mev is None:
        energy_max_mev = max(float(energy_min_mev) + 1.0, 1.45 * barrier / max(ecm_factor, 1e-12))
    energy_points = max(5, min(int(energy_points), 400))
    energies_lab = np.linspace(float(energy_min_mev), float(energy_max_mev), energy_points)
    energies_cm = energies_lab * ecm_factor
    curves = _capture_curve(
        ap=p.a,
        at=t.a,
        zp=p.z,
        zt=t.z,
        energies_cm=energies_cm,
        barrier_radius_fm=radius,
        barrier_mev=barrier,
        curvature_mev=max(0.1, float(barrier_curvature_mev)),
        lmax=lmax,
    )
    single = _capture_curve(
        ap=p.a,
        at=t.a,
        zp=p.z,
        zt=t.z,
        energies_cm=np.asarray([energy_cm]),
        barrier_radius_fm=radius,
        barrier_mev=barrier,
        curvature_mev=max(0.1, float(barrier_curvature_mev)),
        lmax=lmax,
    )
    excitation = energy_cm + q_value
    fission = _fission_screening(compound, excitation)
    comparison = _compare_curve(
        energies_lab.tolist(),
        curves["partial_wave_capture_mb"],
        experimental_points,
    )
    return {
        "ok": True,
        "projectile": p.as_dict(),
        "target": t.as_dict(),
        "compound_nucleus": compound.as_dict(),
        "energy_lab_mev": energy_lab_mev,
        "energy_cm_mev": energy_cm,
        "q_value_mev": q_value,
        "q_value_uncertainty_mev": reaction.get("q_value_uncertainty_mev"),
        "excitation_energy_mev": excitation,
        "contact_radius_fm": radius,
        "coulomb_barrier_mev": barrier,
        "barrier_curvature_mev": float(barrier_curvature_mev),
        "capture_cross_section_mb": single["partial_wave_capture_mb"][0],
        "wong_capture_cross_section_mb": single["wong_capture_mb"][0],
        "partial_waves_used": single["effective_lmax"][0],
        "fission_competition": fission,
        "curve": {
            "energy_lab_mev": energies_lab.tolist(),
            "energy_cm_mev": energies_cm.tolist(),
            **curves,
        },
        "experimental_comparison": comparison,
        "provenance": {
            "mass_source": reaction.get("provenance"),
            "capture_model": "Hill-Wheeler partial-wave sum and Wong approximation",
            "fission_competition": "liquid-drop qualitative screening",
            "status": "research_screening",
            "limitations": [
                "Coupled channels, deformation, transfer, and breakup are not included. / Связанные каналы, деформации, перенос и breakup не включены.",
                (
                    "The capture cross section is not identical to the evaporation-residue "
                    "formation cross section. / Сечение захвата не тождественно сечению образования "
                    "остатка испарения."
                ),
                (
                    "The fission-competition index is not a statistical survival model. / Индекс "
                    "конкуренции деления не является статистической моделью выживания."
                ),
            ],
        },
    }


def fusion_estimate(projectile: str, target: str) -> dict[str, Any]:
    result = fusion_analysis(projectile, target)
    if result.get("ok"):
        result["q_value_mev_estimate"] = result.get("q_value_mev")
        result["coulomb_barrier_mev_estimate"] = result.get("coulomb_barrier_mev")
        result["contact_radius_fm_estimate"] = result.get("contact_radius_fm")
    return result
