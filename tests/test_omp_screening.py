from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.services import adaptive_optical_workflow as workflow, global_omp, hub_plans
from app.services.omp_screening import shortlist


def test_potential_preview_respects_energy_frame_and_provides_publication():
    from app.main import app

    client = TestClient(app)
    endpoint = "/api/global-omp/evaluate/builtin:koning-delaroche-2003-p"
    system = {"projectile": "p", "target": "Ca-40"}
    cm = client.get(endpoint, params={**system, "energy_mev": 40, "energy_frame": "cm"})
    lab = client.get(endpoint, params={**system, "energy_mev": 41})
    assert cm.status_code == lab.status_code == 200
    result = cm.json()
    assert result["energy_lab_mev"] == 41
    assert result["preview"] == lab.json()["preview"]
    assert len(result["preview"]["r_fm"]) == len(result["preview"]["imag_total"]) > 8
    assert result["candidate"]["reference_kind"] == "publication"
    assert result["candidate"]["reference_url"] == "https://doi.org/10.1016/S0375-9474(02)01321-0"
    invalid = client.get(endpoint, params={**system, "energy_mev": 0})
    assert invalid.status_code == 400


def candidate(id_, match="declared_range", **overrides):
    return {
        "id": id_,
        "name": id_,
        "source": "Test catalog",
        "applicability_match": match,
        "adapter_status": "native",
        "calculation_kind": "published_formula_adapted",
        "energy_range_mev": [20, 70],
        "mass_range": [45, 70],
        "charge_range": [22, 30],
        **overrides,
    }


def test_initial_omp_only_uses_in_scope_valid_formulas(monkeypatch):
    from app.main import app

    rows = [
        candidate("extrapolation", "nearby_reference", score=1000),
        candidate("manual-only", automatic_use_disabled=True, score=1000),
        candidate("nonphysical", score=200),
        candidate("valid", score=100),
    ]
    calls = []

    def evaluate(candidate_id, projectile, target, energy, **kwargs):
        calls.append((candidate_id, energy))
        assert kwargs["preview_points"] == 0
        return {"payload": {"v0": 45, "r0": 0 if candidate_id == "nonphysical" else 1.24}}

    monkeypatch.setattr(global_omp, "list_global_omp_candidates", lambda *args, **kwargs: {"items": rows})
    monkeypatch.setattr(global_omp, "evaluate_global_omp", evaluate)
    client = TestClient(app)
    query = {"projectile": "p", "target": "Fe-56", "energy_mev": 56, "energy_frame": "cm"}
    result = client.get("/api/global-omp/initial", params=query)
    assert result.status_code == 200
    assert result.json()["candidate"]["id"] == "valid"
    assert result.json()["payload"]["imag_r0"] == 1.24
    assert [name for name, _ in calls] == ["nonphysical", "valid"]
    assert all(energy == pytest.approx(57) for _, energy in calls)
    assert (
        client.get("/api/global-omp/initial", params={**query, "source_mode": "ripl"}).json()["payload"]
        is None
    )
    assert client.get("/api/global-omp/initial", params={**query, "energy_mev": 90}).json()["payload"] is None


def test_tiers_scope_distance_and_source_are_deterministic():
    rows = [
        candidate("far", "nearby_reference", energy_range_mev=[20, 30]),
        candidate("exact-b"),
        candidate("exact-a"),
        candidate("close", "nearby_reference", energy_range_mev=[20, 59], mass_range=[45, 54]),
        candidate("class", "collision_class"),
        candidate("ripl-analogue:1", "projectile_analogue", source_projectile="He-4"),
        candidate("manual-only", automatic_use_disabled=True),
        candidate("unsupported", adapter_status="unsupported"),
    ]
    expected = ["exact-a", "exact-b", "close", "far", "class", "ripl-analogue:1"]
    ordered, excluded = shortlist(rows, "Fe-56", 60)
    assert [row["id"] for row in ordered] == expected
    assert [row["id"] for row in shortlist(list(reversed(rows)), "Fe-56", 60)[0]] == expected
    assert [row["screening_level"] for row in ordered] == [1, 1, 2, 2, 3, 4]
    assert set(ordered[2]["outside"]) == {"energy_mev", "target_a"}
    assert ordered[-1]["source_projectile"] == "He-4"
    assert {row["reason"] for row in excluded} == {"omp_automatic_disabled", "omp_adapter_unavailable"}
    assert [row["id"] for row in shortlist(rows, "Fe-56", 60, "ripl")[0]] == ["ripl-analogue:1"]
    assert shortlist(rows, "Fe-56", 60, limit=1)[1][-1]["reason"] == "screening_limit"


def test_draft_reports_when_no_catalog_entry_can_be_used(monkeypatch):
    rows = [candidate("unsupported", adapter_status="unsupported")]
    monkeypatch.setattr(global_omp, "list_global_omp_candidates", lambda *args, **kwargs: {"items": rows})
    values, draft = hub_plans._potential("O-16", "Fe-56", 60)
    assert values is None and draft["shortlist"] == []
    assert draft["failure_reason"] == "no_eligible_omp"
    assert draft["exclusions"][0]["reason"] == "omp_adapter_unavailable"


