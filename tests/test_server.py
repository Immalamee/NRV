import json
import os
import time
import threading
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock
from app import sessions, server_access
from app.services import job_queue as queue, local_llm as model
import pytest
from fastapi.testclient import TestClient
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("NRV_SERVER_TEST") != "1", reason="isolated server only")
ORIGIN = "http://127.0.0.1:18181"


def client():
    c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    assert c.get("/").status_code == 200
    return c


def test_s03_two_owners():
    a, b = client(), client()
    for c, energy in ((a, 31), (b, 42)):
        r = c.put(
            "/api/workspace",
            json=dict(energy_mev=energy, projectile="H-1", target="Ca-40", energy_frame="lab"),
        )
        assert r.status_code == 200, r.text
    assert [c.get("/api/workspace").json()["energy_mev"] for c in (a, b, b, a)] == [31, 42, 42, 31]


FIXTURES = Path(__file__).parent / "fixtures"
CASES = json.loads((FIXTURES / "server_cases.json").read_text())
MANUAL = CASES["manual"]


@pytest.fixture(scope="module", autouse=True)
def workers():
    assert sessions.SERVER and sessions.ROOT.resolve() == sessions.STORAGE_ROOT.parent
    queue.start()
    yield
    queue.shutdown()


def post(c, case=MANUAL):
    return c.post("/api/jobs", json=case)


