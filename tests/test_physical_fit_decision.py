import numpy as np
import pytest

from app.services import physical_fit_decision as decision
from app.services.optical_model import OpticalModelInput
from app.services.integration_defaults import opticmod_grid_check


ANGLES = list(range(15, 156, 10))
OBSERVED = [12.0] * len(ANGLES)


def calculation(prediction, fields=None, reported=None):
    fields = (
        fields
        or OpticalModelInput(
            projectile="p", target="Ca-40", rmax=12, radial_step=0.08, dataset_frame_id="experiment"
        ).model_dump()
    )
    reported = [1.0] * len(ANGLES) if reported is None else reported
    return {
        "input": fields,
        "solver_meta": {"binary_sha256": "fixed"},
        "data_card": {"comparison_points": [{"point_id": i} for i in range(len(ANGLES))]},
        "series": {
            "angles_deg": ANGLES,
            "calculated_before": list(prediction),
            "experimental_angles_deg": ANGLES,
            "experimental": OBSERVED,
            "experimental_uncertainty": reported,
            "calculated_before_at_experiment": list(prediction),
        },
        "validation_before": {"ok": True},
        "numerical_protocol": {**opticmod_grid_check(0.0), "refined_step_fm": 0.04},
    }


def row(key, prediction, scope="declared_range"):
    calc = calculation(prediction)
    return {
        "candidate_id": key,
        "calculation": calc,
        "validation": {"ok": True},
        "quality": decision.quality(calc),
        "applicability": {"applicability_match": scope},
    }


@pytest.mark.parametrize(
    "change,expected,warning",
    [
        (0.05, True, False),
        (np.nextafter(0.05, 1.0).item(), True, True),
        (None, False, False),
        (float("nan"), False, False),
        (-0.01, False, False),
    ],
)
def test_opticmod_grid_admission(change, expected, warning):
    candidate = row("A", OBSERVED)
    calc = candidate["calculation"]
    assert calc["input"]["solver_mode"] == "nrv_original"
    protocol = calc["numerical_protocol"] = opticmod_grid_check(change)
    assert protocol["grid_warning"] is warning
    assert protocol["converged"] is (expected and not warning)
    assert decision.baseline_usable(candidate) is expected
    protocol["convergence_error"] = "refinement failed"
    assert not decision.baseline_usable(candidate)


def test_opticmod_rejects_unmeasured_or_inconsistent_protocol():
    candidate = row("A", OBSERVED)
    calc = candidate["calculation"]
    calc["numerical_protocol"] = {"converged": True, "refined_step_fm": 0.04}
    assert not decision.baseline_usable(candidate)
    calc["numerical_protocol"] = dict(opticmod_grid_check(0.06), converged=True, grid_warning=False)
    assert not decision.baseline_usable(candidate)


def trial():
    return {
        "attempt_id": 1,
        "candidate_id": "B",
        "fit_success": True,
        "comparison": {"accepted": True},
        "physical_assessment": {"ok": True},
        "validation_after": {"ok": True},
        "after_quality": {"robust_score": 15},
        "free_parameters": ["v0"],
        "fitted_parameters": {"v0": 40},
        "calculation": {"fit_engine": "nrv_ai", "fit": {"success": True}},
    }


@pytest.mark.parametrize(
    ("behavior", "status"),
    [
        ("local_only", "baseline_retained"),
        ("flip_grid", "review"),
        ("failure", "review"),
        ("win", "fit_accepted"),
    ],
)
def test_final_comparison_uses_global_baseline(behavior, status):
    won = trial()
    baseline = row("A", [15.0] * len(ANGLES))

    def solve(inp):
        fit = inp.v0 == 40
        refined = inp.radial_step < 0.06
        if fit and refined and behavior == "failure":
            raise RuntimeError("native refinement error")
        value = 15.0
        if fit:
            value = 16.0 if behavior == "local_only" or behavior == "flip_grid" and refined else 12.0
        computed = calculation([value] * len(ANGLES), inp.model_dump())
        computed["series"]["polarization"] = [-0.2 if fit else 0.1] * len(ANGLES)
        computed["solver_meta"]["stage"] = "fit" if fit else "baseline"
        return computed

    fit, protocol = decision.final_decision(
        baseline, [won], {"points": [{}] * len(ANGLES)}, solve, lambda: None, auto_fit=True, drift_limit=None
    )
    assert bool(fit) == (status == "fit_accepted")
    assert protocol["baseline_id"] == "A"
    assert protocol["status"] == status
    assert protocol["finalists"][0]["local_improvement"] is True
    assert protocol["baseline_quality"]["points"] == len(ANGLES)
    if fit:
        adopted = fit["calculation"]
        assert adopted["series"]["polarization"] == [0.1] * len(ANGLES)
        assert adopted["series"]["polarization_after"] == [-0.2] * len(ANGLES)
        assert adopted["solver_meta_after"]["stage"] == "fit"


