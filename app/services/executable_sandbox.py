from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
import stat
import sys
from pathlib import Path
from typing import Any

from app.config import STORAGE_ROOT

MODULES_ROOT = Path(os.getenv("NRV_MODULES_ROOT", str(STORAGE_ROOT / "modules"))).resolve()
RUNS_ROOT = STORAGE_ROOT / "module_runs"
MODULE_UPLOAD_MAX_BYTES = int(os.getenv("NRV_MODULE_UPLOAD_MAX_MB", "200")) * 1024 * 1024
MODULE_INPUT_FILES_MAX_BYTES = int(os.getenv("NRV_MODULE_INPUT_FILES_MAX_MB", "500")) * 1024 * 1024
MODULE_ISOLATION = os.getenv("NRV_MODULE_ISOLATION", "process").strip().lower()
MODULE_DOCKER_IMAGE = os.getenv("NRV_MODULE_DOCKER_IMAGE", "").strip()
MODULES_ROOT.mkdir(parents=True, exist_ok=True)
RUNS_ROOT.mkdir(parents=True, exist_ok=True)


class ModuleSandboxError(RuntimeError):
    pass


def _safe_uploaded_name(name: str) -> str:
    value = Path(str(name or "input.bin").replace("\\", "/")).name
    if value in {"", ".", ".."} or any(ch in value for ch in "\x00\r\n"):
        raise ModuleSandboxError("Invalid uploaded input filename")
    return value


def _collect_artifacts(workdir: Path, *, max_items: int = 500) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in sorted(workdir.rglob("*")):
        if not path.is_file() or path.name == "run.json":
            continue
        relative = path.relative_to(workdir).as_posix()
        role = "input" if relative == "input.json" or relative.startswith("attachments/") else "output"
        items.append({
            "path": relative,
            "bytes": path.stat().st_size,
            "role": role,
            "download_url": None,
        })
        if len(items) >= max_items:
            break
    return items


