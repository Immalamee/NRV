"""Build independent acceptance packages and reference curves from the public template."""

from copy import deepcopy
from csv import DictWriter
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile
import json

from build_external_agent_fixtures import dataset, save_json


ANGLES = [20, 40, 60, 80, 100]
PROGRAM = """#!/usr/bin/env python3
import json
import sys
import time

p = json.load(sys.stdin)
print("received:", p, file=sys.stderr)
branch = p.get("branch", "normal")
if branch == "broken":
    sys.exit("probe intentionally failed")
if p.get("delay"):
    time.sleep(p["delay"])
stream = sys.stdout
for t, angle in enumerate([20, 40, 60, 80, 100], 1):
    shape = p.get("shape_factor", 1.75)
    if branch == "offset":
        # На границе получается 1,74 при пороге 1,75
        shape = 1.62 + 0.06 * shape
    print(angle, 1 + shape * t + p.get("offset", 0), file=stream)
"""


def option(kind, **fields):
    return {
        "label": fields.pop("label", kind),
        "description": "Fixture option",
        "type": kind,
        "required": "default" not in fields,
        **fields,
    }


def seed(name, **options):
    return {"id": name, "label": name, "options": options}


def save_series(dest, name, frame):
    save_json(dest / f"{name}.json", frame)
    with (dest / f"{name}.csv").open("w", encoding="utf-8", newline="") as stream:
        for key in (
            "title",
            "projectile",
            "target",
            "energy_mev",
            "energy_frame",
            "angle_frame",
            "value_frame",
            "observable",
            "y_unit",
        ):
            stream.write(f"# {key}: {frame[key]}\n")
        writer = DictWriter(stream, fieldnames=["angle_deg", "value", "uncertainty"])
        writer.writeheader()
        writer.writerows(frame["points"])


def pack(dest, template, identifier, options, agent, *, archive=None, version="1", extras=None):
    manifest, profile, output = deepcopy(template)
    manifest["executable_id"] = identifier
    profile.update(id=identifier, label=identifier, tested_version=version, options=options, agent=agent)
    profile["launch"]["executable_id"] = identifier
    sources = {key: f"options.{key}" for key in options} | {
        "energy": "energy_lab_mev",
        "cm": "energy_cm_mev",
        "projectile_a": "projectile.a",
        "target_a": "target.a",
        "target_z": "target.z",
        "target_n": "target.n",
    }
    profile["input"] = {
        "format": "json",
        "bindings": {key: {"source": value} for key, value in sources.items()},
        "body": {key: {"$field": key} for key in sources},
    }
    output.update(calculator_id=identifier, tested_version=version)
    if identifier == "shape_fixture":
        manifest.update(
            input="incoming-shape.json",
            output="outgoing-shape.json",
            programs={"linux": "bin/integrate-shapes"},
        )
        output["source"] = {"kind": "file", "path": "samples.table"}
        program = PROGRAM.replace("stream = sys.stdout", "stream = open('samples.table', 'w')")
    else:
        program = PROGRAM
    with ZipFile(dest / (archive or identifier + ".zip"), "w", ZIP_DEFLATED) as z:
        for name, value in (
            ("package.json", manifest),
            (manifest["input"], profile),
            (manifest["output"], output),
        ):
            z.writestr(name, json.dumps(value))
        z.writestr(manifest["programs"]["linux"], program)
        for name, value in (extras or {}).items():
            z.writestr(name, json.dumps(value))


