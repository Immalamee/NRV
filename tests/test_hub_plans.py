from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services import hub_plan_store, hub_plans, job_queue


@pytest.fixture(autouse=True)
def fresh_plans(monkeypatch, tmp_path):
    for name in ("_PLANS", "_LATEST", "_RETIRED"):
        monkeypatch.setattr(hub_plans, name, {})
    monkeypatch.setattr(hub_plan_store, "ROOT", tmp_path / "plans")


@pytest.mark.parametrize(
    ("query", "expected", "channel"),
    [
        (
            "Запусти мне упругое рассеяние при 150 МэВ для протона и кальция 40. Проведи самостоятельно подбор потенциала на основе физики.",
            ["calculate", "potential"],
            "elastic",
        ),
        (
            "Найди данные и найди потенциал и посчитай и отфитируй упругое p + Ca-40, 150 МэВ",
            ["data", "potential", "calculate", "fit"],
            "elastic",
        ),
        (
            "Select a potential and compute elastic p + Ca-40 at 150 MeV without fit",
            ["potential", "calculate"],
            "elastic",
        ),
        ("Calculate inelastic p + Ca-40 at 150 MeV", ["calculate"], "inelastic"),
        ("Посчитай бета-распад Co-60", ["calculate"], "beta"),
        (
            (
                "Хочу увидеть теоретическое угловое распределение для упругого рассеяния p + "
                "Ca-40 при 150 МэВ, с подходящей глобальной систематикой ОМП. Фит не нужен."
            ),
            ["calculate", "potential"],
            "elastic",
        ),
    ],
)
def test_request_combinations(query, expected, channel):
    proposal = hub_plans._parse(query, False)
    assert proposal.actions == expected
    assert proposal.channel == channel
    if channel == "elastic":
        assert (proposal.projectile, proposal.target, proposal.energies) == ("p", "Ca-40", [150])


def test_energy_before_quality_and_identity(monkeypatch):
    from app.services import exfor, kb_store

    def frame(identifier, energy, count, target="Ca-40"):
        return {
            "id": identifier,
            "source_id": identifier,
            "projectile": "p",
            "target": target,
            "reaction_type": "elastic",
            "energy_mev": energy,
            "energy_frame": "lab",
            "points": [{"angle_deg": i, "value": 1} for i in range(count)],
        }

    rows = [
        frame("far", 147, 30),
        frame("near-low", 149, 3),
        frame("near-high", 149, 12),
        frame("wrong", 150, 30, "Ca-42"),
        frame("natural", 150, 30, "natCa"),
    ]
    monkeypatch.setattr(kb_store, "read_dataset_frames", lambda limit: rows)
    monkeypatch.setattr(exfor.ExforClient, "search_angular_distribution", lambda *a, **kw: {})
    ranked, _ = hub_plans._find_data("p", "Ca-40", 150, "lab", "elastic")
    assert [item["id"] for _, _, item in ranked] == ["near-high", "near-low", "far"]


def test_confirmation_is_scoped_and_idempotent(monkeypatch):
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"library_id": 12}))
    calls = []

    def submit(kind, payload, title, *, idempotency_key):
        calls.append((kind, payload, idempotency_key))
        return {"id": "JOB-test"}

    monkeypatch.setattr(job_queue, "submit", submit)
    scope = ("owner", "tab")
    first = hub_plans.prepare(scope, "Find potential and calculate elastic p + Ca-40 at 150 MeV", False)
    second = hub_plans.prepare(scope, "Передумал, давай энергию 136 МэВ", False)
    assert not calls
    assert second["revision"] == 2
    with pytest.raises(ValueError):
        hub_plans.confirm(scope, first["id"], first["revision"])
    with pytest.raises(ValueError):
        hub_plans.confirm(("stranger", "tab"), second["id"], 2)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: hub_plans.confirm(scope, second["id"], 2), range(4)))
    assert {item["job_id"] for item in results} == {"JOB-test"}
    assert len(calls) == 1
    assert calls[0][1]["steps"][0]["input"]["energy_mev"] == 136
    hub_plans.close(scope)
    with pytest.raises(ValueError):
        hub_plans.confirm(scope, second["id"], 2)


def test_http_boundary(monkeypatch):
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"library_id": 12}))
    monkeypatch.setattr(job_queue, "submit", lambda *args, **kwargs: {"id": "JOB-confirmed"})
    client = TestClient(app)

    def ask(query):
        return client.post(
            "/api/hub/ask", json={"query": query, "use_llm": False, "conversation_id": "dialog"}
        )

    response = ask("Find potential and calculate elastic p + Ca-40 at 150 MeV")
    assert response.status_code == 200
    plan = response.json()["plan"]
    assert plan["ready"] and plan["job_id"] is None
    path = f"/api/hub/plans/{plan['id']}/confirm"
    body = {"conversation_id": "dialog", "revision": plan["revision"]}
    assert TestClient(app).post(path, json=body).status_code == 403
    assert client.post(path, json=body).json()["job_id"] == "JOB-confirmed"
    assert client.post("/api/jobs", json={"kind": "hub_plan", "payload": {}}).status_code in {403, 422}
    unsupported = ask("Calculate inelastic p + Ca-40 at 150 MeV").json()["plan"]
    assert not unsupported["ready"] and not unsupported["steps"]
    assert client.post("/api/hub/plans/close", json={"conversation_id": "dialog"}).status_code == 200
    assert ask("Find potential and calculate elastic p + Ca-40 at 150 MeV").status_code == 422


