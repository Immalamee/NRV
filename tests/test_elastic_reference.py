"""Контрольный расчёт p + V-51 при 7.25 МэВ. Точки синтетические."""

import pytest

from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering

ANGLES = [
    20.0,
    25.0,
    30.0,
    35.0,
    40.0,
    45.0,
    50.0,
    55.0,
    60.0,
    65.0,
    70.0,
    75.0,
    80.0,
    85.0,
    90.0,
    95.0,
    100.0,
]
CROSS_SECTIONS = [
    12939.67774095,
    5276.32807102,
    2521.59649459,
    1278.02356656,
    653.70730019,
    337.9724803,
    189.01798489,
    128.72758421,
    110.69340149,
    107.81353672,
    105.76538912,
    98.62861133,
    85.62066468,
    68.64822965,
    50.56175954,
    34.02562558,
    20.90395915,
]


def test_numerov_reference_curve_and_fit():
    # Смещаем точки на 3%, чтобы проверить и начальную кривую, и шаги подбора.
    points = [
        {"angle_deg": angle, "value": value * 1.03, "uncertainty": value * 0.05}
        for angle, value in zip(ANGLES, CROSS_SECTIONS, strict=True)
    ]
    request = OpticalModelInput(
        projectile="p",
        target="V-51",
        energy_mev=7.25,
        solver_mode="numerov",
        output_angle_min_deg=20,
        output_angle_max_deg=100,
        output_angle_step_deg=1,
        experimental_points=points,
        experimental_observable="differential_cross_section",
        experimental_energy_mev=7.25,
        experimental_energy_frame="lab",
        fit=True,
        fit_engine="nrv_ai",
        fit_parameters=["v0", "r0"],
        fit_max_nfev=8,
        fit_parallel_workers=1,
    )
    result = calculate_elastic_scattering(request)
    series = result["series"]
    assert series["angles_deg"][::5] == ANGLES
    assert series["calculated_before"][::5] == pytest.approx(CROSS_SECTIONS, rel=1e-8, abs=1e-8)
    assert result["metrics"]["chi2_before"] == pytest.approx(0.3600000000723895)
    assert result["metrics"]["chi2_after"] == pytest.approx(0.19611610838120244, rel=1e-6)