def wait_for(predicate, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := predicate():
            return result
        time.sleep(0.08)
    raise TimeoutError("Condition not reached")


def finish(c, response):
    assert response.status_code == 200, response.text
    url = "/api/jobs/" + response.json()["id"]

    def read():
        j = c.get(url).json()
        return j if j["status"] not in ("queued", "running") else None

    return wait_for(read, 180)


def frame():
    return dict(
        projectile="p",
        target="Ca-40",
        energy_mev=30,
        energy_frame="lab",
        angle_frame="cm",
        observable="absolute_mb_sr",
        y_unit="mb/sr",
        reaction_type="elastic",
        points=CASES["standard"]["payload"]["experimental_points"],
    )


def test_s07_nrv1(monkeypatch):
    expected = json.loads((FIXTURES / "server_expected.json").read_text())
    c = client()
    series = c.post("/api/kb/datasets", json={"frame": frame()}).json()["record"]["id"]
    monkeypatch.setattr(model, "_status", lambda: dict(available=True, configured_model_installed=True))
    monkeypatch.setattr(model, "_cache", None)
    report = {}
    for mode in ("READY", "OFFLINE", "BUSY"):
        monkeypatch.setattr(model, "ENABLED", mode != "OFFLINE")
        with model._generation if mode == "BUSY" else nullcontext():
            assert c.get("/api/llm/status").json()["status"] == mode
            for key, case in CASES.items():
                ref = expected[key]
                payload = case["payload"].copy()
                if key != "manual":
                    payload["dataset_frame_id"] = series
                job = finish(c, post(c, dict(case, payload=payload)))
                assert job["status"] == "completed", job.get("error")
                r = job["result"]
                assert r["input"] == ref["input"]
                assert r["backend_id"] == ref["backend_id"] == "nrv_original"
                assert r["series"].keys() == ref["series"].keys()
                errors = {}
                for name, values in ref["series"].items():
                    actual = r["series"][name]
                    if isinstance(values, list) and values and isinstance(values[0], (float, int)):
                        assert actual == pytest.approx(values, rel=1e-10, abs=1e-12)
                        errors[name] = max(abs(a - b) for a, b in zip(actual, values, strict=True))
                    else:
                        assert actual == values
                entry = dict(max_absolute_diff=errors, points=len(r["series"]["angles_deg"]))
                if key != "manual":
                    assert r["smart_fit"]["mode"] == ref["smart_fit"]["mode"]
                    assert r["smart_fit"]["q"] == pytest.approx(ref["smart_fit"]["q"], rel=1e-10, abs=1e-12)
                    assert r["fit"]["parameters"] == pytest.approx(
                        ref["fit"]["parameters"], rel=1e-10, abs=1e-12
                    )
                    entry.update(
                        parameters=r["fit"]["parameters"],
                        q=r["smart_fit"]["q"],
                        solves=r["smart_fit"]["solves"],
                        residuals=[
                            a - b
                            for a, b in zip(
                                r["series"]["calculated_after_at_experiment"],
                                r["series"]["experimental"],
                                strict=True,
                            )
                        ],
                    )
                report[mode + "-" + key] = entry
                (sessions.ROOT / "comparison.json").write_text(json.dumps(report, indent=2))


def identity(c):
    return sessions.identify(c.cookies[sessions.COOKIE])[0]


def age(c, seconds, *, seen=True):
    uid = identity(c)
    from contextlib import closing

    with closing(sessions.connect()) as db:
        fields = "born=born-:n" + (",seen=seen-:n" if seen else "")
        db.execute(f"UPDATE visitors SET {fields} WHERE uid=:key", dict(n=seconds, key=uid))
    return uid


@pytest.mark.parametrize("name,other", [("DEV", "DEVC"), ("DEVC", "DEV")])
def test_s01_sibling_roots(monkeypatch, tmp_path, name, other):
    from app import server_launch

    monkeypatch.setattr(server_launch.os, "environ", dict(os.environ))
    project = tmp_path / name
    monkeypatch.setattr(server_launch, "__file__", str(project / "app/server_launch.py"))
    for key in ("NRV_STORAGE_ROOT", "NRV_JOBS_ROOT", "NRV_ORIGINAL_WORK_ROOT", "NRV_SERVER_ROOT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NRV_SERVER_ROOT", str(tmp_path / other / "server-data"))
    with pytest.raises(SystemExit, match="overlaps"):
        server_launch.configure()
    monkeypatch.delenv("NRV_SERVER_ROOT")
    assert server_launch.configure() == project / "server-data"


def test_s01_readiness(monkeypatch, tmp_path):
    import app.config

    c = client()
    assert all(c.get("/api/health").json()["components"].values())
    monkeypatch.setattr(app.config, "STORAGE_ROOT", tmp_path)
    assert c.get("/api/health").json()["kb"]["status"] == "incomplete"
    assert c.get("/api/llm/status").json()["status"] == "OFFLINE"


def test_s02_lifetime():
    c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    for token in ("", "unknown"):
        c.cookies.set(sessions.COOKIE, token)
        assert c.put("/api/workspace", json={"energy_mev": 51}).status_code == 401
        c.cookies.clear()
    r = c.get("/")
    header = r.headers["set-cookie"].lower()
    assert all(value in header for value in ("httponly", "samesite=strict", "path=/"))
    assert c.cookies[sessions.COOKIE] not in r.text
    for seconds, idle in ((sessions.IDLE + 1, True), (sessions.LIFETIME + 1, False)):
        assert c.put("/api/workspace", json={"energy_mev": 51}).is_success
        old = age(c, seconds, seen=idle)
        assert c.get("/api/workspace").status_code == 401
        assert c.get("/").is_success
        assert identity(c) != old
        assert c.get("/api/workspace").json()["energy_mev"] != 51


def test_s03_concurrent_changes(monkeypatch, caplog):
    from app.services import workspace

    a, b = client(), client()
    barrier = threading.Barrier(2)

    def put(c, n):
        barrier.wait(5)
        return c.put("/api/workspace", json=dict(energy_mev=n)).json()["energy_mev"]

    with ThreadPoolExecutor(2) as pool:
        for i in range(20):
            assert list(pool.map(put, [a, b], [31 + i, 70 + i])) == [31 + i, 70 + i]
    url = "/api/workspace"
    first = a.get(url).json()
    assert a.put(url, json=dict(energy_mev=35, base={"energy_mev": 50})).is_success
    assert a.put(url, json=dict(target="C-12", base={"target": first["target"]})).is_success
    assert a.put(url, json=dict(energy_mev=34, base={"energy_mev": 50})).status_code == 409
    monkeypatch.setattr(workspace, "write_object", Mock(side_effect=OSError("test-private-path")))
    failed = a.put(url, json={"energy_mev": 81})
    assert failed.status_code == 500 and "test-private-path" not in failed.text
    assert failed.json()["detail"].split("(")[1][:-1] in caplog.text
    last = a.get(url).json()
    assert last["energy_mev"] == 35 and last["target"] == "C-12"


def test_s03_corrupt_workspace_is_not_overwritten():
    from app.services.workspace import WORKSPACE_PATH

    c = client()
    assert c.get("/api/workspace").is_success
    path = sessions.STORAGE_ROOT / "people" / identity(c) / WORKSPACE_PATH.relative_to(sessions.STORAGE_ROOT)
    original = b'{"energy_mev":"broken"}'
    path.write_bytes(original)
    response = c.put("/api/workspace", json=dict(target="C-12"))
    assert response.status_code == 500 and path.read_bytes() == original
    assert str(path) not in response.text


def test_s04_catalog():
    from app.services.kb_store import KB_ROOT

    a, b = client(), client()
    shared = KB_ROOT / "published/dataset_frames.jsonl"
    shared.parent.mkdir(exist_ok=True, parents=True)
    from app.services.dataset_frame import canonical_dataset_frame

    data = json.dumps(dict(canonical_dataset_frame(frame(), source="published"), id="DS-shared"))
    shared.write_text(data)
    for c in (a, b):
        assert c.post("/api/datasets/DS-shared/select").is_success
    assert a.put("/api/workspace", json=dict(series_ids=["DS-shared"], stitch_series=True)).is_success
    cleared = a.post("/api/datasets/clear-selection").json()
    assert cleared["dataset_frame_id"] is None and not cleared["series_ids"] and not cleared["stitch_series"]
    assert a.post("/api/datasets/DS-shared/status", json={"status": "archived"}).is_success
    assert b.get("/api/workspace").json()["dataset_frame_id"] == "DS-shared"
    a.post("/api/datasets/DS-shared/status", json={"status": "active"})
    own = frame()
    own["points"] = [dict(row, value=row["value"] * 1.1) for row in own["points"]]
    ident = a.post("/api/kb/datasets", json={"frame": own}).json()["record"]["id"]
    url = "/api/datasets/" + ident
    for suffix in ("/status", "/select"):
        assert b.post(url + suffix, json={"status": "deleted"}).status_code == 404
    ids = {"dataset_ids": ["DS-shared", ident]}
    before = b.get("/api/kb/datasets").json()
    assert b.post("/api/datasets/merge", json=ids).status_code == 404
    assert b.get("/api/kb/datasets").json() == before
    r = a.post("/api/datasets/merge", json=ids)
    assert r.is_success, r.text
    assert r.json()["record"]["id"] not in b.get("/api/kb/datasets").text
    assert shared.read_text() == data


def test_s04_jobs():
    a, b = client(), client()
    task = post(a)
    path = "/api/jobs/" + task.json()["id"]
    for method, suffix in (("GET", ""), ("GET", "?summary=true"), ("POST", "/cancel"), ("POST", "/retry")):
        assert b.request(method, path + suffix).status_code == 404
    assert finish(a, task)["status"] == "completed"
    assert not b.get("/api/jobs").json()["items"]


def test_s06_policy():
    import re

    def registered():
        return {
            f"{verb} {item.path}"
            for route in app.routes
            for item in (
                route.effective_route_contexts() if hasattr(route, "effective_route_contexts") else [route]
            )
            for verb in getattr(item, "methods", [])
        } | {"GET /static/{path:path}", "HEAD /static/{path:path}"}

    assert registered() == set(server_access.POLICY)
    app.add_api_route("/api/unclassified-test", lambda: True, include_in_schema=False)
    try:
        assert registered() - set(server_access.POLICY) == {"GET /api/unclassified-test"}
        assert client().get("/api/unclassified-test").status_code == 403
    finally:
        app.routes.pop()
    c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    for rule, access in server_access.POLICY.items():
        verb, path = rule.split()
        sample = re.sub(r"\{[^}]+\}", "synthetic", path)
        assert server_access.category(verb, sample) == access, rule
        if access != "PUBLIC":
            assert c.request(verb, sample).status_code == ({"SESSION": 401, "LOCAL": 403}[access]), rule
    assert c.get("/api/unclassified-test").status_code == 403
    a = client()
    assert (
        a.put(
            "/api/workspace", headers={"Origin": "http://invalid.local"}, json={"energy_mev": 55}
        ).status_code
        == 403
    )
    assert a.get("/api/workspace").json()["energy_mev"] != 55
    assert post(a, dict(kind="agent_request", payload={})).status_code in (403, 422)


def test_s06_files_and_limits(monkeypatch):
    from app.api import experiments

    a, b = client(), client()

    def upload(c, data, name="angles.csv", save=True):
        return c.post(
            "/api/datasets/import-table",
            files={"file": (name, data)},
            data=dict(projectile="p", target="Ca-40", energy_mev="30", save=str(save), use_llm="false"),
        )

    csv = b"theta_deg,dsdo_mb_sr,error_mb_sr\n10,25,1\n20,20,1\n30,15,1\n40,10,1\n50,5,1\n"
    for c, data in ((a, csv), (b, csv.replace(b"25", b"24")), (b, csv)):
        r = upload(c, data)
        assert r.is_success, r.text
    assert (
        len(b.get("/api/kb/datasets").json()["items"]) == len(a.get("/api/kb/datasets").json()["items"]) + 1
    )
    parser = Mock(return_value={"dataset_frame": frame()})
    monkeypatch.setattr(experiments, "parse_experiment_table", parser)
    assert upload(a, csv, "bad.exe").status_code == 415
    size = 10 * 1024**2
    assert upload(a, b"x" * size, save=False).is_success
    assert upload(a, b"x" * (size + 1)).status_code == 413
    assert parser.call_count == 1
    monkeypatch.setattr(server_access, "MAX_REQUESTS", 1)
    c = client()
    assert upload(c, csv, save=False).is_success
    r = upload(c, csv)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert parser.call_count == 2


@pytest.fixture
def controlled(monkeypatch):
    wait_for(lambda: not queue._ACTIVE)
    processes = {}
    timeline = []
    original = queue.subprocess.Popen

    def spawn(args, **kw):
        ident = args[-1]
        proc = original([args[0], "-c", "import time;time.sleep(30)"], **kw)
        processes[ident] = proc
        timeline.append((time.monotonic(), "start", ident))

        def watch():
            proc.wait()
            timeline.append((time.monotonic(), "end", ident))

        watcher = threading.Thread(target=watch)
        watcher.start()
        proc.watcher = watcher
        return proc

    monkeypatch.setattr(queue.subprocess, "Popen", spawn)
    yield processes
    with queue._LOCK:
        for uid, ident in queue._WAITING.copy():
            token = sessions.owner.set(uid)
            try:
                queue.cancel(ident)
            finally:
                sessions.owner.reset(token)
    for proc in processes.values():
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=5)
        proc.watcher.join(timeout=5)
    wait_for(lambda: not queue._ACTIVE)
    with (sessions.ROOT / "timeline.jsonl").open("a") as out:
        print(json.dumps(timeline), file=out)


