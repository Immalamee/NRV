from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.services.nuclear_utils import parse_nucleus


DEPTH_PARAMETERS = {
    "v0",
    "surface_v0",
    "w0",
    "surface_w0",
    "spin_orbit_v0",
    "spin_orbit_w0",
}
RADIUS_PARAMETERS = {
    "r0",
    "imag_r0",
    "surface_r0",
    "surface_real_r0",
    "surface_imag_r0",
    "spin_orbit_r0",
    "spin_orbit_real_r0",
    "projectile_radius_r0",
    "target_radius_r0",
}
DIFFUSENESS_PARAMETERS = {
    "a",
    "imag_a",
    "surface_a",
    "surface_real_a",
    "surface_imag_a",
    "spin_orbit_a",
    "spin_orbit_real_a",
}
COULOMB_PARAMETERS = {"coulomb_r0", "projectile_coulomb_r0", "target_coulomb_r0"}


@dataclass(frozen=True)
class PhysicalFitPolicy:
    id: str
    family: str
    title: str
    applicability: dict[str, Any]
    bounds: dict[str, tuple[float, float]]
    fixed_parameters: tuple[str, ...]
    minimum_imaginary_radius_gap: float
    notes: tuple[str, ...]
    reference_values: dict[str, Any]
    reference_source: str | None
    radius_convention: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "family": self.family,
            "title": self.title,
            "applicability": self.applicability,
            "bounds": {key: [float(value[0]), float(value[1])] for key, value in self.bounds.items()},
            "fixed_parameters": list(self.fixed_parameters),
            "minimum_imaginary_radius_gap": float(self.minimum_imaginary_radius_gap),
            "notes": list(self.notes),
            "reference_values": dict(self.reference_values),
            "reference_source": self.reference_source,
            "radius_convention": self.radius_convention,
        }


def _projectile_family(projectile: str) -> str:
    nucleus = parse_nucleus(projectile)
    if nucleus is not None:
        try:
            a, z = int(nucleus.a), int(nucleus.z)
            if a == 1 and z in {0, 1}:
                return "nucleon"
            if a == 2 and z == 1:
                return "deuteron"
            if a == 4 and z == 2:
                return "alpha"
            if a == 6 and z == 3:
                return "li6"
            if a == 7 and z == 3:
                return "li7"
        except (TypeError, ValueError, AttributeError):
            logging.getLogger(__name__).debug("Определение изотопа лития", exc_info=True)
    normalized = str((getattr(nucleus, "normalized", None) if nucleus else projectile) or "").strip().lower()
    aliases = normalized.replace("-", "").replace(" ", "")
    if aliases in {"n", "p", "h1", "1h", "neutron", "proton"}:
        return "nucleon"
    if aliases in {"d", "h2", "2h", "deuteron"}:
        return "deuteron"
    if aliases in {"alpha", "he4", "4he"}:
        return "alpha"
    if aliases in {"li6", "6li"}:
        return "li6"
    if aliases in {"li7", "7li"}:
        return "li7"
    return "other"


def _target_numbers(target: str) -> tuple[int | None, int | None]:
    nucleus = parse_nucleus(target)
    if nucleus is None:
        return None, None
    return int(nucleus.a), int(nucleus.z)


def _projectile_numbers(projectile: str) -> tuple[int | None, int | None]:
    nucleus = parse_nucleus(projectile)
    if nucleus is None:
        return None, None
    return int(nucleus.a), int(nucleus.z)


def _internal_radius(
    physical_radius_fm: float, projectile_mass: int | None, target_mass: int | None
) -> float:
    """В публикациях радиус часто задан только через массу мишени
    Здесь коэффициент r₀ относится к сумме Aₚ^(1/3) + Aₜ^(1/3)
    """
    if not projectile_mass or not target_mass:
        return float(physical_radius_fm)
    scale = projectile_mass ** (1.0 / 3.0) + target_mass ** (1.0 / 3.0)
    return float(physical_radius_fm) / max(scale, 1e-12)


def _base_bounds() -> dict[str, tuple[float, float]]:
    bounds: dict[str, tuple[float, float]] = {
        "v0": (0.0, 300.0),
        "surface_v0": (0.0, 150.0),
        "w0": (0.0, 200.0),
        "surface_w0": (0.0, 150.0),
        "spin_orbit_v0": (-50.0, 50.0),
        "spin_orbit_w0": (-50.0, 50.0),
        "r0": (0.45, 2.2),
        "imag_r0": (0.45, 2.2),
        "surface_r0": (0.45, 2.2),
        "surface_real_r0": (0.45, 2.2),
        "surface_imag_r0": (0.45, 2.2),
        "spin_orbit_r0": (0.45, 2.2),
        "spin_orbit_real_r0": (0.45, 2.2),
        "projectile_radius_r0": (0.6, 2.0),
        "target_radius_r0": (0.6, 2.0),
        "a": (0.4, 1.2),
        "imag_a": (0.4, 1.2),
        "surface_a": (0.4, 1.2),
        "surface_real_a": (0.4, 1.2),
        "surface_imag_a": (0.4, 1.2),
        "spin_orbit_a": (0.4, 1.2),
        "spin_orbit_real_a": (0.4, 1.2),
    }
    return bounds


