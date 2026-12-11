import hashlib
import itertools
import json
import os

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.services import optical_model
from app.services.nrv1_elastic import MODE, _angular_windows
from nrv_opticmod import runner
from nrv_opticmod.native_io import NativeFormatError, read_smatrix


def test_angular_windows_cover_verified_domain():
    windows = _angular_windows(np.array([1.0, 45.237, 179.0]), 0.1)
    assert windows[0]["theta_min_deg"] == 1.0
    assert windows[-1]["theta_max_deg"] == pytest.approx(179.0)
    assert len(windows) == 10
    for left, right in zip(windows, windows[1:]):
        assert left["theta_max_deg"] == pytest.approx(right["theta_min_deg"])
    with pytest.raises(ValueError, match="coverage"):
        _angular_windows(np.array([0.0, 179.0]), 1)
    with pytest.raises(ValueError, match="too many"):
        _angular_windows(np.array([1.0, 179.0]), 0.01)


def test_opticmod2_reads_and_validates_native_moduli(tmp_path):
    file = tmp_path / "smatrix.dat"
    file.write_text("1\n0 0.3 0.4 0 1 0.5 1\n")
    assert read_smatrix(file, "opticmod2")["native_moduli"] == [[0.5, 1.0]]
    file.write_text("1\n0 0.3 0.4 0 1 0.6 1\n")
    with pytest.raises(NativeFormatError, match="modulus"):
        read_smatrix(file, "opticmod2")


@pytest.fixture
def native(tmp_path, monkeypatch):
    if os.name != "nt":
        pytest.skip("OpticMod is a Windows executable")
    monkeypatch.setenv("NRV_ORIGINAL_WORK_ROOT", str(tmp_path / "native calls"))
    monkeypatch.delenv("NRV_ORIGINAL_CONFIG", raising=False)
    monkeypatch.delenv("NRV_ORIGINAL_CANCEL_FILE", raising=False)
    monkeypatch.setattr(runner, "CONFIG", tmp_path / "absent.json")
    return runner.work_root()


def _fail_python_solver(*args, **kwargs):
    pytest.fail("The selected NRV1 run invoked a Python solver")


def test_native_fit_uses_original_process_for_every_probe(native, monkeypatch):
    monkeypatch.setattr(optical_model, "solve_s_matrices", _fail_python_solver)
    monkeypatch.setattr(optical_model, "fast_cross_section", _fail_python_solver)
    inp = optical_model.OpticalModelInput(
        v0=50,
        auto_integration_grid=False,
        output_angle_min_deg=10,
        output_angle_max_deg=60,
        output_angle_step_deg=2,
    )
    baseline = optical_model.calculate_elastic_scattering(inp)
    assert baseline["backend_id"] == MODE
    assert baseline["series"]["nuclear_mb_sr"] is None
    assert baseline["integral_cross_sections"]["available"] is False
    points = [
        {"angle_deg": angle, "value": value, "uncertainty": value * 0.03}
        for angle, value in zip(baseline["series"]["angles_deg"], baseline["series"]["total_mb_sr"])
    ]
    fit = optical_model.calculate_elastic_scattering(
        inp.model_copy(
            update={
                "v0": 45,
                "fit": True,
                "fit_engine": "nrv_ai",
                "experimental_points": points,
                "fit_parameters": ["v0"],
                "fit_max_nfev": 14,
                "fit_enforce_physical_bounds": False,
            }
        )
    )
    assert fit["fit"]["parameters"]["v0"] == pytest.approx(50, abs=0.02)
    assert fit["quality_after"]["chi2_per_point"] < fit["quality_before"]["chi2_per_point"] * 0.01
    trials = fit["fit"]["native_trials"]
    assert len(trials) > 2
    for call in [*fit["solver_meta"]["native_calls"], *trials, *fit["solver_meta_after"]["native_calls"]]:
        record = json.loads((native / "calls" / call["call_id"] / "result.json").read_text())
        assert record["requested_input"]["fit_mode"] == "forward"
        assert record["effective_input"]["fitda"] == [0] * 8
        assert record["binary_sha256"] == runner.KNOWN_ORIGINAL_SHA256


