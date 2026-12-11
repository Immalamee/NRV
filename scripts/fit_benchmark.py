"""Эталон NRV1 строим по данным архива, исполняемые файлы из него не запускаем"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import stat
import zipfile
from pathlib import Path

from app.services.exfor_tables import parse_table

V1 = "9293b32c8524a7f6368d9782151088368162100d178d3d1c924cb1a856385d39"
ROOT = Path(__file__).resolve().parents[1]
EXTRA = {"Ca-40_35.8", "Ni-58_35.2"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_inputs(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        seen = set()
        require(sum(m.file_size for m in archive.infolist()) <= 64 * 1024**2, "archive size")
        for member in archive.infolist():
            name = member.filename
            kind = stat.S_IFMT(member.external_attr >> 16)
            require(
                name == member.orig_filename
                and kind in (0, stat.S_IFREG)
                and name.casefold() not in seen
                and all(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part) for part in name.split("/")),
                f"unsafe member {name}",
            )
            seen.add(name.casefold())
        return {
            n: archive.read(n)
            for n in archive.namelist()
            if re.fullmatch(
                r"raw/[a-f0-9]{40}[.]txt|[A-Za-z0-9_.-]+[.]data|CSV/[A-Za-z0-9_.-]+[.]csv",
                n,
            )
        }


def sigma(value, error, *, percent=False):
    require(
        error is not None and math.isfinite(error) and error > 0,
        "missing or invalid sigma",
    )
    result = abs(value) * error / 100 if percent else error
    require(math.isfinite(result) and result > 0, "invalid absolute error")
    return result


def check_number(actual, expected, label):
    require(
        math.isclose(float(actual), float(expected), rel_tol=1e-10, abs_tol=1e-12),
        f"{label}: {actual} != {expected}",
    )


def records(files, name):
    return list(csv.DictReader(io.StringIO(files["CSV/" + name + ".csv"].decode("utf-8-sig"))))


def series(files, row, raw, native):
    stem = row["reaction"].split()[-1] + "_" + row["energy_lab_MeV"]
    d = json.loads(files[stem + ".data"])
    sha = row["raw_sha256"]
    require(
        sha in raw and sha == d["metadata"]["raw_sha256"],
        f"raw missing or corrupt {stem}",
    )
    table = parse_table(files[raw[sha]].decode("utf8"))
    require(
        d["reaction"] == row["reaction"]
        and d["id"] == row["dataset_id"]
        and table["entry"] == d["source_id"] == row["exfor_id"]
        and d["energy_frame"] == "lab"
        and d["x_unit"] == "deg"
        and table["observable"] == d["observable"] == "differential_cross_section"
        and table["units"] == d["y_unit"] == "mb/sr"
        and table["angle_frame"] == table["value_frame"] == d["angle_frame"] == d["value_frame"] == "cm",
        f"identity, units or frame {stem}",
    )
    for energy in (d["energy_mev"], table["energy_mev"]):
        check_number(energy, row["energy_lab_MeV"], stem)
    extra = stem in EXTRA
    require(row["sigma_source"] == ("assumed_8pct" if extra else "EXFOR"), stem)
    points = []
    terms = {"initial": [], "final": []}
    for ref, p, source in zip(records(files, "p_" + stem), d["points"], table["points"], strict=True):
        label = f"{stem}/{p['id']}"
        require(ref["dataset_id"] == d["id"] and ref["exfor_id"] == d["source_id"], label)
        for key, column in (
            ("angle_deg", "angle_cm_deg"),
            ("value", "experiment_mb_sr"),
            ("uncertainty", "reported_sigma_mb_sr"),
        ):
            check_number(p[key], source[key], label)
            check_number(ref[column] or 0, source[key], label)
        require(not points or p["angle_deg"] >= points[-1]["angle_deg"], label)
        require(not extra or source["uncertainty"] == 0, label)
        error = sigma(p["value"], 8 if extra else source["uncertainty"], percent=extra)
        check_number(error, ref["used_sigma_mb_sr"], label)
        for stage, contributions in terms.items():
            contributions.append(((float(ref[stage + "_mb_sr"]) - p["value"]) / error) ** 2)
        check_number(terms["final"][-1], ref["chi2_point"], label)
        points.append(
            dict(
                point_id=p["id"],
                angle_deg=p["angle_deg"],
                value=p["value"],
                reported_sigma=p["uncertainty"] or None,
                sigma=error,
                chi2_initial=terms["initial"][-1],
                chi2_final=terms["final"][-1],
            )
        )
    require(len({p["point_id"] for p in points}) == len(points) == int(row["N"]), stem)
    for stage, contributions in terms.items():
        total = math.fsum(contributions)
        check_number(total, row["chi2_" + stage], f"{stem}/{stage}: {contributions}")
        per_point = "chi2_per_point" if stage == "final" else "chi2_initial_per_point"
        check_number(total / len(points), row[per_point], stem)
    (grid,) = [
        n
        for n in native
        if n["stage"] == "initial"
        and n["exfor_id"] == d["source_id"]
        and n["energy_lab_MeV"] == row["energy_lab_MeV"]
    ]
    return dict(
        key=[d[k] for k in ("source", "source_id", "energy_mev", "energy_frame", "observable")],
        id=d["id"],
        raw=raw[sha],
        raw_sha256=sha,
        reaction=d["reaction"],
        points=points,
        angle_range=[points[0]["angle_deg"], points[-1]["angle_deg"]],
        frame="cm",
        unit="mb/sr",
        normalization=1,
        sigma_source=row["sigma_source"],
        split="supplemental" if extra else "test",
        start={k[8:]: v for k, v in row.items() if k.startswith("initial_") and v},
        native_start=grid,
        omp=row["OMP"],
        candidates=row["OMP_candidates"].split("|"),
        reference_chi2_N=float(row["chi2_per_point"]),
        binary=row["binary_sha256"],
    )


def prepare(archive, out):
    blob = archive.read_bytes()
    files = read_inputs(blob)
    require(digest(blob) == V1, "archive checksum")
    raw = {digest(data): name for name, data in files.items() if name.startswith("raw/")}
    native = records(files, "native_inputs")
    items = [series(files, row, raw, native) for row in records(files, "summary")]
    require(len(records(files, "attempts")) == 154, "attempt count")
    require(
        sum(s["decision"] == "fit_accepted" for s in records(files, "summary")) == 3,
        "accepted count",
    )
    require(len({tuple(i["key"]) for i in items}) == 9, "series keys")
    for group, n, size in (("test", 7, 425), ("supplemental", 2, 77)):
        subset = [i for i in items if i["split"] == group]
        require(len(subset) == n and sum(len(i["points"]) for i in subset) == size, group)
    manifest = dict(
        version=1,
        archive_sha256=V1,
        files={n: digest(b) for n, b in files.items()},
        scenarios=["fixed_start_same_kernel", "auto_same_candidates"],
        series=items,
        splits=dict(
            train=[],
            validation=[],
            test=[i["id"] for i in items if i["split"] == "test"],
            supplemental=[i["id"] for i in items if i["split"] == "supplemental"],
        ),
    )
    payload = json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)
    require(out.resolve().is_relative_to(ROOT), "output outside DEV")
    out.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        dest = out / V1 / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    (out / "manifest.json").write_text(payload, encoding="utf8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["prepare", "run", "compare"])
    for key in ["archive", "manifest", "criteria", "results"]:
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.archive, args.out)
    else:
        from scripts import fit_runs

        require(args.out.resolve().is_relative_to(ROOT), "output outside DEV")
        if args.command == "run":
            fit_runs.run(args.manifest, args.criteria, args.out)
        else:
            fit_runs.compare(args.results, args.criteria, args.out)
