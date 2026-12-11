import json
from hashlib import sha256

import pytest

from scripts import setup_reference_data as setup


def test_native_checksums():
    binaries = setup.DATA.parent / "nrv_opticmod" / "bin"
    profiles = json.loads((binaries / "EXTENSION_PROFILES.json").read_bytes())
    main = json.loads((binaries / "BINARY_PROFILE.json").read_bytes())
    profiles[main["name"]] = main
    for name, info in profiles.items():
        assert sha256((binaries / name).read_bytes()).hexdigest() == info["sha256"], name


def test_distribution(tmp_path, monkeypatch):
    from app.services import calculator_packages

    monkeypatch.setattr(setup, "ROOT", tmp_path)
    monkeypatch.setattr(calculator_packages, "PACKAGES_ROOT", tmp_path / "calculator_packages")
    manifest = json.loads((setup.DATA / "manifest.json").read_bytes())
    with setup.checked_archive("reference.zip", manifest["reference"]) as archive:
        assert all(path.startswith(("external/", "kb/")) for path in archive.namelist())
        setup.unpack_reference(archive)
        for name, _, digest in setup.TABLES:
            assert sha256((tmp_path / "external" / name).read_bytes()).hexdigest() == digest
        from app.services.kb_store import _article_ingestion_signature

        articles = tmp_path / "kb/inbox/article_extractions.jsonl"
        events = tmp_path / "kb/cache/article_ingestion_events.jsonl"
        index = {x["article_id"]: x["signature"] for x in map(json.loads, events.read_bytes().splitlines())}
        records = [json.loads(row) for row in articles.read_bytes().splitlines()]
        assert len(records) == len(index) > 0
        assert all(index[x["id"]] == _article_ingestion_signature(x) for x in records)
        assert b"10.0000/test" not in articles.read_bytes()
        datasets = tmp_path / "kb/datasets/dataset_frames.jsonl"
        rows = [json.loads(row) for row in datasets.read_text(encoding="utf-8").splitlines()]
        assert rows and {row["source"] for row in rows} <= {
            "exfor_api",
            "legacy_nrv_sample",
            "presentation_demo",
        }
        datasets.write_bytes(b"local")
        setup.unpack_reference(archive)
        assert datasets.read_bytes() == b"local"
    with setup.checked_archive("calculators.zip", manifest["calculators"]) as archive:
        for _ in range(2):
            setup.install_calculators(archive, manifest["profiles"])
    installed = {
        profile.input["id"]: profile.revision for profile in calculator_packages.installed_profiles()
    }
    assert installed == {key: row["revision"] for key, row in manifest["profiles"].items()}


def test_bad_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "DATA", tmp_path)
    (tmp_path / "reference.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        setup.checked_archive("reference.zip", "0" * 64)
