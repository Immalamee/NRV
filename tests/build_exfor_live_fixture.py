"""Build a standalone angular calculator. It has no experimental data or network code."""

import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


archive = Path(sys.argv[1])
stress = "--stress" in sys.argv[2:]
short = "--short" in sys.argv[2:]
revision = "2" if "--revision" in sys.argv[2:] else "1"
archive.parent.mkdir(parents=True, exist_ok=True)
with ZipFile("frontend/calculator-profile-template.zip") as template:
    package, inp, out = [
        json.loads(template.read(f"parameters/{name}.json")) for name in ("package", "input", "output")
    ]

name = "legendre_angular_stress" if stress else "legendre_angular_short" if short else "legendre_angular_demo"
package.update(
    executable_id=name, input="input.json", output="output.json", programs={"linux": "bin/angular"}
)
inp.update(
    id=name,
    label="Angular expansion",
    tested_version=revision,
    schema_version="1.1",
    options={
        key: {
            "type": "number",
            "label": key.capitalize(),
            "description": key.capitalize(),
            "unit": unit,
            "required": True,
            "min": lo,
            "max": hi,
        }
        for key, unit, lo, hi in (
            ("scale", "mb/sr", 1, 2000),
            ("anisotropy", "1", -2, 4),
            ("limit_factor", "1", 0, 1),
            ("anisotropy_limit", "1", 0, 100),
        )
    },
)
inp["options"]["anisotropy_limit"]["precision"] = 5
inp["launch"]["executable_id"] = name
inp["launch"].update(
    delivery="file", filename="native-input.json", argv=[{"ref": "input_path"}, {"field": "energy"}]
)
inp["capabilities"]["projectiles"] = ["n"]
inp["input"] = {
    "format": "json",
    "bindings": {key: {"source": "options." + key} for key in inp["options"]}
    | {"energy": {"source": "energy_lab_mev"}, "target_a": {"source": "target.a"}},
    "body": {
        "reaction": [{"$field": "target_a"}, {"$field": "energy"}],
        "model": {key: {"$field": key} for key in inp["options"]},
    },
}
inp["agent"] = {
    "mode": "parameters",
    "operations": {"scale": ["read", "scan", "fit"], "anisotropy": ["read", "scan", "fit"]},
    "fixed": {"limit_factor": 0.02},
    "derived": {"anisotropy_limit": {"op": "product", "operands": ["scale", "limit_factor"]}},
    "constraints": [{"left": "anisotropy", "op": "le", "right": "anisotropy_limit"}],
    "vary": {"scale": {"min": 1, "max": 2000, "step": 1}, "anisotropy": {"min": -2, "max": 4, "step": 0.02}},
    "starts": [
        {"id": "isotropic", "label": "Isotropic start", "options": {"scale": 35, "anisotropy": 0.0}},
        {"id": "forward", "label": "Forward start", "options": {"scale": 90, "anisotropy": 0.4}},
    ],
}
out.update(calculator_id=name, tested_version=revision, schema_version="1.2")
out["checks"] = {"min_rows": 181, "strictly_increasing_angles": True}
if short:
    out["checks"]["min_rows"] = 10
