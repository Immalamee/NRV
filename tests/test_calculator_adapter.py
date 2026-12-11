import copy
import hashlib
import json
import os
import sys
from queue import Queue
from threading import Event
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import calculator_adapter as adapter, job_queue


REQUEST = {
    "calculator_id": "test_profile",
    "reaction": "elastic_scattering",
    "projectile": {"kind": "p", "z": 1, "a": 1},
    "target": {"z": 23, "a": 51},
    "energy_lab_mev": 2.5,
    "options": {"depth": 3},
}


def put(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


@pytest.fixture
def registration(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, "RUNS_ROOT", tmp_path / "runs")
    executable = str(Path(sys._base_executable).resolve())
    script = tmp_path / "calculator.py"
    script.write_text(
        """import csv, json, pathlib, sys, time
path, filename, x, y, mode = sys.argv[1:]
request = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
assert request["potential"] == [3, 1.25, True] and type(request["potential"][2]) is bool
assert request["projectile"] == "P" and request["mass"] == 51
energy = request["energy"] / 1000
assert energy in (2.5, 5)
if mode == "timeout":
    time.sleep(20)
if mode == "exit":
    raise SystemExit(4)
if mode == "missing":
    raise SystemExit(0)
with open(filename, "w", newline="") as stream:
    writer = csv.writer(stream, delimiter=";")
    writer.writerow([x, "note", y])
    writer.writerow([0.1, "line 1\\n# line 2", energy])
    if mode != "partial":
        writer.writerow([0.2, ";", "NaN" if mode == "invalid" else energy * 2])
""",
        encoding="utf-8",
    )
    registry = tmp_path / "registry.json"
    monkeypatch.setenv("NRV_CALCULATOR_REGISTRY", str(registry))

    def register(
        identifier="test_profile",
        filename="native.json",
        columns=("angle", "sigma"),
        mode="normal",
        edit=lambda inp, out: None,
    ):
        inp = {
            "schema_version": "1.0",
            "id": identifier,
            "label": "Synthetic test",
            "tested_version": "test",
            "reaction": REQUEST["reaction"],
            "capabilities": {"projectiles": ["p"], "angle_grid": "calculator"},
            "options": {
                "depth": {
                    "label": "Depth",
                    "description": "Depth",
                    "type": "integer",
                    "required": True,
                    "min": 0,
                },
                "radius": {
                    "label": "Radius",
                    "description": "Radius",
                    "type": "number",
                    "required": False,
                    "default": 1.25,
                },
                "surface": {
                    "label": "Surface",
                    "description": "Surface",
                    "type": "boolean",
                    "required": False,
                    "default": True,
                },
            },
            "launch": {
                "kind": "cli",
                "executable_id": "test_executable",
                "delivery": "file",
                "filename": filename,
                "argv": [str(script), {"ref": "input_path"}, "out.csv", *columns, mode],
            },
            "input": {
                "format": "json",
                "bindings": {
                    "depth": {"source": "options.depth"},
                    "radius": {"source": "options.radius"},
                    "surface": {"source": "options.surface"},
                    "projectile": {"source": "projectile.kind", "map": {"p": "P"}},
                    "mass": {"source": "target.a"},
                    "energy": {"source": "energy_lab_mev", "unit": "keV"},
                },
                "body": {
                    "potential": [{"$field": field} for field in ("depth", "radius", "surface")],
                    **{field: {"$field": field} for field in ("projectile", "mass", "energy")},
                },
            },
        }
        out = {
            "schema_version": "1.1",
            "calculator_id": identifier,
            "tested_version": "test",
            "source": {"kind": "file", "path": "out.csv"},
            "selection": {"mode": "whole"},
            "table": {"format": "csv", "header": True, "delimiter": ";", "comment_prefix": "#"},
            "angle": {"column": {"name": columns[0]}, "unit": "rad", "frame": "LAB"},
            "value": {
                "column": {"name": columns[1]},
                "quantity": "differential_cross_section",
                "unit": "b/sr",
            },
            "checks": {"exact_rows": 2, "strictly_increasing_angles": True},
        }
        edit(inp, out)
        put(
            registry,
            {
                "executables": {"test_executable": executable},
                "profiles": [
                    {
                        "input": put(tmp_path / "descriptor-input.json", inp),
                        "output": put(tmp_path / "descriptor-output.json", out),
                        "timeout_seconds": 0.5 if mode == "timeout" else 10,
                    }
                ],
            },
        )
        return adapter.CalculatorRegistry()

    return register


def test_reconfigure_and_run_in_parallel(registration):
    def source_hash():
        return hashlib.sha256(Path(adapter.__file__).read_bytes()).digest()

    before = source_hash()
    registry = registration()
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(registry.calculate, (REQUEST, REQUEST | {"energy_lab_mev": 5}))
    assert a["run_id"] != b["run_id"]
    assert a["points"] == [{"angle": 0.1, "value": 2.5}, {"angle": 0.2, "value": 5}]
    assert b["points"][0]["value"] == 5
    assert a["input"]["options"] == {"depth": 3, "radius": 1.25, "surface": True}
    renamed = registration("other_id", "new-input.json", ("theta_alt", "value_alt"))
    result = renamed.calculate(REQUEST | {"calculator_id": "other_id"})
    assert result["points"] == a["points"]
    assert result["artifacts"]["input"].endswith("/new-input.json")
    assert result["angle"] == {"unit": "rad", "frame": "LAB"}
    assert result["value"]["unit"] == "b/sr"
    assert source_hash() == before


def test_native_rounding_rechecks_option_constraints(registration):
    def edit(inp, _):
        inp["options"]["radius"]["unit"] = "MeV"
        inp["input"]["bindings"]["radius"].update(unit="MeV", precision=1)
        inp["agent"] = {
            "mode": "fixed",
            "fixed": {"depth": 3},
            "constraints": [{"left": "radius", "op": "lt", "right": 1.28}],
        }

    profile = registration(edit=edit).get(REQUEST["calculator_id"])
    request = adapter.CalculatorRequest.model_validate(REQUEST | {"options": {"radius": 1.26}})
    with pytest.raises(adapter.CalculatorError, match="radius: constraint"):
        adapter.prepare_input(profile, request)
    _, native = adapter.prepare_input(profile, request.model_copy(update={"options": {"radius": 1.24}}))
    assert json.loads(native)["potential"] == [3, 1.2, True]


def test_native_integer_conversion_with_rounding(registration):
    def edit(inp, _):
        inp["options"]["depth"]["unit"] = "eV"
        inp["input"]["bindings"]["depth"].update(unit="keV", precision=2)

    profile = registration(edit=edit).get(REQUEST["calculator_id"])
    request = adapter.CalculatorRequest.model_validate(REQUEST | {"options": {"depth": 3000}})
    _, native = adapter.prepare_input(profile, request)
    assert json.loads(native)["potential"][0] == 3


def test_requested_grid_validates_endpoints_and_the_actual_table(registration):
    def edit(inp, out):
        inp["capabilities"].update(
            angle_grid="requested",
            requested_grid={
                "default": {"start": 10, "stop": 30, "step": 10},
                "min_angle": 5,
                "max_angle": 40,
                "min_step": 5,
                "max_step": 20,
                "max_points": 8,
                "end": "inclusive",
                "exclusive_edges": True,
            },
        )
        for field in ("start", "stop", "step"):
            inp["input"]["bindings"][field] = {"source": "angles_cm_deg." + field}
            inp["input"]["body"][field] = {"$field": field}
        out["angle"].update(frame="CM", unit="deg")
        out["checks"] = {"requested_grid": {"absolute_tolerance": 1e-8}, "strictly_increasing_angles": True}

    profile = registration(edit=edit).get(REQUEST["calculator_id"])
    request = adapter.CalculatorRequest.model_validate(REQUEST)
    accepted, _ = adapter.prepare_input(profile, request)
    assert accepted["expected_grid_rows"] == 3
    assert len(adapter.parse_output(profile.output, "angle;sigma\n10;1\n20;2\n30;3", accepted)) == 3
    with pytest.raises(adapter.CalculatorError, match="expected 3"):
        adapter.parse_output(profile.output, "angle;sigma\n10;1\n20;2", accepted)
    with pytest.raises(adapter.CalculatorError, match="differs from the declared grid"):
        adapter.parse_output(profile.output, "angle;sigma\n11;1\n20;2\n30;3", accepted)
    invalid = request.model_copy(update={"angles_cm_deg": adapter.AngleGrid(start=10, stop=30, step=12)})
    with pytest.raises(adapter.CalculatorError, match="step must divide"):
        adapter.prepare_input(profile, invalid)


@pytest.mark.parametrize(
    ("mode", "error"),
    [
        ("timeout", "timed out"),
        ("exit", "code 4"),
        ("missing", "Missing calculator output file"),
        ("partial", "row count"),
        ("invalid", "output row 2"),
    ],
)
def test_bad_process_output(registration, mode, error):
    with pytest.raises(adapter.CalculatorError, match=error):
        registration(mode=mode).calculate(REQUEST)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"calculator_id": "unknown"}, "Unknown calculator profile"),
        ({"options": {}}, "Missing required option"),
        ({"options": {"depth": True}}, "expected integer"),
        ({"options": {"depth": -1}}, "declared range"),
        ({"options": {"depth": 3, "other": 1}}, "Unknown options"),
        ({"projectile": {"kind": "p", "z": 0, "a": 1}}, r"kind and \(Z, A\) disagree"),
        ({"energy_lab_mev": float("inf")}, "finite number"),
    ],
)
def test_reject_request_before_launch(registration, changes, error):
    with pytest.raises(ValueError, match=error):
        registration().calculate(REQUEST | changes)
    assert not adapter.RUNS_ROOT.exists()