def test_plan_dataset_access_is_scoped(monkeypatch):
    dataset = {
        "id": "confirmed-frame",
        "energy_mev": 150,
        "energy_frame": "lab",
        "points": [{"angle_deg": 25, "value": 1.2}],
    }
    monkeypatch.setattr(hub_plans, "_find_data", lambda *args, **kwargs: ([(0, -90, dataset)], []))
    owner = TestClient(app)
    plan = owner.post(
        "/api/hub/ask",
        json={
            "query": "Find experimental data for elastic p + Ca-40 at 150 MeV",
            "conversation_id": "dialog",
            "use_llm": False,
        },
    ).json()["plan"]
    candidate = plan["steps"][0]["output"]["selected"]
    assert "points" not in candidate
    path = f"/api/hub/plans/{plan['id']}/dataset"
    params = {"conversation_id": "dialog", "key": candidate["dataset_key"]}
    assert owner.get(path, params=params).json() == dataset
    assert owner.get(path, params={**params, "conversation_id": "wrong"}).status_code == 404
    assert TestClient(app).get(path, params=params).status_code == 403


def test_amendments_and_series(monkeypatch):
    monkeypatch.setattr(
        hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48, "r0": 1.2}, {"library_id": 12})
    )
    scope = ("owner", "series")
    first = hub_plans.prepare(
        scope, "Find potential and calculate elastic p + Ca-40 from 130 to 140 MeV step 5", False
    )
    assert first["energies"] == [130, 135, 140]
    ambiguous = hub_plans.prepare(scope, "Объёмную часть радиус лучше на 0.4 больше сделать", False)
    assert not ambiguous["ready"]
    revised = hub_plans.prepare(scope, "Increase real r0 by 0.1 fm", False)
    assert revised["ready"]
    assert [
        step["input"]["r0"] for step in revised["steps"] if step["action"] == "calculate"
    ] == pytest.approx([1.3] * 3)
    from app.services import local_llm

    monkeypatch.setattr(local_llm, "status", lambda: pytest.fail("An energy amendment reached the model."))
    energy_only = hub_plans.prepare(scope, "Давай энергию 136 МэВ", True)
    assert energy_only["ready"] and energy_only["actions"] == first["actions"]


def test_independent_results_survive_a_failure(monkeypatch):
    class Context:
        def check(self):
            pass

        def update(self, *args):
            pass

    def run(action, values):
        if values.get("fail"):
            raise ValueError("Controlled failure")
        return values

    monkeypatch.setattr(hub_plans, "_execute_step", run)
    result = hub_plans.execute(
        {
            "steps": [
                {"action": "calculate", "energy": 136, "input": {"fail": True}},
                {"action": "fit", "energy": 136, "input": {}},
                {"action": "calculate", "energy": 150, "input": {"energy": 150}},
            ]
        },
        Context(),
    )
    assert result["partial"]
    assert [step["status"] for step in result["steps"]] == ["failed", "skipped", "completed"]


def test_model_cannot_supply_an_unregistered_action(monkeypatch):
    from app.services import local_llm

    monkeypatch.setattr(local_llm, "status", lambda: {"configured_model_installed": True})
    monkeypatch.setattr(
        local_llm,
        "generate_json",
        lambda **kwargs: {
            "actions": ["shell"],
            "projectile": "p",
            "target": "Ca-40",
            "path": "C:/private",
            "confirm": True,
        },
    )
    plan = hub_plans.prepare(
        ("owner", "injection"), "Find potential and calculate elastic p + Ca-40 at 150 MeV", True
    )
    assert plan["job_id"] is None
    assert plan["actions"] == ["potential", "calculate"]


def test_superscript_and_pending_decay_clarification():
    scope = ("owner", "clarification")
    direct = hub_plans.prepare(scope, "Альфа распада ²³⁸U", False)
    assert direct["steps"][0]["input"]["notation"] == "U-238"
    assert not hub_plans.prepare(scope, "Посчитай альфа-распад", False)["ready"]
    clarified = hub_plans.prepare(scope, "Уран 238", False)
    assert clarified["ready"] and clarified["revision"] == 3
    assert clarified["steps"][0]["action"] == "alpha"
    assert clarified["steps"][0]["input"] == {"notation": "U-238"}


def test_explicit_actions_survive_model_and_missing_fit_data(monkeypatch):
    from app.services import local_llm

    monkeypatch.setattr(local_llm, "status", lambda: {"configured_model_installed": True})
    monkeypatch.setattr(
        local_llm, "generate_json", lambda **kwargs: {"exclude": ["potential", "calculate", "data"]}
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"library_id": 12}))
    monkeypatch.setattr(hub_plans, "_find_data", lambda *args, **kwargs: ([], []))
    plan = hub_plans.prepare(
        ("owner", "compound"),
        (
            "Найди экспериментальные данные и подбери оптический потенциал для упругого "
            "рассеяния p + Ca-40 при 136 МэВ LAB. Посчитай базовый результат. Если найдёшь "
            "подходящие данные, отфитируй."
        ),
        True,
    )
    assert plan["ready"]
    assert [step["action"] for step in plan["steps"]] == ["data", "potential", "calculate"]
    assert any("No compatible fit dataset" in note for note in plan["warnings"])
    catalog = hub_plans.prepare(
        ("owner", "catalog"), "Подбери потенциал p + Ca-40 при 136 МэВ. Без расчёта.", False
    )
    assert not catalog["ready"]
    assert [step["action"] for step in catalog["steps"]] == ["potential"]
    standalone = hub_plans.prepare(
        ("owner", "omp"), "Сравни ОМП p + Ca-40 при 136 МэВ. Без отдельного расчёта.", False
    )
    assert standalone["ready"]
    assert [step["action"] for step in standalone["steps"]] == ["potential", "omp_screen"]


