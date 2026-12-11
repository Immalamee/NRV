from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import stat
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile, ZipInfo

from app.config import STORAGE_ROOT
from app.services.calculator_adapter import (
    CalculatorError,
    CalculatorRegistry,
    PROFILE_ID,
    Profile,
    _check_agent,
    _check_pair,
    _descriptor,
    _read_json,
    _safe_native_path,
)
from app.services.calculator_profile_sources import read_examples, validate_scope
from app.services.calculator_container import ContainerRunner

PACKAGES_ROOT = STORAGE_ROOT / "calculator_packages"
MAX_UPLOAD_BYTES = 100 << 20
MAX_UNPACKED_BYTES = 512 << 20
MAX_FILES = 4000
MAX_DEPTH = 16
MAX_DESCRIPTION_BYTES = 1 << 20
MAX_PACKAGES = 20
MAX_STORED_REVISIONS = 128
MAX_STORED_BYTES = 4 << 30
TIMEOUT = 120
DIGEST = re.compile(r"[a-f0-9]{64}")


@dataclass
class ArchiveBudget:
    entries: int = 0
    size: int = 0

    def charge(self, entries: list[ZipInfo]) -> None:
        self.entries += len(entries)
        self.size += sum(info.file_size for info in entries)
        if self.entries > MAX_FILES or self.size > MAX_UNPACKED_BYTES:
            raise CalculatorError("The archive exceeds the total unpacked size or file-count limit")


def _parts(name: str) -> list[str]:
    parts = name.split("/")
    if len(parts) > MAX_DEPTH or any(
        not part
        or part in {".", ".."}
        or part.endswith(" ")
        or len(part) > 180
        or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
        for part in parts
    ):
        raise CalculatorError("The archive contains an unsafe path")
    _safe_native_path(name)
    return parts


def _entries(archive: ZipFile, budget: ArchiveBudget) -> dict[str, ZipInfo]:
    entries = archive.infolist()
    budget.charge(entries)
    paths: dict[str, ZipInfo] = {}
    ancestors: dict[str, str] = {}
    files = set()
    for entry in entries:
        name = entry.filename.rstrip("/") if entry.is_dir() else entry.filename
        if entry.orig_filename != entry.filename or entry.flag_bits & 1:
            raise CalculatorError("The archive contains an invalid or encrypted entry")
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if mode not in {0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG}:
            raise CalculatorError("Archive links and special files are not allowed")
        parts = _parts(name)
        for end in range(1, len(parts) + 1):
            path = "/".join(parts[:end])
            if ancestors.setdefault(path.casefold(), path) != path:
                raise CalculatorError("The archive contains paths that differ only by letter case")
        if name in paths:
            raise CalculatorError("The archive contains a duplicate path")
        paths[name] = entry
        if not entry.is_dir():
            files.add(name)
    for name in paths:
        parts = name.split("/")
        if any("/".join(parts[:end]) in files for end in range(1, len(parts))):
            raise CalculatorError("An archive file conflicts with a directory")
    return paths


def _copy(source: BinaryIO, target: BinaryIO, expected: int) -> str:
    digest = hashlib.sha256()
    remaining = expected
    for chunk in iter(lambda: source.read(min(1 << 20, remaining + 1)), b""):
        remaining -= len(chunk)
        if remaining < 0:
            raise CalculatorError("Archive entry exceeds the declared size")
        target.write(chunk)
        digest.update(chunk)
    if remaining:
        raise CalculatorError("Archive entry is shorter than its declared size")
    return digest.hexdigest()


