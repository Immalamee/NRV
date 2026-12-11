import copy
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import adaptive_optical_workflow as workflow, calculator_adapter as adapter
from app.services import profile_optical_workflow as external, workflow_store


REVISION = "a" * 64
OTHER_REVISION = "b" * 64
IDENTITY = {"projectile": "p", "target": "V-51", "energy_mev": 8.0, "dataset_id": "test-experiment"}
SELECTED = {"calculator_id": "example_numeric"}
ANGLES = list(range(10, 151, 10))


def sample_experiment(observable="differential_cross_section"):
    return {
        "id": "test-experiment",
        "projectile": "p",
        "target": "V-51",
        "energy_mev": 8.0,
        "energy_frame": "lab",
        "reaction_type": "elastic",
        "observable": observable,
        "y_unit": "mb/sr",
        "angle_frame": "cm",
        "value_frame": "cm",
        "points": [
            {"angle_deg": angle, "value": 2 + 4.3 * (1 + angle / 180), "uncertainty": 0.1} for angle in ANGLES
        ],
    }


def descriptions(tmp_path):
    with ZipFile(Path(__file__).parents[1] / "frontend/calculator-profile-template.zip") as archive:
        paths = {kind: tmp_path / (kind + ".json") for kind in ("input", "output")}
        for kind, path in paths.items():
            path.write_bytes(archive.read(f"parameters/{kind}.json"))
    return [adapter._descriptor(paths[kind], kind) for kind in paths]


@pytest.fixture
def model(tmp_path, monkeypatch):
    inp, out = descriptions(tmp_path)
    adapter._check_pair(inp, out)
    profile = adapter.Profile(inp, out, tmp_path / "fake", 2, revision=REVISION)
    newer = adapter.Profile(inp, out, tmp_path / "fake", 2, revision=OTHER_REVISION)
    versions = {REVISION: profile, OTHER_REVISION: newer, None: profile}

    def get(identifier, revision=None):
        if identifier != SELECTED["calculator_id"] or revision not in versions:
            raise adapter.CalculatorError("Unknown pinned solver revision")
        return versions[revision]

    monkeypatch.setattr(external, "CalculatorRegistry", lambda: SimpleNamespace(get=get))
    (tmp_path / "workflows").mkdir()
    monkeypatch.setattr(workflow_store, "WORKFLOW_ROOT", tmp_path / "workflows")
    monkeypatch.setattr(workflow, "_rank_datasets", lambda *args: (sample_experiment(), []))

    def native(*args, **kwargs):
        pytest.fail("A native solver was called by the external workflow")

    monkeypatch.setattr(workflow, "calculate_elastic_scattering", native)
    captured = []

    def calculate(request, selection, cancel, current, *, prepared=None):
        assert current.revision == selection.profile_revision
        assert request.energy_mev == 8
        captured.append((current.revision, copy.deepcopy(selection.options)))
        coupling = selection.options["strength"]
        if coupling == 2:
            raise ValueError("first start intentionally failed")
        values = [2 + coupling * (1 + angle / 180) for angle in ANGLES]
        return {
            "input": IDENTITY
            | {"energy_frame": "lab", "external_calculator": selection.model_dump(exclude_none=True)},
            "external_result": {
                "label": inp["label"],
                "calculator_id": inp["id"],
                "run_id": f"probe-{len(captured)}",
                "angle": out["angle"],
                "value": out["value"],
                "input": {"options": selection.options},
                "points": [{"angle": x, "value": y} for x, y in zip(ANGLES, values)],
                "artifacts": {"input": "native-input"},
            },
            "series": {
                "angles": ANGLES,
                "calculated": values,
                "angle_label": "Theta CM",
                "value_label": "mb/sr",
            },
        }

    monkeypatch.setattr(external, "_calculate_external_elastic", calculate)
    return inp, out, versions, captured


def test_fit_reuses_the_pinned_profile_and_shared_workflow(model):
    inp, _, versions, captured = model
    initial = workflow.run_adaptive_optical_workflow(
        **IDENTITY, external_calculator=SELECTED, stop_after_stage="baseline"
    )
    assert initial["status"] == "paused"
    assert initial["screening"][0]["error"] == "first start intentionally failed"
    assert initial["screening"][1]["quality"]["available"]
    versions[None] = versions[OTHER_REVISION]
    new_job = workflow.run_adaptive_optical_workflow(
        **IDENTITY,
        workflow_id=initial["workflow_id"],
        resume=True,
        external_calculator=SELECTED,
        solver_mode="external",
    )
    assert new_job["status"] == "completed"
    assert all(revision == REVISION for revision, options in captured)
    assert {row["stage"] for row in new_job["external_probes"]} >= {"baseline", "sensitivity", "fit", "final"}
    assert new_job["accepted_fit"]["calculation"]["quality_after"]["chi2"] < 1e-6
    assert new_job["final_parameters"]["external_calculator"]["options"]["strength"] == pytest.approx(
        4.3, abs=1e-5
    )
    versions.pop(REVISION)
    with pytest.raises(ValueError, match="pinned solver"):
        workflow.run_adaptive_optical_workflow(**IDENTITY, workflow_id=initial["workflow_id"], resume=True)