@pytest.mark.parametrize(
    ("dataset_energy", "expected"),
    [
        (30.8, ["data", "potential", "calculate"]),
        (99.0, ["data", "potential", "calculate", "fit"]),
    ],
)
def test_colloquial_calculation_and_fit_keep_independent_steps(monkeypatch, dataset_energy, expected):
    from app.services import local_llm

    monkeypatch.setattr(
        local_llm, "status", lambda: pytest.fail("Complete request should not need the model")
    )
    dataset = {
        "id": "ni60-data",
        "energy_mev": dataset_energy,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "y_unit": "mb/sr",
        "observable": "absolute_mb_sr",
        "points": [{"angle_deg": angle, "value": 10.0} for angle in (10, 20, 30, 40)],
    }
    monkeypatch.setattr(
        hub_plans, "_find_data", lambda *args, **kwargs: ([(abs(100 - dataset_energy), -90, dataset)], [])
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"library_id": 12}))
    tasks = []
    monkeypatch.setattr(
        job_queue,
        "submit",
        lambda kind, payload, *args, **kwargs: tasks.extend(payload["steps"]) or {"id": "test-modeling"},
    )
    scope = ("owner", "colloquial")
    plan = hub_plans.prepare(
        scope,
        "Сделай мне упругое рассеяние p на Ni60 при около 100 МэВ. "
        "Найди данные, подбери потенциал, сделай фиттирование",
        True,
    )
    assert plan["target"] == "Ni-60"
    assert plan["ready"], plan["issues"]
    assert [step["action"] for step in plan["steps"]] == expected
    assert plan["steps"][2]["input"]["energy_mev"] == 100
    if dataset_energy < 98:
        assert plan["skipped_steps"] == [{"action": "fit", "energy": 100, "reason": "no_fit_data"}]
        assert not plan["steps"][2]["input"]["dataset_frame_id"]
    else:
        assert plan["steps"][3]["input"]["energy_mev"] == dataset_energy
        assert plan["skipped_steps"] == []
    assert tasks == []
    hub_plans.confirm(scope, plan["id"], plan["revision"])
    assert [step["action"] for step in tasks] == expected[2:]
    assert not tasks[0]["input"].get("experimental_points")


def test_modeling_colloquial_with_fit_prohibition_and_implicit_omp(monkeypatch):
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"library_id": 12}))
    plan = hub_plans.prepare(
        ("owner", "colloquial-theory"),
        "Сделай моделирование упругого рассеяния p + Ni-60 при 100 МэВ без фитирования",
        False,
    )
    assert plan["ready"], plan["issues"]
    assert [step["action"] for step in plan["steps"]] == ["potential", "calculate"]


def test_interpret_only_and_explicit_pause_are_distinct(monkeypatch):
    monkeypatch.setattr(hub_plans, "_find_data", lambda *args, **kw: pytest.fail("Unexpected search"))
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kw: pytest.fail("Unexpected OMP lookup"))
    preview = hub_plans.prepare(
        ("owner", "parse"), "Только разбери запрос: найди данные и посчитай p + Ca-40 при 136 МэВ LAB.", False
    )
    assert preview["options"]["interpret_only"] and not preview["ready"]
    assert preview["target"] == "Ca-40" and preview["energies"] == [136]
    assert preview["steps"] == []
    parsed = hub_plans._parse(
        "Найди только локальные данные p + Ca-40 при 136 МэВ LAB. Остановись после поиска ОМП.", False
    )
    assert parsed.data_source == "local" and parsed.pause_after == "global_omp"


def test_plan_conditions_and_skipped_fit_are_structured_per_branch(monkeypatch):
    monkeypatch.setattr(hub_plans, "_find_data", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(
        hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48, "r0": 1.2}, {"id": "test-omp"})
    )
    plan = hub_plans.prepare(
        ("owner", "diagram"),
        "Find a potential and calculate elastic p + Ca-40 at 40 MeV. Find data and fit if available; "
        "Find a potential and calculate elastic p + Ca-40 at 45 MeV CM",
        False,
    )
    assert plan["ready"], plan["issues"]
    assert [(row["frame"], row["frame_proposed"]) for row in plan["branches"]] == [
        ("lab", True),
        ("cm", False),
    ]
    assert plan["skipped_steps"] == [{"action": "fit", "energy": 40, "reason": "no_fit_data", "branch": 1}]
    assert not any(step["action"] == "fit" for step in plan["steps"])


def test_local_observable_restriction_never_queries_exfor(monkeypatch):
    from app.services import exfor, kb_store

    common = {
        "projectile": "p",
        "target": "Ca-40",
        "reaction_type": "elastic",
        "energy_mev": 135,
        "energy_frame": "lab",
        "points": [{"angle_deg": 10, "value": 1}],
    }
    monkeypatch.setattr(
        kb_store,
        "read_dataset_frames",
        lambda _: [
            {**common, "id": "absolute", "observable": "absolute_mb_sr"},
            {**common, "id": "ratio", "observable": "ratio_to_rutherford"},
        ],
    )
    monkeypatch.setattr(
        exfor.ExforClient,
        "search_angular_distribution",
        lambda *a, **kw: pytest.fail("Unexpected EXFOR query"),
    )
    rows, _ = hub_plans._find_data(
        "p", "Ca-40", 136, "lab", "elastic", source="local", observable="rutherford"
    )
    assert [row[2]["id"] for row in rows] == ["ratio"]


def test_continue_after_completed_fit_reuses_saved_artifacts(monkeypatch):
    from app.services import adaptive_optical_workflow as workflow

    inputs = {"projectile": "p", "target": "Ca-40", "energy_mev": 135, "solver_mode": "fast"}
    saved = {
        "workflow_id": "WF-test",
        "inputs": inputs,
        "revision": 1,
        "status": "paused",
        "current_stage": "fit",
        "paused_after": "fit",
        "execution_trace": [],
        "artifacts": {
            "experiment": {"dataset": None},
            "global_omp": {},
            "baseline": {"selected": {"calculation": {"input": inputs}, "parameters": {}}},
            "fit": {"trials": [], "accepted": None},
        },
    }
    monkeypatch.setattr(workflow, "load_workflow", lambda _: saved)
    monkeypatch.setattr(workflow, "save_workflow", lambda _: None)
    monkeypatch.setattr(
        workflow, "_baseline", lambda *a, **kw: pytest.fail("Saved baseline was recalculated")
    )
    result = workflow.run_adaptive_optical_workflow(
        **inputs,
        workflow_id="WF-test",
        resume=True,
        confirmed=workflow.ConfirmedOpticalInputs(None, resumable=True),
    )
    assert result["status"] == "completed"
    assert result["workflow_id"] == "WF-test"
    assert result["last_resume"]["reused_stages"] == ["experiment", "global_omp", "baseline", "fit"]


