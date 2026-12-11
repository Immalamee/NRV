from pathlib import Path

import pytest

from app.services import job_queue


@pytest.mark.parametrize("error", [PermissionError, FileNotFoundError])
@pytest.mark.parametrize("summary", [True, False])
def test_poll_during_worker_replace(tmp_path, monkeypatch, summary, error):
    monkeypatch.setattr(job_queue, "JOBS_ROOT", tmp_path)
    job_queue._write({"id": "JOB-test", "status": "running", "payload": {"x": 1}})
    original = Path.read_text
    attempts = []

    def interrupted(path, *args, **kwargs):
        attempts.append(path)
        if len(attempts) == 1:
            raise error()
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", interrupted)
    read = job_queue._read_summary if summary else job_queue.get_job
    record = read("JOB-test")
    assert record["status"] == "running"
    assert ("payload" in record) != summary
    assert len(attempts) == 2
    assert read("JOB-missing") is None