def test_incompatible_data_still_returns_a_curve_without_fit(model, monkeypatch):
    monkeypatch.setattr(
        workflow,
        "_rank_datasets",
        lambda *args: (sample_experiment("differential_cross_section_ratio_to_mott"), []),
    )
    result = workflow.run_adaptive_optical_workflow(
        **IDENTITY, external_calculator=SELECTED, save_state=False
    )
    calc = result["final_calculation"]
    assert not calc["external_analysis"]["available_comparison"]
    assert "Incompatible observable" in calc["external_analysis"]["reason"]
    assert not result["accepted_fit"]
    assert "experimental" not in calc["series"]
    assert calc["experimental_reference"]["id"] == IDENTITY["dataset_id"]
    assert result["external_probes"][-1]["stage"] == "final"


def test_unavailable_exfor_keeps_theory_with_no_local_fallback(model, monkeypatch):
    query = {key: value for key, value in IDENTITY.items() if key != "dataset_id"}
    calls = []

    def unavailable(backend, cancelled):
        calls.append(backend.lab_energy)
        return None, [], {"status": "unavailable", "reason": "EXFOR unavailable"}

    monkeypatch.setattr(external, "search_profile_experiment", unavailable)
    result = workflow.run_adaptive_optical_workflow(**query, external_calculator=SELECTED, save_state=False)
    calc = result["final_calculation"]
    assert calls == [8]
    assert result["artifacts"]["experiment"]["dataset"] is None
    assert result["artifacts"]["experiment"]["exfor"]["status"] == "unavailable"
    assert calc["series"]["calculated"] and not calc["series"].get("experimental")
    assert not calc["external_analysis"]["available_comparison"]
    assert calc["external_analysis"]["reason"] == "EXFOR unavailable"


def test_legacy_profile_with_manual_numbers_and_matching_experiment_can_fit(model, monkeypatch):
    inp, _, _, _ = model
    inp.pop("agent")
    monkeypatch.setattr(external, "read_external_experiment", lambda identifier: sample_experiment())
    inputs = {
        **IDENTITY,
        "energy_frame": "lab",
        "external_calculator": SELECTED | {"options": {"strength": 4.0}},
    }
    assert external.profile_task_readiness(inputs)["fit"]
    inp["agent"] = {"mode": "fixed"}
    assert not external.profile_task_readiness(inputs)["fit"]


def test_cancel_is_saved_and_resume_can_recalculate(model):
    _, _, _, captured = model
    reported = []

    def progress(event):
        reported.append(event)

    with pytest.raises(InterruptedError, match="cancelled"):
        workflow.run_adaptive_optical_workflow(
            **IDENTITY,
            external_calculator=SELECTED,
            progress_callback=progress,
            cancel_callback=lambda: len(captured) >= 1,
        )
    ident = reported[0]["workflow_id"]
    state = workflow_store.load_workflow(ident)
    assert state["status"] == "cancelled"
    assert state["current_stage"] == "global_omp"
    assert state["external_probes"][0]["status"] == "failed"
    result = workflow.run_adaptive_optical_workflow(**IDENTITY, workflow_id=ident, resume=True)
    assert result["status"] == "completed"


def test_http_keeps_external_choice_and_schedules_work(model, monkeypatch):
    from app.api import optical_workflows as routes

    def submit(kind, payload):
        return {"kind": kind, "payload": payload}

    monkeypatch.setattr(routes, "submit_job", submit)
    client = TestClient(app)
    status = client.post(
        "/api/optical/workflow",
        json=IDENTITY | {"external_calculator": SELECTED | {"options": {"strength": 2}}},
    )
    assert status.status_code == 200
    assert status.json()["payload"]["external_calculator"]["options"] == {"strength": 2}
    assert status.json()["kind"] == "optical_workflow"