def _extract(archive: ZipFile, entries: dict[str, ZipInfo], root: Path) -> str:
    fingerprints = {}
    for name, entry in entries.items():
        path = root.joinpath(*name.split("/"))
        if entry.is_dir():
            path.mkdir(parents=True, exist_ok=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as source, path.open("xb") as target:
            fingerprints[name] = _copy(source, target, entry.file_size)
    data = json.dumps(fingerprints, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def _relative(data: dict, key: str, root: Path, label: str) -> Path:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise CalculatorError(f"Missing {label}")
    path = root.joinpath(*_parts(value))
    if not path.is_file():
        raise CalculatorError(f"Missing {label}: {value}")
    return path


def _check_program(path: Path, architecture: str) -> None:
    with path.open("rb") as stream:
        header = stream.read(20)
    if header.startswith(b"#!"):
        path.chmod(0o755)
        return
    machine = {"amd64": 62, "arm64": 183}[architecture]
    if (
        header[:4] != b"\x7fELF"
        or len(header) < 20
        or header[4:6] != b"\x02\x01"
        or int.from_bytes(header[18:20], "little") != machine
    ):
        raise CalculatorError(f"Program {path.name} requires a Linux {architecture} build or a Linux script")
    path.chmod(0o755)


def _string_list(package: dict, key: str) -> list[str]:
    values = package.get(key, [])
    if not isinstance(values, list) or not all(isinstance(value, str) and value for value in values):
        raise CalculatorError(f"Invalid manifest field {key}")
    return values


def _validate(
    root: Path, manifest_file: Path, runner: ContainerRunner, digest: str
) -> tuple[dict, str, str, str]:
    if manifest_file.stat().st_size > MAX_DESCRIPTION_BYTES:
        raise CalculatorError("package.json exceeds the metadata size limit")
    manifest = _read_json(manifest_file)
    if not isinstance(manifest, dict):
        raise CalculatorError("package.json must contain an object")
    manifest_root = manifest_file.parent
    inp_path = _relative(manifest, "input", manifest_root, "input descriptor")
    out_path = _relative(manifest, "output", manifest_root, "output descriptor")
    if any(path.stat().st_size > MAX_DESCRIPTION_BYTES for path in (inp_path, out_path)):
        raise CalculatorError("A calculator descriptor exceeds the metadata size limit")
    inp, out = _descriptor(inp_path, "input"), _descriptor(out_path, "output")
    _check_pair(inp, out)
    content_digest = digest
    compatibility_path = Path(__file__).with_name("calculator_compatibility") / f"{content_digest}.json"
    compatibility = None
    if compatibility_path.is_file():
        compatibility = _read_json(compatibility_path)
        validate_scope(compatibility["scope"])
        validate_scope(compatibility.get("fixed_model_domain", {}))
        _check_agent(inp, compatibility["agent"])
        digest = hashlib.sha256((digest + json.dumps(compatibility, sort_keys=True)).encode()).hexdigest()
    agent = compatibility["agent"] if compatibility else inp.get("agent", {})
    allowed_files = []
    for binding in inp["input"]["bindings"].values():
        if binding.get("package_file"):
            key = binding["source"][8:]
            spec = inp["options"][key]
            values = list(spec.get("choices", [])) + list(agent.get("discrete", {}).get(key, []))
            if "default" in spec:
                values.append(spec["default"])
            if key in agent.get("fixed", {}):
                values.append(agent["fixed"][key])
            values.extend(
                start["options"][key] for start in agent.get("starts", []) if key in start["options"]
            )
            values.extend(rule["value"] for rule in agent.get("sources", {}).get(key, []) if "value" in rule)
            allowed_files.append((key, values))
    examples = read_examples(agent, inp["options"], manifest_root, allowed_files)
    programs = manifest.get("programs")
    if not isinstance(programs, dict) or "linux" not in programs:
        raise CalculatorError("This worker needs a Linux version of the calculator")
    executable = _relative(programs, "linux", manifest_root, "Linux executable")
    _check_program(executable, runner.architecture)
    for helper in _string_list(manifest, "linux_helpers"):
        _check_program(
            _relative({"helper": helper}, "helper", manifest_root, "Linux helper"), runner.architecture
        )
    for resource in _string_list(manifest, "required_paths"):
        if not manifest_root.joinpath(*_parts(resource)).exists():
            raise CalculatorError(f"Missing package resource: {resource}")
    if manifest.get("status") == "dependency_missing":
        reason = manifest.get("blocker")
        raise CalculatorError(
            str(reason)[:300] if isinstance(reason, str) and reason else "Missing package dependency"
        )
    requirements = _string_list(manifest, "requires_python_packages")
    if len(requirements) > 100 or any(
        not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,80}", name) for name in requirements
    ):
        raise CalculatorError("Invalid Python dependency names")
    if missing := runner.missing_python(requirements):
        raise CalculatorError("Missing worker Python packages: " + ", ".join(missing))
    info = {
        "input": inp_path.relative_to(root).as_posix(),
        "output": out_path.relative_to(root).as_posix(),
        "program": executable.relative_to(root).as_posix(),
        "architecture": runner.architecture,
        "python_packages": requirements,
        "resource_root": manifest_root.relative_to(root).as_posix(),
        "examples": examples,
        "compatibility": compatibility,
        "content_digest": content_digest,
    }
    return info, inp["id"], inp["label"], digest


def _connect(root: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(root / "registry.sqlite3", timeout=15)
    connection.execute("""CREATE TABLE IF NOT EXISTS packages (
        id TEXT NOT NULL, revision TEXT NOT NULL, metadata TEXT NOT NULL, active INTEGER NOT NULL,
        PRIMARY KEY (id, revision)
    )""")
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_profile ON packages(id) WHERE active=1")
    return connection


def installed_profiles(identifier: str | None = None, revision: str | None = None) -> list[Profile]:
    root = PACKAGES_ROOT
    if not (root / "registry.sqlite3").is_file():
        return []
    with closing(_connect(root)) as connection:
        if revision is None:
            rows = connection.execute(
                "SELECT revision, metadata FROM packages WHERE active=1 ORDER BY id"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT revision, metadata FROM packages WHERE id=? AND revision=?", (identifier, revision)
            ).fetchall()
    profiles = []
    for digest, metadata in rows:
        directory = root / "content" / digest
        info = json.loads(metadata)
        try:
            inp = _descriptor(directory / info["input"], "input")
            out = _descriptor(directory / info["output"], "output")
        except CalculatorError:
            if revision is not None:
                raise
            continue
        profiles.append(
            Profile(
                inp,
                out,
                directory / info["program"],
                TIMEOUT,
                package_root=directory,
                revision=digest,
                architecture=info["architecture"],
                python_packages=tuple(info["python_packages"]),
                resource_root=directory / info.get("resource_root", str(Path(info["input"]).parent)),
                examples=info.get("examples"),
                compatibility=info.get("compatibility"),
            )
        )
    return profiles


def _publish(source: Path, info: dict, identifier: str, digest: str, approval: set, server_ids: set) -> dict:
    root = PACKAGES_ROOT
    if identifier in server_ids:
        raise CalculatorError("This ID belongs to an operator-registered calculator")
    destination = root / "content" / digest
    with closing(_connect(root)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT revision, metadata FROM packages WHERE id=? AND active=1", (identifier,)
        ).fetchone()
        current = row[0] if row else None
        if current == digest:
            return {"status": "already_added"}
        same_content = (
            row
            and info.get("compatibility")
            and json.loads(row[1]).get("content_digest", current) == info["content_digest"]
        )
        if current and not same_content and (identifier, current, digest) not in approval:
            return {
                "status": "conflict",
                "reason": "A different package with this ID is already installed",
                "approval": f"{identifier}:{current}:{digest}",
            }
        if not destination.exists():
            # Старые версии и каталоги без записи в реестре тоже занимают место
            directories = [path for path in destination.parent.iterdir() if path.is_dir()]
            if len(directories) >= MAX_STORED_REVISIONS:
                raise CalculatorError("Calculator package storage has reached its revision limit")
            stored_bytes = sum(
                file.stat().st_size for folder in directories for file in folder.rglob("*") if file.is_file()
            )
            staged_bytes = sum(file.stat().st_size for file in source.rglob("*") if file.is_file())
            if stored_bytes + staged_bytes > MAX_STORED_BYTES:
                raise CalculatorError("Calculator package storage is full")
            source.rename(destination)
        connection.execute("UPDATE packages SET active=0 WHERE id=?", (identifier,))
        connection.execute(
            """INSERT INTO packages VALUES (?, ?, ?, 1)
                              ON CONFLICT(id, revision) DO UPDATE SET active=1, metadata=excluded.metadata""",
            (identifier, digest, json.dumps(info)),
        )
    return {"status": "updated" if current else "added"}


def _one(
    archive: ZipFile,
    entries: dict[str, ZipInfo],
    name: str,
    runner: ContainerRunner,
    approvals: set,
    server_ids: set,
) -> dict:
    result = {"file": name}
    try:
        manifests = [
            path
            for path, entry in entries.items()
            if not entry.is_dir() and path.split("/")[-1] == "package.json" and path.count("/") <= 1
        ]
        if len(manifests) != 1:
            raise CalculatorError(
                "Expected one package.json in the archive root or its single top-level folder"
            )
        if "/" in manifests[0]:
            top = manifests[0].split("/")[0]
            if any(path != top and not path.startswith(top + "/") for path in entries):
                raise CalculatorError("A wrapped package must use one top-level folder")
        with TemporaryDirectory(prefix="stage-", dir=PACKAGES_ROOT) as staging:
            source = Path(staging) / "package"
            source.mkdir()
            digest = _extract(archive, entries, source)
            info, identifier, label, revision = _validate(source, source / manifests[0], runner, digest)
            descriptor = _descriptor(source / info["input"], "input")
            output = _descriptor(source / info["output"], "output")
            readiness = Profile(
                descriptor, output, source / info["program"], TIMEOUT, compatibility=info["compatibility"]
            ).public()["readiness"]
            result.update(id=identifier, label=label, readiness=readiness)
            return result | _publish(source, info, identifier, revision, approvals, server_ids)
    except (ValueError, OSError, BadZipFile, NotImplementedError, RuntimeError, sqlite3.Error) as exc:
        return result | {"status": "rejected", "reason": str(exc)}


def import_archive(stream: BinaryIO, name: str, replace: list[str]) -> dict:
    if Path(name).suffix.lower() != ".zip":
        raise CalculatorError("Choose a ZIP archive")
    approvals = set()
    for token in replace:
        parts = token.split(":")
        if (
            len(parts) != 3
            or not PROFILE_ID.fullmatch(parts[0])
            or not all(DIGEST.fullmatch(x) for x in parts[1:])
        ):
            raise CalculatorError("Invalid package update confirmation")
        approvals.add(tuple(parts))
    server_ids = set(CalculatorRegistry(include_imported=False).profiles)
    (PACKAGES_ROOT / "content").mkdir(parents=True, exist_ok=True)
    budget = ArchiveBudget()
    try:
        with ZipFile(stream) as archive:
            entries = _entries(archive, budget)
            children = [
                (path, entry)
                for path, entry in entries.items()
                if not entry.is_dir()
                and path.count("/") == 1
                and path.split("/")[0] in {"calculators", "diagnostics"}
                and path.lower().endswith(".zip")
            ]
            if len(children) > MAX_PACKAGES:
                raise CalculatorError("Too many calculator packages in one upload")
            runner = ContainerRunner.for_import()
            runner.verify()
            if not children:
                return {
                    "bundle": False,
                    "items": [_one(archive, entries, name, runner, approvals, server_ids)],
                }
            # Проверяем весь архив до установки первого модуля
            with TemporaryDirectory(prefix="bundle-", dir=PACKAGES_ROOT) as staging:
                batches, results = [], []
                for index, (path, entry) in enumerate(children):
                    label = path.split("/")[-1]
                    nested_path = Path(staging) / str(index)
                    try:
                        with archive.open(entry) as source, nested_path.open("wb") as target:
                            _copy(source, target, entry.file_size)
                        with ZipFile(nested_path) as nested:
                            budget.charge(nested.infolist())
                        batches.append((label, nested_path))
                    except (BadZipFile, NotImplementedError, RuntimeError) as exc:
                        results.append({"file": label, "status": "rejected", "reason": str(exc)})
                for label, nested_path in batches:
                    try:
                        with ZipFile(nested_path) as nested:
                            validated = _entries(nested, ArchiveBudget())
                            results.append(_one(nested, validated, label, runner, approvals, server_ids))
                    except (CalculatorError, BadZipFile) as exc:
                        results.append({"file": label, "status": "rejected", "reason": str(exc)})
                return {"bundle": True, "items": results}
    except (BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise CalculatorError("Invalid or unsupported ZIP archive") from exc