def test_legacy_fit_uses_native_outputs_and_checks_drift(native, monkeypatch):
    monkeypatch.setattr(optical_model, "solve_curve_fit", _fail_python_solver)
    source = optical_model.OpticalModelInput(
        v0=50,
        auto_integration_grid=False,
        output_angle_min_deg=10,
        output_angle_max_deg=60,
        output_angle_step_deg=1,
    )
    baseline = optical_model.calculate_elastic_scattering(source)
    points = [
        {"angle_deg": angle, "value": value, "uncertainty": value * 0.03}
        for angle, value in zip(
            baseline["series"]["angles_deg"], baseline["series"]["total_mb_sr"], strict=True
        )
    ]
    inp = source.model_copy(
        update={
            "v0": 45,
            "fit": True,
            "experimental_points": points,
            "fit_parameters": ["v0"],
            "fit_enforce_physical_bounds": False,
            "fit_limit_parameter_drift": True,
            "fit_max_relative_change": 0.01,
        }
    )
    fitted = optical_model.calculate_elastic_scattering(inp)
    assert fitted["fit_engine"] == "nrv_legacy"
    assert len(fitted["fit"]["native_trials"]) == 1
    call = fitted["fit"]["native_trials"][0]["call_id"]
    record = json.loads((native / "calls" / call / "result.json").read_text())
    assert record["effective_input"]["fitda"] == [1, 1, 0, 0, 0, 0, 50, 0.001]
    assert record["requested_input"]["experiment"]["points"][0]["error_percent"] == pytest.approx(3)
    assert fitted["series"]["calculated_before"] == pytest.approx(
        record["angular_distribution_initial"]["total_mb_sr"]
    )
    assert fitted["series"]["calculated_after"] == pytest.approx(
        record["angular_distribution"]["total_mb_sr"]
    )
    assert fitted["series"]["polarization"] == pytest.approx(
        record["angular_distribution_initial"]["polarization"]
    )
    assert fitted["series"]["polarization_after"] == pytest.approx(
        record["angular_distribution"]["polarization"]
    )
    assert any(abs(value) > 1e-7 for value in fitted["series"]["polarization_after"])
    assert fitted["quality_after"]["chi2_per_point"] < fitted["quality_before"]["chi2_per_point"]
    assert fitted["fit"]["parameter_drift_assessment"]["limit_exceeded"]
    assert not fitted["fit"]["accepted"]
    assert not fitted["fit"]["statistical_diagnostics"]["available"]

    from app.services import nrv1_elastic

    legacy_fit = nrv1_elastic.legacy_fit

    def zero_depth_fit(*args, **kwargs):
        trial, start, parameters = legacy_fit(*args, **kwargs)
        return trial, start, {**parameters, "v0": 0.0}

    monkeypatch.setattr(nrv1_elastic, "legacy_fit", zero_depth_fit)
    rejected = optical_model.calculate_elastic_scattering(inp)
    assert not rejected["fit"]["accepted"]
    assert "strictly positive: v0" in rejected["fit"]["message"]
    assert "calculated_after" not in rejected["series"]


def test_native_fine_grid_is_complete(native):
    result = optical_model.calculate_elastic_scattering(
        optical_model.OpticalModelInput(output_angle_step_deg=0.1)
    )
    meta = result["solver_meta"]
    assert len(meta["native_calls"]) == 10
    assert len(meta["native_angles_deg"]) == 1781
    assert meta["native_angles_deg"][-1] == pytest.approx(179.0, abs=1e-5)


