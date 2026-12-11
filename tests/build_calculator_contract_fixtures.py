"""Use the published template to assemble independent calculator acceptance cases."""

from copy import deepcopy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import argparse
import json
import math

from build_external_agent_fixtures import dataset
from build_universal_solver_fixtures import option, save_series, seed


STDIN = """#!/usr/bin/env python3
import json, sys, time
d = json.load(sys.stdin)
print(json.dumps(d), file=sys.stderr)
"""
ANGULAR_GRID = {
    "default": {"start": 15, "stop": 135, "step": 15},
    "min_angle": 5,
    "max_angle": 175,
    "min_step": 5,
    "max_step": 40,
    "max_points": 45,
    "end": "inclusive",
    "exclusive_edges": True,
}


def build(folder, prefix, pack, goal=3.26, boundary_goal=1.75):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "expected.json").write_text(
        json.dumps({"surface_gain": goal, "tolerance": 0.015, "boundary_goal": boundary_goal}),
        encoding="utf-8",
    )
    with ZipFile("frontend/calculator-profile-template.zip") as template:
        base = tuple(
            json.loads(template.read("parameters/" + name + ".json"))
            for name in ("package", "input", "output")
        )

    def write(
        name,
        options,
        agent,
        program,
        *,
        bindings=None,
        controls=None,
        output=None,
        files=None,
        v="1",
        label=None,
        text=False,
    ):
        manifest, inp, out = deepcopy(base)
        ident = prefix + "_" + (label or name)
        manifest.update(
            input="native-fields.json",
            output="curve-table.json",
            executable_id=ident,
            programs={"linux": "bin/" + name},
        )
        inp.update(id=ident, label=ident, tested_version=v, options=options)
        if agent:
            inp["agent"] = agent
        else:
            inp.pop("agent", None)
        inp["launch"]["executable_id"] = ident
        inp["capabilities"]["projectiles"] = ["p", "n"]
        keys = {k: {"source": "options." + k} for k in options} | (bindings or {})
        inp["input"] = {"format": "json", "bindings": keys, "body": {k: {"$field": k} for k in keys}}
        if text:
            inp["launch"].update(
                delivery="file", filename="potential-request.dat", argv=[{"ref": "input_path"}]
            )
            inp["input"] = {"format": "text", "bindings": keys, "template": "{{potential_path}}\n"}
        if controls:
            inp["capabilities"].update(angle_grid="requested", requested_grid=controls)
        out.update(calculator_id=ident, tested_version=v)
        out.update(output or {})
        archive = folder / (name + ".zip")
        with ZipFile(archive, "w", ZIP_DEFLATED) as z:
            for path, content in (
                ("package.json", manifest),
                ("native-fields.json", inp),
                ("curve-table.json", out),
            ):
                z.writestr(path, json.dumps(content))
            z.writestr(manifest["programs"]["linux"], program)
            for path, content in (files or {}).items():
                z.writestr(path, content)
        return archive

    # Эти параметры нужны только для эталонной серии
    numeric = option("number", unit="1", min=0, max=6, precision=4)
    rule = {"min": 0, "max": 6, "step": 0.04, "initial_span": 0.5}
    fixed = {"fixed_gain": 2, "enabled": False, "tag": ""}
    options = {
        "surface_gain": numeric,
        "fixed_gain": option("integer"),
        "enabled": option("boolean"),
        "tag": option("string"),
        "label_note": option("string") | {"required": False},
    }
    fit = {
        "mode": "parameters",
        "fixed": fixed,
        "vary": {"surface_gain": rule},
        "starts": [seed("primary", surface_gain=1), seed("secondary", surface_gain=2)],
    }
    code = (
        STDIN
        + """assert d['enabled'] is False and d['tag'] == '' and 'label_note' not in d
if d.get('delay'): time.sleep(d['delay'])
for t in range(1,8):
    print(20*t, d['fixed_gain'] + d['surface_gain']*(1+t/5) + d.get('revision_offset',0))
"""
    )
    optional = {"label_note": {"source": "options.label_note", "omit_if_missing": True}}
    write("numeric", options, fit, code, bindings=optional)
    for version, offset in (("1", 0), ("2", 0.2)):
        slow_opts = options | {"delay": option("number"), "revision_offset": option("number")}
        write(
            "slow_" + version,
            slow_opts,
            fit | {"fixed": fixed | {"delay": 0.35, "revision_offset": offset}},
            code,
            bindings=optional,
            v=version,
            label="slow",
        )

    named_program = """#!/usr/bin/env python3
from pathlib import Path
import sys
p = Path(sys.argv[1]).read_text().strip()
v = float(Path(p).read_text())
print(p, file=sys.stderr)
with open('beam-output.tbl','w') as f:
    print('bearing;counts',file=f)
    for t in range(1,8): print(f'{20*t};{2+v*(1+t/5)}',file=f)
"""
    files = {"sets/red.dat": "1.0", "sets/blue.dat": str(goal)}
    write(
        "named",
        {"potential_path": option("string")},
        {"mode": "named", "discrete": {"potential_path": list(files)}},
        named_program,
        text=True,
        files=files,
        bindings={"potential_path": {"source": "options.potential_path", "package_file": True}},
        output={
            "source": {"kind": "file", "path": "beam-output.tbl"},
            "table": {"format": "csv", "header": True, "delimiter": ";"},
            "angle": {"column": {"name": "bearing"}, "frame": "CM", "unit": "deg"},
            "value": {
                "column": {"name": "counts"},
                "quantity": "differential_cross_section",
                "unit": "mb/sr",
            },
        },
    )
    direct = STDIN + f"for t in range(1,8): print(20*t, 2+{goal!r}*(1+t/5))\n"
    fixed_output = {
        "checks": {
            "exact_rows": 7,
            "strictly_increasing_angles": True,
            "grid": {"start": 20, "step": 20, "absolute_tolerance": 1e-8},
        }
    }
    write(
        "fixed",
        {"marker": option("integer", default=0) | {"required": True}},
        {"mode": "fixed"},
        direct,
        output=fixed_output,
    )
    energy_binding = {"energy": {"source": "energy_lab_mev"}}
    write(
        "broken",
        {},
        {"mode": "fixed"},
        STDIN + "sys.exit('intentional process failure')\n",
        bindings=energy_binding,
    )
    va = {"projectile": "p", "target": {"z": 23, "a": 51}}
    cd = {"projectile": "p", "target": {"z": 48, "a": 112}}
    scopes = {
        "mode": "parameters",
        "applicability": [va, cd],
        "vary": {"surface_gain": rule},
        "physical": {"depth": "woods_saxon_volume_real_depth_mev"},
        "starts": fit["starts"],
        "sources": {
            "depth": [{"when": cd, "value": 42}],
            "portable": [{"example": {"file": "examples/ref.json", "pointer": "/shared", "portable": True}}],
            "scoped": [
                {
                    "when": va,
                    "example": {"file": "examples/ref.json", "pointer": "/scoped", "portable": False},
                },
                {"value": 3},
            ],
            "neutrons": [{"request": "target.n"}],
        },
    }
    write(
        "scoped",
        {
            "surface_gain": numeric,
            "depth": option("number", unit="MeV", min=1, max=85, default=43) | {"required": True},
            "portable": option("integer"),
            "scoped": option("integer"),
            "neutrons": option("integer"),
            "only_default": option("integer", default=17) | {"required": True},
        },
        scopes,
        STDIN + "for t in range(1,8): print(20*t,2+d['surface_gain']*(1+t/5))\n",
        bindings={
            "charge": {"source": "target.z"},
            "mass": {"source": "target.a"},
            "energy": {"source": "energy_lab_mev"},
        },
        files={"examples/ref.json": json.dumps({"shared": 7, "scoped": 9})},
    )
    missing = {"missing_alpha": option("number"), "missing_beta": option("integer")}
    invalid = write("missing", missing, {"mode": "fixed"}, direct)
    write("manual", missing, None, direct)
    write(
        "missing_file",
        {"marker": option("integer")},
        {
            "mode": "fixed",
            "sources": {
                "marker": [{"example": {"file": "absent-seed.json", "pointer": "/value", "portable": True}}]
            },
        },
        direct,
    )
    write(
        "bad_bounds",
        {"surface_gain": numeric},
        {
            "mode": "parameters",
            "starts": fit["starts"],
            "vary": {"surface_gain": rule | {"min": 5, "max": 2}},
        },
        direct,
    )
    write(
        "conditional",
        {"marker": option("integer")},
        {"mode": "fixed", "sources": {"marker": [{"when": va, "value": 0}]}},
        direct,
    )
    good = write("bundle_valid", {}, {"mode": "fixed"}, direct, bindings=energy_binding)
    with ZipFile(folder / "mixed.zip", "w", ZIP_DEFLATED) as z:
        for item in (good, invalid):
            z.write(item, "calculators/" + item.name)

    grid_code = (
        STDIN
        + """n = round((d['last']-d['first'])/d['stride'])+1
for t in range(n-(d['mode']=='short')):
    angle = d['first'] + d['stride']*t + (d['mode']=='shifted')
    print(angle,3+t)
"""
    )
    write(
        "grid",
        {"mode": option("string", choices=["ok", "short", "shifted"], default="ok")},
        {"mode": "fixed"},
        grid_code,
        bindings={
            k: {"source": "angles_cm_deg." + i}
            for k, i in zip(("first", "last", "stride"), ("start", "stop", "step"))
        },
        controls=ANGULAR_GRID,
        output={
            "checks": {"strictly_increasing_angles": True, "requested_grid": {"absolute_tolerance": 1e-7}}
        },
    )

    lab_code = (
        STDIN
        + """for t in range(1,8):
    print(15*t, 8+d['stretch']*(1+t/7))
"""
    )
    write(
        "lab",
        {"stretch": numeric},
        {
            "mode": "parameters",
            "starts": [seed("alpha", stretch=1), seed("beta", stretch=2)],
            "vary": {"stretch": rule},
        },
        lab_code,
        output={
            "angle": {"column": {"position": 1}, "frame": "LAB", "unit": "deg"},
            "value": {
                "column": {"position": 2},
                "quantity": "differential_cross_section",
                "unit": "mb/sr",
                "frame": "LAB",
            },
        },
    )

    boundary_code = (
        STDIN
        + """if d['branch']=='broken': sys.exit('intentional rejected start')
shape = d['shape']
if d['branch']=='offset': shape=1.63+.06*shape
for t in range(1,8):
    print(20*t, 1 + shape*t)
"""
    )
    branch = option("string", choices=["normal", "offset", "broken"])
    write(
        "boundary",
        {
            "shape": option("number", unit="1", precision=4),
            "blur": option("number", unit="1", precision=0),
            "branch": branch,
        },
        {
            "mode": "parameters",
            "vary": {
                "shape": {"min": 0, "max": 2, "step": 0.03, "initial_span": 0.2},
                "blur": {"min": 0, "max": 2, "step": 0.05},
            },
            "starts": [seed(b, shape=0.5, blur=1, branch=b) for b in ("offset", "normal", "broken")],
        },
        boundary_code,
    )

    # Эталон не должен зависеть от проверяемого решателя
    for name, gain in (("numeric", goal), ("other", 2.92)):
        frame = dataset(
            prefix + " " + name, "p", "V-51", 7.25, [(20 * t, 2 + gain * (1 + t / 5)) for t in range(1, 8)]
        )
        save_series(folder, name, frame)
    for name, gain in (("boundary", boundary_goal), ("hard", 2.4)):
        frame = dataset(prefix + " " + name, "p", "V-51", 7.25, [(20 * t, 1 + gain * t) for t in range(1, 8)])
        save_series(folder, name, frame)

    def lab_values(t):
        lab = math.radians(15 * t)
        cm = lab + math.asin(math.sin(lab) / 4)
        jac = abs(1 + math.cos(cm) / 4) / (1 + math.cos(cm) / 2 + 1 / 16) ** 1.5
        return math.degrees(cm), (8 + 3.7 * (1 + t / 7)) * jac / 1000

    lab_pairs = [lab_values(t) for t in range(1, 8)]
    for name, pairs, e, ratio in (
        ("lab", lab_pairs, 11, False),
        ("energy", lab_pairs, 12, False),
        ("ratio", lab_pairs, 11, True),
        ("partial", [(3, 0.02), *lab_pairs[1:5], (156, 0.02)], 11, False),
    ):
        frame = dataset(prefix + " " + name, "p", "He-4", e, pairs, ratio=ratio)
        if ratio:
            frame["observable"] = "differential_cross_section_ratio_to_mott"
        frame["y_unit"] = "1" if ratio else "b/sr"
        for point in frame["points"]:
            point["uncertainty"] = 0.00005
        save_series(folder, name, frame)
    if pack:
        with ZipFile(pack) as z:
            for name in z.namelist():
                if name.startswith("datasets/") and name.endswith(".csv"):
                    (folder / ("pack-" + name.split("/")[-1])).write_bytes(z.read(name))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("folder", type=Path)
    args.add_argument("prefix")
    args.add_argument("--pack", type=Path)
    args.add_argument("--goal", type=float, default=3.26)
    args.add_argument("--boundary-goal", type=float, default=1.75)
    options = args.parse_args()
    build(options.folder, options.prefix, options.pack, options.goal, options.boundary_goal)
