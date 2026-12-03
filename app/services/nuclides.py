from __future__ import annotations

import math
from typing import Any

from app.services.nuclear_utils import Nucleus, parse_nucleus

MP_U = 1.007276466621
MN_U = 1.00866491595
U_MEV = 931.49410242

# Semi-empirical mass formula coefficients. These are used only as an
# explicitly labelled estimate when an evaluated mass table is unavailable.
AV = 15.75
AS = 17.8
AC = 0.711
AA = 23.7
AP = 11.18


def pairing_term(z: int, a: int) -> float:
    n = a - z
    if a <= 1:
        return 0.0
    if z % 2 == 0 and n % 2 == 0:
        return AP / math.sqrt(a)
    if z % 2 == 1 and n % 2 == 1:
        return -AP / math.sqrt(a)
    return 0.0


def binding_energy_mev(nucleus: Nucleus) -> float:
    if nucleus.kind == "light_particle":
        known = {"n": 0.0, "p": 0.0, "d": 2.224566, "t": 8.481798, "alpha": 28.295674}
        return known.get(nucleus.normalized, 0.0)
    a = float(nucleus.a)
    z = float(nucleus.z)
    if a <= 1:
        return 0.0
    return (
        AV * a
        - AS * a ** (2.0 / 3.0)
        - AC * z * (z - 1.0) / a ** (1.0 / 3.0)
        - AA * (a - 2.0 * z) ** 2 / a
        + pairing_term(nucleus.z, nucleus.a)
    )


def estimated_atomic_mass_u(nucleus: Nucleus) -> float:
    # Nuclear mass estimate; electron masses are intentionally omitted because
    # Q-value differences for charge-balanced reactions largely cancel them.
    b = binding_energy_mev(nucleus)
    return nucleus.z * MP_U + nucleus.n * MN_U - b / U_MEV


def nuclide_card(value: str) -> dict[str, Any]:
    nucleus = parse_nucleus(value)
    if not nucleus:
        return {"ok": False, "error": f"Could not recognize nuclide: {value}. / Не удалось распознать нуклид: {value}"}
    b = binding_energy_mev(nucleus)
    radius = 1.2 * nucleus.a ** (1.0 / 3.0)
    return {
        "ok": True,
        "nucleus": nucleus.as_dict(),
        "derived": {
            "neutron_number": nucleus.n,
            "radius_fm_estimate": radius,
            "binding_energy_mev_estimate": b,
            "binding_energy_per_nucleon_mev_estimate": b / max(nucleus.a, 1),
            "nuclear_mass_u_estimate": estimated_atomic_mass_u(nucleus),
        },
        "provenance": {
            "method": "semi_empirical_mass_formula",
            "status": "estimate_not_evaluated_mass",
            "note": "Exact Q-values require an evaluated atomic-mass table.",
            "note_ru": "Для точных Q-value требуется оценённая таблица атомных масс.",
        },
    }
