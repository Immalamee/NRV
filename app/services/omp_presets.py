from __future__ import annotations

from typing import Any

from app.services.nuclear_utils import parse_nucleus

PRESETS: dict[str, dict[str, Any]] = {
    "neutron_volume_surface": {
        "title": "NRV neutron start",
        "description": "Starting parameters for neutron elastic scattering; intended only as a fitting seed.",
        "description_ru": "Стартовые параметры для нейтронного упругого рассеяния; предназначены только как начальная точка фитирования.",
        "v0": 48.0,
        "w0": 3.0,
        "r0": 1.25,
        "a": 0.65,
        "surface_v0": 0.0,
        "surface_w0": 7.0,
        "surface_r0": 1.28,
        "surface_a": 0.55,
        "spin_orbit_v0": 5.5,
        "projectile_spin": 0.5,
        "spin_orbit_r0": 1.1,
        "spin_orbit_a": 0.6,
        "projectile_radius_r0": 1.25,
        "target_radius_r0": 1.22,
        "coulomb_r0": 1.25,
        "projectile_coulomb_r0": 1.25,
        "target_coulomb_r0": 1.25,
        "potential_mode": "woods_saxon",
    },
    "proton_volume_surface": {
        "title": "NRV proton start",
        "description": "Starting parameters for proton scattering with the Coulomb contribution included.",
        "description_ru": "Стартовые параметры для протонного рассеяния с кулоновским вкладом.",
        "v0": 50.0,
        "w0": 5.0,
        "r0": 1.22,
        "a": 0.65,
        "surface_v0": 0.0,
        "surface_w0": 8.0,
        "surface_r0": 1.25,
        "surface_a": 0.58,
        "spin_orbit_v0": 6.0,
        "projectile_spin": 0.5,
        "spin_orbit_r0": 1.05,
        "spin_orbit_a": 0.62,
        "projectile_radius_r0": 1.25,
        "target_radius_r0": 1.22,
        "coulomb_r0": 1.25,
        "projectile_coulomb_r0": 1.25,
        "target_coulomb_r0": 1.25,
        "potential_mode": "woods_saxon",
    },
    "deuteron": {
        "title": "NRV deuteron start",
        "description": "Starting point for deuterons; breakup is not modeled explicitly.",
        "description_ru": "Стартовая точка для дейтронов; распад дейтрона явно не моделируется.",
        "v0": 80.0,
        "w0": 12.0,
        "r0": 1.16,
        "a": 0.75,
        "surface_v0": 0.0,
        "surface_w0": 10.0,
        "surface_r0": 1.3,
        "surface_a": 0.7,
        "spin_orbit_v0": 3.0,
        "projectile_spin": 0.0,
        "spin_orbit_r0": 1.0,
        "spin_orbit_a": 0.7,
        "projectile_radius_r0": 1.25,
        "target_radius_r0": 1.22,
        "coulomb_r0": 1.25,
        "projectile_coulomb_r0": 1.25,
        "target_coulomb_r0": 1.25,
        "potential_mode": "woods_saxon",
    },
    "alpha": {
        "title": "NRV alpha start",
        "description": "Starting parameters for alpha-particle scattering.",
        "description_ru": "Стартовые параметры для рассеяния альфа-частиц.",
        "v0": 120.0,
        "w0": 18.0,
        "r0": 1.2,
        "a": 0.72,
        "surface_v0": 0.0,
        "surface_w0": 0.0,
        "surface_r0": 1.2,
        "surface_a": 0.72,
        "spin_orbit_v0": 0.0,
        "projectile_spin": 0.0,
        "spin_orbit_r0": 1.0,
        "spin_orbit_a": 0.65,
        "projectile_radius_r0": 1.25,
        "target_radius_r0": 1.22,
        "coulomb_r0": 1.25,
        "projectile_coulomb_r0": 1.25,
        "target_coulomb_r0": 1.25,
        "potential_mode": "woods_saxon",
    },
    "heavy_ion": {
        "title": "NRV heavy-ion start",
        "description": "Woods-Saxon starting point for heavy-ion elastic scattering; experimental fitting is recommended.",
        "description_ru": "Стартовая точка Вудса—Саксона для упругого рассеяния тяжёлых ионов; рекомендуется подгонка по эксперименту.",
        "v0": 65.0,
        "w0": 25.0,
        "r0": 1.15,
        "a": 0.8,
        "surface_v0": 0.0,
        "surface_w0": 8.0,
        "surface_r0": 1.2,
        "surface_a": 0.8,
        "spin_orbit_v0": 0.0,
        "projectile_spin": 0.0,
        "spin_orbit_r0": 1.0,
        "spin_orbit_a": 0.7,
        "projectile_radius_r0": 1.25,
        "target_radius_r0": 1.22,
        "coulomb_r0": 1.2,
        "projectile_coulomb_r0": 1.2,
        "target_coulomb_r0": 1.2,
        "potential_mode": "woods_saxon",
    },
}


def choose_preset(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        key = "neutron_volume_surface"
    elif p.normalized == "n":
        key = "neutron_volume_surface"
    elif p.normalized == "p":
        key = "proton_volume_surface"
    elif p.normalized in {"d", "t"}:
        key = "deuteron"
    elif p.normalized == "alpha":
        key = "alpha"
    elif p.a >= 6:
        key = "heavy_ion"
    else:
        key = "proton_volume_surface"
    preset = {"id": key, **PRESETS[key]}
    if p:
        if p.normalized in {"n", "p", "t", "He-3"}:
            preset["projectile_spin"] = 0.5
        elif p.normalized in {"d", "alpha"} or (p.z % 2 == 0 and p.n % 2 == 0):
            preset["projectile_spin"] = 0.0
    # Mild energy-aware initialization, still explicitly a heuristic.
    if key in {"neutron_volume_surface", "proton_volume_surface"}:
        preset["v0"] = max(35.0, preset["v0"] - 0.12 * max(energy_mev - 10.0, 0.0))
        preset["w0"] = preset["w0"] + 0.05 * max(energy_mev - 5.0, 0.0)
    preset["selection"] = {
        "projectile": p.as_dict() if p else projectile,
        "target": t.as_dict() if t else target,
        "energy_mev": energy_mev,
        "status": "heuristic_initialization",
        "note": "These parameters are only a starting point. A scientific result requires a published global parametrization or fitting to experimental data.",
        "note_ru": "Параметры служат только стартовой точкой. Для научного результата требуется опубликованная глобальная параметризация или фитирование по экспериментальным данным.",
    }
    return preset


def list_presets() -> list[dict[str, Any]]:
    return [{"id": key, **value} for key, value in PRESETS.items()]