@pytest.mark.parametrize("availability", ["some", "none", "explicit", "only", "solver_error"])
def test_confirmed_omp_list_survives_catalog_changes_and_preserves_reaction(monkeypatch, availability):
    original = [
        candidate("ripl-analogue:1", "projectile_analogue", source_projectile="He-4"),
        candidate("ripl-analogue:2", "projectile_analogue", source_projectile="He-4"),
        candidate("ripl-analogue:3", "projectile_analogue", source_projectile="He-4"),
    ]
    if availability == "only":
        original = original[:1]
    seen = []

    def evaluate(cid, p, t, energy, **kwargs):
        seen.append((cid, p, t, energy))
        return {
            "payload": {"v0": 70 if availability == "solver_error" and cid.endswith(":3") else 45},
            "candidate": {"name": cid},
        }

    monkeypatch.setattr(global_omp, "list_global_omp_candidates", lambda *args, **kwargs: {"items": original})
    monkeypatch.setattr(global_omp, "evaluate_global_omp", evaluate)
    values, draft = hub_plans._potential("O-16", "Fe-56", 60, source="ripl")
    assert values and draft["screening_level"] == 4
    selections = (
        []
        if availability == "none"
        else [*reversed(original if availability == "solver_error" else original[:2]), candidate("ripl:4")]
    )
    monkeypatch.setattr(workflow, "list_global_omp_candidates", lambda *args, **kwargs: {"items": selections})
    monkeypatch.setattr(workflow, "evaluate_global_omp", evaluate)
    calculated = []

    def baseline(p, t, energy, frame, dataset, payload, solver):
        calculated.append((p, t, energy, solver, dataset))
        if payload["v0"] == 70:
            raise RuntimeError("Test solver failure")
        return {
            "input": {
                "projectile": p,
                "target": t,
                "energy_mev": energy,
                "energy_frame": frame,
                "solver_mode": solver,
            },
            "series": {"angles_deg": [10, 20], "calculated_before": [1, 2]},
            "quality_before": {"available": False},
            "validation_before": {"ok": True},
            "numerical_protocol": {"converged": True},
        }

    monkeypatch.setattr(workflow, "_baseline", baseline)
    step = {
        "action": "calculate",
        "input": hub_plans._with_grid(dict(projectile="O-16", target="Fe-56", energy_mev=60)),
        "adaptive": {"omp": True, "energy_lab": 60, "source": "ripl", "shortlist": draft["shortlist"]},
        "standard": True,
    }
    if availability == "explicit":
        step["resume_controls"] = {"candidate_id": "ripl-analogue:2", "candidate_limit": 1}
    ctx = SimpleNamespace(check=lambda: None, cancelled=lambda: False, update=lambda *args: None)
    if availability == "none":
        with pytest.raises(hub_plans.OpticalStepFailure) as failure:
            hub_plans._run_adaptive_step(step, ctx, 0, 100)
        assert failure.value.output["omp_comparison"]["curves"] == 0
        assert all(row["failure_code"] == "omp_catalog_changed" for row in failure.value.output["omp_trials"])
        assert not calculated
        return
    result = hub_plans._run_adaptive_step(step, ctx, 0, 100)
    assert all(call[1:] == ("O-16", "Fe-56", 60) for call in seen)
    count = 2 if availability == "solver_error" else 1
    assert calculated == [("O-16", "Fe-56", 60, "nrv_original", None)] * count
    assert result["physical_omp_decision"]["starting_only"]
    stats = result["omp_comparison"]
    assert stats["checked"] == count and stats["curves"] == 1
    if availability == "explicit":
        assert stats["reason"] == "single_omp_selected" and stats["records"] == 1
        assert result["omp_selection"]["candidate_id"] == "ripl-analogue:2"
    elif availability == "only":
        assert stats["reason"] == "only_eligible_omp" and stats["records"] == 1
    else:
        assert stats["records"] == 3
        assert result["omp_trials"][1]["reused_calculation_from"] == "ripl-analogue:1"
        assert result["omp_trials"][2]["failure_code"] == (
            "solver_failed" if availability == "solver_error" else "omp_catalog_changed"
        )
        rows = hub_plans._variant_index([{"action": "calculate", "result": result}])
        assert rows[0]["curve_id"] == rows[1]["curve_id"] and not rows[2]["has_curve"]


def test_job_status_can_use_persisted_result_during_metadata_replacement(monkeypatch):
    from app.services import job_queue

    scope = ("owner", "dialog")
    job = {
        "id": job_queue.STANDARD_JOB_PREFIX + "1" * 24,
        "status": "completed",
        "hub_plan_id": "plan",
        "hub_owner": hub_plans._scope_key(scope),
        "hub_revision": 1,
        "result": {"steps": []},
    }
    monkeypatch.setattr(job_queue, "_read_summary", lambda _: None)
    monkeypatch.setattr(job_queue, "get_job", lambda _: job)
    assert hub_plans.standard_job(scope, "plan", 1, job["id"], summary=True)["status"] == "completed"
    with pytest.raises(ValueError):
        hub_plans.standard_job(("other", "dialog"), "plan", 1, job["id"], summary=True)