def resolve_run_artifact(run_id: str, relative_path: str) -> Path:
    safe_run = "".join(ch for ch in str(run_id) if ch.isalnum() or ch in "-_")
    if not safe_run or safe_run != str(run_id):
        raise ModuleSandboxError("Invalid module run id")
    run_root = (RUNS_ROOT / safe_run).resolve()
    if not run_root.exists():
        raise ModuleSandboxError(f"Module run {run_id!r} was not found")
    relative = _safe_archive_member(relative_path)
    path = (run_root / relative).resolve()
    if not _inside(path, run_root) or not path.is_file():
        raise ModuleSandboxError("Requested module artifact was not found")
    return path


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _load_manifest(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    data["manifest_path"] = str(path)
    data["module_dir"] = str(path.parent.resolve())
    data.setdefault("id", path.parent.name)
    data.setdefault("name", data["id"])
    data.setdefault("timeout_seconds", 120)
    data.setdefault("input", {"mode": "json_file", "filename": "input.json"})
    data.setdefault("output", {"mode": "json_file", "filename": "output.json"})
    runtime = str(data.get("runtime") or "native").strip().lower()
    if runtime == "python" and data.get("entrypoint") and not data.get("executable"):
        # NRV 2.5.15 accepts the documented portable Python-module contract.
        # The entry point still has to live inside the module directory; only
        # the trusted interpreter comes from the active NRV environment.
        data["executable"] = str(data.get("entrypoint"))
        data["execution_mode"] = "python"
    else:
        data.setdefault("execution_mode", "native")
    if "args" not in data and isinstance(data.get("arguments"), list):
        data["args"] = list(data.get("arguments") or [])
    data.setdefault("args", [])
    data["args"] = [
        str(value).replace("{input_json}", "{input}").replace("{output_json}", "{output}")
        for value in data.get("args") or []
    ]
    return data


def _safe_archive_member(name: str) -> Path:
    normalized = Path(str(name).replace("\\", "/"))
    if normalized.is_absolute() or ".." in normalized.parts or not normalized.parts:
        raise ModuleSandboxError(f"Unsafe archive path: {name}")
    return normalized


def install_module_bundle(filename: str, content: bytes, *, replace: bool = False) -> dict[str, Any]:
    """Install a trusted scientific module from a ZIP bundle.

    The archive must contain exactly one module root with module.json.  Archive
    traversal, links and oversized unpacked content are rejected.  This protects
    NRV's module registry; it does not make an untrusted executable safe to run.
    """
    if len(content) > MODULE_UPLOAD_MAX_BYTES:
        raise ModuleSandboxError(f"Module bundle exceeds {MODULE_UPLOAD_MAX_BYTES} bytes")
    if not str(filename or "").lower().endswith(".zip"):
        raise ModuleSandboxError("Upload a ZIP bundle containing module.json and the executable")
    import io
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = archive.infolist()
        if not members or len(members) > 5000:
            raise ModuleSandboxError("Module bundle is empty or contains too many files")
        total = sum(int(item.file_size) for item in members)
        if total > MODULE_UPLOAD_MAX_BYTES * 2:
            raise ModuleSandboxError("Unpacked module bundle is too large")
        safe_members: list[tuple[zipfile.ZipInfo, Path]] = []
        manifest_members: list[Path] = []
        for item in members:
            path = _safe_archive_member(item.filename)
            unix_mode = (item.external_attr >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise ModuleSandboxError("Symbolic links are not allowed in module bundles")
            safe_members.append((item, path))
            if path.name == "module.json":
                manifest_members.append(path)
        if len(manifest_members) != 1:
            raise ModuleSandboxError("The bundle must contain exactly one module.json")
        manifest_path = manifest_members[0]
        try:
            manifest = json.loads(archive.read(str(manifest_path).replace("\\", "/")).decode("utf-8"))
        except Exception as exc:
            raise ModuleSandboxError(f"Invalid module.json: {exc}") from exc
        module_id = str(manifest.get("id") or manifest_path.parent.name or "").strip()
        if not module_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in module_id):
            raise ModuleSandboxError("module.json id may contain only letters, numbers, '-' and '_'")
        destination = (MODULES_ROOT / module_id).resolve()
        if not _inside(destination, MODULES_ROOT):
            raise ModuleSandboxError("Module destination escapes the registry")
        if destination.exists():
            if not replace:
                raise ModuleSandboxError(f"Module {module_id!r} already exists")
            shutil.rmtree(destination)
        staging = Path(tempfile.mkdtemp(prefix="nrv-module-", dir=str(MODULES_ROOT)))
        try:
            root_prefix = manifest_path.parent
            for item, path in safe_members:
                try:
                    relative = path.relative_to(root_prefix) if root_prefix.parts else path
                except ValueError:
                    continue
                if not relative.parts:
                    continue
                output = (staging / relative).resolve()
                if not _inside(output, staging):
                    raise ModuleSandboxError("Archive extraction escaped staging directory")
                if item.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                    continue
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(archive.read(item))
                mode = (item.external_attr >> 16) & 0o777
                if mode:
                    output.chmod(mode)
            extracted_manifest = staging / "module.json"
            if not extracted_manifest.exists():
                raise ModuleSandboxError("module.json was not extracted at the module root")
            loaded = _load_manifest(extracted_manifest)
            if not loaded:
                raise ModuleSandboxError("module.json could not be loaded")
            executable = (staging / str(loaded.get("executable") or "")).resolve()
            if not loaded.get("executable") or not _inside(executable, staging) or not executable.is_file():
                raise ModuleSandboxError(
                    "Declared executable/entrypoint is missing or escapes the module root. "
                    "Native modules use 'executable'; portable Python modules may use "
                    "'runtime': 'python' with an in-bundle 'entrypoint'."
                )
            staging.replace(destination)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
    item = get_module(module_id)
    return {"installed": True, "module": item, "warning": "Only run scientific executables that you trust."}


def discover_modules() -> dict[str, Any]:
    items = []
    for manifest_path in sorted(MODULES_ROOT.glob("*/module.json")):
        manifest = _load_manifest(manifest_path)
        if not manifest:
            continue
        module_dir = Path(manifest["module_dir"])
        executable = (module_dir / str(manifest.get("executable") or "")).resolve()
        valid = bool(manifest.get("executable")) and _inside(executable, module_dir) and executable.is_file()
        runtime_label = "Python entrypoint" if manifest.get("execution_mode") == "python" else "Executable"
        items.append({
            **manifest,
            "executable_path": str(executable),
            "available": valid,
            "validation_errors": [] if valid else [f"{runtime_label} is missing or escapes the module directory"],
        })
    return {
        "root": str(MODULES_ROOT),
        "items": items,
        "contract": {
            "manifest": "<module-folder>/module.json",
            "boundary": "The executable and declared output files must remain inside a per-run working directory.",
            "note": "This is a controlled scientific-module boundary. Process mode is for trusted executables; optional Docker mode adds network and resource isolation.",
            "isolation_mode": MODULE_ISOLATION,
            "upload_max_bytes": MODULE_UPLOAD_MAX_BYTES,
        },
    }


def get_module(module_id: str) -> dict[str, Any]:
    for item in discover_modules()["items"]:
        if str(item.get("id")) == str(module_id):
            return item
    raise ModuleSandboxError(f"Module {module_id!r} was not found under {MODULES_ROOT}")


def _render_arg(value: Any, context: dict[str, str]) -> str:
    text = str(value)
    for key, replacement in context.items():
        text = text.replace("{" + key + "}", replacement)
    return text


def _read_output(spec: dict[str, Any], workdir: Path, process_stdout: str) -> Any:
    mode = str(spec.get("mode") or "json_file")
    if mode == "stdout_json":
        try:
            return json.loads(process_stdout or "{}")
        except json.JSONDecodeError:
            return {"raw_stdout": process_stdout}
    filename = str(spec.get("filename") or "output.json")
    path = (workdir / filename).resolve()
    if not _inside(path, workdir):
        raise ModuleSandboxError("Output path escapes the run directory")
    if not path.exists():
        return {"missing_output": filename}
    if mode == "text_file":
        return path.read_text(encoding="utf-8", errors="replace")
    if mode == "binary_file":
        return {"path": str(path), "bytes": path.stat().st_size}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"raw": path.read_text(encoding="utf-8", errors="replace")}