def test_read_only_results_do_not_require_jobs(monkeypatch):
    monkeypatch.setattr(job_queue, "submit", lambda *a, **kw: pytest.fail("read-only request queued"))
    client = TestClient(app)
    cases = [
        ("Посчитай Q-value для p + Ca-40 -> p + Ca-40.", "q_value", "q_value_mev"),
        ("Посчитай Q-value упругого рассеяния p + Ca-40 -> p + Ca-40.", "q_value", "q_value_mev"),
        ("Посчитай кинематику для p + Ca-40 -> p + Ca-40 при 136 МэВ.", "kinematics", "beam_energy_mev"),
        ("Найди каналы реакции для p + Ca-40 при 136 МэВ.", "channels", "channels"),
        ("Сделай оценку слияния C-12 + C-12.", "fusion", "coulomb_barrier_mev"),
    ]
    for query, action, field in cases:
        plan = client.post("/api/hub/ask", json={"query": query, "use_llm": False}).json()["plan"]
        output = plan["steps"][0]["output"]
        assert plan["steps"][0]["action"] == action and output["ok"] and field in output
        assert not plan["ready"]


def test_chat_reaction_revision_rebuilds_search_and_waits_for_confirmation(monkeypatch):
    searched = []
    screened = []

    def search(projectile, target, energy, frame, channel):
        searched.append((projectile, target, energy, frame, channel))
        return [], []

    def potential(projectile, target, energy):
        screened.append((projectile, target, energy))
        return {"v0": 48}, {"name": target}

    monkeypatch.setattr(hub_plans, "_find_data", search)
    monkeypatch.setattr(hub_plans, "_potential", potential)
    monkeypatch.setattr(
        job_queue, "submit", lambda *a, **kw: pytest.fail("An update must not run a calculation.")
    )
    client = TestClient(app)

    def ask(query):
        response = client.post(
            "/api/hub/ask", json={"query": query, "use_llm": False, "conversation_id": "edit"}
        )
        assert response.status_code == 200, response.text
        return response.json()

    first = ask(
        "Сделай мне упругое рассеяние H1 на He56 при 30.3 МэВ. Найди данные, подбери потенциал, сделай фиттирование."
    )["plan"]
    second = ask("H1 на Fe56")["plan"]
    assert (second["revision"], second["projectile"], second["target"], second["frame"]) == (
        2,
        "p",
        "Fe-56",
        "lab",
    )
    assert second["energies"] == first["energies"] == [30.3]
    assert second["actions"] == first["actions"]
    assert second["ready"] and second["job_id"] is None
    assert second["skipped_steps"][0]["action"] == "fit"
    assert [item[1] for item in searched] == [first["target"], "Fe-56"]
    assert [item[1] for item in screened] == [first["target"], "Fe-56"]
    assert "plan" not in ask("Какие свойства у H1 и Fe56?")

    fields = dict(
        conversation_id="edit",
        revision=2,
        projectile="H1",
        target="Ni60",
        channel="elastic",
        energies=[30.8],
        frame="lab",
    )
    url = f"/api/hub/plans/{second['id']}/reaction"
    stranger = TestClient(app)
    assert stranger.post(url, json=fields).status_code == 403
    assert client.post(url, json={**fields, "target": "not-a-nuclide"}).status_code == 409
    assert client.post(url, json={**fields, "energies": [-1]}).status_code == 422
    response = client.post(url, json=fields)
    assert response.status_code == 200, response.text
    third = response.json()["plan"]
    assert (third["revision"], third["target"], third["energies"], third["job_id"]) == (
        3,
        "Ni-60",
        [30.8],
        None,
    )
    assert third["actions"] == first["actions"]
    assert searched[-1] == ("p", "Ni-60", 30.8, "lab", "elastic")
    assert client.post(url, json=fields).status_code == 409
    assert (
        client.post(
            f"/api/hub/plans/{second['id']}/confirm", json={"conversation_id": "edit", "revision": 2}
        ).status_code
        == 409
    )


@pytest.mark.parametrize("target", ["кальций 40", "Ca40", "Ca-40", "⁴⁰Ca"])
def test_standard_draft_preserves_explicit_isotopes_and_order(target):
    plan = hub_plans.prepare(("owner", "tab"), f"p + {target} при 136 МэВ", False)
    assert plan["standard"] and not plan["ready"] and not plan["steps"]
    assert (plan["projectile"], plan["target"], plan["channel"], plan["energies"]) == (
        "p",
        "Ca-40",
        None,
        [136],
    )
    assert plan["frame_proposed"] and not plan["participant_suggestions"]
    assert plan["review_stage"] == "mode"


def _choose_mode(scope, plan, mode="automatic"):
    return hub_plans.prepare(scope, "", False, mode_edit=(plan["id"], plan["revision"], mode))