def build(dest, original_pack):
    dest.mkdir(parents=True, exist_ok=True)
    with ZipFile("frontend/calculator-profile-template.zip") as template:
        profile = [
            json.loads(template.read("parameters/" + name))
            for name in ("package.json", "input.json", "output.json")
        ]
    shape = option("number", label="Shape factor", unit="1", precision=4, min=0, max=2)
    rule = {"min": 0, "max": 2, "step": 0.03, "initial_span": 0.2}
    fit = {
        "mode": "parameters",
        "fixed": {"constant_gain": 2},
        "vary": {"shape_factor": rule},
        "starts": [seed("low", shape_factor=0.5), seed("mid", shape_factor=1)],
    }
    pack(dest, profile, "shape_fixture", {"shape_factor": shape, "constant_gain": option("integer")}, fit)
    branch = option("string", choices=["normal", "offset", "broken"])
    pack(
        dest,
        profile,
        "boundary_fixture",
        {"shape_factor": shape, "branch": branch},
        {
            "mode": "parameters",
            "vary": fit["vary"],
            "starts": [
                seed("offset", shape_factor=0.5, branch="offset"),
                seed("normal", shape_factor=0.5, branch="normal"),
                seed("broken", shape_factor=0.5, branch="broken"),
            ],
        },
    )
    preset = option("string", choices=["normal", "offset"])
    pack(
        dest,
        profile,
        "named_fixture",
        {"branch": preset},
        {"mode": "named", "discrete": {"branch": ["normal", "offset"]}},
    )
    pack(
        dest,
        profile,
        "fixed_fixture",
        {"constant_gain": option("integer")},
        {"mode": "fixed", "fixed": {"constant_gain": 2}},
    )
    pack(
        dest, profile, "failure_fixture", {"branch": branch}, {"mode": "fixed", "fixed": {"branch": "broken"}}
    )
    a = {"projectile": "p", "target": {"z": 23, "a": 51}}
    b = {"projectile": "p", "target": {"z": 48, "a": 112}}
    scoped = {
        "mode": "parameters",
        "applicability": [a, b],
        "vary": {"shape_factor": rule},
        "physical": {"depth": "woods_saxon_volume_real_depth_mev"},
        "starts": [seed("primary", shape_factor=0.5), seed("secondary", shape_factor=1)],
        "sources": {
            "depth": [{"when": {**b, "energy_lab_min_mev": 29}, "value": 42}],
            "portable": [{"example": {"file": "examples/a.json", "pointer": "/portable", "portable": True}}],
            "scoped": [
                {"when": a, "example": {"file": "examples/a.json", "pointer": "/a_only", "portable": False}},
                {"value": 3},
            ],
            "neutrons": [{"request": "target.n"}],
        },
    }
    mapped_depth = option("number", unit="MeV", min=1, max=80, default=43)
    scope_options = {
        "shape_factor": shape,
        "depth": mapped_depth,
        "portable": option("integer"),
        "scoped": option("integer"),
        "neutrons": option("integer"),
    }
    pack(
        dest,
        profile,
        "scoped_fixture",
        scope_options,
        scoped,
        extras={"examples/a.json": {"portable": 7, "a_only": 9}},
    )
    for version, offset in (("1", 0), ("2", 0.125)):
        pack(
            dest,
            profile,
            "slow_fixture",
            {
                "shape_factor": shape,
                "constant_gain": option("integer"),
                "offset": option("number"),
                "delay": option("number"),
            },
            fit | {"fixed": {"constant_gain": 2, "offset": offset, "delay": 0.35}},
            archive=f"slow-{version}.zip",
            version=version,
        )
    pack(dest, profile, "missing_source", {"constant_gain": option("integer")}, {"mode": "fixed"})
    pack(
        dest,
        profile,
        "missing_file",
        {"constant_gain": option("integer")},
        {
            "mode": "fixed",
            "sources": {
                "constant_gain": [{"example": {"file": "missing.json", "pointer": "/gain", "portable": True}}]
            },
        },
    )
    pack(
        dest,
        profile,
        "bad_bounds",
        {"shape_factor": shape},
        {
            "mode": "parameters",
            "starts": [seed("base", shape_factor=1)],
            "vary": {"shape_factor": rule | {"min": 1.8, "max": 1.2}},
        },
    )
    for name, title, target, energy, factor in (
        ("shape", "Universal shape, five points", "V-51", 7.25, 1.75),
        ("other", "Alternate series, five points", "V-51", 7.25, 1.52),
        ("hard", "Minimum beyond hard bound", "V-51", 7.25, 2.4),
        ("scope-b", "Cadmium scope B", "Cd-112", 27.9, 1.75),
        ("different-energy", "Cadmium at 26 MeV", "Cd-112", 26, 1.75),
    ):
        frame = dataset(
            title, "p", target, energy, [(angle, 1 + factor * t) for t, angle in enumerate(ANGLES, 1)]
        )
        if name != "hard":
            for point in frame["points"]:
                point["uncertainty"] = 0.05
        save_series(dest, name, frame)
    with ZipFile(original_pack) as z:
        for part in ("01_CoH3.zip", "02_FRESCO.zip"):
            (dest / part).write_bytes(z.read("calculators/" + part))
        with ZipFile(dest / "02_FRESCO.zip") as f:
            reference = next(name for name in f.namelist() if name.endswith("/03_changed_potential/fort.16"))
            points = []
            for line in f.read(reference).decode().splitlines():
                try:
                    angle, value = map(float, line.split()[:2])
                except ValueError:
                    continue
                if 12 <= angle <= 150:
                    points.append((angle, value))
            assert len(points) == 70
            save_series(
                dest,
                "fresco",
                dataset("FRESCO independent reference", "p", "Cd-112", 27.9, points, ratio=True),
            )
        with ZipFile(dest / "01_CoH3.zip") as coh:
            reference = next(
                name for name in coh.namelist() if name.endswith("/01_1MeV/CoHAngularDistribution.dat")
            )
            points = [
                tuple(map(float, s.split()[:2]))
                for s in coh.read(reference).decode().splitlines()
                if s.strip() and not s.lstrip().startswith("#")
            ]
            assert len(points) == 180
            save_series(dest, "coh", dataset("CoH3 independent reference", "n", "V-51", 1, points))


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