def test_registration_validation(registration, tmp_path):
    with pytest.raises(adapter.CalculatorError, match="different calculator IDs"):
        registration(edit=lambda a, b: b.update(calculator_id="different"))
    with pytest.raises(adapter.CalculatorError, match="undeclared source"):
        registration(edit=lambda a, b: a["input"]["bindings"]["depth"].update(source="options.unknown"))
    with pytest.raises(adapter.CalculatorError, match="unknown output schema version"):
        registration(edit=lambda a, b: b.update(schema_version="2.0"))
    with pytest.raises(adapter.CalculatorError, match="unknown launch kind"):
        registration(edit=lambda a, b: a["launch"].update(kind="other"))
    with pytest.raises(adapter.CalculatorError, match="incompatible unit"):
        registration(edit=lambda a, b: a["input"]["bindings"]["energy"].update(unit="rad"))
    registration()
    path = tmp_path / "descriptor-input.json"
    path.write_text(path.read_text(encoding="utf-8").replace("{", '{"id":"repeated",', 1), encoding="utf-8")
    with pytest.raises(adapter.CalculatorError, match="Duplicate JSON key: id"):
        adapter.CalculatorRegistry()


def test_prepare_text_uses_only_declared_fields(registration):
    def edit(inp, out):
        inp["input"].update(format="text", template=" {{ energy }}\r\n{{projectile}}\n")
        inp["input"].pop("body")

    profile = registration(edit=edit).get(REQUEST["calculator_id"])
    _, text = adapter.prepare_input(profile, adapter.CalculatorRequest.model_validate(REQUEST))
    assert text == " 2500.0\r\nP\n"