def _posix_limits(timeout: float):
    if os.name == "nt":
        return None
    def apply() -> None:
        try:
            import resource
            cpu = max(1, int(math.ceil(timeout)))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
            memory = int(os.getenv("NRV_MODULE_MEMORY_MB", "2048")) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
            file_size = int(os.getenv("NRV_MODULE_OUTPUT_MAX_MB", "512")) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (file_size, file_size))
            resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
        except Exception:
            pass
    return apply


def _docker_command(module: dict[str, Any], executable: Path, module_dir: Path, workdir: Path, args: list[str]) -> list[str]:
    image = str(module.get("docker_image") or MODULE_DOCKER_IMAGE).strip()
    if not image:
        raise ModuleSandboxError("Docker isolation is enabled but no docker_image is configured")
    rel_executable = executable.relative_to(module_dir).as_posix()
    translated = []
    for arg in args:
        value = str(arg).replace(str(module_dir), "/module").replace(str(workdir), "/work")
        translated.append(value)
    module_command = (["python3", f"/module/{rel_executable}"] if module.get("execution_mode") == "python" else [f"/module/{rel_executable}"])
    return [
        "docker", "run", "--rm", "--network", "none", "--read-only",
        "--pids-limit", "128", "--memory", os.getenv("NRV_MODULE_MEMORY_MB", "2048") + "m",
        "--cpus", os.getenv("NRV_MODULE_CPUS", "2"),
        "--security-opt", "no-new-privileges", "--cap-drop", "ALL",
        "-v", f"{module_dir}:/module:ro", "-v", f"{workdir}:/work:rw", "-w", "/work",
        image, *module_command, *translated,
    ]