def test_s02_s04_expire(controlled, monkeypatch):
    a, b = client(), client()
    active = post(a).json()["id"]
    waiting = post(a).json()["id"]
    other = post(b).json()["id"]
    wait_for(lambda: len(controlled) == 2)
    old = age(a, sessions.IDLE + 1)
    queue.expire()
    assert not queue._WAITING and controlled[active].poll() is None
    assert a.get("/api/jobs").status_code == 401
    a.get("/")
    assert not a.get("/api/jobs").json()["items"]
    folder = sessions.JOBS_ROOT / old
    assert json.loads((folder / (waiting + ".meta.json")).read_bytes())["status"] == "cancelled"
    controlled[active].terminate()
    wait_for(lambda: old not in queue._ACTIVE)
    monkeypatch.setattr(sessions, "RETENTION", 0)
    queue.expire()
    assert not folder.exists() and controlled[other].poll() is None
    assert b.get("/api/jobs/" + other).is_success


def test_s02_active_completion():
    a = client()
    uid = identity(a)
    task = post(a).json()["id"]
    wait_for(lambda: task in queue._PROCESSES)
    age(a, sessions.IDLE + 1)
    queue.expire()
    assert a.get("/api/jobs/" + task).status_code == 401
    wait_for(lambda: uid not in queue._ACTIVE)
    completed = json.loads((sessions.JOBS_ROOT / uid / (task + ".json")).read_bytes())
    assert completed["status"] == "completed"
    assert completed["result"]["input"]["energy_mev"] == 30
    a.get("/")
    assert a.get("/api/jobs/" + task).status_code == 404