def _nrv1_policy(family: str, ap: int, at: int) -> PhysicalFitPolicy:
    from nrv_opticmod.native_io import geometry_alpha

    # Нижние границы из Sgenoaz.cpp заданы в координатах OpticMod
    scale = geometry_alpha(ap, at) / (ap ** (1 / 3) + at ** (1 / 3))
    bounds = {name: (0.0, 1000.0) for name in DEPTH_PARAMETERS}
    for name in ("spin_orbit_v0", "spin_orbit_w0"):
        bounds[name] = (-1000.0, 1000.0)
    for name in RADIUS_PARAMETERS:
        if name in {"projectile_radius_r0", "target_radius_r0"}:
            bounds[name] = (1e-8, 3.0)
        else:
            # У действительного поверхностного члена нет нижней границы XGEN, но радиус и диффузность должны быть положительными
            minimum = 1e-8 if name in {"surface_real_r0", "surface_r0"} else 0.01
            bounds[name] = (minimum * scale, 3.0 * scale)
    for name in DIFFUSENESS_PARAMETERS:
        bounds[name] = (1e-8 if name in {"surface_real_a", "surface_a"} else 0.02, 3.0)
    bounds["coulomb_r0"] = (0.0, 3.0 * scale)
    return PhysicalFitPolicy(
        id="nrv1",
        family=family,
        title="NRV1 (OpticMod)",
        applicability={},
        bounds=bounds,
        fixed_parameters=("projectile_coulomb_r0", "target_coulomb_r0"),
        minimum_imaginary_radius_gap=0.0,
        notes=("No real/imaginary radius ordering.",),
        reference_values={},
        reference_source=None,
        radius_convention="R = r0 * (Ap^(1/3) + At^(1/3))",
    )


