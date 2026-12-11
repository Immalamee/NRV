import json
import os
import stat
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from queue import Queue
from threading import Event
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import calculator_packages as packages, job_queue
from app.services.calculator_adapter import CalculatorRegistry
from app.services.calculator_container import ContainerRunner


IDENTIFIER = "independent_angular_law"
PROGRAM = """#!/usr/bin/env python3
import csv, json, math, os, sys
from pathlib import Path

path = Path(sys.argv[1])
assert path.name == "mesh-run.json"
request = json.loads(path.read_text())
assert request["potential"] == [7.0, 0.25, True] and type(request["potential"][2]) is bool
assert request["target"] == [23, 51] and request["energy"] == 2.5
assert os.environ.get("NRV_TEST_HOST_SECRET") is None
assert not Path("/var/run/docker.sock").exists()
assert set(os.listdir("/sys/class/net")) == {"lo"}
try:
    (Path(__file__).parent / "write-test").write_text("no")
except OSError:
    pass
else:
    raise RuntimeError("Package mount is writable")

scale = json.loads((Path(__file__).parent / "coeff.json").read_text())["scale"]
Path("reports").mkdir()
with open("reports/spectrum.tbl", "w", newline="") as output:
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["intensity", "note", "bearing"])
    for angle in [15, 35, 75]:
        writer.writerow([scale * (request["energy"] + (1 + math.cos(math.radians(angle))) * 7), "synthetic", angle])
"""


def _zip(entries):
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        for name, value in entries:
            archive.writestr(name, value)
    return stream.getvalue()


def archive_entries(scale=1, *, identifier=IDENTIFIER):
    manifest = {
        "input": "request.profile.json",
        "output": "result.profile.json",
        "executable_id": "declared_in_index",
        "programs": {"linux": "programs/angle-law"},
        "required_paths": ["programs/coeff.json"],
    }
    inp = {
        "schema_version": "1.0",
        "id": identifier,
        "label": "Independent angular law",
        "tested_version": str(scale),
        "reaction": "elastic_scattering",
        "capabilities": {"projectiles": ["n"], "angle_grid": "calculator"},
        "options": {
            "depth": {
                "type": "number",
                "required": True,
                "label": "Depth",
                "description": "Depth",
                "unit": "MeV",
            },
            "mix": {
                "type": "number",
                "required": False,
                "default": 0.25,
                "label": "Mix",
                "description": "Mix",
            },
            "surface": {
                "type": "boolean",
                "required": False,
                "default": True,
                "label": "Surface",
                "description": "Surface",
            },
        },
        "launch": {
            "kind": "cli",
            "executable_id": "executable_in_profile",
            "delivery": "file",
            "filename": "mesh-run.json",
            "argv": [{"ref": "input_path"}],
        },
        "input": {
            "format": "json",
            "bindings": {
                name: {"source": source}
                for name, source in (
                    ("depth", "options.depth"),
                    ("mix", "options.mix"),
                    ("surface", "options.surface"),
                    ("z", "target.z"),
                    ("a", "target.a"),
                    ("energy", "energy_lab_mev"),
                )
            },
            "body": {
                "potential": [{"$field": field} for field in ("depth", "mix", "surface")],
                "target": [{"$field": "z"}, {"$field": "a"}],
                "energy": {"$field": "energy"},
            },
        },
    }
    out = {
        "schema_version": "1.1",
        "calculator_id": identifier,
        "tested_version": str(scale),
        "source": {"kind": "file", "path": "reports/spectrum.tbl"},
        "selection": {"mode": "whole"},
        "table": {"format": "csv", "header": True, "delimiter": ";"},
        "angle": {"column": {"name": "bearing"}, "unit": "deg", "frame": "LAB"},
        "value": {"column": {"name": "intensity"}, "quantity": "differential_cross_section", "unit": "b/sr"},
        "checks": {"exact_rows": 3, "strictly_increasing_angles": True},
    }
    return {
        "package.json": json.dumps(manifest),
        "request.profile.json": json.dumps(inp),
        "result.profile.json": json.dumps(out),
        "programs/angle-law": PROGRAM,
        "programs/coeff.json": json.dumps({"scale": scale}),
    }


def example_zip(scale=1, *, identifier=IDENTIFIER):
    return _zip(archive_entries(scale, identifier=identifier).items())


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(packages, "PACKAGES_ROOT", tmp_path / "calculator_packages")
    monkeypatch.delenv("NRV_CALCULATOR_REGISTRY", raising=False)
    monkeypatch.setenv("NRV_CALCULATOR_IMPORT", "local")
    monkeypatch.setattr(ContainerRunner, "configured", classmethod(lambda cls: cls("test-image", "amd64")))
    monkeypatch.setattr(ContainerRunner, "verify", lambda _: None)
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 9000))