def run_module(module_id: str, payload: dict[str, Any], *, timeout_seconds: float | None = None, keep_workdir: bool = True, input_files: list[tuple[str, bytes]] | None = None) -> dict[str, Any]:
    module = get_module(module_id)
    if not module.get("available"):
        raise ModuleSandboxError("Module executable is unavailable")
    module_dir = Path(module["module_dir"]).resolve()
    executable = Path(module["executable_path"]).resolve()
    run_id = f"MOD-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    persistent = RUNS_ROOT / run_id
    persistent.mkdir(parents=True, exist_ok=False)
    workdir = persistent

    uploaded_files: list[dict[str, Any]] = []
    if input_files:
        attachments = workdir / "attachments"
        attachments.mkdir(parents=True, exist_ok=True)
        total_bytes = sum(len(content) for _, content in input_files)
        if total_bytes > MODULE_INPUT_FILES_MAX_BYTES:
            raise ModuleSandboxError(f"Input files exceed {MODULE_INPUT_FILES_MAX_BYTES} bytes")
        seen: set[str] = set()
        for original_name, content in input_files:
            safe_name = _safe_uploaded_name(original_name)
            if safe_name in seen:
                stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
                index = 2
                while f"{stem}-{index}{suffix}" in seen:
                    index += 1
                safe_name = f"{stem}-{index}{suffix}"
            seen.add(safe_name)
            destination = (attachments / safe_name).resolve()
            if not _inside(destination, attachments):
                raise ModuleSandboxError("Uploaded input file escaped the attachments directory")
            destination.write_bytes(content)
            uploaded_files.append({"name": safe_name, "path": f"attachments/{safe_name}", "bytes": len(content)})

    payload = dict(payload or {})
    if uploaded_files:
        payload["_nrv_files"] = uploaded_files

    input_spec = module.get("input") or {}
    input_mode = str(input_spec.get("mode") or "json_file")
    input_filename = str(input_spec.get("filename") or "input.json")
    input_path = (workdir / input_filename).resolve()
    if not _inside(input_path, workdir):
        raise ModuleSandboxError("Input path escapes the run directory")
    stdin_data: str | None = None
    if input_mode == "stdin_json":
        stdin_data = json.dumps(payload, ensure_ascii=False)
    elif input_mode == "text_file":
        input_path.write_text(str(payload.get("text") or payload.get("input") or ""), encoding="utf-8")
    else:
        input_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    context = {
        "executable": str(executable),
        "module_dir": str(module_dir),
        "workdir": str(workdir),
        "attachments": str((workdir / "attachments").resolve()),
        "input": str(input_path),
        "output": str((workdir / str((module.get("output") or {}).get("filename") or "output.json")).resolve()),
    }
    for item in uploaded_files:
        context[f"file:{item['name']}"] = str((workdir / item["path"]).resolve())
    rendered_args = [_render_arg(arg, context) for arg in (module.get("args") or [])]
    command = ([sys.executable, str(executable)] if module.get("execution_mode") == "python" else [str(executable)]) + rendered_args
    for path_value in command[1:]:
        # Arguments may be scalar parameters, but any path-like placeholder that
        # resolves to an absolute path must remain in the module or run roots.
        candidate = Path(path_value)
        if candidate.is_absolute() and not (_inside(candidate, module_dir) or _inside(candidate, workdir)):
            raise ModuleSandboxError(f"Command argument escapes sandbox roots: {path_value}")

    env = {
        "PATH": os.environ.get("PATH", ""),
        "NRV_MODULE_ID": str(module_id),
        "NRV_RUN_ID": run_id,
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "PYTHONIOENCODING": "utf-8",
        "NRV_MODULE_DIR": str(module_dir),
        "NRV_INPUT_DIR": str((workdir / "attachments").resolve()),
    }
    # Windows Python needs these to locate OS libraries in an isolated environment.
    for key in ('SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP'):
        if key in os.environ:
            env[key] = os.environ[key]
    for key in module.get("environment_allowlist") or []:
        if key in os.environ:
            env[str(key)] = os.environ[str(key)]
    effective_timeout = float(timeout_seconds or module.get("timeout_seconds") or 120)
    isolation_mode = str(module.get("isolation") or MODULE_ISOLATION or "process").lower()
    if isolation_mode == "docker":
        command = _docker_command(module, executable, module_dir, workdir, rendered_args)
    started = time.time()
    try:
        completed = subprocess.run(
            command,
            cwd=workdir,
            input=stdin_data,
            text=True,
            capture_output=True,
            timeout=effective_timeout,
            shell=False,
            env=env,
            check=False,
            preexec_fn=_posix_limits(effective_timeout) if isolation_mode == "process" else None,
        )
    except subprocess.TimeoutExpired as exc:
        raise ModuleSandboxError(f"Module exceeded its time limit: {exc}") from exc
    except OSError as exc:
        hint = " On Windows use a native executable or a module with runtime='python' and an in-bundle entrypoint." if os.name == 'nt' else ''
        raise ModuleSandboxError(f"Module could not start: {exc.strerror or str(exc)}.{hint}") from exc
    duration = time.time() - started
    output = _read_output(module.get("output") or {}, workdir, completed.stdout)
    result = {
        "id": run_id,
        "module": {k: module.get(k) for k in ("id", "name", "version", "description")},
        "command": command,
        "working_directory": str(workdir),
        "return_code": completed.returncode,
        "duration_seconds": duration,
        "stdout": completed.stdout[-20000:],
        "stderr": completed.stderr[-20000:],
        "output": output,
        "input_files": uploaded_files,
        "ok": completed.returncode == 0,
        "boundary": {
            "shell": False,
            "isolation_mode": isolation_mode,
            "network_isolation": isolation_mode == "docker",
            "read_only_root": isolation_mode == "docker",
            "resource_limits": True if isolation_mode == "docker" or os.name != "nt" else "timeout only on Windows process mode",
            "filesystem_contract": "declared NRV input/output paths are constrained to the per-run directory; Docker mode mounts the module read-only and work directory read-write",
        },
    }
    result["artifacts"] = _collect_artifacts(workdir)
    for item in result["artifacts"]:
        item["download_url"] = f"/api/modules/runs/{run_id}/files/{item['path']}"
    (workdir / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if not keep_workdir and completed.returncode == 0:
        shutil.rmtree(workdir, ignore_errors=True)
        result["working_directory"] = None
    return result


def create_example_module() -> dict[str, Any]:
    folder = MODULES_ROOT / "echo-json-example"
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / ("module.py")
    script.write_text(
        """import json,sys\nfrom pathlib import Path\ninput_path=Path(sys.argv[1]); output_path=Path(sys.argv[2])\ndata=json.loads(input_path.read_text(encoding='utf-8'))\noutput_path.write_text(json.dumps({'ok':True,'received':data},ensure_ascii=False,indent=2),encoding='utf-8')\n""",
        encoding="utf-8",
    )
    launcher = folder / ("run.bat" if os.name == "nt" else "run.sh")
    if os.name == "nt":
        launcher.write_text("@echo off\r\npython \"%~dp0module.py\" %1 %2\r\n", encoding="utf-8")
    else:
        launcher.write_text("#!/usr/bin/env sh\npython3 \"$(dirname \"$0\")/module.py\" \"$1\" \"$2\"\n", encoding="utf-8")
        launcher.chmod(0o755)
    manifest = {
        "id": "echo-json-example",
        "name": "Echo JSON example",
        "version": "1.0",
        "description": "Reference contract for a trusted external calculation module.",
        "executable": script.name,
        "runtime": "python",
        "execution_mode": "python",
        "args": ["{input}", "{output}"],
        "input": {"mode": "json_file", "filename": "input.json"},
        "output": {"mode": "json_file", "filename": "output.json"},
        "timeout_seconds": 30,
    }
    (folder / "module.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