out["table"] = {
    "format": "json",
    "header": False,
    "path": "/curves",
    "match": {
        "energy": {"request": "energy_lab_mev"},
        "mass": {"request": "target.a"},
        "kind": {"value": "elastic"},
    },
    "rows_path": "/points",
}
out["angle"]["column"], out["value"]["column"] = {"name": "angle"}, {"name": "value"}
out["additional_tables"] = [
    {
        "id": "radial",
        "label": "Rebuilt radial table",
        "path": "/radial",
        "columns": [
            {"field": "radius", "label": "Radius", "unit": "fm"},
            {"field": "coefficient", "label": "Coefficient", "unit": "mb/sr"},
        ],
    }
]
package["required_paths"] = ["resources/radial.tsv", "resources/weights.tsv"]
if stress:
    inp["options"]["dormant"] = {
        "type": "number",
        "unit": "1",
        "label": "Dormant",
        "description": "Sensitivity control",
        "required": True,
        "min": -1,
        "max": 1,
        "default": 0,
        "precision": 1,
    }
    inp["input"]["bindings"]["dormant"] = {"source": "options.dormant"}
    inp["input"]["body"]["model"]["dormant"] = {"$field": "dormant"}
    inp["agent"]["vary"]["dormant"] = {"min": -1, "max": 1, "step": 0.001}
    inp["agent"]["starts"] = [
        {"id": "native_error", "label": "Unavailable start", "options": {"scale": 12, "anisotropy": 0}},
        {"id": "active", "label": "Active baseline", "options": {"scale": 71, "anisotropy": 0.4}},
        {"id": "limited", "label": "Hard bound", "options": {"scale": 80, "anisotropy": 0.0}},
    ]
    inp["options"]["scale"]["max"] = inp["agent"]["vary"]["scale"]["max"] = 80
    out["checks"]["min_rows"] = 40
else:
    key = "degenerate_offset"
    inp["options"][key] = {
        "type": "number",
        "unit": "mb/sr",
        "label": "Offset",
        "description": "Identifiability control",
        "required": True,
        "min": -5,
        "max": 5,
        "default": 0,
    }
    inp["input"]["bindings"][key] = {"source": "options." + key}
    inp["input"]["body"]["model"][key] = {"$field": key}
    inp["agent"]["vary"][key] = {"min": -5, "max": 5, "step": 0.03}
with ZipFile(archive, "w", ZIP_DEFLATED) as result:
    for path, data in (("package.json", package), ("input.json", inp), ("output.json", out)):
        result.writestr(path, json.dumps(data))
    result.writestr("controls/ignored.csv", "angle,value,error\n10,999999,1\n90,999999,1\n")
    result.writestr("resources/radial.tsv", "\n".join(f"{r}\t1" for r in range(7)))
    result.writestr("resources/weights.tsv", "\n".join("1" for _ in range(7)))
    script = """#!/usr/bin/env python3
import json
import math
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text())
options, (mass, energy) = data["model"], data["reaction"]
assert float(sys.argv[2]) == energy
assert options["anisotropy"] <= options["anisotropy_limit"]
basis = [{"angle": angle, "cosine": math.cos(math.radians(angle))} for angle in range(181)]
amplitude = options["scale"] + options.get("degenerate_offset", 0)
resources = Path(__file__).resolve().parents[1] / "resources"
radial = [line.split() for line in (resources / "radial.tsv").read_text().splitlines()]
weights = list(map(float, (resources / "weights.tsv").read_text().splitlines()))
table = [{"radius": float(radius), "coefficient": amplitude * float(shape)} for radius, shape in radial]
native_table = Path("trial-potential.json")
native_table.write_text(json.dumps(table))
table = json.loads(native_table.read_text())
amplitude = sum(weight * point["coefficient"] for weight, point in zip(weights, table)) / sum(weights)
points = [{"angle": row["angle"], "value": amplitude * math.exp(options["anisotropy"] * row["cosine"])}
          for row in basis]
if "dormant" in options:
    if options["scale"] == 12:
        sys.exit("unavailable start")
    if 0.415 < options["anisotropy"] < 0.425:
        points = points[:5]
    elif options["anisotropy"] == 0.0:
        points = points[5:-5]
print(json.dumps({"curves": [{"mass": mass, "energy": energy, "kind": "diagnostic", "points": []},
                              {"mass": mass, "energy": energy, "kind": "elastic", "points": points}],
                  "radial": table}))
"""
    if revision != "1":
        script = script.replace("amplitude = ", "amplitude = 1 + ")
    if short:
        script = script.replace('"points": points}],', '"points": points[:12]}],')
    result.writestr("bin/angular", script)
