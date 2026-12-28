from __future__ import annotations

import math
from typing import Any

from app.services.optical_model import (
    DEFAULT_FIT_TOLERANCE,
    HBARC,
    OpticalModelInput,
    _energy_frames,
    _geometry,
    parse_system,
)

OPTICMOD_GRID_THRESHOLD = 0.05


def opticmod_grid_check(change: float | None) -> dict[str, Any]:
    measured = type(change) in (float, int) and math.isfinite(change) and change >= 0
    converged = measured and change <= OPTICMOD_GRID_THRESHOLD
    warning = measured and not converged
    return {
        "convergence_checked": True,
        "maximum_relative_curve_change": change if measured else None,
        "threshold": OPTICMOD_GRID_THRESHOLD,
        "converged": converged,
        "grid_warning": warning,
        "decision": (
            "The OpticMod curve change exceeds the advisory grid threshold."
            if warning
            else "The OpticMod curve change is within the grid threshold."
            if converged
            else "No valid OpticMod grid comparison is available."
        ),
    }


def recommended_integration_parameters(
    projectile: str, target: str, energy_mev: float, **overrides: Any
) -> dict[str, Any]:
    inp = OpticalModelInput(
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        **{key: value for key, value in overrides.items() if key in OpticalModelInput.model_fields},
    )
    system = parse_system(projectile, target)
    geometry = _geometry(inp.model_dump(), system)
    frames = _energy_frames(energy_mev, inp.energy_frame, system)
    e_cm = float(frames["energy_cm_mev"])
    k = math.sqrt(max(2.0 * system["mu_mev"] * e_cm, 0.0)) / HBARC
    k_safe = max(k, 1e-9)
    coulomb_radius = float(geometry.get("coulomb_radius_fm") or geometry.get("interaction_radius_fm") or 0.0)
    radial_step = min(0.05, 1.0 / (10.0 * k_safe))
    radial_step = max(0.0025, radial_step)
    rmax = min(50.0, coulomb_radius + 5.0 / k_safe)
    rmax = max(float(geometry.get("interaction_radius_fm") or 0.0) + 2.0, rmax, 12.0)
    lmax = max(8, int(math.ceil(k * rmax + 3.0)))
    native = inp.solver_mode == "nrv_original"
    return {
        "projectile": system["projectile"],
        "target": system["target"],
        **frames,
        "energy_cm_mev": float(e_cm),
        "k_fm_minus_1": float(k),
        "coulomb_radius_fm": coulomb_radius,
        "initial_angle_deg": 1.0,
        "maximum_angle_deg": 179.0,
        "angle_step_deg": 1.0,
        "auto_angle_padding_deg": 7.5,
        "lcut": 0,
        "lmax": lmax,
        "rmax_fm": round(float(rmax), 5),
        "radial_step_fm": round(float(radial_step), 6),
        "radial_intervals": int(math.ceil(rmax / radial_step)),
        "fit_max_steps": 50,
        "fit_stop_relative": DEFAULT_FIT_TOLERANCE,
        "fit_stop_percent": 100 * DEFAULT_FIT_TOLERANCE,
        "convergence_check": {
            "step_multiplier": 0.5,
            "maximum_relative_curve_change": OPTICMOD_GRID_THRESHOLD if native else 0.01,
            "action_when_converged_but_fit_is_poor": "change optical-potential parameters, not h or Rmax",
        },
        "integration_rescue_policy": [
            {"attempt": 1, "action": "increase_step", "factor": 1.5, "maximum_step_fm": 0.2},
            {"attempt": 2, "action": "reduce_rmax", "factor": 0.8, "minimum_rmax_fm": 30.0},
            {
                "attempt": 3,
                "action": "increase_step_and_reduce_rmax",
                "step_factor": 1.5,
                "rmax_factor": 0.8,
                "maximum_step_fm": 0.2,
                "minimum_rmax_fm": 30.0,
            },
        ],
        "basis": [
            "h = min(0.05 fm, 1/(10k)); a small 0.0025 fm floor avoids a pathological zero-sized mesh.",
            "Rmax = min(50 fm, R_C + 5/k), while retaining at least 2 fm beyond the interaction radius.",
            (
                f"The OpticMod refinement check passes up to {OPTICMOD_GRID_THRESHOLD:.0%}; "
                "a larger measured change is advisory."
                if native
                else "After a successful calculation the agent repeats it with h/2; a curve change below 1% establishes numerical convergence."
            ),
            "Once convergence is established, a poor fit is treated as a potential-physics problem rather than an integration-grid problem.",
            (
                "With an attached experiment, the automatic angular grid extends 7.5 degrees "
                "beyond the measured range, within 1..179 degrees for OpticMod or 0..180 "
                "degrees for other solvers."
            ),
        ],
    }
