from __future__ import annotations

import math
from typing import Any

import numpy as np


def _check(
    code: str,
    severity: str,
    message: str,
    *,
    value: Any = None,
    expected: Any = None,
    field: str | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "value": value,
        "expected": expected,
        "field": field,
    }


def validate_optical_result(result: dict[str, Any]) -> dict[str, Any]:
    inp = result.get("input") or {}
    potential = result.get("potential") or {}
    system = result.get("system") or {}
    solver = result.get("solver_meta") or {}
    checks: list[dict[str, Any]] = []

    def range_check(field: str, lo: float, hi: float, severity: str = "warning") -> None:
        value = inp.get(field)
        if value is None:
            return
        try:
            number = float(value)
        except (TypeError, ValueError):
            checks.append(
                _check(f"invalid.{field}", "error", f"{field} is not numeric", value=value, field=field)
            )
            return
        if not lo <= number <= hi:
            checks.append(
                _check(
                    f"range.{field}",
                    severity,
                    f"{field} is outside the broad diagnostic range",
                    value=number,
                    expected=[lo, hi],
                    field=field,
                )
            )

    for field in ("r0", "imag_r0", "surface_real_r0", "surface_imag_r0", "spin_orbit_real_r0"):
        range_check(field, 0.45, 2.2)
    for field in ("a", "imag_a", "surface_real_a", "surface_imag_a", "spin_orbit_real_a"):
        range_check(field, 0.15, 1.5)
    for field in (
        "projectile_radius_r0",
        "target_radius_r0",
        "coulomb_r0",
        "projectile_coulomb_r0",
        "target_coulomb_r0",
    ):
        range_check(field, 0.5, 2.0)

    geometry = potential.get("geometry") or {}
    contact = float(geometry.get("interaction_radius_fm") or potential.get("interaction_radius_fm") or 0.0)
    rmax = float(inp.get("rmax") or 0.0)
    max_a = max(
        float(inp.get(key) or 0.0)
        for key in ("a", "imag_a", "surface_real_a", "surface_imag_a", "spin_orbit_real_a")
    )
    recommended_rmax = contact + max(8.0, 10.0 * max_a)
    if rmax and rmax < recommended_rmax:
        checks.append(
            _check(
                "grid.rmax",
                "warning",
                "Rmax may be too small for stable asymptotic matching",
                value=rmax,
                expected=f">= {recommended_rmax:.3f}",
                field="rmax",
            )
        )
    dr = float(inp.get("radial_step") or 0.0)
    if dr > 0.15:
        checks.append(
            _check(
                "grid.radial_step",
                "warning",
                "The radial integration step is coarse",
                value=dr,
                expected="<= 0.15 fm",
                field="radial_step",
            )
        )
    if dr > 0 and rmax / dr < 160:
        checks.append(
            _check(
                "grid.points_low",
                "warning",
                "The radial mesh may be too coarse",
                value=rmax / dr,
                expected=">= 160 intervals",
            )
        )
    if dr > 0 and rmax / dr > 700:
        checks.append(
            _check(
                "grid.points_high",
                "warning",
                "Rmax is too large relative to the integration step; the mesh may amplify numerical noise",
                value=rmax / dr,
                expected="<= 700 intervals",
            )
        )

    lmax = int(solver.get("lmax") or inp.get("lmax") or 0)
    k = float(solver.get("k_fm_minus_1") or 0.0)
    grazing = k * max(contact, 0.0)
    if lmax and lmax < grazing + 8:
        checks.append(
            _check(
                "partial_waves.lmax",
                "warning",
                "Lmax may truncate relevant grazing partial waves",
                value=lmax,
                expected=f">= {math.ceil(grazing + 8)}",
                field="lmax",
            )
        )
    if int(inp.get("lcut") or 0) > lmax and lmax:
        checks.append(
            _check(
                "partial_waves.lcut",
                "error",
                "Lcut is greater than Lmax",
                value=inp.get("lcut"),
                expected=f"<= {lmax}",
                field="lcut",
            )
        )

    r = np.asarray(potential.get("r_fm") or [], dtype=float)
    real = np.asarray(potential.get("real_total") or [], dtype=float)
    imag = np.asarray(potential.get("imag_total") or [], dtype=float)
    ap = max(float(system.get("ap") or 1.0), 1.0)
    at = max(float(system.get("at") or 1.0), 1.0)
    volume_integrals: dict[str, float | None] = {"real_mev_fm3_per_pair": None, "imag_mev_fm3_per_pair": None}
    if len(r) == len(real) == len(imag) and len(r) > 3:
        scale = 4.0 * math.pi / (ap * at)
        jr = scale * float(np.trapezoid(real * r * r, r))
        ji = scale * float(np.trapezoid(imag * r * r, r))
        volume_integrals = {"real_mev_fm3_per_pair": jr, "imag_mev_fm3_per_pair": ji}
        if abs(jr) > 1500:
            checks.append(
                _check(
                    "potential.real_volume_integral",
                    "warning",
                    "The real-potential volume integral is an extreme outlier",
                    value=jr,
                    expected="|J_R| <= 1500 MeV fm^3",
                )
            )
        if abs(ji) > 800:
            checks.append(
                _check(
                    "potential.imag_volume_integral",
                    "warning",
                    "The imaginary-potential volume integral is an extreme outlier",
                    value=ji,
                    expected="|J_I| <= 800 MeV fm^3",
                )
            )

    unity = solver.get("s_matrix_diagnostics") or {}
    if unity and float(unity.get("max_modulus") or 0.0) > 1.02:
        checks.append(
            _check(
                "s_matrix.unitarity",
                "error",
                "One or more absorptive-channel S-matrix moduli exceed the numerical tolerance",
                value=unity.get("max_modulus"),
                expected="<= 1.02",
            )
        )

    curve = result.get("curve_diagnostics") or {}
    if curve.get("nonfinite_count"):
        checks.append(
            _check(
                "curve.nonfinite",
                "error",
                "The calculated curve contains non-finite values",
                value=curve.get("nonfinite_count"),
                expected=0,
            )
        )
    if curve.get("jump_indices"):
        checks.append(
            _check(
                "curve.jumps",
                "warning",
                "The calculated curve contains extreme adjacent jumps",
                value=curve.get("jump_indices"),
                expected="no jumps above 10^4",
            )
        )

    errors = [item for item in checks if item["severity"] == "error"]
    warnings = [item for item in checks if item["severity"] == "warning"]
    score = max(0.0, 100.0 - 25.0 * len(errors) - 7.5 * len(warnings))
    return {
        "ok": not errors,
        "score": score,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "volume_integrals": volume_integrals,
        "recommended": {
            "rmax_min_fm": recommended_rmax,
            "lmax_min": math.ceil(grazing + 8) if k and contact else None,
            "radial_step_max_fm": 0.15,
        },
    }