def test_text_stdin_and_stdout(registration):
    def edit(inp, out):
        launch = inp["launch"]
        launch.pop("filename")
        launch.update(
            delivery="stdin",
            argv=["-c", ('import sys; assert sys.stdin.buffer.read() == b"P 2500.0\\n"; print("1 2\\n2 4")')],
        )
        inp["input"].update(format="text", template="{{projectile}} {{energy}}\n")
        inp["input"].pop("body")
        out.update(source={"kind": "stdout"}, table={"format": "whitespace", "header": False})
        out["angle"]["column"], out["value"]["column"] = {"position": 1}, {"position": 2}

    result = registration(edit=edit).calculate(REQUEST)
    assert result["points"] == [{"angle": 1, "value": 2}, {"angle": 2, "value": 4}]
    assert result["artifacts"]["input"].endswith("/stdin.txt")


def test_running_calculator_can_be_cancelled(registration):
    registry = registration(mode="timeout")
    started = time.monotonic()
    with pytest.raises(InterruptedError, match="cancelled"):
        registry.calculate(REQUEST, cancel=lambda: time.monotonic() - started > 0.15)
    (code_file,) = adapter.RUNS_ROOT.glob("*/exit-code.txt")
    assert int(code_file.read_text()) != 0


def test_marked_table_validation(registration):
    out = copy.deepcopy(registration().get(REQUEST["calculator_id"]).output)
    out.update(
        selection={
            "mode": "single_marked_block",
            "marker": {"line_prefix": "#", "contains_token": "TABLE"},
            "energy_lab_mev": {"token_position": 2, "absolute_tolerance_mev": 1e-8},
            "end_line": "END",
        },
        table={"format": "whitespace", "header": False},
    )
    out["angle"]["column"], out["value"]["column"] = {"position": 1}, {"position": 2}
    out["checks"]["grid"] = {"start": 0.1, "step": 0.1, "absolute_tolerance": 1e-8}
    table = "noise\n# 2.5 TABLE\n0.1 0D0\n0.2 1D0\nEND\nfooter\n"
    assert adapter.parse_output(out, table, REQUEST)[0]["value"] == 0
    for sample, error in [
        (table + "# 2.5 TABLE\n", "marked output block"),
        (table.replace("2.5 TABLE", "2.6 TABLE"), "Output energy"),
        (table.replace("END", "BROKEN"), "terminator"),
        (table.replace("0.2", "0.3"), "declared grid"),
        (table.replace("1D0", "-1"), "Invalid point"),
    ]:
        with pytest.raises(adapter.CalculatorError, match=error):
            adapter.parse_output(out, sample, REQUEST)


