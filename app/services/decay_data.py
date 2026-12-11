"""Для расчёта распадов нужны атомные массы и однозначно определённые уровни ENSDF"""

from __future__ import annotations

from app.services.mass_table import lookup_mass, table_summary
from app.services.nuclear_data_gateway import ensdf_bundle


def evaluated_decay_card(notation: str) -> dict:
    mass = lookup_mass(notation)
    card = {"notation": notation, "levels": [], "source_audit": []}
    if mass is not None:
        card.update(
            mass_excess_kev=mass.mass_excess_kev,
            atomic_mass_u=mass.atomic_mass_u,
            mass_estimated=mass.estimated,
            mass_convention="neutral atomic mass",
        )
        card["source_audit"].append(
            {
                "source": "AME2020",
                "sha256": table_summary()["sha256"],
                "estimated": mass.estimated,
                "mass_excess_unc_keV": mass.mass_excess_unc_kev,
            }
        )
    # Для ⁴He здесь нужна только атомная масса
    if notation in {"He-4", "4He"}:
        card["spin_parity"] = "0+"
        card["source_audit"].append({"source": "He-4 ground state", "spin_parity": "0+"})
        return card
    bundle = ensdf_bundle(notation)
    card["source_audit"].append(
        {
            "source": "ENSDF",
            "available": bundle.get("available"),
            "cache_status": bundle.get("cache_status"),
            "release": bundle.get("release"),
            "sha256": bundle.get("sha256"),
            "errors": bundle.get("errors"),
        }
    )
    for row in bundle.get("levels", []):
        energy = row.get("energy") or {}
        value = energy.get("value")
        if value is None:
            continue
        unit = str(energy.get("unit", "keV")).lower()
        if unit not in {"kev", "mev", "ev"}:
            continue
        try:
            e = float(value) * {"kev": 1, "mev": 1000, "ev": 0.001}[unit]
        except (ValueError, TypeError):
            continue
        spin = (row.get("spinParity") or {}).get("stringRepresentation")
        card["levels"].append(
            {"energy_keV": e, "jpi": spin, "source": "ENSDF", "energy_uncertainty": energy.get("uncertainty")}
        )
        if e == 0:
            card["spin_parity"] = spin
            half = row.get("halflifeSeconds")
            if isinstance(half, (float, int)) and half > 0:
                card["half_life_s"] = half
            card["ground_state_source"] = "ENSDF adopted; E=0 keV"
    return card