def test_standard_channel_and_revisions(monkeypatch):
    from app.services import chart_decay

    monkeypatch.setattr(
        chart_decay,
        "index",
        lambda: (
            {(20, 40): {"abundance": {"value": 97}}, (20, 42): {"abundance": {"value": 1}}},
            {"name": "NUBASE2020", "url": "https://example.org/source"},
        ),
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP A"}))
    search = []
    monkeypatch.setattr(hub_plans, "_find_data", lambda *args, **kwargs: (search.append(args) or [], []))
    scope = ("owner", "tab")
    draft = hub_plans.prepare(scope, "p + кальций", False)
    assert not draft["ready"] and draft["target"] == "Ca-40"
    assert draft["participant_suggestions"]["target"]["source"] == "NUBASE2020"
    _choose_mode(scope, draft)
    for channel in ("Неупругое рассеяние", "Реакция передачи"):
        plan = hub_plans.prepare(scope, channel, False)
        assert not plan["ready"] and not search
    fixed = hub_plans.prepare(scope, "поставь 35 МэВ CM", False)
    assert fixed["energies"] == [35] and fixed["frame"] == "cm"
    elastic = hub_plans.prepare(scope, "Упругое рассеяние", False)
    assert elastic["channel"] == "elastic" and elastic["ready"]
    assert search == [("p", "Ca-40", 35, "cm", "elastic")]
    amended = hub_plans.prepare(scope, "замени мишень на железо 56", False)
    assert (amended["projectile"], amended["target"], amended["energies"], amended["frame"]) == (
        "p",
        "Fe-56",
        [35],
        "cm",
    )
    assert elastic["skipped_steps"][0]["reason"] == "no_fit_data"
    pending = hub_plans.prepare(("owner", "other"), "p + неизвестно при 35 MeV", False)
    assert pending["target"] is None and pending["participant_suggestions"]["target"]["raw"] == "неизвестно"


@pytest.mark.parametrize(("energy", "usable"), [(136, True), (135, True), (130, False)])
def test_standard_uses_first_compatible_frame(monkeypatch, energy, usable):
    def candidate(name, units, energy):
        return {
            "id": name,
            "energy_mev": energy,
            "energy_frame": "lab",
            "angle_frame": "cm",
            "observable": "absolute_mb_sr",
            "y_unit": units,
            "points": [{"angle_deg": angle, "value": 1, "uncertainty": 0.1} for angle in range(10, 60, 10)],
        }

    good = candidate("compatible", "mb/sr", energy)
    bad = candidate("bad-unit", "barn", 136)
    monkeypatch.setattr(
        hub_plans, "_find_data", lambda *args, **kwargs: ([(0, -99, bad), (136 - energy, -80, good)], [])
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP A"}))
    scope = ("owner", "tab")
    plan = _choose_mode(scope, hub_plans.prepare(scope, "Elastic scattering p + Ca40 at 136 MeV", False))
    fit = next((step for step in plan["steps"] if step["action"] == "fit"), None)
    assert bool(fit) == usable
    if fit:
        assert fit["input"]["dataset_frame_id"] == "compatible" and fit["input"]["energy_mev"] == energy
        assert plan["steps"][0]["output"]["selected"]["id"] == "compatible"
        assert fit["input"]["fit_engine"] == "nrv_ai"
    assert next(step for step in plan["steps"] if step["action"] == "calculate")["input"]["energy_mev"] == 136


def test_standard_exfor_timeout_preserves_local_and_reports_incomplete(monkeypatch):
    from app.services import exfor, kb_store

    monkeypatch.setattr(kb_store, "read_dataset_frames", lambda limit: [])
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP A"}))
    monkeypatch.setattr(
        exfor.ExforClient,
        "search_angular_distribution",
        lambda *args, **kwargs: {"dataset_frames": [], "list_result": {"errors": [{"error": "timeout"}]}},
    )
    scope = ("owner", "tab")
    plan = _choose_mode(scope, hub_plans.prepare(scope, "Elastic p + Ca40 at 136 MeV", False))
    assert plan["ready"] and "EXFOR search incomplete; available records retained." in plan["warnings"]
    assert not any(line.startswith("No confirmed experiment") for line in plan["warnings"])


def test_timeout_keeps_local_selection_without_repeating_exfor(monkeypatch):
    from app.services import exfor, kb_store

    local = dict(
        projectile="p",
        target="Ca-40",
        reaction_type="elastic",
        source="local",
        energy_frame="lab",
        angle_frame="cm",
        observable="absolute_mb_sr",
        y_unit="mb/sr",
        points=[dict(angle_deg=a, value=1, uncertainty=0.1) for a in range(10, 60, 10)],
    )
    frames = [dict(local, id=str(e), source_id=str(e), energy_mev=e) for e in (135, 136)]
    calls = []

    def timeout(*args, **kwargs):
        calls.append(kwargs)
        return {"dataset_frames": [], "list_result": {"errors": [{"error": "timeout"}]}}

    monkeypatch.setattr(kb_store, "read_dataset_frames", lambda limit: frames)
    monkeypatch.setattr(exfor.ExforClient, "search_angular_distribution", timeout)
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP A"}))
    scope = ("owner", "tab")
    plan = _choose_mode(scope, hub_plans.prepare(scope, "Elastic p + Ca40 at 136 MeV", False))
    assert "EXFOR search incomplete; available records retained." in plan["warnings"]
    initial = len(calls)
    assert initial
    choice = next(c for c in plan["steps"][0]["output"]["candidates"] if c["id"] == "135")
    revised = hub_plans.prepare(
        scope, "", False, dataset_edit=(plan["id"], plan["revision"], choice["dataset_key"])
    )
    assert len(calls) == initial
    assert revised["steps"][0]["output"]["selected"]["id"] == "135"
    assert next(s for s in revised["steps"] if s["action"] == "fit")["input"]["dataset_frame_id"] == "135"
    assert not revised["job_id"]


def test_standard_job_and_variant_are_scoped(monkeypatch):
    client = TestClient(app)
    scope = ("S" * 43, "dialog")
    client.cookies.set("nrv_hub_session", scope[0])
    job_id = "JOB-HUB-STANDARD-" + "a" * 24
    summary = {
        "id": job_id,
        "status": "completed",
        "hub_owner": hub_plans._scope_key(scope),
        "hub_plan_id": "plan",
        "hub_revision": 2,
    }
    calc = {
        "input": {"projectile": "p", "target": "Ca-40", "energy_mev": 136, "energy_frame": "lab"},
        "series": {"angles_deg": [10, 20], "calculated_before": [1, 2]},
    }
    steps = [
        {
            "action": "calculate",
            "result": {
                "omp_trials": [
                    {"candidate_id": "first", "calculation": calc},
                    {"candidate_id": "failed", "error": "solver error"},
                ]
            },
        }
    ]
    result = {"steps": steps, "variants": hub_plans._variant_index(steps)}
    monkeypatch.setattr(job_queue, "_read_summary", lambda _: summary)
    monkeypatch.setattr(
        job_queue, "get_job", lambda _: {**summary, "result": result, "payload": {"datasets": {}}}
    )
    path = f"/api/hub/plans/plan/jobs/{job_id}"
    params = {"conversation_id": "dialog", "revision": 2, "variant": "0:omp:0", "curve_only": True}
    assert client.get(path, params=params).json()["series"]["calculated_before"] == [1, 2]
    assert client.get(path, params={**params, "revision": 3}).status_code == 404
    assert client.get(path, params={**params, "variant": "0:omp:1"}).status_code == 404
    other = TestClient(app, cookies={"nrv_hub_session": "X" * 43})
    assert other.get(path, params=params).status_code == 404
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
    assert hub_plans.variant_reference(
        scope,
        "покажи первый потенциал",
        {"standard_run": {"job_id": job_id, "plan_id": "plan", "revision": 2}},
    ) == {"job_id": job_id, "variant_id": "0:omp:0"}


def test_standard_confirmed_revision_survives_new_conditions(monkeypatch):
    monkeypatch.setattr(hub_plans, "_find_data", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 50}, {"name": "OMP"}))
    jobs = []

    def submit(kind, payload, title, *, idempotency_key):
        jobs.append(payload)
        return {"id": idempotency_key}

    monkeypatch.setattr(job_queue, "submit", submit)
    scope = ("owner", "tab")
    first = _choose_mode(scope, hub_plans.prepare(scope, "Elastic p + Ca-40 at 136 MeV", False))
    run = hub_plans.confirm(scope, first["id"], first["revision"])
    second = hub_plans.prepare(scope, "поставь 35 МэВ", False)
    assert second["revises"] == first["id"] and second["energies"] == [35]
    assert hub_plans.confirm(scope, first["id"], first["revision"])["job_id"] == run["job_id"]
    assert len(jobs) == 1 and jobs[0]["plan_id"] == first["id"] and jobs[0]["revision"] == first["revision"]


