import numpy as np
import pytest
from app.services.fit_core.smart import choose, optimize
from app.services.fit_core import Budget, scope, launch


def rank(j, r=(1, 0), **args):
    return choose(
        np.array(r, float),
        {k: np.array(v, float) for k, v in j.items()},
        {k: (-3.0, 3.0) for k in j},
        **args,
    )


def test_q14_useful():
    group, gain = rank({"a": [0, 100], "b": [1, 0]})
    assert group == ("b",)
    assert gain == pytest.approx(2 * (2**0.5 - 1))


@pytest.mark.parametrize("scale", [1, -10, 1e6])
def test_q15_rank(scale):
    group, _ = rank({"z": [scale, 0], "a": [1, 0], "b": [0, 1], "c": [0, 0]}, r=(1, 1))
    assert group == ("a", "b")
    assert rank({"b": [0, 1], "a": [1, 0]}, r=(1, 1), limit=1)[0] == ("a",)
    assert rank({"radius": [1, 0], "depth": [0, 1]}, requires={"radius": "depth"})[0] == ("depth", "radius")
    assert not rank({"radius": [1, 0]}, requires={"radius": "depth"})[0]


def run(fun, **opts):
    return optimize(
        fun,
        ["a", "b"],
        np.zeros(2),
        (-2.0, 2.0),
        [0.01, 0.01],
        20,
        0.00001,
        limit=1,
        **opts,
    )


def test_q16_reconsider():
    out = run(lambda x: np.array([x[0] - 1, x[0] * (x[1] - 0.5)]))
    assert [a["group"] for a in out.trace][:2] == [["a"], ["b"]]
    assert out.cost < 1e-5
    bad = run(lambda x: x - 1, check=lambda x: False)
    assert np.all(bad.x == 0) and len(bad.trace) == 2
    assert not run(lambda x: x * 0 + 1).trace


def test_q17_stop():
    with scope(Budget(4, reserve=1)) as meter:
        out = run(lambda x: launch(lambda: x - 1))
        assert not out.success and meter.spent == 3
    with scope(Budget(cancel=lambda: meter.spent >= 4)):

        def f(x):
            meter.spent += 1
            return launch(lambda: x - 1)

        with pytest.raises(InterruptedError):
            run(f)

    def failed(x):
        if x.any():
            raise ValueError("solver")
        return x - 1

    assert not run(failed).success
    assert not run(lambda x: x - 1, effective=lambda x: tuple(np.round(x))).trace


@pytest.mark.parametrize("budget", [2, 50])
def test_q17_real_opticmod(budget):
    from app.services.optical_model import (
        OpticalModelInput,
        calculate_elastic_scattering,
    )

    base = dict(
        projectile="n",
        target="Fe-56",
        energy_mev=5.0,
        v0=48.0,
        w0=3.0,
        surface_w0=7.0,
        imag_r0=1.30,
        imag_a=0.65,
        auto_integration_grid=False,
        output_angle_min_deg=10.0,
        output_angle_max_deg=60.0,
        output_angle_step_deg=1.0,
    )
    y = calculate_elastic_scattering(OpticalModelInput(**(base | {"v0": 49.0})))["series"]["total_mb_sr"]
    points = [dict(angle_deg=10 + i, value=v, uncertainty=0.03 * v) for i, v in enumerate(y)]
    p = OpticalModelInput(
        **base,
        fit=True,
        fit_strategy="smart",
        fit_budget_calls=budget,
        fit_parameters=["v0", "r0"],
        experimental_points=points,
    )
    result = calculate_elastic_scattering(p)
    assert result["fit_usage"]["spent"] <= budget
    fit = result["fit"]
    if budget == 2:
        assert not fit["accepted"] and not fit["parameters"]
    else:
        assert fit["accepted"] and fit["parameters"]["v0"] == pytest.approx(49.0, abs=0.001)
        assert fit["physical_assessment"]["ok"]


def test_q17_independent_check():
    out = run(lambda x: x - 1, verify=lambda x: x * 0 + 10)
    assert not out.success and np.all(out.x == 0)
    out = run(lambda x: x - 1, verify=lambda x: np.full(2, np.nan))
    assert not out.success and np.all(out.x == 0)


def test_q17_cancel_between_probes():
    calls = []
    with scope(Budget(cancel=lambda: len(calls) >= 2)):
        with pytest.raises(InterruptedError):
            run(lambda x: launch(lambda: calls.append(x) or x - 1))
    assert len(calls) == 2


def test_q15_bound_and_fix():
    out = optimize(
        lambda x: x + 1,
        ["a", "b"],
        [0.0, 0.0],
        ([-2, 0], [0, 2]),
        [0.01, 0.01],
        20,
        0.0001,
    )
    assert out.x == pytest.approx([-1.0, 0.0], abs=1e-4)