def test_s05_fairness(controlled):
    a, b = client(), client()
    first = post(a).json()["id"]
    wait_for(lambda: first in controlled)
    queued = [post(a).json()["id"] for _ in range(3)]
    r = post(a)
    assert r.status_code == 429 and r.headers["retry-after"]
    second = post(b).json()["id"]
    wait_for(lambda: second in controlled)
    assert controlled[first].poll() is None and len(controlled) == 2
    assert a.post("/api/jobs/" + queued[1] + "/cancel").is_success
    assert post(a).is_success
    assert a.post("/api/jobs/" + first + "/cancel").is_success
    wait_for(lambda: queued[0] in controlled)
    assert controlled[first].poll() is not None
    assert queued[1] not in controlled


def test_s05_capacity(controlled):
    owners = [client() for _ in range(13)]
    for c in owners[:2]:
        assert post(c).is_success
    wait_for(lambda: len(controlled) == 2)
    for c in owners[2:12]:
        for _ in range(3):
            assert post(c).is_success
    r = post(owners[-1])
    assert r.status_code == 503 and int(r.headers["retry-after"]) > 0
    assert len(queue._ACTIVE) == 2 and len(queue._WAITING) == 30
    assert not owners[-1].get("/api/jobs").json()["items"]


def test_s05_timeout(monkeypatch):
    a = client()
    with monkeypatch.context() as m:
        m.setattr(queue, "JOB_TIMEOUT", 0)
        task = finish(a, post(a))
        assert task["stage"] == "timeout", task["stage"]
    bad = finish(a, post(a, dict(MANUAL, payload=dict(MANUAL["payload"], target="invalid"))))
    assert bad["status"] == "failed" and bad["id"] in bad["error"]
    assert finish(a, post(a))["status"] == "completed"