def test_bad_capabilities_fail_registration(tmp_path):
    inp, out = descriptions(tmp_path)
    missing = copy.deepcopy(inp)
    missing["agent"]["starts"][0]["options"].clear()
    with pytest.raises(ValueError, match="missing required"):
        adapter._check_pair(missing, out)
    invalid = copy.deepcopy(inp)
    invalid["agent"]["vary"]["strength"]["step"] = 100
    with pytest.raises(ValueError, match="bounds or probe step"):
        adapter._check_pair(invalid, out)


def test_comparison_respects_angle_frame_and_units(model):
    _, _, versions, _ = model
    profile = versions[REVISION]
    system = external.parse_system("p", "V-51")
    dataset = sample_experiment()
    dataset["y_unit"] = "b/sr"
    comparison = external.Comparison.from_dataset(dataset, profile, system, 8)
    np.testing.assert_allclose(comparison.values, [x["value"] * 1000 for x in dataset["points"]])
    dataset["angle_frame"] = "unknown"
    with pytest.raises(ValueError, match="reference frame"):
        external.Comparison.from_dataset(dataset, profile, system, 8)


def test_two_series_with_same_conditions_keep_different_ids_and_bindings(tmp_path, monkeypatch):
    from app.services import kb_store

    monkeypatch.setitem(kb_store.PATHS, "datasets", tmp_path / "series.jsonl")
    first = sample_experiment()
    first.pop("id")
    second = copy.deepcopy(first)
    second["points"][0]["value"] += 1
    with_points = kb_store.append_dataset_frame(first)["record"]
    changed = kb_store.append_dataset_frame(second)["record"]
    replay = kb_store.append_dataset_frame(second)
    assert with_points["id"] != changed["id"]
    assert replay["duplicate"] and replay["record"]["id"] == changed["id"]
    assert external.bind_experiment(with_points)["revision"] != external.bind_experiment(changed)["revision"]


def test_readiness_uses_the_same_prepared_starts_as_the_job(model, monkeypatch):
    monkeypatch.setattr(external, "read_external_experiment", lambda ident: sample_experiment())
    payload = IDENTITY | {"external_calculator": SELECTED, "candidate_limit": 8}
    client = TestClient(app)
    readiness = client.post("/api/optical/calculators/readiness", json=payload).json()
    assert readiness["compare"] and readiness["fit"] and readiness["candidate_count"] == 2
    result = workflow.run_adaptive_optical_workflow(**payload, auto_fit=False, save_state=False)
    assert len(result["artifacts"]["global_omp"]["candidates"]) == readiness["candidate_count"]
    versions = model[2]
    profile = versions[REVISION]
    profile.input["agent"]["targets"] = [{"z": 23, "a": 51}]
    response = client.post(
        "/api/jobs", json={"kind": "optical_workflow", "payload": payload | {"target": "O-16"}}
    )
    assert response.status_code == 400
    assert "outside" in response.json()["detail"]


def test_identical_candidates_leave_room_for_bounded_seeds(model):
    profile = model[2][REVISION]
    profile.input["agent"]["starts"][0]["options"]["strength"] = 3.00001
    backend = external.ProfileCurves(
        SELECTED | {"profile_revision": REVISION}, IDENTITY | {"energy_frame": "lab"}, None, []
    )
    starts, excluded = external.prepare_candidates(backend, IDENTITY | {"source_mode": "auto"})
    assert len(starts) >= 2
    assert any(row["source"] == "bounded search" for row in starts)
    assert any("Identical native input" in item["reason"] for item in excluded)


def test_lab_curve_converts_angle_cross_section_and_experimental_errors(model):
    from dataclasses import replace
    from math import asin, cos, degrees, radians, sin

    profile = model[2][REVISION]
    output = copy.deepcopy(profile.output)
    output["angle"]["frame"] = "LAB"
    output["value"]["frame"] = "LAB"
    profile = replace(profile, output=output)
    system = external.parse_system("p", "He-4")
    lab = radians(30)
    cm = lab + asin(sin(lab) / 4)
    jacobian = abs(1 + cos(cm) / 4) / (1 + cos(cm) / 2 + 1 / 16) ** 1.5
    data = sample_experiment() | {
        "target": "He-4",
        "y_unit": "b/sr",
        "angle_frame": "lab",
        "value_frame": "lab",
        "points": [
            {"angle_deg": 30, "value": 0.020, "uncertainty": 0.001},
            {"angle_deg": 60, "value": 0.030, "uncertainty": 0.0015},
        ],
    }
    converted = external.Comparison.from_dataset(data, profile, system, 8)
    assert converted.angles[0] == pytest.approx(degrees(cm))
    assert converted.values[0] == pytest.approx(20 * jacobian)
    assert converted.errors[0] == pytest.approx(jacobian)
    result = {
        "external_result": {
            "angle": output["angle"],
            "points": [{"angle": 30, "value": 20}, {"angle": 60, "value": 30}],
        }
    }
    np.testing.assert_allclose(converted.predict(result), converted.values)


