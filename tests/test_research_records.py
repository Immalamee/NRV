from app.services import hub_plans, rule_manager, run_manager, validation
from app.services.optical_model import OpticalModelInput


def test_rule_edit_survives_review(tmp_path, monkeypatch):
    monkeypatch.setattr(rule_manager, "EVENTS", tmp_path / "events.jsonl")
    monkeypatch.setattr(rule_manager, "PATHS", {"rules": tmp_path / "rules.jsonl"})
    rule_manager._append(rule_manager.PATHS["rules"], {"id": "r", "then": "old"})
    rule_manager.edit_rule("r", {"then": "new"})
    rule_manager.review_rule("r", status="active")
    rule = rule_manager.managed_rules()["items"][0]
    assert rule["then"] == "new"
    assert rule["governance_status"] == "active"


def test_repeat_reaction(monkeypatch):
    inputs = dict(
        reactants=["p", "C-12"],
        products=["n", "N-12"],
        beam_energy_mev=30,
        use_llm=False,
        expression=None,
        projectile_index=0,
    )
    monkeypatch.setattr(run_manager, "create_run", lambda **options: options)
    repeated = run_manager._repeat_run("original", {"kind": "reaction", "inputs": inputs})
    assert repeated["parent_id"] == "original"
    assert repeated["result"]["ok"]
    assert repeated["result"]["threshold_lab_mev"] > 0


def test_proton_scattering_request():
    plan = hub_plans._parse("Рассчитай упругое рассеяние протонов на 40Ca при 30.3 МэВ", False)
    assert (plan.projectile, plan.target, plan.energies) == ("p", "Ca-40", [30.3])


def test_legacy_angles_outside_solver_grid(monkeypatch):
    series = {"angles_deg": [1, 2, 3], "calculated_before": [10, 20, 30]}
    monkeypatch.setattr(
        validation,
        "calculate_elastic_scattering",
        lambda _: {"series": series, "system": {}, "solver_meta": {}, "input": {}},
    )
    data = b"3 30\n1 10\n2 20\n179.000057 1\n"
    report = validation.validate_cross_section("crsect.dat", data, OpticalModelInput())
    assert report["compared_points"] == 3
    assert report["excluded_angles_deg"] == [179.000057]
    assert report["metrics"]["rmse"] == 0
