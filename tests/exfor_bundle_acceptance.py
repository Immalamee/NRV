"""Exercise the supplied programs through the application queue with no pinned series."""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests


base, archive, artifacts = sys.argv[1:]
artifacts = Path(artifacts)
artifacts.mkdir(parents=True, exist_ok=True)


def save(name, value):
    (artifacts / f"{name}.json").write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def run(case):
    name, calc, projectile, target, energy, count, grid = case
    selection = {"calculator_id": calc, "options": {}}
    if grid:
        selection["angles_cm_deg"] = dict(zip(("start", "stop", "step"), grid))
    payload = {
        "projectile": projectile,
        "target": target,
        "energy_mev": energy,
        "energy_frame": "lab",
        "external_calculator": selection,
        "auto_fit": False,
        "candidate_limit": 1,
    }
    response = requests.post(
        base + "/api/jobs", json={"kind": "optical_workflow", "payload": payload}, timeout=15
    )
    response.raise_for_status()
    job_url = base + "/api/jobs/" + response.json()["id"]
    for _ in range(1200):
        response = requests.get(job_url, timeout=15)
        response.raise_for_status()
        job = response.json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.5)
    save(name, job)
    assert job["status"] == "completed", (name, job.get("error"))
    result = job["result"]["final_calculation"]["external_result"]
    assert len(result["points"]) == count, (name, len(result["points"]))
    if grid:
        assert all(
            abs(result["points"][index]["angle"] - (grid[0] + index * grid[2])) < 0.01
            for index in range(count)
        ), name
    assert job["result"]["artifacts"]["experiment"]["exfor"]["query"]["cache"] is False
    native = requests.get(base + result["artifacts"]["input"], timeout=15)
    native.raise_for_status()
    (artifacts / f"{name}-input.txt").write_bytes(native.content)
    print(name, job["id"], result["run_id"], count, flush=True)


with Path(archive).open("rb") as stream:
    response = requests.post(
        base + "/api/optical/calculators/import",
        data=stream,
        params={"filename": Path(archive).name},
        headers={"Content-Type": "application/zip"},
        timeout=60,
    )
    response.raise_for_status()
imported = response.json()
save("R02-import", imported)
assert sum(row["status"] in {"added", "already_added"} for row in imported["items"]) == 6, imported
assert any("TALYS" in row["file"] and "database absent" in row.get("reason", "") for row in imported["items"])

cases = [
    ("R02-CoH3", "coh3_neutron", "n", "V-51", 1, 180, None),
    ("C10-FRESCO-default", "fresco_elastic_explicit", "p", "Cd-112", 27.9, 91, None),
    ("C10-FRESCO-requested", "fresco_elastic_explicit", "p", "Cd-112", 27.9, 29, (10, 150, 5)),
    ("R02-JSON-CSV", "demo_json_csv", "p", "V-51", 2.5, 4, None),
    ("R02-FRESCOX", "frescox_elastic_explicit", "p", "Cd-112", 27.9, 91, None),
    ("R02-Studio", "fresco_studio_core_elastic", "p", "Cd-112", 27.9, 91, None),
    ("C10-R02-jitr", "jitr_gaussian_elastic", "n", "Ca-48", 12, 11, None),
]
with ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(run, cases))