def test_s05_s07_confirm(monkeypatch):
    a, b = client(), client()
    wait_for(lambda: not queue._ACTIVE)
    queue.shutdown()
    monkeypatch.setattr(queue, "NRV_JOB_WORKERS", 1)
    queue.start()
    try:
        plans = []
        for c in (a, b):
            r = c.post(
                "/api/hub/ask",
                json=dict(
                    query="Find potential and calculate elastic p + Ca-40 at 30 MeV",
                    conversation_id="dialog",
                    use_llm=False,
                ),
            )
            plan = r.json()["plan"]
            assert plan["ready"], str(plan)[:400]
            path = "/api/hub/plans/" + plan["id"] + "/confirm"
            body = dict(conversation_id="dialog", revision=plan["revision"])
            if c is a:
                assert b.post(path, json=body).status_code == 404
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: c.post(path, json=body), range(2)))
            ids = {r.json()["job_id"] for r in results}
            assert len(ids) == 1
            plans.append(ids.pop())
        assert plans[0] != plans[1]
        task = post(a)
        assert finish(a, task)["status"] == "completed"
        for c, ident in zip((a, b), plans):
            assert c.get("/api/jobs/" + ident).status_code == 404
            c.headers["x-nrv-conversation"] = "dialog"
            job = c.get("/api/jobs/" + ident).json()
            assert job["status"] == "completed", str(job.get("error"))
    finally:
        queue.shutdown()
        monkeypatch.undo()
        queue.start()


def test_s07_slow(monkeypatch):
    a, b = client(), client()
    entered = threading.Event()
    release = threading.Event()

    def generate(*args, **kwargs):
        entered.set()
        assert release.wait(25)
        return "ok"

    monkeypatch.setattr(model, "ENABLED", True)
    monkeypatch.setattr(model, "_request_generate", generate)
    with ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr(model, "_status", lambda: dict(available=True, configured_model_installed=True))
        monkeypatch.setattr(model, "_cache", None)
        body = dict(
            query="Explain diffraction briefly in one sentence.",
            locale="en",
            use_llm=True,
            conversation_id="slow",
        )
        future = pool.submit(a.post, "/api/hub/ask", json=body)
        try:
            assert entered.wait(1)
            assert b.get("/api/llm/status").json()["status"] == "BUSY"
            assert b.get("/api/workspace").is_success
            assert b.get("/api/nuclides/Ca-40").is_success
            assert finish(b, post(b))["status"] == "completed"
            assert b.post("/api/hub/ask", json=body).json()["model_warning"] == "BUSY"
            with pytest.raises(model.LocalLLMError, match="BUSY"):
                model.generate_text("second")
            assert not future.done()
        finally:
            release.set()
        assert future.result().json()["answer"] == "ok"