def test_dataset_choice_revises_without_search_and_keeps_selected_fit(monkeypatch):
    first = {
        "id": "preferred",
        "energy_mev": 135,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "observable": "absolute_mb_sr",
        "y_unit": "mb/sr",
        "points": [{"angle_deg": a, "value": 1} for a in range(10, 50, 10)],
    }
    second = {**first, "id": "alternative", "energy_mev": 134.5}
    far = {**first, "id": "far", "energy_mev": 120}
    searches = []
    monkeypatch.setattr(
        hub_plans,
        "_find_data",
        lambda *args, **kwargs: (
            searches.append(args) or [(1, -91, first), (1.5, -90, second), (16, -90, far)],
            [],
        ),
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "test"}))
    scope = ("owner", "tab")
    before = _choose_mode(scope, hub_plans.prepare(scope, "p + Ca-40 at 136 MeV elastic", False))
    data = before["steps"][0]["output"]
    key = next(row["dataset_key"] for row in data["candidates"] if row["id"] == "alternative")
    far_key = next(row["dataset_key"] for row in data["candidates"] if row["id"] == "far")
    with pytest.raises(ValueError, match="outside the fit tolerance"):
        hub_plans.prepare(scope, "", False, dataset_edit=(before["id"], before["revision"], far_key))
    after = hub_plans.prepare(scope, "", False, dataset_edit=(before["id"], before["revision"], key))
    assert len(searches) == 1 and after["revises"] == before["id"]
    assert after["steps"][0]["output"]["selected"]["id"] == "alternative"
    assert next(step for step in after["steps"] if step["action"] == "fit")["input"]["energy_mev"] == 134.5
    assert (
        next(step for step in after["steps"] if step["action"] == "calculate")["input"]["energy_mev"] == 136
    )


