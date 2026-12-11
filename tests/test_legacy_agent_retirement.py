from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services import job_queue, run_manager


def test_legacy_agent_records_remain_readable_without_reexecution(tmp_path, monkeypatch):
    history = tmp_path / "research_runs"
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    monkeypatch.setattr(run_manager, "RESEARCH_RUNS_ROOT", history)
    monkeypatch.setattr(run_manager, "COUNTER", history / "counter.json")
    monkeypatch.setattr(job_queue, "JOBS_ROOT", jobs)
    monkeypatch.setattr(job_queue, "start", lambda: pytest.fail("Retired job started the queue"))
    first = run_manager.create_run(
        name="Old comparison",
        kind="agent",
        inputs={"solver_strategy": "agent_compare"},
        result={"solver_comparison": {"compared": True}, "chi2": 3.0},
    )
    second = run_manager.create_run(
        name="Older run",
        kind="agent",
        inputs={"dataset_id": "missing-dataset"},
        result={"chi2": 5.0},
    )
    job = {
        "id": "JOB-archived",
        "kind": "agent_request",
        "status": "cancelled",
        "payload": {"query": "legacy"},
        "result": None,
    }
    job_queue._write(job)
    original = {path: path.read_bytes() for root in (history, jobs) for path in root.iterdir()}

    client = TestClient(app)
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/agent/run", "/api/assistant/ask"):
        assert path not in paths
        assert client.post(path, json={"query": "legacy"}).status_code == 404
    assert client.post("/api/jobs", json={"kind": "agent_request", "payload": {}}).status_code == 400
    assert client.get("/api/jobs/JOB-archived").json() == job
    assert client.get("/api/jobs/JOB-archived?summary=true").json()["status"] == "cancelled"
    assert client.post("/api/jobs/JOB-archived/retry").status_code == 409
    assert {row["id"] for row in client.get("/api/research-runs").json()["items"]} == {
        first["id"],
        second["id"],
    }
    for record in (first, second):
        url = f"/api/research-runs/{record['id']}"
        assert client.get(url).json() == record
        assert client.get(url + "/export").json() == record
        retired = client.post(url + "/repeat")
        assert retired.status_code == 409
        assert retired.json()["detail"]["code"] == "legacy_agent_repeat_retired"
    comparison = client.post(
        "/api/research-runs/compare", json={"first_id": first["id"], "second_id": second["id"]}
    )
    assert comparison.json()["metrics"] == [{"metric": "chi2", "first": 3.0, "second": 5.0, "delta": 2.0}]
    assert {path: path.read_bytes() for root in (history, jobs) for path in root.iterdir()} == original
    clone = client.post(f"/api/research-runs/{first['id']}/clone", json={}).json()
    assert clone["kind"] == "agent" and clone["parent_id"] == first["id"] and clone["status"] == "draft"
