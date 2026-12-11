import json

import pytest

from app.services.fit_protocol import (
    assess_parameter_drift,
    assess_physical_result,
    build_physical_fit_policy,
    enforce_physical_constraints,
    parameter_relative_changes,
)
from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering


@pytest.mark.parametrize("rw", [0.9, 1.1, 1.3])
def test_opticmod_radius_order_is_not_a_veto(rw):
    policy = build_physical_fit_policy("p", "Ca-40", 30, protocol_hint="nrv1")
    params = dict(r0=1.1, imag_r0=rw, a=0.28, w0=2, v0=80, spin_orbit_w0=-3)
    assert enforce_physical_constraints(params, policy) == (params, [])
    assert assess_physical_result(policy=policy, parameters=params)["ok"]
    assert policy.bounds["r0"][0] == pytest.approx(0.01 * 40 ** (1 / 3) / (1 + 40 ** (1 / 3)))
    assert not assess_physical_result(policy=policy, parameters=dict(a=0.019, v0=2))["ok"]
    assert "coulomb_r0" not in policy.fixed_parameters


def test_drift_is_an_explicit_option():
    assert not OpticalModelInput().fit_limit_parameter_drift
    assert OpticalModelInput(solver_mode="numerov").fit_limit_parameter_drift
    assert OpticalModelInput(fit_limit_parameter_drift=True).fit_limit_parameter_drift
    changes = parameter_relative_changes({"a": 0, "b": -2}, {"a": 1, "b": -4})
    assert changes == {"a": None, "b": -1}
    for enabled in (False, True):
        status = assess_parameter_drift(changes, limit_enabled=enabled, limit=1)
        assert status["limit_exceeded"] is enabled
        json.dumps(status, allow_nan=False)


@pytest.mark.parametrize("smart", [False, True])
def test_opticmod_activates_zero_depth_without_moving_radii(smart):
    base = OpticalModelInput(
        projectile="n",
        target="Fe-56",
        energy_mev=5,
        imag_r0=1.25,
        auto_integration_grid=False,
        output_angle_min_deg=10,
        output_angle_max_deg=60,
        output_angle_step_deg=1,
    )
    y = calculate_elastic_scattering(base)["series"]["total_mb_sr"]
    points = [dict(angle_deg=10 + i, value=v, uncertainty=0.03 * v) for i, v in enumerate(y)]
    request = base.model_copy(
        update=dict(
            w0=0.0,
            fit=True,
            fit_engine="nrv_ai",
            fit_strategy="smart" if smart else None,
            fit_parameters=["w0"],
            fit_max_nfev=18,
            experimental_points=points,
        )
    )
    fit = calculate_elastic_scattering(request)["fit"]
    assert fit["accepted"]
    assert fit["parameters"] == {"w0": pytest.approx(3, abs=0.02)}
    assert fit["physical_assessment"]["ok"]
    assert fit["parameter_relative_changes"]["w0"] is None
    json.dumps(fit, allow_nan=False)


def test_inactive_geometry_and_shared_surface_alias():
    policy = build_physical_fit_policy("p", "Ca-40", 30, protocol_hint="nrv1")
    params = dict(
        v0=48,
        a=0.65,
        r0=1.1,
        w0=0,
        imag_a=0,
        imag_r0=0,
        surface_w0=0,
        surface_a=0,
        surface_r0=0,
        surface_v0=0,
    )
    assert assess_physical_result(policy=policy, parameters=params)["ok"]
    params.update(surface_w0=2, surface_a=0.01, surface_r0=1)
    assert not assess_physical_result(policy=policy, parameters=params)["ok"]
