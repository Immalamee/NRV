import argparse
import json
import sys
from io import BytesIO
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from hashlib import sha256
from os import getenv
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(
    getenv("NRV_STORAGE_ROOT", str(Path(__file__).resolve().parents[1] / "app" / "storage"))
).expanduser()
TABLES = (
    (
        "ame2020/mass_1.mas20.txt",
        "https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt",
        "e8599c6d7f724fac91934e59f1b9de8fb8f63e820f4b39456b790665ed2a3307",
    ),
    (
        "nubase2020/nubase_4.mas20.txt",
        "https://www-nds.iaea.org/amdc/ame2020/nubase_4.mas20.txt",
        "1585a5eea86c5e17e90307c7e6e786d060049c4039e392a261ff6db977df9859",
    ),
)


def download_tables():
    for relative, url, expected in TABLES:
        path = ROOT / "external" / relative
        if path.exists():
            print(f"Kept existing {relative}")
            continue
        try:
            request = Request(url, headers={"User-Agent": "NRV (scientific reference setup)"})
            with urlopen(request, timeout=25) as source:
                data = source.read(2 << 20)
        except URLError as error:
            raise SystemExit(f"Could not download {relative}: {error}") from error
        if sha256(data).hexdigest() != expected:
            raise SystemExit(f"Checksum mismatch: {relative}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            tmp = Path(temporary.name)
            temporary.write(data)
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        print(f"Installed {relative}")


DATA = Path(__file__).resolve().parents[1] / "data"


def checked_archive(name, digest):
    path = DATA / name
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch: {path}")
    return ZipFile(BytesIO(data))


def unpack_reference(archive):
    added = 0
    for entry in archive.infolist():
        target = ROOT / entry.filename
        if not target.resolve().is_relative_to(ROOT.resolve()) or entry.is_dir():
            raise ValueError(entry.filename)
        if target.exists():
            continue
        data = archive.read(entry)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(data)
        added += 1
    print(f"Reference files added: {added} of {len(archive.infolist())}")


def install_calculators(archive, profiles):
    from app.services import calculator_packages as packages

    root = packages.PACKAGES_ROOT
    (root / "content").mkdir(parents=True, exist_ok=True)
    reserved = set(packages.CalculatorRegistry(include_imported=False).profiles)
    for identifier, record in profiles.items():
        with TemporaryDirectory(dir=root) as folder:
            source = Path(folder) / "package"
            source.mkdir()
            with ZipFile(BytesIO(archive.read(record["file"]))) as bundle:
                entries = packages._entries(bundle, packages.ArchiveBudget())
                digest = packages._extract(bundle, entries, source)
            if digest != record["revision"]:
                raise ValueError(f"Unexpected revision: {identifier}")
            metadata = record["metadata"]
            for key in ("input", "output", "program"):
                if metadata[key] not in entries:
                    raise ValueError(f"Missing {key} for {identifier}")
            result = packages._publish(source, metadata, identifier, digest, set(), reserved)
            print(f"{identifier}: {result['status']}")


def initial_example():
    from app.services.workspace import update_workspace

    if (ROOT / "workspace/current.json").exists():
        return
    sample = json.loads((DATA.parent / "examples/initial_reaction.json").read_bytes())
    catalog = ROOT / "kb/datasets/dataset_frames.jsonl"
    with catalog.open(encoding="utf-8") as rows:
        if any(json.loads(row).get("id") == sample["dataset_frame_id"] for row in rows if row.strip()):
            update_workspace(sample)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true", help="Fetch missing AME and NUBASE tables only")
    parser.add_argument("--reference-only", action="store_true", help="Skip external calculator packages")
    parser.add_argument("--example", action="store_true", help="Open the Ca-40 example on first use")
    args = parser.parse_args()
    if args.download:
        download_tables()
        return
    prepare_references(with_calculators=not args.reference_only)
    if args.example:
        initial_example()


def prepare_references(*, with_calculators=False):
    from app.services.nuclide_reference import ARCHIVE

    expected = (ARCHIVE.with_suffix(".sha256")).read_text(encoding="ascii").strip()
    if sha256(ARCHIVE.read_bytes()).hexdigest() != expected:
        raise ValueError("Nuclide reference checksum mismatch")
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    with checked_archive("reference.zip", manifest["reference"]) as archive:
        unpack_reference(archive)
    if with_calculators:
        with checked_archive("calculators.zip", manifest["calculators"]) as archive:
            install_calculators(archive, manifest["profiles"])


if __name__ == "__main__":
    if not __package__:
        sys.path.insert(0, str(DATA.parent))
    main()