def build_physical_fit_policy(
    projectile: str,
    target: str,
    energy_mev: float,
    *,
    protocol_hint: str | None = None,
) -> PhysicalFitPolicy:
    family = _projectile_family(projectile)
    hint = str(protocol_hint or "auto").strip().lower()
    mass, charge = _target_numbers(target)
    projectile_mass, projectile_charge = _projectile_numbers(projectile)
    if hint == "nrv1":
        if not projectile_mass or not mass:
            raise ValueError("NRV1 requires known projectile and target masses")
        return _nrv1_policy(family, projectile_mass, mass)
    bounds = _base_bounds()
    fixed: set[str] = set(COULOMB_PARAMETERS)
    notes: list[str] = [
        "The Coulomb radius is never varied by the automatic fit.",
        "All active diffuseness parameters are restricted to 0.4-1.2 fm.",
        "The absorptive radius is constrained to remain larger than the real radius.",
    ]
    applicability: dict[str, Any] = {
        "projectile_family": family,
        "energy_mev": float(energy_mev),
        "target_mass": mass,
        "target_charge": charge,
        "inside_recommended_range": None,
    }
    minimum_gap = 0.01
    reference_values: dict[str, Any] = {}
    reference_source: str | None = None
    radius_convention = "NRV internal: R = r0 * (A_p^(1/3) + A_t^(1/3))"
    policy_id = f"researcher-{family}-general"
    title = f"Researcher physical protocol: {family}"

    is_ch89 = "ch89" in hint or "chapel" in hint
    is_nolte = "nolte" in hint
    is_kalpak = "kalpak" in hint
    is_cook = "cook" in hint

    if family == "nucleon":
        proton_projectile = projectile_charge == 1
        inside = bool(
            mass is not None
            and 40 <= mass <= 209
            and (
                (proton_projectile and 16 <= energy_mev <= 65)
                or (not proton_projectile and 10 <= energy_mev <= 26)
            )
        )
        applicability.update(
            {
                "recommended_energy_mev": [16.0, 65.0] if proton_projectile else [10.0, 26.0],
                "recommended_target_mass": [40, 209],
                "inside_recommended_range": inside,
            }
        )
        # За пределами области применимости CH89 берём её ограничения только при явном выборе этой модели
        if is_ch89 or inside:
            policy_id = "researcher-ch89"
            title = "CH89-oriented nucleon fit protocol"
            target_a13 = float(mass ** (1.0 / 3.0)) if mass else 1.0
            asymmetry = float((mass - 2 * charge) / mass) if mass and charge is not None else 0.0
            proton = bool(projectile_charge == 1)
            isospin_sign = 1.0 if proton else -1.0
            v_reference = 52.9 - 0.299 * float(energy_mev) + isospin_sign * 13.0 * asymmetry
            real_radius_reference = _internal_radius(1.25 * target_a13 - 0.225, projectile_mass, mass)
            imag_radius_reference = _internal_radius(1.33 * target_a13 - 0.42, projectile_mass, mass)
            real_radius_bounds = (
                _internal_radius(max(0.05, 1.20 * target_a13 - 0.40), projectile_mass, mass),
                _internal_radius(1.30 * target_a13, projectile_mass, mass),
            )
            imag_radius_bounds = (
                _internal_radius(max(0.05, 1.25 * target_a13 - 0.42), projectile_mass, mass),
                _internal_radius(1.40 * target_a13 - 0.42, projectile_mass, mass),
            )
            coulomb_reference = _internal_radius(1.238 * target_a13 + 0.116, projectile_mass, mass)
            bounds.update(
                {
                    "v0": (max(0.0, v_reference - 2.0), max(0.1, v_reference + 2.0)),
                    "r0": real_radius_bounds,
                    "a": (0.60, 0.75),
                    "w0": (5.0, 12.0),
                    "imag_r0": imag_radius_bounds,
                    "surface_imag_r0": imag_radius_bounds,
                    "surface_w0": (0.0, 20.0),
                    "spin_orbit_v0": (5.5, 6.5),
                    "spin_orbit_w0": (-0.5, 0.5),
                }
            )
            minimum_gap = _internal_radius(0.30, projectile_mass, mass)
            if energy_mev <= 20.0:
                surface_absorption_reference = 10.0
            elif energy_mev >= 60.0:
                surface_absorption_reference = 0.0
            else:
                surface_absorption_reference = 10.0 * (60.0 - float(energy_mev)) / 40.0
            reference_values = {
                "real_form": "volume",
                "imaginary_form": "volume" if surface_absorption_reference <= 1e-12 else "superposition",
                "v0": v_reference,
                "r0": real_radius_reference,
                "a": 0.69,
                "w0": 7.8,
                "imag_r0": imag_radius_reference,
                "imag_a": 0.69,
                "surface_w0": surface_absorption_reference,
                "surface_imag_r0": imag_radius_reference,
                "surface_imag_a": 0.69,
                "spin_orbit_v0": 5.9,
                "spin_orbit_w0": 0.0,
                "coulomb_r0": coulomb_reference,
            }
            reference_source = "Researcher-supplied CH89 protocol; target-only radii converted to the NRV collision-radius convention"
            notes.extend(
                [
                    "CH89 depth, radius, diffuseness and spin-orbit intervals are used as hard box bounds.",
                    "The reference surface absorption is 10 MeV below 20 MeV and is tapered to zero at 60 MeV, as required by the supplied protocol.",
                    (
                        "The current single-reaction workflow cannot verify smoothness against "
                        "neighbouring masses or energies; that item is reported as not evaluated."
                    ),
                ]
            )
    elif family == "alpha":
        if energy_mev > 80:
            applicability.update({"recommended_energy_mev": [80.0, None], "inside_recommended_range": True})
            policy_id = "researcher-nolte" if is_nolte or hint == "auto" else policy_id
            title = "Nolte-oriented alpha fit protocol"
            target_a13 = float(mass ** (1.0 / 3.0)) if mass else 1.0
            real_radius = _internal_radius(1.245 * target_a13, projectile_mass, mass)
            imag_radius = _internal_radius(1.570 * target_a13, projectile_mass, mass)
            real_diff = 0.817 - 0.0085 * target_a13
            imag_diff = 0.692 - 0.02 * target_a13
            real_depth = (
                101.1 + 6.051 * float(charge or 0) / max(target_a13, 1e-12) - 0.248 * float(energy_mev)
            )
            imag_depth = 26.82 - 1.706 * target_a13 + 0.0006 * float(energy_mev)
            bounds.update(
                {
                    "r0": (
                        _internal_radius(1.15 * target_a13, projectile_mass, mass),
                        _internal_radius(1.40 * target_a13, projectile_mass, mass),
                    ),
                    "imag_r0": (
                        _internal_radius(1.30 * target_a13, projectile_mass, mass),
                        _internal_radius(1.80 * target_a13, projectile_mass, mass),
                    ),
                    "a": (0.50, 0.95),
                    "imag_a": (0.40, 0.95),
                    "surface_real_a": (0.50, 0.95),
                    "surface_imag_a": (0.40, 0.95),
                }
            )
            reference_values = {
                "real_form": "volume",
                "imaginary_form": "volume",
                "v0": max(0.0, real_depth),
                "r0": real_radius,
                "a": min(1.2, max(0.4, real_diff)),
                "w0": max(0.0, imag_depth),
                "imag_r0": imag_radius,
                "imag_a": min(1.2, max(0.4, imag_diff)),
                "surface_v0": 0.0,
                "surface_w0": 0.0,
                "coulomb_r0": real_radius,
                "spin_orbit_mode": "off",
                "spin_orbit_v0": 0.0,
                "spin_orbit_w0": 0.0,
            }
            reference_source = "Researcher-supplied Nolte formula; target-only radii converted to the NRV collision-radius convention"
            notes.append(
                "For alpha particles above 80 MeV, depths may move first; geometry remains inside the stated alpha-particle intervals."
            )
        else:
            applicability.update({"recommended_energy_mev": [0.0, 80.0], "inside_recommended_range": False})
            policy_id = "researcher-alpha-low-energy"
            title = "Low-energy alpha phenomenological protocol"
            target_a13 = float(mass ** (1.0 / 3.0)) if mass else 1.0
            bounds.update(
                {
                    "r0": (
                        _internal_radius(1.20 * target_a13, projectile_mass, mass),
                        _internal_radius(1.40 * target_a13, projectile_mass, mass),
                    ),
                    "imag_r0": (
                        _internal_radius(1.20 * target_a13, projectile_mass, mass),
                        _internal_radius(1.75 * target_a13, projectile_mass, mass),
                    ),
                    "surface_real_r0": (
                        _internal_radius(1.20 * target_a13, projectile_mass, mass),
                        _internal_radius(1.40 * target_a13, projectile_mass, mass),
                    ),
                    "surface_imag_r0": (
                        _internal_radius(1.20 * target_a13, projectile_mass, mass),
                        _internal_radius(1.75 * target_a13, projectile_mass, mass),
                    ),
                    "a": (0.50, 0.80),
                    "imag_a": (0.50, 0.80),
                    "surface_real_a": (0.50, 0.80),
                    "surface_imag_a": (0.50, 0.80),
                }
            )
            # За пределами опубликованного диапазона формула Нольте даёт лишь стартовую оценку
            real_radius = _internal_radius(1.245 * target_a13, projectile_mass, mass)
            imag_radius = _internal_radius(1.570 * target_a13, projectile_mass, mass)
            reference_values = {
                "real_form": "volume",
                "imaginary_form": "volume",
                "v0": max(
                    0.0,
                    101.1 + 6.051 * float(charge or 0) / max(target_a13, 1e-12) - 0.248 * float(energy_mev),
                ),
                "r0": real_radius,
                "a": min(0.80, max(0.50, 0.817 - 0.0085 * target_a13)),
                "w0": max(0.0, 26.82 - 1.706 * target_a13 + 0.0006 * float(energy_mev)),
                "imag_r0": imag_radius,
                "imag_a": min(0.80, max(0.50, 0.692 - 0.02 * target_a13)),
                "surface_v0": 0.0,
                "surface_w0": 0.0,
                "coulomb_r0": real_radius,
                "spin_orbit_mode": "off",
                "spin_orbit_v0": 0.0,
                "spin_orbit_w0": 0.0,
            }
            reference_source = "Researcher-supplied Nolte formula extrapolated below 80 MeV; requires experimental validation"
            notes.append(
                "Below 80 MeV the alpha fit is treated as a phenomenological fit from the nearest available global start."
            )
    elif family == "deuteron":
        applicability.update({"inside_recommended_range": None})
        policy_id = "researcher-deuteron"
        title = "Deuteron optical-fit protocol"
        bounds.update(
            {
                "r0": (0.9, 1.6),
                "imag_r0": (0.9, 1.8),
                "a": (0.4, 1.0),
                "imag_a": (0.4, 1.1),
                "surface_imag_a": (0.4, 1.1),
                "spin_orbit_v0": (-15.0, 15.0),
                "spin_orbit_w0": (-10.0, 10.0),
            }
        )
        notes.append(
            "A small imaginary spin-orbit term is allowed, but only after central geometry, depths and diffuseness have been tested."
        )
    elif family in {"li6", "li7"}:
        isotope = 6 if family == "li6" else 7
        cook_energy = (13.0, 156.0) if isotope == 6 else (28.0, 88.0)
        cook_inside = bool(
            mass is not None and 24 <= mass <= 208 and cook_energy[0] <= energy_mev <= cook_energy[1]
        )
        kalpak_inside = bool(
            family == "li6" and mass is not None and 12 <= mass <= 208 and 35 <= energy_mev <= 100
        )
        use_cook = bool(is_cook or family == "li7" or (cook_inside and not is_kalpak))
        target_a13 = float(mass ** (1.0 / 3.0)) if mass else 1.0
        bounds.update(
            {
                "v0": (40.0, 260.0),
                "w0": (0.0, 120.0),
                "surface_w0": (0.0, 120.0),
                "r0": (
                    _internal_radius(0.9 * target_a13, projectile_mass, mass),
                    _internal_radius(1.60 * target_a13, projectile_mass, mass),
                ),
                "imag_r0": (
                    _internal_radius(1.0 * target_a13, projectile_mass, mass),
                    _internal_radius(2.15 * target_a13, projectile_mass, mass),
                ),
                "a": (0.5, 1.1),
                "imag_a": (0.5, 1.2),
                "surface_imag_a": (0.5, 1.2),
            }
        )
        if use_cook and mass:
            policy_id = f"cook-1982-li{isotope}"
            title = f"Cook 1982 global {isotope}Li fit protocol"
            applicability.update(
                {
                    "recommended_energy_mev": list(cook_energy),
                    "recommended_target_mass": [24, 208],
                    "inside_recommended_range": cook_inside,
                }
            )
            if isotope == 6:
                v_depth, real_coefficient, real_diff = 109.5, 1.326, 0.811
                w_depth = 58.16 - 0.328 * float(mass) + 0.00075 * float(mass) ** 2
                imag_coefficient, imag_diff = 1.534, 0.884
            else:
                v_depth, real_coefficient, real_diff = 114.2, 1.286, 0.853
                w_depth = 40.13 - 0.341 * float(mass) + 0.00093 * float(mass) ** 2
                imag_coefficient, imag_diff = 1.739, 0.809
            real_radius = _internal_radius(real_coefficient * target_a13, projectile_mass, mass)
            imag_radius = _internal_radius(imag_coefficient * target_a13, projectile_mass, mass)
            coulomb_radius = _internal_radius(1.3 * target_a13, projectile_mass, mass)
            reference_values = {
                "real_form": "volume",
                "imaginary_form": "volume",
                "v0": v_depth,
                "r0": real_radius,
                "a": real_diff,
                "w0": max(0.0, w_depth),
                "imag_r0": imag_radius,
                "imag_a": imag_diff,
                "surface_v0": 0.0,
                "surface_w0": 0.0,
                "coulomb_r0": coulomb_radius,
                "spin_orbit_mode": "off",
                "spin_orbit_v0": 0.0,
                "spin_orbit_w0": 0.0,
            }
            reference_source = "J. Cook, Nuclear Physics A388 (1982) 153-172; target-only radii converted to the NRV collision-radius convention"
            notes.append(
                f"Cook {isotope}Li is used as the published starting point. Published range: A=24-208, E_lab={cook_energy[0]:g}-{cook_energy[1]:g} MeV."
            )
            if not cook_inside:
                notes.append(
                    "The requested system is outside the Cook applicability box; the result requires explicit experimental validation."
                )
        else:
            inside = kalpak_inside
            applicability.update(
                {
                    "recommended_energy_mev": [35.0, 100.0],
                    "recommended_target_mass": [12, 208],
                    "inside_recommended_range": inside,
                }
            )
            policy_id = "researcher-kalpakchieva" if family == "li6" else f"researcher-{family}"
            title = "Kalpakchieva-oriented light-ion fit protocol"
            if family == "li6" and mass:
                real_radius = _internal_radius(1.276 * target_a13, projectile_mass, mass)
                imag_physical = 1.92 * target_a13 - 0.014 * float(mass)
                imag_radius = _internal_radius(max(0.05, imag_physical), projectile_mass, mass)
                reference_values = {
                    "real_form": "volume",
                    "imaginary_form": "volume",
                    "v0": max(
                        0.0,
                        164.46
                        - 0.339 * float(energy_mev)
                        + 2.0 * float(charge or 0) / max(target_a13, 1e-12),
                    ),
                    "r0": real_radius,
                    "a": 0.811,
                    "w0": max(
                        0.0, 4.542 + 0.33 * float(energy_mev) - 0.26 * float(mass) + 0.0014 * float(mass) ** 2
                    ),
                    "imag_r0": imag_radius,
                    "imag_a": 0.88,
                    "surface_v0": 0.0,
                    "surface_w0": 0.0,
                    "coulomb_r0": real_radius,
                    "spin_orbit_mode": "off",
                    "spin_orbit_v0": 0.0,
                    "spin_orbit_w0": 0.0,
                }
                reference_source = "Researcher-supplied Kalpakchieva 6Li formula; target-only radii converted to the NRV collision-radius convention"
        notes.append(
            "Large target-to-target variation is allowed for weakly bound lithium projectiles, but every result is flagged for physical review."
        )
    else:
        applicability.update({"inside_recommended_range": None})
        notes.append(
            "No projectile-specific hard intervals were supplied; the general Woods-Saxon physical envelope is used."
        )

    return PhysicalFitPolicy(
        id=policy_id,
        family=family,
        title=title,
        applicability=applicability,
        bounds=bounds,
        fixed_parameters=tuple(sorted(fixed)),
        minimum_imaginary_radius_gap=minimum_gap,
        notes=tuple(notes),
        reference_values=reference_values,
        reference_source=reference_source,
        radius_convention=radius_convention,
    )