def upload(client, payload, *replace):
    return client.post(
        "/api/optical/calculators/import",
        content=payload,
        params=[("filename", "test.zip"), *(("replace", value) for value in replace)],
        headers={"Content-Type": "application/zip"},
    )


def test_import_publishes_only_valid_profiles(store):
    invalid = archive_entries(identifier="missing_output")
    del invalid["result.profile.json"]
    wrapped = _zip([("folder/" + k, v) for k, v in archive_entries().items()])
    bundle = _zip(
        [
            ("calculators/good.zip", wrapped),
            ("calculators/missing.zip", _zip(invalid.items())),
            ("calculators/damaged.zip", b"broken"),
        ]
    )
    result = upload(store, bundle).json()
    assert result["bundle"]
    assert {item["file"]: item["status"] for item in result["items"]} == {
        "good.zip": "added",
        "missing.zip": "rejected",
        "damaged.zip": "rejected",
    }
    assert store.get("/api/optical/calculators").json()["items"][0]["id"] == IDENTIFIER
    assert {profile.input["id"] for profile in CalculatorRegistry().profiles.values()} == {IDENTIFIER}
    assert not list(packages.PACKAGES_ROOT.glob("stage-*"))


def test_conflict_confirmation_retains_prior_revision(store):
    first = example_zip()
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(
            pool.map(lambda data: upload(store, data).json()["items"][0]["status"], [first, first])
        )
    assert sorted(outcomes) == ["added", "already_added"]
    old = CalculatorRegistry().get(IDENTIFIER)
    next_zip = example_zip(2)
    conflict = upload(store, next_zip).json()["items"][0]
    assert conflict["status"] == "conflict"
    assert CalculatorRegistry().get(IDENTIFIER).revision == old.revision
    assert upload(store, next_zip, conflict["approval"]).json()["items"][0]["status"] == "updated"
    registry = CalculatorRegistry()
    assert registry.get(IDENTIFIER).input["tested_version"] == "2"
    assert registry.get(IDENTIFIER, old.revision).input["tested_version"] == "1"
    stale = upload(store, example_zip(3), conflict["approval"]).json()["items"][0]
    assert stale["status"] == "conflict"


def test_reject_wrong_platform_and_missing_runtime(store, monkeypatch):
    entries = archive_entries()
    manifest = json.loads(entries["package.json"])
    manifest["programs"] = {"windows": "test.exe"}
    entries["package.json"] = json.dumps(manifest)
    item = upload(store, _zip(entries.items())).json()["items"][0]
    assert item["status"] == "rejected" and "Linux" in item["reason"]
    monkeypatch.undo()
    monkeypatch.setenv("NRV_CALCULATOR_IMPORT", "local")
    monkeypatch.delenv("NRV_CALCULATOR_IMAGE", raising=False)
    response = upload(store, example_zip())
    assert response.status_code == 503
    assert "Isolated" in response.json()["detail"]


def test_only_local_operator_can_install_before_reading_upload(store, monkeypatch):
    remote = TestClient(app, base_url="http://127.0.0.1", client=("198.51.100.10", 1234))
    assert upload(remote, example_zip()).status_code == 403
    response = store.post(
        "/api/optical/calculators/import?filename=test.zip",
        content=example_zip(),
        headers={"Content-Type": "application/zip", "Origin": "https://example.test"},
    )
    assert response.status_code == 403
    monkeypatch.delenv("NRV_CALCULATOR_IMPORT")
    assert upload(store, example_zip()).status_code == 403
    assert not packages.PACKAGES_ROOT.exists()


def test_archive_rejects_unsafe_members_and_enforces_shared_budgets(store, monkeypatch):
    bad_entry = ZipInfo("alias")
    bad_entry.create_system = 3
    bad_entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    for extra in [("../outside.txt", b"fixture"), (bad_entry, "safe.txt"), ("PACKAGE.JSON", "{}")]:
        result = upload(store, _zip([*archive_entries().items(), extra]))
        assert result.status_code == 422
    assert not (packages.PACKAGES_ROOT.parent / "outside.txt").exists()
    malformed = upload(store, b"not a zip")
    assert malformed.status_code == 422
    monkeypatch.setattr(packages, "MAX_FILES", 10)
    bundle = _zip([("calculators/a.zip", example_zip()), ("calculators/b.zip", example_zip(2))])
    response = upload(store, bundle)
    assert response.status_code == 422
    assert store.get("/api/optical/calculators").json() == {"items": []}
    monkeypatch.setattr(packages, "MAX_UPLOAD_BYTES", 8)
    assert upload(store, example_zip()).status_code == 413


