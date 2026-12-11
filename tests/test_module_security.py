import json
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from app.api import modules as routes
from app.main import app
from app.services import calculator_container, calculator_packages, executable_sandbox


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(executable_sandbox, "MODULES_ROOT", tmp_path / "old-modules")
    monkeypatch.setattr(executable_sandbox, "RUNS_ROOT", tmp_path / "runs")
    monkeypatch.delenv("NRV_TRUSTED_MODULES_ROOT", raising=False)
    monkeypatch.delenv("FRESCO_EXECUTABLE", raising=False)
    monkeypatch.setattr(routes, "_safe_create_run", lambda **_: {})
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1234))


def test_legacy_modules_do_not_load_code_from_writable_storage(local):
    old = executable_sandbox.MODULES_ROOT / "old-calculator"
    old.mkdir(parents=True)
    (old / "module.json").write_text(
        json.dumps({"id": "old-calculator", "entrypoint": "old.py", "runtime": "python"})
    )
    (old / "old.py").write_text('raise RuntimeError("Not a trusted module")')
    assert local.post("/api/modules/upload", content=b"not an archive").status_code == 403
    assert "old-calculator" not in {m["id"] for m in local.get("/api/modules").json()["items"]}
    assert local.post("/api/modules/old-calculator/run", json={}).status_code == 400
    assert local.post("/api/modules/old-calculator/run-upload").status_code == 400
    assert (old / "old.py").is_file()


def test_trusted_runtime_cannot_use_writable_storage(local, monkeypatch):
    monkeypatch.setenv("NRV_TRUSTED_MODULES_ROOT", str(executable_sandbox.MODULES_ROOT / "nested"))
    assert local.get("/api/modules").status_code == 503


def test_module_requests_are_local_and_same_origin(local):
    remote = TestClient(app, base_url="http://127.0.0.1", client=("198.51.100.10", 1234))
    assert remote.get("/api/modules").status_code == 403
    assert remote.get("/api/modules/runs/example/files/input.json").status_code == 403
    assert remote.post("/api/optman/run-text", json={"input_text": "test data only"}).status_code == 403
    assert (
        local.post(
            "/api/modules/echo-json-example/run", json={}, headers={"Origin": "http://127.0.0.1:8082"}
        ).status_code
        == 403
    )
    assert (
        local.post(
            "/api/modules/echo-json-example/run-upload", headers={"Sec-Fetch-Site": "same-site"}
        ).status_code
        == 403
    )


def test_echo_and_fresco_input_still_work(local, monkeypatch):
    # Модули запускаются напрямую, без оболочки
    echo = local.post("/api/modules/echo-json-example/run", json={"payload": {"value": 12}})
    assert echo.is_success, echo.text
    assert echo.json()["output"]["received"] == {"value": 12}
    data = {"projectile": "He-3", "target": "C-14", "energy_mev": 72, "title": "First\nSecond"}
    run = local.post(
        "/api/modules/nrv-fresco-elastic/run-upload",
        data={"payload_json": json.dumps(data)},
        files={"files": ("notes.txt", b"ordinary attachment")},
    )
    assert run.is_success, run.text
    assert run.json()["output"]["mode"] == "input_only"
    link = next(item["download_url"] for item in run.json()["artifacts"] if item["path"] == "fresco.in")
    response = local.get(link)
    assert response.text.splitlines()[:2] == ["First Second;", "NAMELIST"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert (
        local.post(
            "/api/modules/nrv-fresco-elastic/run", json={"payload": data | {"fresco_executable": "local"}}
        ).status_code
        == 400
    )
    assert (
        local.post(
            "/api/modules/nrv-fresco-elastic/run-upload",
            data={"payload_json": json.dumps(data | {"run_fresco": True})},
            files={"files": ("notes.txt", b"ordinary attachment")},
        ).status_code
        == 400
    )
    monkeypatch.setattr(routes, "MODULE_INPUT_FILES_MAX_BYTES", 8)
    assert (
        local.post(
            "/api/modules/echo-json-example/run-upload",
            files={"files": ("too-large.txt", b"test data above limit")},
        ).status_code
        == 413
    )


def test_calculator_result_allowlist_and_size(tmp_path, monkeypatch):
    capture, work = tmp_path / "capture", tmp_path / "work"
    capture.mkdir()
    work.mkdir()
    artifact = capture / "stdout.txt"
    with ZipFile(artifact, "w") as archive:
        for name, value in {
            "stdout.txt": b"1 2",
            "stderr.txt": b"",
            "exit-code.txt": b"0\n",
            "extra.txt": b"",
        }.items():
            archive.writestr(name, value)
    with pytest.raises(calculator_container.CalculatorError, match="Unexpected"):
        calculator_container._collect_result(capture, work, "", 1)
    monkeypatch.setattr(calculator_container, "MAX_RESULT_BYTES", 8)
    with pytest.raises(calculator_container.CalculatorError, match="limit"):
        calculator_container._collect_result(capture, work, "", 1)
    assert not (tmp_path / "stdout.txt").exists()


def test_calculator_result_copies_successful_artifacts(tmp_path):
    capture, work = tmp_path / "capture", tmp_path / "work"
    capture.mkdir()
    work.mkdir()
    with ZipFile(capture / "stdout.txt", "w") as archive:
        archive.writestr("stdout.txt", b"finished\n")
        archive.writestr("stderr.txt", b"")
        archive.writestr("exit-code.txt", b"0\n")
        archive.writestr("output", b"1 2\n")

    output = calculator_container._collect_result(capture, work, "results/curve.txt", 1)

    assert output == work / "results" / "curve.txt"
    assert output.read_bytes() == b"1 2\n"
    assert (tmp_path / "stdout.txt").read_bytes() == b"finished\n"


def test_calculator_revision_quota_is_transactional(tmp_path, monkeypatch):
    root = tmp_path / "packages"
    (root / "content").mkdir(parents=True)
    monkeypatch.setattr(calculator_packages, "PACKAGES_ROOT", root)
    monkeypatch.setattr(calculator_packages, "MAX_STORED_REVISIONS", 1)
    # В гонке участвуют только установки пакетов
    calculator_packages._connect(root).close()

    def publish(i):
        path = tmp_path / str(i)
        path.mkdir()
        (path / "profile.json").write_text("{}")
        try:
            return calculator_packages._publish(path, {}, f"calc{i}", str(i) * 64, set(), set())["status"]
        except calculator_packages.CalculatorError as error:
            assert "revision limit" in str(error)
            return "limited"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(publish, [1, 2])) == ["added", "limited"]
    assert len(list((root / "content").iterdir())) == 1