def test_baseline_closeness_is_direct_and_values_every_region():
    a = row("A", [11.75] * len(ANGLES))
    b = row("B", [12] * len(ANGLES), "nearby_reference")
    c = row("C", [12.30] * len(ANGLES))
    winner, audit = decision.choose_baseline([a, b, c])
    assert winner is a
    assert audit["curve_family"] == ["A", "B"]
    assert decision.curve_distance(b["calculation"], c["calculation"])["classification"] == "close"
    forward = row("forward", [12.0] * 7 + [14.0] * 8)
    back = row("back", [14.0] * 8 + [12.0] * 7)
    different = decision.curve_distance(forward["calculation"], back["calculation"])
    assert different["chi2_per_point_delta"] == pytest.approx(0)
    assert different["classification"] == "distinct"
    assert different["measured_points"][0]["chi2_left"] < different["measured_points"][0]["chi2_right"]
    assert different["measured_points"][-1]["chi2_left"] > different["measured_points"][-1]["chi2_right"]


def test_scope_preference_and_reported_weights():
    a = row("A", [12] * len(ANGLES), "nearby_reference")
    b = row("B", [12.1] * len(ANGLES))
    for order in ([a, b], [b, a]):
        assert decision.choose_baseline(order)[0] is b
    unreported = calculation([12] * len(ANGLES), reported=[0] * len(ANGLES))
    assert decision.curve_distance(unreported, unreported)["classification"] == "limited_close"
    assert len(decision.samples(unreported)[0]) == len(ANGLES)
    result = decision.quality(unreported, n_parameters=len(ANGLES))
    assert result["reduced_chi2"] is None and result["aicc"] is None


def test_one_imputed_point_cannot_decide_and_cancellation_propagates():
    reported = [0] + [1] * (len(ANGLES) - 1)
    a = calculation([30] + OBSERVED[1:], reported=reported)
    b = calculation(OBSERVED, reported=reported)
    assert decision.one_fallback_point(a, b) == [ANGLES[0]]
    baseline = row("A", [15] * len(ANGLES))

    def cancel():
        raise InterruptedError("cancel")

    with pytest.raises(InterruptedError):
        decision.final_decision(
            baseline,
            [trial()],
            {"points": [{}] * len(ANGLES)},
            lambda inp: pytest.fail("solver was called"),
            cancel,
            auto_fit=True,
            drift_limit=None,
        )


def test_structure_requires_reported_neighboring_points():
    angles = np.array([20.0, 30.0, 40.0])
    observed = np.array([5.0, 1.0, 6.0])
    assert decision.structure(angles, observed, observed, np.array([0.2, 0.2, 0.2]))["angles"] == [20, 30, 40]
    assert decision.structure(angles, observed, observed, np.array([0.2, 0.2, 0])) is None


@pytest.mark.parametrize("compensating", [False, True])
def test_reversion_probes_distinguish_shift_and_contrast(compensating):
    fields = OpticalModelInput(
        projectile="p",
        target="Ca-40",
        dataset_frame_id="structure",
        real_form="volume",
        imaginary_form="volume",
        r0=1.1,
        imag_r0=1.45,
        w0=10,
        v0=48,
    ).model_dump()
    angles = [10, 20, 30, 40, 50]
    measured = [9.0, 7.0, 2.0, 7.0, 9.0]

    def solve(model):
        shift = 30 + 100 * (model["r0"] - 1.1)
        if compensating:
            shift += 2 * (model["w0"] - 10)
        contrast = 7 if compensating else 7 + 0.4 * (model["w0"] - 10)
        curve = (9 - contrast * np.exp(-(((np.asarray(angles) - shift) / 8) ** 2))).tolist()
        result = calculation(curve, model)
        result["series"].update(
            experimental_angles_deg=angles,
            angles_deg=angles,
            experimental=measured,
            experimental_uncertainty=[0.3] * 5,
            calculated_before=curve,
        )
        result["data_card"]["comparison_points"] = [{"point_id": angle} for angle in angles]
        return result

    start = {"r0": 1.2, "w0": 15}
    fitted = solve(fields)
    baseline = solve({**fields, **start})
    report = decision.explain(baseline, fitted, {"candidate_starting_parameters": start}, fields, solve)
    probes = {(probe["parameter"], probe["kind"]): probe for probe in report["probes"]}
    assert probes["r0", "revert"]["status"] == "calculated"
    assert probes["r0", "revert"]["metrics"]["minimum_offset_deg"] == 10
    assert probes["w0", "revert"]["status"] == "calculated"
    if compensating:
        assert report["status"] == "not_separable"
        assert ["r0", "w0"] in report["correlated_groups"]
    else:
        assert report["status"] == "confirmed_probe"
        assert any(
            row["parameter"] == "r0" and row["feature"] == "minimum_offset_deg" for row in report["confirmed"]
        )
        assert probes["w0", "revert"]["metrics"]["minimum_offset_deg"] == 0
        assert (
            probes["w0", "revert"]["metrics"]["log_contrast"]
            != report["features"][0]["fitted"]["log_contrast"]
        )
        assert report["separability"] == "not_tested_by_constrained_refit"