@pytest.mark.skipif(not os.getenv("NRV_CALCULATOR_IMAGE"), reason="requires the local isolated runner image")
def test_unknown_package_runs_in_the_queued_container(tmp_path, monkeypatch):
    monkeypatch.setenv("NRV_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setenv("NRV_CALCULATOR_IMPORT", "local")
    monkeypatch.setenv("NRV_TEST_HOST_SECRET", "must-stay-on-host")
    monkeypatch.setattr(packages, "PACKAGES_ROOT", tmp_path / "calculator_packages")
    monkeypatch.setattr(job_queue, "JOBS_ROOT", tmp_path / "jobs")
    monkeypatch.setattr(job_queue, "_STOP", Event())
    monkeypatch.setattr(job_queue, "_QUEUE", Queue())
    monkeypatch.setattr(job_queue, "_WORKERS", [])
    payload = {
        "projectile": "n",
        "target": "V-51",
        "energy_mev": 2.5,
        "external_calculator": {"calculator_id": IDENTIFIER, "options": {"depth": 7}},
    }
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 9000)) as client:
        assert upload(client, example_zip()).json()["items"][0]["status"] == "added"
        direct = client.post("/api/optical/calculate?save_run=false", json=payload)
        assert direct.status_code == 422 and "queue" in direct.json()["detail"]

        def run():
            submitted = client.post("/api/jobs", json={"kind": "optical_calculation", "payload": payload})
            assert submitted.status_code == 200
            path = "/api/jobs/" + submitted.json()["id"]
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                job = client.get(path).json()
                if job["status"] in {"completed", "failed", "cancelled"}:
                    return job
                time.sleep(0.1)
            pytest.fail("The queued calculator did not finish")

        job = run()
        assert job["status"] == "completed", job.get("error")
        curve = job["result"]["external_result"]
        assert [point["angle"] for point in curve["points"]] == [15, 35, 75]
        assert curve["points"][1]["value"] == pytest.approx(15.2340643100)
        assert curve["angle"]["frame"] == "LAB"
        assert curve["input"]["profile_revision"] == CalculatorRegistry().get(IDENTIFIER).revision
        monkeypatch.delenv("NRV_CALCULATOR_IMAGE")
        blocked = run()
        assert blocked["status"] == "failed"
        assert blocked["result"] is None and "Isolated" in blocked["error"]


def test_queued_jobs_pin_the_revision_before_an_update(store, monkeypatch):
    assert upload(store, example_zip()).json()["items"][0]["status"] == "added"
    original = CalculatorRegistry().get(IDENTIFIER)
    monkeypatch.setattr(job_queue, "start", lambda: None)
    monkeypatch.setattr(job_queue, "_write", lambda _: None)
    monkeypatch.setattr(job_queue, "_STOP", Event())
    monkeypatch.setattr(job_queue, "_QUEUE", Queue())
    pending = job_queue.submit("optical_calculation", {"external_calculator": {"calculator_id": IDENTIFIER}})
    conflict = upload(store, example_zip(2)).json()["items"][0]
    upload(store, example_zip(2), conflict["approval"]).raise_for_status()
    pinned = pending["payload"]["external_calculator"]["profile_revision"]
    assert pinned == original.revision
    assert CalculatorRegistry().get(IDENTIFIER, pinned).input["tested_version"] == "1"
    assert CalculatorRegistry().get(IDENTIFIER).input["tested_version"] == "2"


def prepare_browser_fixtures(pack_path, folder):
    import csv

    folder.mkdir(parents=True, exist_ok=True)
    with ZipFile(pack_path) as bundle:
        for name in ("01_CoH3.zip", "03_JSON_CSV.zip"):
            (folder / name).write_bytes(bundle.read("calculators/" + name))
    with ZipFile(folder / "01_CoH3.zip") as coh:
        file = next(f for f in coh.namelist() if f.endswith("/01_1MeV/CoHAngularDistribution.dat"))
        expected = [
            [float(v) for v in line.split()[:2]]
            for line in coh.read(file).decode().splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        (folder / "coh-reference.json").write_text(json.dumps(expected), encoding="utf-8")
    with ZipFile(folder / "03_JSON_CSV.zip") as demo:
        file = next(f for f in demo.namelist() if f.endswith("/01_neutron/elastic.csv"))
        rows = csv.DictReader(demo.read(file).decode().splitlines(), delimiter=";")
        expected = [[float(row["theta_lab"]), float(row["test_value"])] for row in rows]
        (folder / "demo-reference.json").write_text(json.dumps(expected), encoding="utf-8")
    (folder / "independent.zip").write_bytes(example_zip())
    (folder / "independent-v2.zip").write_bytes(example_zip(2))


if __name__ == "__main__":
    from pathlib import Path
    import sys

    prepare_browser_fixtures(Path(sys.argv[1]), Path(sys.argv[2]))