def _resolved_value(values: dict[str, Any], primary: str, fallback: str | None = None) -> float | None:
    raw = values.get(primary)
    if raw is None and fallback:
        raw = values.get(fallback)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def enforce_physical_constraints(
    values: dict[str, Any], policy: PhysicalFitPolicy
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    constrained = dict(values)
    adjustments: list[dict[str, Any]] = []
    for name, (lo, hi) in policy.bounds.items():
        if name not in constrained or constrained.get(name) is None:
            continue
        try:
            number = float(constrained[name])
        except (TypeError, ValueError):
            continue
        clipped = min(float(hi), max(float(lo), number))
        if not math.isclose(clipped, number, rel_tol=0.0, abs_tol=1e-12):
            adjustments.append(
                {"parameter": name, "requested": number, "used": clipped, "reason": "physical box bound"}
            )
            constrained[name] = clipped

    if policy.id == "nrv1":
        return constrained, adjustments
    real_form = str(constrained.get("real_form") or "superposition")
    imaginary_form = str(constrained.get("imaginary_form") or "superposition")
    real_radius_name = "r0" if real_form in {"volume", "superposition"} else "surface_real_r0"
    imag_radius_name = "imag_r0" if imaginary_form in {"volume", "superposition"} else "surface_imag_r0"
    real_radius = _resolved_value(
        constrained, real_radius_name, "surface_r0" if real_radius_name.startswith("surface") else None
    )
    imag_radius = _resolved_value(
        constrained, imag_radius_name, "surface_r0" if imag_radius_name.startswith("surface") else "r0"
    )
    if real_radius is not None and imag_radius is not None and imag_radius <= real_radius:
        # Для CH89 добавляем 0,3 фм только при R_W ≤ R_V
        required = real_radius + float(policy.minimum_imaginary_radius_gap)
        upper = policy.bounds.get(imag_radius_name, (0.0, 2.2))[1]
        replacement = min(float(upper), required)
        if replacement > imag_radius:
            constrained[imag_radius_name] = replacement
            adjustments.append(
                {
                    "parameter": imag_radius_name,
                    "requested": imag_radius,
                    "used": replacement,
                    "reason": "R_W <= R_V; repaired using the projectile-specific NRV reduced-radius gap",
                }
            )
    return constrained, adjustments


def parameter_relative_changes(initial: dict[str, Any], fitted: dict[str, Any]) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    for name, value in fitted.items():
        if name in {"normalization"} or name not in initial:
            continue
        try:
            before = float(initial[name])
            after = float(value)
        except (TypeError, ValueError):
            continue
        if abs(before) <= 1e-12:
            result[name] = 0.0 if abs(after) <= 1e-12 else None
        else:
            result[name] = (after - before) / abs(before)
    return result


def assess_parameter_drift(
    changes: dict[str, float | None],
    *,
    limit_enabled: bool,
    limit: float,
) -> dict[str, Any]:
    finite = {
        name: abs(float(value))
        for name, value in changes.items()
        if value is not None and math.isfinite(float(value))
    }
    infinite = [name for name, value in changes.items() if value is None or not math.isfinite(float(value))]
    maximum = max(finite.values(), default=0.0)
    if infinite:
        severity = "undefined"
        message = "Relative change is undefined for a zero starting value."
        message_ru = "Для нулевого начального значения относительное изменение не определено."
    elif maximum > 0.50:
        severity = "extreme"
        message = (
            "One or more optical-potential parameters changed by more than 50%; the "
            "numerical minimum may describe the curve but the selected global potential is "
            "probably a poor physical starting point."
        )
        message_ru = (
            "Один или несколько параметров оптического потенциала изменились более чем на "
            "50%. Численный минимум может описывать график, но выбранный глобальный "
            "потенциал, вероятно, является плохой физической стартовой точкой."
        )
    elif maximum > 0.25:
        severity = "large"
        message = "The fit required parameter changes above 25%; inspect the selected OMP, forms and physical checks before using the result."
        message_ru = (
            "Для подгонки потребовались изменения параметров более чем на 25%. Перед "
            "использованием результата проверьте выбранный OMP, формы потенциала и "
            "физические контрольные точки."
        )
    elif maximum > 0.10:
        severity = "moderate"
        message = "The parameters moved beyond the conventional ten-percent neighbourhood, but remained inside the configured physical bounds."
        message_ru = "Параметры вышли за обычную десятипроцентную окрестность, но остались внутри заданных физических границ."
    else:
        severity = "normal"
        message = "All fitted parameters remained within the conventional ten-percent neighbourhood of the starting potential."
        message_ru = (
            "Все подогнанные параметры остались в обычной десятипроцентной окрестности стартового потенциала."
        )
    exceeded = bool(limit_enabled and (infinite or maximum > max(float(limit), 0.0) + 1e-12))
    return {
        "severity": severity,
        "message": message,
        "message_ru": message_ru,
        "maximum_absolute_relative_change": None if infinite else maximum,
        "maximum_percent": None if infinite else 100.0 * maximum,
        "limit_enabled": bool(limit_enabled),
        "limit": float(limit),
        "limit_exceeded": exceeded,
        "infinite_change_parameters": infinite,
        "changes": changes,
    }


def _nrv1_active_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    """У отключённых компонент геометрию не подбираем, общие радиусы учитываем один раз"""
    active = dict(parameters)
    for prefix, depth, form, excluded, fallback in (
        ("", "v0", "real_form", "surface", None),
        ("imag_", "w0", "imaginary_form", "surface", ""),
        ("surface_real_", "surface_v0", "real_form", "volume", "surface_"),
        ("surface_imag_", "surface_w0", "imaginary_form", "volume", "surface_"),
        ("spin_orbit_real_", "spin_orbit_v0", "spin_orbit_mode", "off", "spin_orbit_"),
    ):
        disabled = parameters.get(form) == excluded
        zero = parameters.get(depth) == 0
        if form == "spin_orbit_mode":
            zero = zero and not parameters.get("spin_orbit_w0")
            if disabled:
                active.pop("spin_orbit_w0", None)
        if disabled:
            active.pop(depth, None)
        for suffix in ("r0", "a"):
            key = prefix + suffix
            if disabled or zero:
                active.pop(key, None)
            elif fallback is not None and parameters.get(key) is None:
                active[key] = parameters.get(fallback + suffix)
    for alias in ("surface_r0", "surface_a", "spin_orbit_r0", "spin_orbit_a"):
        active.pop(alias, None)
    return active


def assess_physical_result(
    *,
    policy: PhysicalFitPolicy,
    parameters: dict[str, Any],
    validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    hard_failure = False
    if policy.id == "nrv1":
        parameters = _nrv1_active_parameters(parameters)
    for name, (lo, hi) in policy.bounds.items():
        if parameters.get(name) is None:
            continue
        try:
            value = float(parameters[name])
        except (TypeError, ValueError):
            continue
        ok = lo - 1e-12 <= value <= hi + 1e-12
        checks.append(
            {
                "id": f"bound:{name}",
                "ok": ok,
                "value": value,
                "expected": [lo, hi],
                "severity": "error" if not ok else "ok",
            }
        )
        hard_failure = hard_failure or not ok

    real_form = str(parameters.get("real_form") or "superposition")
    imag_form = str(parameters.get("imaginary_form") or "superposition")
    real_name = "r0" if real_form in {"volume", "superposition"} else "surface_real_r0"
    imag_name = "imag_r0" if imag_form in {"volume", "superposition"} else "surface_imag_r0"
    real_radius = _resolved_value(
        parameters, real_name, "surface_r0" if real_name.startswith("surface") else None
    )
    imag_radius = _resolved_value(
        parameters, imag_name, "surface_r0" if imag_name.startswith("surface") else "r0"
    )
    radius_ok = real_radius is None or imag_radius is None or imag_radius > real_radius
    checks.append(
        {
            "id": "imaginary_radius_greater_than_real",
            "ok": radius_ok,
            "value": {"real": real_radius, "imaginary": imag_radius},
            "expected": "R_W > R_V",
            "severity": "ok" if radius_ok else ("review" if policy.id == "nrv1" else "error"),
        }
    )
    hard_failure = hard_failure or (policy.id != "nrv1" and not radius_ok)

    volume_integrals = (validation or {}).get("volume_integrals") or {}
    jr = volume_integrals.get("real_mev_fm3_per_pair")
    jw = volume_integrals.get("imag_mev_fm3_per_pair")
    if policy.family == "nucleon" and jr is not None and jw is not None:
        # Решатель выдаёт интеграл на пару нуклонов, напрямую сравнивать его с J/A нельзя
        checks.append(
            {
                "id": "nucleon_volume_integrals",
                "ok": 300.0 <= abs(float(jr)) <= 400.0 and 100.0 <= abs(float(jw)) <= 120.0,
                "value": {"J_R": jr, "J_W": jw},
                "expected": {"J_R_abs": [300.0, 400.0], "J_W_abs": [100.0, 120.0]},
                "severity": "review",
                "note": "Review the integral-normalisation convention before treating this as a hard rejection.",
            }
        )
    checks.append(
        {
            "id": "smoothness_across_neighbouring_systems",
            "ok": None,
            "severity": "not_evaluated",
            "note": "A single-reaction fit has no neighbouring A/E sequence; batch-systematics mode is required for the 10% smoothness check.",
        }
    )
    return {
        "ok": not hard_failure,
        "policy": policy.as_dict(),
        "checks": checks,
        "errors": [item for item in checks if item.get("severity") == "error"],
        "review_items": [item for item in checks if item.get("severity") in {"review", "not_evaluated"}],
    }


def diagnose_curve_mismatch(calculation: dict[str, Any]) -> dict[str, Any]:
    series = calculation.get("series") or {}
    exp = np.asarray(series.get("experimental") or [], dtype=float)
    exp_angles = np.asarray(series.get("experimental_angles_deg") or [], dtype=float)
    theory_angles = np.asarray(series.get("angles_deg") or [], dtype=float)
    theory = np.asarray(series.get("calculated_before") or [], dtype=float)
    if (
        len(exp) < 5
        or len(exp_angles) != len(exp)
        or len(theory_angles) < 5
        or len(theory) != len(theory_angles)
    ):
        return {
            "available": False,
            "reason": "at least five aligned experimental and calculated points are required",
        }
    positive = (exp > 0) & np.isfinite(exp) & np.isfinite(exp_angles)
    if int(np.sum(positive)) < 5:
        return {"available": False, "reason": "not enough positive experimental points"}
    x = exp_angles[positive]
    y_exp = np.log(np.maximum(exp[positive], 1e-300))
    order = np.argsort(theory_angles)
    tx = theory_angles[order]
    ty = np.log(np.maximum(theory[order], 1e-300))
    shifts = np.linspace(-10.0, 10.0, 41)
    scores: list[tuple[float, float]] = []
    for shift in shifts:
        sampled = np.interp(x + shift, tx, ty, left=np.nan, right=np.nan)
        valid = np.isfinite(sampled)
        if int(np.sum(valid)) < 5:
            continue
        a = y_exp[valid] - float(np.mean(y_exp[valid]))
        b = sampled[valid] - float(np.mean(sampled[valid]))
        denom = float(np.linalg.norm(a) * np.linalg.norm(b))
        correlation = float(np.dot(a, b) / denom) if denom > 1e-12 else -1.0
        scores.append((correlation, float(shift)))
    best_shift = max(scores, default=(-1.0, 0.0))[1]
    sampled = np.interp(x, tx, ty)
    level_log_ratio = float(np.median(y_exp - sampled))
    exp_spread = float(np.std(y_exp - np.mean(y_exp)))
    theory_spread = float(np.std(sampled - np.mean(sampled)))
    oscillation_ratio = exp_spread / max(theory_spread, 1e-12)
    actions: list[dict[str, Any]] = []
    if abs(best_shift) >= 1.0:
        direction = -1.0 if best_shift < 0 else 1.0
        actions.append(
            {
                "parameter": "r0",
                "relative_step": 0.0,
                "absolute_step": 0.05 * direction,
                "reason": "angular displacement of the oscillatory pattern",
            }
        )
    if abs(level_log_ratio) >= math.log(1.05):
        actions.append(
            {
                "parameter": "v0",
                "relative_step": 0.05 if level_log_ratio > 0 else -0.05,
                "reason": "overall cross-section level mismatch",
            }
        )
    if oscillation_ratio > 1.10:
        actions.append(
            {
                "parameter": "w0",
                "relative_step": -0.05,
                "reason": "experimental oscillations are deeper than the calculated oscillations",
            }
        )
    elif oscillation_ratio < 0.90:
        actions.append(
            {
                "parameter": "w0",
                "relative_step": 0.05,
                "reason": "calculated oscillations are deeper than the experimental oscillations",
            }
        )
    return {
        "available": True,
        "experimental_relative_to_theory_shift_deg": best_shift,
        "level_ratio_experiment_over_theory": float(math.exp(level_log_ratio)),
        "oscillation_amplitude_ratio_experiment_over_theory": oscillation_ratio,
        "recommended_actions": actions,
    }


def propose_diagnostic_seed(
    payload: dict[str, Any],
    diagnosis: dict[str, Any],
    policy: PhysicalFitPolicy,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    proposed = dict(payload)
    actions_taken: list[dict[str, Any]] = []
    for action in diagnosis.get("recommended_actions") or []:
        name = str(action.get("parameter") or "")
        if name not in proposed or name in policy.fixed_parameters:
            continue
        try:
            before = float(proposed[name])
        except (TypeError, ValueError):
            continue
        if action.get("absolute_step") is not None:
            after = before + float(action["absolute_step"])
        else:
            after = before * (1.0 + float(action.get("relative_step") or 0.0))
        proposed[name] = after
        actions_taken.append({**action, "before": before, "requested": after})
    constrained, adjustments = enforce_physical_constraints(proposed, policy)
    for adjustment in adjustments:
        actions_taken.append(
            {
                "parameter": adjustment["parameter"],
                "before": adjustment["requested"],
                "requested": adjustment["used"],
                "reason": adjustment["reason"],
            }
        )
    for action in actions_taken:
        name = action.get("parameter")
        action["after"] = constrained.get(name)
    return constrained, actions_taken


def build_form_variants(
    payload: dict[str, Any], family: str, policy: PhysicalFitPolicy | None = None
) -> list[dict[str, Any]]:
    variants: list[dict[str, Any]] = [
        {
            "id": "selected-forms",
            "payload": dict(payload),
            "changes": [],
            "reason": "Use the global-potential forms as published.",
        }
    ]
    if policy and policy.reference_values:
        protocol_payload = {**payload, **policy.reference_values}
        protocol_changes = []
        for parameter, after in policy.reference_values.items():
            before = payload.get(parameter)
            if before != after:
                protocol_changes.append(
                    {
                        "parameter": parameter,
                        "before": before,
                        "after": after,
                        "reason": policy.reference_source or policy.title,
                    }
                )
        variants.append(
            {
                "id": "protocol-reference",
                "payload": protocol_payload,
                "changes": protocol_changes,
                "reason": policy.reference_source or policy.title,
                "selection_override": {
                    "candidate_id": policy.id,
                    "name": policy.title,
                    "source": "Researcher protocol",
                    "reference": policy.reference_source,
                    "real_form": protocol_payload.get("real_form"),
                    "imaginary_form": protocol_payload.get("imaginary_form"),
                },
            }
        )
    current_real = str(payload.get("real_form") or "superposition")
    current_imag = str(payload.get("imaginary_form") or "superposition")
    imaginary_forms = [current_imag]
    for form in ("volume", "surface", "superposition"):
        if form not in imaginary_forms:
            imaginary_forms.append(form)
    for form in imaginary_forms[1:]:
        changed = dict(payload)
        changes: list[dict[str, Any]] = [
            {"parameter": "imaginary_form", "before": current_imag, "after": form}
        ]
        changed["imaginary_form"] = form
        if form in {"volume", "superposition"} and abs(float(changed.get("w0") or 0.0)) <= 1e-12:
            changed["w0"] = 7.8 if family == "nucleon" else 8.0
            changes.append(
                {
                    "parameter": "w0",
                    "before": payload.get("w0"),
                    "after": changed["w0"],
                    "reason": "activate absorptive volume term",
                }
            )
        if form in {"surface", "superposition"} and abs(float(changed.get("surface_w0") or 0.0)) <= 1e-12:
            changed["surface_w0"] = 10.0
            changes.append(
                {
                    "parameter": "surface_w0",
                    "before": payload.get("surface_w0"),
                    "after": changed["surface_w0"],
                    "reason": "activate absorptive surface term",
                }
            )
        variants.append(
            {
                "id": f"imaginary-{form}",
                "payload": changed,
                "changes": changes,
                "reason": f"Test {form} absorption while keeping the published real form.",
            }
        )
    real_surface_active = abs(float(payload.get("surface_v0") or 0.0)) > 1e-12
    real_forms = [current_real]
    if real_surface_active:
        for form in ("volume", "surface", "superposition"):
            if form not in real_forms:
                real_forms.append(form)
    elif current_real != "volume":
        real_forms.append("volume")
    for form in real_forms[1:]:
        changed = dict(payload)
        changed["real_form"] = form
        changes = [
            {
                "parameter": "real_form",
                "before": current_real,
                "after": form,
                "reason": "test an alternative real-potential form available in the calculator",
            }
        ]
        if form in {"volume", "superposition"} and abs(float(changed.get("v0") or 0.0)) <= 1e-12:
            changed["v0"] = 50.0
            changes.append(
                {
                    "parameter": "v0",
                    "before": payload.get("v0"),
                    "after": 50.0,
                    "reason": "activate the real volume term",
                }
            )
        if form in {"surface", "superposition"} and abs(float(changed.get("surface_v0") or 0.0)) <= 1e-12:
            changed["surface_v0"] = 10.0
            changes.append(
                {
                    "parameter": "surface_v0",
                    "before": payload.get("surface_v0"),
                    "after": 10.0,
                    "reason": "activate the real surface term for an explicit calculator-form trial",
                }
            )
        variants.append(
            {
                "id": f"real-{form}",
                "payload": changed,
                "changes": changes,
                "reason": f"Test the {form} real-potential form before the hierarchical fit.",
            }
        )

    paired_forms = [
        ("volume", "volume"),
        ("volume", "surface"),
        ("volume", "superposition"),
        ("superposition", "superposition"),
        ("surface", "surface"),
    ]
    for real_form, imag_form in paired_forms:
        required_depths: list[str] = []
        if real_form in {"volume", "superposition"}:
            required_depths.append("v0")
        if real_form in {"surface", "superposition"}:
            required_depths.append("surface_v0")
        if imag_form in {"volume", "superposition"}:
            required_depths.append("w0")
        if imag_form in {"surface", "superposition"}:
            required_depths.append("surface_w0")
        same_forms = real_form == current_real and imag_form == current_imag
        if same_forms and all(abs(float(payload.get(name) or 0.0)) > 1e-12 for name in required_depths):
            continue
        changed = dict(payload)
        changes: list[dict[str, Any]] = []
        if real_form != current_real:
            changed["real_form"] = real_form
            changes.append(
                {
                    "parameter": "real_form",
                    "before": current_real,
                    "after": real_form,
                    "reason": "paired calculator-form screening",
                }
            )
        if imag_form != current_imag:
            changed["imaginary_form"] = imag_form
            changes.append(
                {
                    "parameter": "imaginary_form",
                    "before": current_imag,
                    "after": imag_form,
                    "reason": "paired calculator-form screening",
                }
            )
        activation_defaults = {
            "v0": 50.0,
            "surface_v0": 10.0,
            "w0": 7.8 if family == "nucleon" else 8.0,
            "surface_w0": 10.0,
        }
        for name in required_depths:
            if abs(float(changed.get(name) or 0.0)) <= 1e-12:
                changed[name] = activation_defaults[name]
                changes.append(
                    {
                        "parameter": name,
                        "before": payload.get(name),
                        "after": changed[name],
                        "reason": "activate the term selected by the paired form",
                    }
                )
        variants.append(
            {
                "id": f"forms-{real_form}-{imag_form}",
                "payload": changed,
                "changes": changes,
                "reason": f"Screen calculator forms real={real_form}, absorptive={imag_form} before fitting.",
            }
        )

    unique: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for item in variants:
        candidate = item["payload"]
        numeric_identity = (
            "v0",
            "r0",
            "a",
            "surface_v0",
            "surface_real_r0",
            "surface_real_a",
            "w0",
            "imag_r0",
            "imag_a",
            "surface_w0",
            "surface_imag_r0",
            "surface_imag_a",
            "spin_orbit_v0",
            "spin_orbit_w0",
            "spin_orbit_real_r0",
            "spin_orbit_real_a",
            "projectile_radius_r0",
            "target_radius_r0",
            "coulomb_r0",
        )
        key = (
            candidate.get("real_form"),
            candidate.get("imaginary_form"),
            candidate.get("spin_orbit_mode"),
            *(round(float(candidate.get(name) or 0.0), 9) for name in numeric_identity),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique[:10]
