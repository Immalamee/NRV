"""Exercise live queue cancellation, confirmation, and resume with immutable revisions."""

from copy import copy
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile


def run(base, fixtures):
    def request(path, data=None, content_type="application/json"):
        if data is not None and content_type == "application/json":
            data = json.dumps(data).encode()
        with urlopen(
            Request(base + path, data=data, headers={"Content-Type": content_type}), timeout=20
        ) as response:
            return json.load(response)

    def await_job(job, stage=None):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            item = request("/api/jobs/" + job["id"])
            if item["status"] in {"completed", "failed", "cancelled"}:
                return item
            if stage and item.get("stage") == stage:
                return item
            time.sleep(0.15)
        raise AssertionError(f"Job timed out: {job['id']}")

    fixture = json.loads((fixtures / "unseen_azimuth_v2-browser-workflow.json").read_text(encoding="utf-8"))
    inputs = fixture["inputs"]
    payload = {
        key: inputs[key]
        for key in ("projectile", "target", "energy_mev", "dataset_id", "external_calculator")
    }
    old = payload["external_calculator"]["profile_revision"]
    paused = await_job(request("/api/optical/workflow", payload | {"stop_after_stage": "baseline"}))
    assert paused["status"] == "completed" and paused["result"]["status"] == "paused", paused.get("error")

    live = request("/api/optical/workflow", payload)
    running = await_job(live, "fit")
    assert running["status"] == "running", running.get("error")

    buffer = BytesIO()
    with ZipFile(fixtures / "unseen_azimuth_v2.zip") as original, ZipFile(buffer, "w") as updated:
        for entry in original.infolist():
            content = original.read(entry)
            if entry.filename in {"input.json", "output.json"}:
                descriptor = json.loads(content)
                descriptor["tested_version"] = "2"
                content = json.dumps(descriptor).encode()
            updated.writestr(copy(entry), content)
    path = "/api/optical/calculators/import?filename=second-revision.zip"
    report = request(path, buffer.getvalue(), "application/zip")["items"][0]
    assert report["status"] == "conflict", report
    revision = report["approval"].split(":")[-1]
    result = request(path + "&replace=" + report["approval"], buffer.getvalue(), "application/zip")
    assert result["items"][0]["status"] == "updated"

    completed = await_job(live)
    assert completed["status"] == "completed", completed.get("error")
    assert {p["profile_revision"] for p in completed["result"]["external_probes"]} == {old}
    paused_id = paused["result"]["workflow_id"]
    resumed = await_job(
        request(
            f"/api/optical/workflows/{paused_id}/resume",
            paused["result"]["inputs"] | {"stop_after_stage": None},
        )
    )
    assert resumed["status"] == "completed", resumed.get("error")
    assert resumed["result"]["status"] == "completed"
    assert {p["profile_revision"] for p in resumed["result"]["external_probes"]} == {old}

    current = payload | {"external_calculator": {"calculator_id": "unseen_azimuth_v2"}}
    cancel_job = request("/api/optical/workflow", current)
    active = await_job(cancel_job, "fit")
    assert active["status"] == "running"
    request(f"/api/jobs/{cancel_job['id']}/cancel", {})
    stopped = await_job(cancel_job)
    assert stopped["status"] == "cancelled" and stopped["result"] is None
    archive = request("/api/optical/workflows?limit=30")["items"]
    cancelled = next(item for item in archive if item["status"] == "cancelled")
    stopped_workflow = request("/api/optical/workflows/" + cancelled["workflow_id"])
    assert stopped_workflow["inputs"]["external_calculator"]["profile_revision"] == revision
    assert not stopped_workflow.get("final_calculation")
    state = {
        "running_while_updated": completed["result"],
        "resumed": resumed["result"],
        "cancelled": stopped_workflow,
    }
    (fixtures / "external-queue-resume-update.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        "A running job and resumed workflow used the previous revision; a newer job cancelled without a result."
    )


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
