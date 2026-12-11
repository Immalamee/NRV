import numpy as np
import pytest
from app.services.standard_fit import solve_standard_fit, _multiplier, _line_step


@pytest.mark.parametrize(
    "threshold,left,right",
    [(10, 1, 0.5), (30, 0.5, 0.2), (50, 0.2, 0.1), (100, 0.1, 0.05)],
)
def test_q10_thresholds(threshold, left, right):
    assert _multiplier(threshold - 1e-8) == left
    assert _multiplier(threshold) == right
    assert _multiplier(threshold + 1e-8) == pytest.approx(right)


def test_q09_linear_direction():
    matrix = np.array([[1.0, 2.0], [2.0, -1.0], [3.0, 1.0]])
    offset = np.array([1.0, 2.0, 3.0])
    x = np.array([0.5, 0.4])
    cholesky = np.linalg.cholesky(matrix.T @ matrix)
    expected = np.linalg.solve(cholesky.T, np.linalg.solve(cholesky, matrix.T @ (offset - matrix @ x)))
    fit = solve_standard_fit(
        lambda v: matrix @ v - offset,
        x0=x,
        bounds=(-5, 5),
        max_steps=3,
        tolerance=0.001,
    )
    np.testing.assert_allclose(fit.trace[0]["direction"], expected, atol=1e-10)
    assert fit.jac_x is not None and fit.rank == 2


def test_q10_stops_and_rounding():
    opts = dict(x0=[1], bounds=(0.9, 1.1), max_steps=4, tolerance=0.001)
    fixed = solve_standard_fit(lambda x: x - 2, **opts, effective=lambda x: np.round(x))
    assert fixed.unavailable == [0] and not fixed.success
    assert solve_standard_fit(lambda x: x - 1, **opts).status == 1
    assert solve_standard_fit(lambda x: x - 2, **(opts | {"max_steps": 1})).status == 0
    assert solve_standard_fit(lambda x: np.array([x[0] - 2, x[0]]), **opts).status == 2
    with pytest.raises(ValueError):
        solve_standard_fit(lambda x: np.array([np.nan]), **opts)


def test_q10_line_branches():
    assert _line_step(1, 1, 0, 1) == 1
    assert _line_step(1, 1, 4, 5) == -1
    assert _line_step(1, 4, 3, 1) == 3
    assert _line_step(1, 1, 5, 10) == -2
    assert _line_step(1, 10, 5, 1) == 4
    for func, expected in [
        (lambda x: x - 1.05, "double"),
        (lambda x: 1 + (x - 1) + 1000 * (x - 1) ** 2, "half"),
    ]:
        result = solve_standard_fit(func, x0=[1], bounds=(-3, 3), max_steps=2, tolerance=0.001)
        assert result.trace[0]["branch"] == expected


def test_q09_native_limit():
    from app.services.nrv1_elastic import legacy_fit, FIT_CODES

    with pytest.raises(ValueError, match="five"):
        legacy_fit({"fit_parameters": list(FIT_CODES)[:6]}, None, None, None, None, None, None)


def test_q11_real_cancel():
    from app.services.fit_core import Budget, scope
    from app.services.optical_model import (
        OpticalModelInput,
        calculate_elastic_scattering,
    )

    points = [dict(angle_deg=i, value=50.0, uncertainty=1.0) for i in range(10, 61)]
    base = OpticalModelInput(
        projectile="n",
        target="Fe-56",
        energy_mev=5.0,
        fit_engine="nrv_legacy",
        fit_parameters=["v0"],
        experimental_points=points,
    )
    for native in (True, False):
        with (
            scope(Budget(cancel=lambda: True)) as meter,
            pytest.raises(InterruptedError),
        ):
            if native:
                calculate_elastic_scattering(base.model_copy(update={"fit": True}))
            else:
                solve_standard_fit(
                    lambda x: calculate_elastic_scattering(base.model_copy(update={"v0": float(x[0])}))[
                        "series"
                    ]["total_mb_sr"],
                    x0=[48],
                    bounds=(30, 60),
                    max_steps=3,
                    tolerance=0.001,
                )
        assert meter.spent == 0