def test_current_reproduces_archived_nrv_web_output(native):
    # Эталон NRV от 16.10.2026, Scripts/users/0/elastic.txt
    inp = optical_model.OpticalModelInput(
        projectile="He-3",
        target="C-14",
        energy_mev=72,
        projectile_radius_r0=1.2,
        target_radius_r0=1.2,
        projectile_spin=0,
        v0=150,
        r0=0.3,
        a=0.86,
        real_form="volume",
        imaginary_form="superposition",
        w0=3.8,
        imag_r0=1.66,
        imag_a=0.469,
        surface_w0=6.8,
        surface_imag_r0=0.633,
        surface_imag_a=0.425,
        coulomb_r0=0.65,
        spin_orbit_real_r0=0.96,
        spin_orbit_real_a=0.444,
        rmax=20,
        radial_step=0.1,
        lmax=40,
        auto_integration_grid=False,
        output_angle_min_deg=1,
        output_angle_max_deg=179,
        output_angle_step_deg=1,
    )
    result = optical_model.calculate_elastic_scattering(inp)
    folder = native / "calls" / result["solver_meta"]["native_calls"][0]["call_id"]
    hashes = {
        "crsect.dat": "e6209f6ee15119db4f0373f110fc300c0fc30fa8f3b903d30ec80b0f5fd5cbd5",
        "smatrix.dat": "fa75df828764a3416eee349f7011f851eecc617988dbc407de1be085782c1433",
    }
    for name, expected in hashes.items():
        assert hashlib.sha256(b" ".join((folder / name).read_bytes().split())).hexdigest() == expected


@pytest.mark.parametrize(
    ("real", "imaginary"),
    tuple(
        itertools.product(
            ("volume", "surface", "superposition"),
            repeat=2,
        )
    ),
)
def test_native_woods_saxon_shapes(native, real, imaginary):
    inp = optical_model.OpticalModelInput(
        real_form=real,
        imaginary_form=imaginary,
        surface_v0=5,
        output_angle_min_deg=10,
        output_angle_max_deg=30,
    )
    result = optical_model.calculate_elastic_scattering(inp)
    assert result["backend_id"] == MODE
    assert np.all(np.isfinite(result["series"]["total_mb_sr"]))


def test_missing_native_backend_does_not_switch_solver(native, tmp_path, monkeypatch):
    cfg = tmp_path / "missing-executable.json"
    cfg.write_text(json.dumps({"executable": str(tmp_path / "missing.exe")}))
    monkeypatch.setenv("NRV_ORIGINAL_CONFIG", str(cfg))
    monkeypatch.setattr(optical_model, "solve_s_matrices", _fail_python_solver)
    monkeypatch.setattr(optical_model, "fast_cross_section", _fail_python_solver)
    with pytest.raises(runner.OriginalBackendError, match="OpticMod"):
        optical_model.calculate_elastic_scattering(optical_model.OpticalModelInput())


def test_hub_comparison_keeps_both_explicit_python_modes_and_dataset(monkeypatch):
    from app.services import hub_plans

    modes = []

    def record(step, ctx, progress, span):
        values = step["input"]
        modes.append((values["solver_mode"], values["dataset_frame_id"]))
        return {"input": values, "adaptive_trace": []}

    monkeypatch.setattr(hub_plans, "_run_adaptive_step", record)
    result = hub_plans._run_solver_comparison(
        {
            "action": "calculate",
            "input": {
                "projectile": "n",
                "target": "Fe-56",
                "energy_mev": 12,
                "dataset_frame_id": "confirmed-data",
            },
        },
        None,
        0,
        100,
    )
    assert modes == [("fast", "confirmed-data"), ("numerov", "confirmed-data")]
    assert result["solver_comparison"]["compared"]


def test_native_sensitivity_reports_calculations_at_experimental_angles(native, monkeypatch):
    from app.services.fit_strategy import analyse_parameter_sensitivity

    monkeypatch.setattr(optical_model, "solve_s_matrices", _fail_python_solver)
    data = {
        "observable": "absolute_mb_sr",
        "points": [
            {"angle_deg": angle, "value": 1, "uncertainty": 0.1} for angle in (10.2, 15.7, 25.3, 31.1)
        ],
    }
    result = analyse_parameter_sensitivity(
        projectile="n",
        target="Fe-56",
        energy_mev=5,
        energy_frame="lab",
        dataset=data,
        payload={"v0": 50, "real_form": "volume", "solver_mode": "fast", "cross_section_scale": 1.0},
        solver_mode=MODE,
        max_parameters=1,
    )
    assert result["solver_mode"] == MODE
    assert result["baseline_native_calls"]
    assert result["parameters"][0]["parameter"] == "v0"
    assert result["parameters"][0]["native_calls"]
    assert result["parameters"][0]["score"] > 0