def test_dataset_choice_is_available_on_explicit_single_elastic_fit(monkeypatch):
    source = {
        "id": "first",
        "energy_mev": 135,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "observable": "absolute_mb_sr",
        "y_unit": "mb/sr",
        "points": [{"angle_deg": a, "value": 1} for a in range(10, 50, 10)],
    }
    another = {**source, "id": "second", "energy_mev": 134.5}
    searches, jobs = [], []
    monkeypatch.setattr(
        hub_plans,
        "_find_data",
        lambda *args, **kwargs: (searches.append(args) or [(1, -91, source), (1.5, -90, another)], []),
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP"}))
    monkeypatch.setattr(
        job_queue, "submit", lambda kind, payload, title, **kwargs: jobs.append(payload) or {"id": "job"}
    )
    scope = ("owner", "explicit")
    query = "Найди данные, подбери потенциал, посчитай и отфитируй упругое p + Ca-40, 136 МэВ"
    plan = hub_plans.prepare(
        scope, query, False, fit_preferences={"fit_engine": "nrv_legacy", "legacy_fit_steps": 9}
    )
    assert plan["ready"] and not plan.get("standard")
    data = next(step["output"] for step in plan["steps"] if step["action"] == "data")
    assert data["selected"]["id"] == "first"
    assert all(row["can_select"] for row in data["candidates"])
    next_plan = hub_plans.prepare(
        scope, "", False, dataset_edit=(plan["id"], plan["revision"], data["candidates"][1]["dataset_key"])
    )
    fit = next(step["input"] for step in next_plan["steps"] if step["action"] == "fit")
    assert (fit["dataset_frame_id"], fit["energy_mev"], fit["fit_engine"], fit["legacy_fit_steps"]) == (
        "second",
        134.5,
        "nrv_legacy",
        9,
    )
    assert not jobs and len(searches) == 1
    hub_plans.confirm(scope, next_plan["id"], next_plan["revision"])
    assert (
        next(step["input"] for step in jobs[0]["steps"] if step["action"] == "fit")["dataset_frame_id"]
        == "second"
    )


def test_dataset_choices_outside_initial_six_are_available_after_restart(monkeypatch):
    source = {
        "energy_mev": 135,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "observable": "absolute_mb_sr",
        "points": [{"angle_deg": a, "value": 1} for a in range(10, 50, 10)],
    }
    frames = [{**source, "id": f"candidate-{i}", "y_unit": "mb/sr" if i >= 6 else "barn"} for i in range(8)]
    monkeypatch.setattr(
        hub_plans,
        "_find_data",
        lambda *args, **kwargs: ([(1, -100 + i, frame) for i, frame in enumerate(frames)], []),
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP"}))
    scope = ("owner", "restart")
    plan = _choose_mode(scope, hub_plans.prepare(scope, "Elastic p + Ca-40 at 136 MeV", False))
    data = next(step["output"] for step in plan["steps"] if step["action"] == "data")
    assert data["selected"]["id"] == "candidate-6"
    assert [row["selection_issue"] for row in data["candidates"][:6]] == ["units_incompatible"] * 6
    other = next(row for row in data["candidates"] if row["id"] == "candidate-7")
    hub_plans._PLANS.clear()
    hub_plans._LATEST.clear()
    assert hub_plans.plan_dataset(("stranger", "restart"), plan["id"], other["dataset_key"]) is None
    assert hub_plans.plan_dataset(scope, plan["id"], other["dataset_key"])["id"] == "candidate-7"
    revision = hub_plans.prepare(
        scope, "", False, dataset_edit=(plan["id"], plan["revision"], other["dataset_key"])
    )
    fit = next(step for step in revision["steps"] if step["action"] == "fit")
    assert (fit["dataset_key"], fit["input"]["dataset_frame_id"]) == (other["dataset_key"], "candidate-7")


def test_selected_and_visible_datasets_share_branch_prefix(monkeypatch):
    source = {
        "id": "exfor-frame",
        "energy_mev": 136,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "observable": "absolute_mb_sr",
        "y_unit": "mb/sr",
        "points": [{"angle_deg": a, "value": 1} for a in range(10, 50, 10)],
    }
    monkeypatch.setattr(
        hub_plans, "_find_data", lambda p, t, e, *args, **kw: ([(abs(e - 136), -90, source)], [])
    )
    monkeypatch.setattr(hub_plans, "_potential", lambda *args, **kwargs: ({"v0": 48}, {"name": "OMP"}))
    scope = ("owner", "branches")
    query = "; ".join(
        f"Найди данные, подбери потенциал, посчитай и отфитируй упругое p + Ca-40, {e} МэВ"
        for e in (136, 137)
    )
    plan = hub_plans.prepare(scope, query, False)
    for step in plan["steps"]:
        if step["action"] == "data":
            selected = step["output"]["selected"]["dataset_key"]
            assert selected == step["output"]["candidates"][0]["dataset_key"]
            assert selected.startswith(f"{step['branch']}:")
            assert hub_plans.plan_dataset(scope, plan["id"], selected) == source


def test_search_does_not_merge_different_energies_of_one_source_record(monkeypatch):
    from app.services import kb_store

    data = {
        "projectile": "p",
        "target": "Ca-40",
        "reaction_type": "elastic",
        "source": "local",
        "source_id": "same-entry",
        "energy_frame": "lab",
        "observable": "absolute_mb_sr",
        "angle_frame": "cm",
        "y_unit": "mb/sr",
        "points": [{"angle_deg": 20, "value": 1}],
    }
    frames = [{**data, "id": f"entry-{energy}", "energy_mev": energy} for energy in (134.5, 135, 135)]
    monkeypatch.setattr(kb_store, "read_dataset_frames", lambda limit: frames)
    rows, _ = hub_plans._find_data("p", "Ca-40", 136, "lab", "elastic", source="local")
    assert [row[2]["energy_mev"] for row in rows] == [135, 134.5]


def test_study_question_uses_saved_result_without_creating_plan(monkeypatch):
    from app.services import local_llm

    scope = ("S" * 43, "dialog")
    client = TestClient(app, cookies={"nrv_hub_session": scope[0]})
    job_id = job_queue.STANDARD_JOB_PREFIX + "b" * 24
    ref = {
        "id": job_id,
        "status": "completed",
        "hub_owner": hub_plans._scope_key(scope),
        "hub_plan_id": "saved-plan",
        "hub_revision": 2,
    }
    monkeypatch.setattr(
        job_queue, "list_jobs", lambda *a, **kw: [ref] if kw["standard_owner"] == ref["hub_owner"] else []
    )
    measured = {
        "id": "frame",
        "source_id": "T0101-002",
        "energy_mev": 135,
        "energy_frame": "lab",
        "points": [{}] * 43,
    }
    values = {"projectile": "p", "target": "Ca-40", "energy_mev": 136, "energy_frame": "lab"}
    baseline = {"input": values, "omp_selection": {"name": "KD03"}}
    fit = {
        "input": {**values, "energy_mev": 135, "dataset_frame_id": "frame"},
        "quality_after": {"chi2_per_point": 2.49},
        "physical_fit_decision": {"status": "fit_accepted", "reason": "wins_final_comparison"},
    }
    monkeypatch.setattr(job_queue, "_read_summary", lambda _: ref)
    monkeypatch.setattr(
        job_queue,
        "get_job",
        lambda _: {
            "payload": {"datasets": {"a": measured}, "steps": [{"input": values}]},
            "result": {
                "steps": [{"action": "calculate", "result": baseline}, {"action": "fit", "result": fit}]
            },
        },
    )
    monkeypatch.setattr(local_llm, "status", lambda: {"configured_model_installed": True})
    seen = []
    monkeypatch.setattr(
        local_llm, "generate_json", lambda **kwargs: seen.append(kwargs["prompt"]) or {"lead": 0}
    )
    monkeypatch.setattr(
        hub_plans, "prepare", lambda *args, **kwargs: pytest.fail("A discussion must not prepare a plan")
    )
    hub_plans._research_evidence.cache_clear()
    try:
        request = {
            "query": "Какой результат исследования? Почему выбран такой потенциал и фит?",
            "conversation_id": "dialog",
            "use_llm": True,
        }
        response = client.post("/api/hub/ask", json=request).json()
        assert response.get("model_answer") and "plan" not in response
        assert all(value in seen[-1] for value in ("KD03", "T0101-002", "136", "135", "2.49"))
        fallback = client.post("/api/hub/ask", json={**request, "use_llm": False}).json()["answer"]
        assert "2.49" in fallback and "Подгонка принята" in fallback
        assert hub_plans.research_context(("X" * 43, "dialog"), {}) is None
    finally:
        hub_plans._research_evidence.cache_clear()


def test_semi_automatic_waits_for_data_omp_and_fit_approval(monkeypatch):
    from copy import deepcopy

    client = TestClient(app, cookies={"nrv_hub_session": "A" * 43})
    chat = {"conversation_id": "review"}
    chosen = {
        "id": "first",
        "energy_mev": 135,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "observable": "absolute_mb_sr",
        "y_unit": "mb/sr",
        "points": [{"angle_deg": a, "value": 1} for a in range(10, 50, 10)],
    }
    alternative = {**chosen, "id": "second", "energy_mev": 134.5}
    searches, potentials, submissions = [], [], {}
    monkeypatch.setattr(
        hub_plans,
        "_find_data",
        lambda *args, **kw: (searches.append(args) or [(1, -90, chosen), (1.5, -89, alternative)], []),
    )
    candidates = [
        {
            "id": key,
            "name": key,
            "adapter_status": "native",
            "applicability_match": "declared_range",
            "automatic_use_disabled": False,
            "hard_incompatible": False,
            "requires_experimental_validation": False,
        }
        for key in ("one", "two")
    ]

    def potential(p, t, energy, *, preferred=None, **kw):
        potentials.append((energy, preferred))
        key = preferred or "one"
        return {"v0": 55 if preferred else 48}, {
            "id": key,
            "name": key,
            "alternatives": [row for row in candidates if row["id"] != key],
        }

    def submit(kind, payload, title, *, idempotency_key):
        identity = job_queue.STANDARD_JOB_PREFIX + idempotency_key
        job = {
            "id": identity,
            "status": "queued",
            "hub_owner": payload["owner"],
            "hub_plan_id": payload["plan_id"],
            "hub_revision": payload["revision"],
            "payload": deepcopy(payload),
        }
        return submissions.setdefault(identity, job)

    monkeypatch.setattr(hub_plans, "_potential", potential)
    monkeypatch.setattr(job_queue, "submit", submit)
    monkeypatch.setattr(job_queue, "get_job", submissions.get)
    monkeypatch.setattr(job_queue, "_read_summary", submissions.get)

    def ask(query):
        return client.post("/api/hub/ask", json={**chat, "query": query, "use_llm": False}).json()["plan"]

    def call(plan, action, status=200, **details):
        res = client.post(
            f"/api/hub/plans/{plan['id']}/{action}", json={**chat, "revision": plan["revision"], **details}
        )
        assert res.status_code == status, res.text
        return res.json()

    draft = ask("p + Ca-40 at 136 MeV")
    assert draft["review_stage"] == "mode" and not draft["steps"]
    mode = call(draft, "mode", mode="semi_automatic")["plan"]
    assert mode["execution_mode"] == "semi_automatic" and not mode["channel"]
    call(draft, "mode", 409, mode="automatic")
    data = ask("Elastic scattering")
    assert [step["action"] for step in data["steps"]] == ["data"]
    assert data["review_stage"] == "data" and data["ready"] and not potentials and not submissions
    call(data, "confirm", 409)
    key = data["steps"][0]["output"]["candidates"][1]["dataset_key"]
    data = call(data, "dataset-choice", dataset_key=key)["plan"]
    assert data["steps"][0]["output"]["selected"]["id"] == "second" and len(searches) == 1
    stage = call(data, "confirm", stage="data")
    assert stage["review_stage"] == "potential" and not submissions
    call(stage, "omp-choice", 409, candidate_id="unknown")
    stage = call(stage, "omp-choice", candidate_id="two")["plan"]
    assert (136, "two") in potentials and (134.5, "two") in potentials
    baseline = call(stage, "confirm", stage="potential")
    assert baseline["review_stage"] == "baseline"
    queued = submissions[baseline["job_id"]]
    work = queued["payload"]
    assert [step["action"] for step in work["steps"]] == ["calculate"]
    assert work["steps"][0]["resume_controls"] == {"candidate_id": "two", "candidate_limit": 1}
    assert work["remaining_steps"][0]["input"]["dataset_frame_id"] == "second"
    call(baseline, "continue", 409, job_id=queued["id"])
    queued.update(
        status="completed", result={"steps": [{"action": "calculate", "status": "completed", "result": {}}]}
    )
    foreign = TestClient(app, cookies={"nrv_hub_session": "B" * 43})
    assert (
        foreign.post(
            f"/api/hub/plans/{baseline['id']}/continue",
            json={**chat, "revision": baseline["revision"], "job_id": queued["id"]},
        ).status_code
        == 409
    )
    final = call(baseline, "continue", job_id=queued["id"])
    assert final["review_stage"] == "complete"
    assert call(baseline, "continue", job_id=queued["id"]) == final and len(submissions) == 2
    fit_work = submissions[final["job_id"]]["payload"]
    assert [step["action"] for step in fit_work["steps"]] == ["fit"]
    assert fit_work["steps"][0]["input"]["energy_mev"] == 134.5
    assert fit_work["prior_results"][0]["action"] == "calculate"