def test_s07_service(monkeypatch):
    c = client()
    from app.services.nuclide_panel import gateway
    from app.services.exfor import ExforClient

    monkeypatch.setattr(
        gateway,
        "_fetch_json",
        lambda *a, **kw: {"items": [{"id": 1, "energy": {"value": 3200, "unit": "keV"}}]},
    )
    monkeypatch.setattr(
        ExforClient, "list_datasets", lambda *a, **kw: dict(datasets=[], query={}, source="test")
    )
    get = Mock()
    monkeypatch.setattr(model.requests, "get", get)
    monkeypatch.setattr(model, "_cache", None)
    assert model.status()["status"] == "OFFLINE"
    with pytest.raises(model.LocalLLMError):
        model.generate_text("offline")
    for path in (
        "/api/hub/nuclides/chart-fast",
        "/api/hub/nuclides/Ca-40/levels?offset=0",
        "/api/exfor/search?projectile=p&target=Ca-40",
        "/api/nuclides/Ca-40",
        "/api/jobs",
    ):
        assert c.get(path).is_success, path
    response = c.post(
        "/api/hub/ask",
        json=dict(
            query="Explain diffraction briefly in one sentence.",
            locale="en",
            use_llm=True,
            conversation_id="offline",
        ),
    )
    assert response.json().get("model_warning"), response.text[:200]
    get.assert_not_called()
    monkeypatch.setattr(model, "ENABLED", True)
    for exc, reason in (
        (model.requests.ConnectionError(), "offline"),
        (model.requests.Timeout(), "timeout"),
        (ValueError(), "invalid_response"),
    ):
        model._cache = None
        get.side_effect = exc
        calls = get.call_count
        assert model.status()["reason"] == reason
        assert model.status()["reason"] == reason
        assert get.call_count == calls + 1
    get.side_effect = None
    get.return_value.json.return_value = {"models": []}
    model._cache = None
    assert model.status()["reason"] == "model_missing"
    get.return_value.json.return_value = {"models": [{"name": model.OLLAMA_MODEL}]}
    model._cache = (0, model._cache[1])
    assert model.status()["status"] == "READY"
    monkeypatch.setattr(model, "_request_generate", lambda **kwargs: "Recovered")
    reply = c.post(
        "/api/hub/ask",
        json=dict(
            query="Explain diffraction briefly in one sentence.",
            locale="en",
            use_llm=True,
            conversation_id="offline",
        ),
    )
    assert reply.json()["answer"] == "Recovered"
    assert not c.get("/api/jobs").json()["items"]


def test_s04_history_and_resume():
    from app.services import workflow_store

    a, b = client(), client()
    r = a.post("/api/optical/calculate", json=MANUAL["payload"])
    assert r.is_success, r.text[:200]
    ident = r.json()["research_run"]["id"]
    url = "/api/research-runs/" + ident
    assert a.get(url + "/export").json()["inputs"]["energy_mev"] == 30
    assert b.get(url + "/export").status_code == 404
    assert b.post(url + "/repeat").status_code == 404
    assert b.post(url + "/clone", json={}).status_code == 404
    assert ident not in b.get("/api/research-runs").text
    token = sessions.owner.set(identity(a))
    try:
        workflow = workflow_store.new_workflow(MANUAL["payload"])
        workflow_store.save_workflow(workflow)
    finally:
        sessions.owner.reset(token)
    ident = workflow["workflow_id"]
    path = "/api/optical/workflows/" + ident
    assert a.get(path).is_success
    assert b.get(path).status_code == 404
    body = dict(projectile="H-1", target="Ca-40", energy_mev=30)
    assert b.post(path + "/resume", json=body).status_code == 404
    assert (
        post(b, dict(kind="workflow_resume", payload=dict(workflow_id=ident, request=body))).status_code
        == 404
    )
    assert not b.get("/api/jobs").json()["items"]


def test_s05_mixed(controlled):
    a, b, c = client(), client(), client()
    question = dict(
        query="Find potential and calculate elastic p + Ca-40 at 30 MeV",
        conversation_id="mixed",
        use_llm=False,
    )
    plan = a.post("/api/hub/ask", json=question).json()["plan"]
    first = a.post(
        "/api/hub/plans/" + plan["id"] + "/confirm",
        json=dict(conversation_id="mixed", revision=plan["revision"]),
    ).json()["job_id"]
    series = b.post("/api/kb/datasets", json={"frame": frame()}).json()["record"]["id"]
    case = CASES["standard"]
    second = post(b, dict(case, payload=dict(case["payload"], dataset_frame_id=series))).json()["id"]
    wait_for(lambda: first in controlled and second in controlled)
    third = post(c).json()["id"]
    assert third not in controlled
    assert b.post("/api/jobs/" + second + "/cancel").is_success
    wait_for(lambda: third in controlled)
    assert controlled[second].poll() is not None
    assert controlled[first].poll() is None
