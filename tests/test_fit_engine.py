import json
import sys
import threading
import time

import pytest

from app.services import adaptive_optical_workflow as workflow
from app.services import job_queue, run_manager
from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering


def test_legacy_fit_rejects_python_solver_before_computation():
    with pytest.raises(ValueError, match="requires the NRV1"):
        calculate_elastic_scattering(OpticalModelInput(fit=True, solver_mode="fast"))


def test_queue_records_default_and_retries_existing_implicit_ai(monkeypatch):
    queued = []
    monkeypatch.setattr(job_queue, "start", lambda: None)
    monkeypatch.setattr(job_queue, "_write", queued.append)
    monkeypatch.setattr(job_queue._QUEUE, "put", lambda job_id: None)
    monkeypatch.setattr(
        job_queue,
        "get_job",
        lambda job_id: {
            "kind": "optical_calculation",
            "payload": {"fit": True},
            "title": "historical",
        },
    )
    new = job_queue.submit("optical_calculation", {"fit": True})
    retry = job_queue.retry("JOB-old")
    assert new["payload"]["fit_engine"] == "nrv_legacy"
    assert retry["payload"]["fit_engine"] == "nrv_ai"
    for engine in ("unexpected", "nrv_legacy"):
        with pytest.raises(ValueError):
            job_queue.submit(
                "optical_calculation", {"fit": True, "fit_engine": engine, "solver_mode": "fast"}
            )
    assert len(queued) == 2


@pytest.mark.parametrize("saved, expected", [({}, "nrv_ai"), ({"fit_engine": "nrv_legacy"}, "nrv_legacy")])
def test_repeat_uses_recorded_engine(saved, expected, monkeypatch):
    from app.services import optical_model

    monkeypatch.setattr(
        run_manager,
        "get_run",
        lambda run_id: {
            "kind": "optical",
            "inputs": {"solver_mode": "nrv_original", "fit": True, **saved},
        },
    )
    monkeypatch.setattr(run_manager, "create_run", lambda **values: values)
    monkeypatch.setattr(
        optical_model, "calculate_elastic_scattering", lambda inputs: {"fit_engine": inputs.fit_engine}
    )
    result = run_manager.repeat_run("RUN-000001")
    assert result["inputs"]["fit_engine"] == result["result"]["fit_engine"] == expected


def test_switching_engine_invalidates_only_fit():
    state = {
        "inputs": {"fit_engine": "nrv_ai"},
        "artifacts": {name: {"columns": []} for name in ("experiment", "global_omp", "baseline", "fit")},
        "execution_trace": [],
    }
    assert workflow._apply_interventions(state, {"fit_engine": "nrv_legacy"}, None, "en") == "fit"
    assert state["inputs"]["fit_engine"] == "nrv_legacy"
    assert set(state["artifacts"]) == {"experiment", "global_omp", "baseline"}


def test_native_slot_timeout_and_cancellation_do_not_leak_slot(tmp_path, monkeypatch):
    from nrv_opticmod import runner

    monkeypatch.setenv("NRV_ORIGINAL_WORK_ROOT", str(tmp_path))
    cancel = tmp_path / "cancelled"
    monkeypatch.setenv("NRV_ORIGINAL_CANCEL_FILE", str(cancel))
    with runner._slot(1, 0.1):
        with pytest.raises(runner.OriginalBackendError):
            with runner._slot(1, 0.02):
                pytest.fail("The second request acquired an occupied native slot")
        cancel.touch()
        with pytest.raises(InterruptedError):
            with runner._slot(1, 0.1):
                pytest.fail("A cancelled request acquired a native slot")
    cancel.unlink()
    with runner._slot(1, 0.1):
        assert not cancel.exists()


@pytest.mark.parametrize("cancel_running", [False, True])
def test_native_timeout_or_cancel_terminates_started_process(tmp_path, monkeypatch, cancel_running):
    from nrv_opticmod import runner
    from nrv_opticmod.contracts import OriginalRequest

    executable = tmp_path / "wait_for_stop.py"
    executable.write_text(
        "from pathlib import Path\nimport time\nPath('started').touch()\ntime.sleep(20)\n", encoding="utf8"
    )
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "executable": str(executable),
                "command_prefix": [sys.executable],
                "timeout_seconds": 4 if cancel_running else 1,
            }
        ),
        encoding="utf8",
    )
    cancel = tmp_path / "cancel"
    monkeypatch.setenv("NRV_ORIGINAL_CONFIG", str(config))
    monkeypatch.setenv("NRV_ORIGINAL_WORK_ROOT", str(tmp_path))
    monkeypatch.setenv("NRV_ORIGINAL_CANCEL_FILE", str(cancel))

    def request_cancel():
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if any((tmp_path / "calls").glob("*/started")):
                cancel.touch()
                return
            time.sleep(0.02)

    worker = threading.Thread(target=request_cancel, daemon=True) if cancel_running else None
    if worker:
        worker.start()
    try:
        with pytest.raises(InterruptedError if cancel_running else runner.OriginalBackendError):
            runner.run(OriginalRequest())
    finally:
        if worker:
            worker.join(4)
    (folder,) = (tmp_path / "calls").iterdir()
    failure = json.loads((folder / "failure.json").read_text(encoding="utf8"))
    assert failure["status"] == ("cancelled" if cancel_running else "failed")
    assert failure["process_started"] and failure["process_exit_code"] is not None
    assert (folder / "started").exists()
    assert not (folder / "result.json").exists()