def test_optical_http_and_queued_calculation(registration, tmp_path, monkeypatch):
    registration()
    monkeypatch.setattr(job_queue, "JOBS_ROOT", tmp_path / "jobs")
    monkeypatch.setattr(job_queue, "_STOP", Event())
    monkeypatch.setattr(job_queue, "_QUEUE", Queue())
    monkeypatch.setattr(job_queue, "_WORKERS", [])
    payload = {
        "projectile": "p",
        "target": "V-51",
        "energy_mev": 2.5,
        "external_calculator": {"calculator_id": REQUEST["calculator_id"], "options": REQUEST["options"]},
    }
    with TestClient(app) as client:
        assert client.get("/api/optical/calculators").json()["items"][0]["id"] == REQUEST["calculator_id"]
        sync = client.post("/api/optical/calculate?save_run=false", json=payload)
        assert sync.status_code == 200, sync.text
        assert sync.json()["series"] == {
            "angles": [0.1, 0.2],
            "calculated": [2.5, 5],
            "angle_label": "θ (LAB), rad",
            "value_label": "dσ/dΩ, b/sr",
        }

        def submit(request):
            job = client.post("/api/jobs", json={"kind": "optical_calculation", "payload": request})
            assert job.status_code == 200, job.text
            path = "/api/jobs/" + job.json()["id"]
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                job = client.get(path).json()
                if job["status"] in {"completed", "failed", "cancelled"}:
                    return job
                time.sleep(0.1)
            pytest.fail(f"Job did not finish: {job}")

        job = submit(payload)
        assert job["status"] == "completed", job.get("error")
        assert job["result"]["series"] == sync.json()["series"]
        bad = submit(payload | {"external_calculator": {"calculator_id": "unknown"}})
        assert bad["status"] == "failed"
        assert bad["result"] is None
        assert "Unknown calculator profile" in bad["error"]


@pytest.mark.skipif(not os.getenv("NRV_CALCULATOR_TEST_PACK"), reason="requires the calculator test ZIP")
def test_supplied_test_pack(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, "RUNS_ROOT", tmp_path / "runs")
    platform = "windows" if os.name == "nt" else "linux"
    executables, profiles, cases = {}, [], []
    with ZipFile(os.environ["NRV_CALCULATOR_TEST_PACK"]) as pack:
        for index, name in enumerate(sorted(pack.namelist())):
            if not name.startswith("calculators/") or not name.endswith(".zip"):
                continue
            root = tmp_path / str(index)
            with ZipFile(BytesIO(pack.read(name))) as bundle:
                bundle.extractall(root)
            (package_file,) = root.rglob("package.json")
            folder = package_file.parent
            package = json.loads(package_file.read_text(encoding="utf-8"))
            input_path, output_path = folder / package["input"], folder / package["output"]
            inp = json.loads(input_path.read_text(encoding="utf-8"))
            executable = folder / package["programs"][platform]
            if platform == "linux":
                for path in (executable, *(folder / helper for helper in package.get("linux_helpers", []))):
                    path.chmod(path.stat().st_mode | 0o100)
            executables[inp["launch"]["executable_id"]] = str(executable)
            profiles.append({"input": str(input_path), "output": str(output_path)})
            cases.extend((request, package) for request in sorted((folder / "cases").glob("*/request.json")))
    registry = adapter.CalculatorRegistry(
        Path(
            put(
                tmp_path / "registry.json",
                {
                    "executables": executables,
                    "profiles": profiles,
                },
            )
        )
    )
    assert cases
    for request_file, package in cases:
        request = json.loads(request_file.read_text(encoding="utf-8"))
        profile = registry.get(request["calculator_id"])
        if probe := package.get("dependency_probe"):
            sample = request_file.parents[2] / probe["parser_only_sample"]
            assert adapter.parse_output(profile.output, sample.read_text(encoding="utf-8"), request)
            monkeypatch.setenv(probe["empty_directory_environment_variable"], str(tmp_path))
            exit_code = (request_file.parent / "exit-code.txt").read_text().strip()
            with pytest.raises(adapter.CalculatorError, match=f"code {exit_code}"):
                registry.calculate(request)
            continue
        result = registry.calculate(request)
        reference = request_file.parent / profile.output["source"].get("path", "stdout.txt")
        expected = adapter.parse_output(profile.output, reference.read_text(encoding="utf-8"), request)
        assert len(result["points"]) == len(expected)
        for actual, point in zip(result["points"], expected, strict=True):
            assert actual == pytest.approx(point, rel=1e-8, abs=1e-10)
        difference = {
            key: max(
                abs(actual[key] - point[key])
                for actual, point in zip(result["points"], expected, strict=True)
            )
            for key in ("angle", "value")
        }
        print(
            request["calculator_id"],
            request_file.parent.name,
            len(expected),
            result["angle"],
            result["value"],
            "max absolute differences =",
            difference,
        )
