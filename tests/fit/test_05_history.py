from concurrent.futures import ThreadPoolExecutor
import csv
import json
import pytest
from app.services.fit_core import history as h


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(h, "ROOT", tmp_path / "history")


def test_q12_transaction():
    def simulate(i):
        log = h.Journal()
        log.emit("session_started", {"target": str(i)})
        log.emit("action_selected", {}, action="test")
        with pytest.raises(ValueError):
            log.emit("action_evaluated", {"quality": float("nan")}, action="test")
        log.emit("failed", {}, event=log.id)
        log.emit("failed", {}, event=log.id)
        return log.id

    with ThreadPoolExecutor(2) as pool:
        ids = list(pool.map(simulate, range(2)))
    for i, sid in enumerate(ids):
        events = h.read(sid)
        assert [x["seq"] for x in events] == [1, 2, 3]
        assert events[0]["payload"]["target"] == str(i)
        assert events[-1]["event_type"] == "failed"


def test_q13_export(tmp_path):
    log = h.Journal()
    log.emit(
        "session_started",
        dict(origin="manual", solver="S", version="1", reaction="α,я", energy_mev=35.1),
    )
    for action, ok in (("x", True), ("y", False), ("z", None)):
        log.emit("action_selected", {}, action=action)
        if ok is not None:
            log.emit("action_evaluated", dict(accepted=ok), action=action)
    log.emit(
        "verification_finished",
        dict(accepted=False, points=[dict(value=1.12345678901234, sigma=None)]),
    )
    log.emit("session_finished", {})
    out = tmp_path / "out"
    for _ in range(2):
        h.export(
            out,
            origin="manual",
            solver="S",
            version="1",
            reaction="α,я",
            minimum=35,
            maximum=36,
            status="session_finished",
        )

    def rows(name):
        with (out / (name + ".csv")).open(encoding="utf8") as f:
            return list(csv.DictReader(f))

    assert rows("sessions")[0]["reaction"] == "α,я"
    assert [r["accepted"] for r in rows("actions")] == ["True", "False", ""]
    assert rows("actions")[2]["status"] == "incomplete"
    assert rows("points")[0]["sigma"] == ""
    assert float(rows("points")[0]["value"]) == 1.12345678901234
    assert len((out / "events.jsonl").read_text(encoding="utf8").splitlines()) == 8
    h.export(out, minimum=36)
    assert rows("sessions") == []


def test_q12_manual_and_cancel():
    from app.services.optical_model import (
        OpticalModelInput,
        calculate_elastic_scattering,
    )

    points = [dict(angle_deg=i, value=50.0, uncertainty=1.0) for i in range(10, 61)]
    base = OpticalModelInput(
        projectile="n",
        target="Fe-56",
        energy_mev=5.0,
        fit_strategy="standard",
        fit=True,
        legacy_fit_steps=1,
        fit_parameters=["v0"],
        experimental_points=points,
    )
    with pytest.raises(InterruptedError):
        calculate_elastic_scattering(base, cancel=lambda: True)
    events = h.read()
    assert [r["event_type"] for r in events] == [
        "session_started",
        "action_selected",
        "cancelled",
    ]
    token = h.parent.set(events[0]["session_id"])
    try:
        result = calculate_elastic_scattering(base)
    finally:
        h.parent.reset(token)
    records = h.read(result["fit_session_id"])
    assert records[0]["parent_id"] == events[0]["session_id"] != records[0]["session_id"]
    assert records[1]["action_id"] == records[2]["action_id"]
    assert records[2]["payload"]["accepted"] is False
    rows = records[-2]["payload"]["points"]
    assert len(rows) == len(points)
    assert rows[0]["unit"] == "mb/sr"
    assert sum(p["chi2"] for p in rows) == pytest.approx(result["quality_after"]["chi2"])
    assert records[2]["payload"]["calls"] == result["fit_usage"]["spent"]


def test_q13_isolation():
    h.import_legacy([{}, {}])
    assert not h.read()
    events = h.read(root=h.ROOT / "imported")
    assert len(events) == 2 and events[0]["payload"]["training_eligible"] is False
    assert events[0]["payload"]["energy_mev"] is None


def test_q13_untrusted_checkpoint():
    state = dict(
        inputs={"external_calculator": {"profile_revision": "v1"}},
        artifacts={"experiment": {"dataset": {"points": [1]}}},
    )
    log = h.Journal()
    state["fit_session_id"] = log.id
    log.emit("session_started", {})
    log.terminal("paused", checkpoint=h.fingerprint(state))
    for key in ["inputs", "artifacts"]:
        with pytest.raises(ValueError, match="Incompatible"), h.recording({}, state | {key: {}}, True):
            pytest.fail("corrupted checkpoint must not run")
    assert h.read()[-1]["event_type"] == "paused"


def test_q13_old_workflow(tmp_path):
    from scripts.fit_events import legacy

    path = tmp_path / "WF-old.json"
    old = dict(workflow_id="WF-old", status="completed", fit_trials=[{}])
    path.write_text(json.dumps(old))
    h.import_legacy(legacy(tmp_path))
    assert json.loads(path.read_text()) == old
    assert h.read(root=h.ROOT / "imported")[0]["payload"]["training_eligible"] is False
