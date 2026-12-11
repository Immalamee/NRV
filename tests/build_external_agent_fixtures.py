"""Build acceptance ZIPs using the public template and separately compiled programs."""

from copy import copy
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED


def dataset(title, projectile, target, energy, values, *, ratio=False):
    return {
        "title": title,
        "projectile": projectile,
        "target": target,
        "reaction_type": "elastic",
        "energy_mev": energy,
        "energy_frame": "lab",
        "x_unit": "deg",
        "angle_frame": "cm",
        "value_frame": "cm",
        "observable": "differential_cross_section_ratio_to_rutherford"
        if ratio
        else "differential_cross_section",
        "y_unit": "1" if ratio else "mb/sr",
        "points": [
            {"angle_deg": x, "value": y, "uncertainty": max(0.03 * abs(y), 0.0001)} for x, y in values
        ],
    }


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def pack_new(dest, mode, identifier, program, output_name, field, starts):
    with ZipFile("frontend/calculator-profile-template.zip") as template:
        manifest, inp, out = [
            json.loads(template.read(mode + "/" + name))
            for name in ("package.json", "input.json", "output.json")
        ]
    option = next(iter(inp["options"].values()))
    inp.update(id=identifier, label=identifier, options={field: option})
    inp["launch"]["executable_id"] = "run_" + identifier
    inp["input"]["bindings"]["value"]["source"] = "options." + field
    inp["agent"]["starts"] = [
        {"id": f"set_{i}", "label": f"Set {i}", "options": {field: value}}
        for i, value in enumerate(starts, 1)
    ]
    if mode == "parameters":
        inp["agent"]["vary"] = {field: {"min": 1.0, "max": 7.0, "step": 0.04}}
        option.update(label="Coupling strength", default=starts[0], required=False)
    else:
        option.update(label="Optical preset", choices=starts, default=starts[0], required=False)
    out.update(calculator_id=identifier, source={"kind": "file", "path": output_name})
    out["table"] = {"format": "csv", "header": True, "delimiter": ";" if mode == "parameters" else ","}
    out["angle"]["column"] = {"name": "bearing"}
    out["value"]["column"] = {"name": "intensity" if mode == "parameters" else "signal"}
    manifest["programs"]["linux"] = "bin/" + program
    with ZipFile(dest / (identifier + ".zip"), "w", ZIP_DEFLATED) as result:
        for name, body in (("package.json", manifest), ("input.json", inp), ("output.json", out)):
            result.writestr(name, json.dumps(body, ensure_ascii=False))
        result.write(dest / program, manifest["programs"]["linux"])


def prepare(dest, test_pack):
    pack_new(
        dest,
        "parameters",
        "unseen_azimuth_v2",
        "azimuth-engine",
        "observations.scv",
        "surface_coupling",
        [2.1, 3.0],
    )
    pack_new(
        dest,
        "named",
        "unseen_glass_catalog",
        "catalog-engine",
        "variant-table.txt",
        "material_id",
        ["sand", "glass"],
    )
    energy, target = 7.25, 4.36
    values = []
    for angle in range(10, 171, 5):
        c = math.cos(math.radians(angle))
        values.append((angle, (energy + 1) * (2 + target * (1 + 0.55 * c) + 0.13 * target**2 * c**2)))
    save_json(
        dest / "independent_observation.json",
        dataset("Independent synthetic observations", "p", "V-51", energy, values),
    )

    with ZipFile(test_pack) as outer:
        (dest / "legacy-coh-control.zip").write_bytes(outer.read("calculators/01_CoH3.zip"))
        with ZipFile(dest / "legacy-coh-control.zip") as coh:
            reference = next(
                name for name in coh.namelist() if name.endswith("/01_1MeV/CoHAngularDistribution.dat")
            )
            points = [
                tuple(map(float, line.split()[:2]))
                for line in coh.read(reference).decode().splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            ]
            save_json(dest / "coh_observation.json", dataset("CoH3 reference", "n", "V-51", 1.0, points))
        with ZipFile(BytesIO(outer.read("calculators/02_FRESCO.zip"))) as fresco:
            names = fresco.namelist()
            find = lambda tail: next(name for name in names if name.endswith("/" + tail))
            settings = json.loads(fresco.read(find("fresco.input.json")))
            start = json.loads(fresco.read(find("01_27p9MeV/request.json")))
            settings["agent"] = {
                "mode": "parameters",
                "starts": [
                    {"id": f"start_{i}", "label": f"Seed {i}", "options": start["options"] | {"imag_v": w}}
                    for i, w in enumerate((3.5, 3.8), 1)
                ],
                "vary": {"imag_v": {"min": 2.5, "max": 5.5, "step": 0.04}},
            }
            with ZipFile(dest / "fresco-agent-control.zip", "w", ZIP_DEFLATED) as result:
                for name in names:
                    info = fresco.getinfo(name)
                    if not info.is_dir():
                        result.writestr(
                            copy(info),
                            json.dumps(settings).encode()
                            if name == find("fresco.input.json")
                            else fresco.read(name),
                        )
            values = []
            for line in fresco.read(find("03_changed_potential/fort.16")).decode().splitlines():
                fields = line.split()
                try:
                    angle, value = map(float, fields[:2])
                except ValueError:
                    continue
                if 12 <= angle <= 150:
                    values.append((angle, value))
            assert len(values) == 70
            save_json(
                dest / "fresco_observation.json",
                dataset("FRESCO withheld reference", "p", "Cd-112", 27.9, values, ratio=True),
            )


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