def test_portable_standard_profile_resume(model):
    paused = workflow.run_adaptive_optical_workflow(
        **IDENTITY, external_calculator=SELECTED, fit_engine="nrv_legacy", stop_after_stage="baseline"
    )
    done = workflow.run_adaptive_optical_workflow(**IDENTITY, workflow_id=paused["workflow_id"], resume=True)
    assert done["inputs"]["fit_engine"] == "nrv_legacy"
    assert done["accepted_fit"]["fit_engine"] == "nrv_legacy"
    assert done["accepted_fit"]["stop"]["message"].startswith("Standard fit")
    assert done["final_parameters"]["external_calculator"]["options"]["strength"] == pytest.approx(
        4.3, abs=1e-5
    )


@pytest.mark.parametrize("engine", ["nrv_ai", "nrv_legacy"])
def test_profile_manual_engine(model, engine):
    from app.services.optical_model import OpticalModelInput

    request = OpticalModelInput(
        projectile="p",
        target="V-51",
        energy_mev=8,
        external_calculator={**SELECTED, "profile_revision": REVISION, "options": {"strength": 3.5}},
        fit=True,
        fit_engine=engine,
    )
    result = external.calculate_profile_series(request, sample_experiment(), None)
    assert result["fit_engine"] == result["input"]["fit_engine"] == engine
    assert result["fit"]["trial"]["fit_engine"] == engine
    assert result["fit"]["parameters"]["strength"] == pytest.approx(4.3, abs=1e-4)


def test_explicit_profile_contract_resume(model):
    paused = workflow.run_adaptive_optical_workflow(
        **IDENTITY,
        external_calculator=SELECTED,
        fit_strategy="standard",
        fit_budget_calls=100,
        stop_after_stage="baseline",
    )
    assert paused["inputs"]["fit_kernel"] == "portable_standard"
    with pytest.raises(ValueError, match="Incompatible"):
        workflow.run_adaptive_optical_workflow(
            **IDENTITY, workflow_id=paused["workflow_id"], resume=True, fit_budget_calls=2
        )
    result = workflow.run_adaptive_optical_workflow(
        **IDENTITY, workflow_id=paused["workflow_id"], resume=True
    )
    assert result["accepted_fit"]["fit_engine"] == "nrv_legacy"
    from app.services.fit_core.history import read

    assert paused["fit_session_id"] == result["fit_session_id"]
    events = read(result["fit_session_id"])
    assert [r["event_type"] for r in events] == [
        "session_started",
        "paused",
        "resumed",
        "action_selected",
        "action_evaluated",
        "verification_finished",
        "session_finished",
    ]
    assert events[3]["action_id"] == events[4]["action_id"]
    assert len(events[5]["payload"]["points"]) == len(ANGLES)
    assert events[5]["payload"]["accepted"] is True
    assert result["fit_usage"]["residual_evaluations"] > 0
    assert result["fit_configuration"]["fit_budget_calls"] == 100


def test_q06_http_contract(model, monkeypatch):
    from app.api import optical_workflows as routes

    monkeypatch.setattr(routes, "submit_job", lambda kind, payload: payload)
    client = TestClient(app)
    request = IDENTITY | {"fit_strategy": "standard", "external_calculator": SELECTED, "fit_budget_calls": 50}
    response = client.post("/api/optical/workflow", json=request)
    assert response.status_code == 200
    assert response.json()["fit_kernel"] == "portable_standard"
    assert client.post("/api/optical/workflow", json=request | {"fit_engine": "nrv_ai"}).status_code == 422


def test_q05_no_numeric_before_launch(model, monkeypatch):
    monkeypatch.setattr(external.ProfileCurves, "fit_rules", lambda self, options: {})
    with pytest.raises(ValueError, match="No numerical"):
        workflow.run_adaptive_optical_workflow(
            **IDENTITY, external_calculator=SELECTED, fit_strategy="standard"
        )
    assert model[-1] == []


def test_q17_smart_profile(model):
    result = workflow.run_adaptive_optical_workflow(
        **IDENTITY, external_calculator=SELECTED, fit_strategy="smart", fit_budget_calls=100
    )
    assert result["accepted_fit"]["fitted_options"]["strength"] == pytest.approx(4.3, abs=0.001)
    assert result["fit_usage"]["spent"] <= 100
    from app.services.fit_core.history import read

    events = read(result["fit_session_id"])
    assert any(e["event_type"] == "action_selected" and e["payload"]["source"] == "math" for e in events)
