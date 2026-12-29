"""Create the indexed scientific supplement. Never execute the source SQL."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

TARGET = Path(__file__).resolve().parents[1] / "app/reference_data/nuclides.zip"
FIELDS = {
    "spin_t": "jpi hl abundance",
    "levels": "e de pe se t tt tplus tminus pt spin",
    "decmodes": "e t sign_t mode mode_text metastable p err sign",
    "radii": "a r1 dr1 r2 dr2 r3 dr3",
    "moller95": "a bet2 bet3 bet4 bet6 emic mth emicfl mthfl",
    "mq2": "e m q",
    "thermon": "reaction sigma",
    "radalpha": "e_rad",
    "radgamma": "e_rad",
    "radbetam": "e_end_pt",
    "radbetap": "e_end_pt",
    "transition_strength": "lambda e_sign e de bel_sign bel dbel tay_sign tay dtay beta_sign beta dbeta ratio dratio q0 dq0 ewsr1 dewsr1 ewsr2 dewsr2",
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(sql, folder, target=TARGET):
    density = folder / "density-deVries.txt"
    citations = folder / "references-deVries.txt"
    files = [sql, density, citations]
    counts = Counter()
    index = defaultdict(lambda: defaultdict(list))
    refs = dict(
        line.split(maxsplit=1)
        for line in citations.read_text(encoding="latin1").splitlines()[1:]
        if len(line.split(maxsplit=1)) == 2
    )
    lines = density.read_text(encoding="latin1").splitlines()
    for line in lines[2 : 2 + int(lines[0].split()[0])]:
        z, a, kind, rms, *params, ref = line.split()
        assert len(params) == {"FB": 18, "GS": 25}.get(kind, 5), line
        index[int(z), int(a)]["density"].append(
            dict(model=kind, rms=float(rms), params=list(map(float, params)), ref=ref, citation=refs.get(ref))
        )
        counts["density"] += 1
    schemas = {}
    with sql.open("rb") as f:
        for line in f:
            if line.startswith(b"CREATE TABLE "):
                name = line.split(b"`")[1].decode()
                if name not in FIELDS:
                    continue
                cols = []
                for field in f:
                    if not field.startswith(b"  `"):
                        break
                    cols.append(field.split(b"`")[1].decode().lower())
                if cols[4:] != FIELDS[name].split():
                    raise ValueError((name, cols))
                schemas[name] = cols
            if not line.startswith(b"INSERT INTO `"):
                continue
            name = line.split(b"`")[1].decode()
            if name not in FIELDS:
                continue
            cols = schemas[name]
            for part in re.split(
                r"\),\((?=\d+,)", line.split(b" VALUES (", 1)[1].rstrip(b";\r\n")[:-1].decode("utf8")
            ):
                row = next(csv.reader([part], quotechar="'", escapechar=chr(92)))
                if len(row) != len(cols):
                    raise ValueError((name, row))
                z, a = int(row[cols.index("z")]), int(row[cols.index("a")])
                data = {k: v for k, v in zip(cols[4:], row[4:]) if k != "a" and v not in ("NULL", "")}
                data["id"] = int(row[0])
                index[z, a][name].append(data)
                counts[name] += 1
    if not all(counts[t] for t in FIELDS) or counts["density"] != 264:
        raise ValueError(counts)
    manifest = dict(schema=1, revision="2026-10-16", sha256={p.name: digest(p) for p in files}, counts=counts)
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with ZipFile(path, "w") as archive:

            def put(name, obj):
                archive.writestr(
                    ZipInfo(name),
                    json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(),
                    compress_type=ZIP_DEFLATED,
                )

            for (z, a), tables in sorted(index.items()):
                for group in ("levels", "decmodes"):
                    if group in tables:
                        tables[group].sort(key=lambda row: float(row.get("e", 0)))
                put(f"{z}-{a}", tables)
            previews = {}
            for (z, a), tables in index.items():
                groups = {}
                for r in tables.get("decmodes", []):
                    if r.get("metastable") == "Y" and float(r.get("p", 0)) > 0:
                        groups.setdefault((r["e"], r.get("t")), []).append((r.get("mode_text"), r["p"]))
                if groups:
                    previews[f"{z}-{a}"] = [
                        len(groups),
                        [
                            [e, t, max(branches, key=lambda x: float(x[1]))]
                            for (e, t), branches in list(groups.items())[:2]
                        ],
                    ]
            put("preview.json", previews)
            put("manifest.json", manifest)
        with ZipFile(path) as check:
            if check.testzip():
                raise ValueError("Invalid reference archive")
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)
    target.with_suffix(".sha256").write_text(digest(target) + "\n", encoding="ascii")
    print(manifest, digest(target))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sql", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    build(args.sql, args.folder)