def test_incompatible_comparison_context_is_rejected():
    a = calculation(OBSERVED)
    b = calculation(OBSERVED, {**a["input"], "energy_mev": 136})
    assert not decision.paired(a, b)
    b = calculation(OBSERVED)
    b["data_card"]["comparison_points"][0]["point_id"] = "other"
    assert not decision.paired(a, b)


def test_native_duplicate_screening_reuses_effective_input_per_context(tmp_path, monkeypatch):
    from app.services.adaptive_optical_workflow import _baseline
    from app.services.nrv1_elastic import screening_cache
    from nrv_opticmod.runner import native_call_observer, status

    if not status().get("ready"):
        pytest.skip("Original OpticMod is unavailable")
    monkeypatch.setenv("NRV_ORIGINAL_WORK_ROOT", str(tmp_path))
    calls = []
    observer = native_call_observer.set(calls.append)
    token = screening_cache.set({})
    try:
        grid = {
            "auto_integration_grid": False,
            "rmax": 12,
            "radial_step": 0.08,
            "lmax": 60,
            "output_angle_min_deg": 10,
            "output_angle_max_deg": 45,
        }
        first = _baseline("p", "Ca-40", 40, "lab", None, {**grid, "v0": 40}, "nrv_original")
        initial_count = len(calls)
        second = _baseline("p", "Ca-40", 40, "lab", None, {**grid, "v0": 40.00000000000001}, "nrv_original")
        assert initial_count > 0 and len(calls) == initial_count
        assert first["solver_meta"]["native_calls"] == second["solver_meta"]["native_calls"]
        _baseline("p", "Ca-40", 41, "lab", None, {**grid, "v0": 40}, "nrv_original")
        assert len(calls) > initial_count
    finally:
        screening_cache.reset(token)
        native_call_observer.reset(observer)


@pytest.mark.parametrize(("scores", "expected"), [([13, 12, 12], 3), ([12, 13, 14], 1), ([12, 12, 12], 3)])
def test_finalists_follow_chi2_and_parameter_count(scores, expected):
    baseline = row("A", [16.0] * len(ANGLES))
    attempts = [
        dict(
            trial(),
            attempt_id=i,
            fitted_parameters={"v0": 40 + i},
            free_parameters=["v0", "r0"] if i != 3 else ["v0"],
            after_quality={"chi2_per_point": 3 - i, "robust_score": i},
        )
        for i in (1, 2, 3)
    ]
    rejected = dict(
        attempts[0], attempt_id=4, comparison={"accepted": False}, after_quality={"chi2_per_point": 0}
    )

    def solve(inp):
        value = scores[int(inp.v0) - 41] if 41 <= inp.v0 <= 43 else 16
        return calculation([value] * len(ANGLES), inp.model_dump())

    selected, protocol = decision.final_decision(
        baseline,
        [*attempts, rejected],
        {"points": [{}] * len(ANGLES)},
        solve,
        lambda: None,
        auto_fit=True,
        drift_limit=None,
    )
    assert selected and protocol["attempt_id"] == expected
    assert [row["attempt_id"] for row in protocol["finalists"]] == [3, 2, 1]


def test_final_verification_budget_keeps_already_verified_attempt(monkeypatch):
    monkeypatch.setitem(decision.PROFILE, "extra_solver_calls", 4)
    baseline = row("A", [16.0] * len(ANGLES))
    first = dict(trial(), after_quality={"chi2_per_point": 1})
    second = dict(trial(), attempt_id=2, fitted_parameters={"v0": 42}, after_quality={"chi2_per_point": 2})

    def solve(inp):
        return calculation([12.0 if inp.v0 == 40 else 16.0] * len(ANGLES), inp.model_dump())

    selected, protocol = decision.final_decision(
        baseline,
        [second, first],
        {"points": [{}] * len(ANGLES)},
        solve,
        lambda: None,
        auto_fit=True,
        drift_limit=None,
    )
    assert selected and protocol["attempt_id"] == 1 and protocol["budget_exhausted"]


def test_different_measurements_cannot_take_a_finalist_slot(monkeypatch):
    monkeypatch.setitem(decision.PROFILE, "max_finalists", 1)
    baseline = row("A", [16.0] * len(ANGLES))
    correct = dict(trial(), after_quality={"chi2_per_point": 2})
    wrong = dict(
        trial(),
        attempt_id=2,
        after_quality={"chi2_per_point": 0},
        calculation=calculation(
            [12.0] * len(ANGLES), {**baseline["calculation"]["input"], "dataset_frame_id": "different-frame"}
        ),
    )

    def solve(inp):
        return calculation([12.0 if inp.v0 == 40 else 16.0] * len(ANGLES), inp.model_dump())

    selected, protocol = decision.final_decision(
        baseline,
        [wrong, correct],
        {"points": [{}] * len(ANGLES)},
        solve,
        lambda: None,
        auto_fit=True,
        drift_limit=None,
    )
    assert selected and [finalist["attempt_id"] for finalist in protocol["finalists"]] == [1]