def test_partial_waves_read_the_matching_spin_zero_native_files(native):
    from app.main import app
    from nrv_opticmod.extensions import read_partial

    inp = optical_model.OpticalModelInput(projectile="He-4", target="C-12", projectile_spin=0)
    output = optical_model.calculate_elastic_scattering(inp)
    call = output["solver_meta"]["native_calls"][0]["call_id"]
    client = TestClient(app)
    url = f"/api/original/calls/{call}/partial"
    listing = client.get(url)
    assert listing.is_success, listing.text
    levels = listing.json()["available_l"]
    assert levels[0] == 0 and levels[-1] > 1
    for l in (0, levels[-1]):
        response = client.get(url, params={"l": l})
        assert response.is_success, response.text
        assert response.json() == read_partial(native / "calls" / call / f"partial{l}.dat")
    assert client.get(url, params={"l": 999}).status_code == 404
    broken = native / "calls" / call / "partial1.dat"
    broken.write_text("2\n0 0 0\n", encoding="ascii")
    assert 1 not in client.get(url).json()["available_l"]
    assert client.get(url, params={"l": 1}).status_code == 422
    spinful = optical_model.calculate_elastic_scattering(inp.model_copy(update={"projectile_spin": 0.5}))
    spin_call = spinful["solver_meta"]["native_calls"][0]["call_id"]
    assert client.get(f"/api/original/calls/{spin_call}/partial").status_code == 422


def test_spin_zero_legacy_after_wave_request_uses_fitted_potential(native):
    inp = optical_model.OpticalModelInput(
        projectile="He-4",
        target="C-12",
        projectile_spin=0,
        v0=50,
        auto_integration_grid=False,
        output_angle_min_deg=10,
        output_angle_max_deg=60,
        output_angle_step_deg=2,
    )
    baseline = optical_model.calculate_elastic_scattering(inp)
    points = [
        {"angle_deg": angle, "value": value, "uncertainty": value * 0.03}
        for angle, value in zip(
            baseline["series"]["angles_deg"], baseline["series"]["total_mb_sr"], strict=True
        )
    ]
    fitted = optical_model.calculate_elastic_scattering(
        inp.model_copy(
            update={
                "v0": 45,
                "fit": True,
                "experimental_points": points,
                "fit_parameters": ["v0"],
                "fit_enforce_physical_bounds": False,
            }
        )
    )
    assert fitted["fit"]["success"]
    before, after = (fitted[key]["partial_wave_request"] for key in ("solver_meta", "solver_meta_after"))
    assert before["potential"]["real_volume"]["depth_mev"] == -45
    assert after["potential"]["real_volume"]["depth_mev"] == pytest.approx(-fitted["fit"]["parameters"]["v0"])
    assert before["numerical_settings"] == after["numerical_settings"]
    from app.main import app

    client = TestClient(app)
    response = client.post("/api/original/partial", json={**after, "wavefunctions": {"partial_l": [0]}})
    assert response.is_success, response.text
    call_id = response.json()["call_id"]
    parsed = client.get(f"/api/original/calls/{call_id}/partial", params={"l": 0})
    assert parsed.is_success and parsed.json()["radius_fm"]
    assert (
        client.post("/api/original/partial", json={**after, "wavefunctions": {"partial_l": [1]}}).status_code
        == 422
    )


@pytest.mark.parametrize("library_id", [4418, 5405, 5410, 5411, 5501])
def test_ripl_extended_forms_feed_native_solver(library_id, native):
    from app.services.hub_plans import _with_grid
    from app.services.ripl4 import RIPL4Library

    values = RIPL4Library().evaluate(library_id, projectile="p", target="Ca-40", energy_mev=135)["payload"]
    assert 0 < values["v0"] < 150
    assert -4 < values["spin_orbit_w0"] < 0
    inp = optical_model.OpticalModelInput.model_validate(
        _with_grid(dict(projectile="p", target="Ca-40", energy_mev=135, solver_mode="nrv_original", **values))
    )
    calculated = optical_model.calculate_elastic_scattering(inp)
    assert calculated["series"]["calculated_before"] and calculated["validation_before"]["ok"]
