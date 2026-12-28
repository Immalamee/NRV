from __future__ import annotations

import json
import logging
import math
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.sessions import private
from app.config import APP_ROOT, STORAGE_ROOT
from app.services.json_files import read_object

MODULES_ROOT = Path(os.getenv("NRV_MODULES_ROOT", str(STORAGE_ROOT / "modules"))).resolve()
RUNS_ROOT = STORAGE_ROOT / "module_runs"
MODULE_INPUT_FILES_MAX_BYTES = int(os.getenv("NRV_MODULE_INPUT_FILES_MAX_MB", "500")) * 1024 * 1024
BUILTIN_MODULES_ROOT = APP_ROOT / "builtin_modules"
MAX_TIMEOUT = 600
RUNS_ROOT.mkdir(parents=True, exist_ok=True)


class ModuleSandboxError(RuntimeError):
    pass


def _safe_uploaded_name(name: str) -> str:
    value = Path(str(name or "input.bin").replace("\\", "/")).name
    if (
        value in {"", ".", ".."}
        or len(value) > 180
        or value[-1] in ". "
        or any(ord(ch) < 32 or ch in '<>:"|?*' for ch in value)
        or value.split(".", 1)[0].upper()
        in {"CON", "PRN", "AUX", "NUL", *(f"{p}{i}" for p in ("COM", "LPT") for i in "0123456789¹²³")}
    ):
        raise ModuleSandboxError("Invalid uploaded input filename")
    return value


def _collect_artifacts(workdir: Path, *, max_items: int = 500) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in sorted(workdir.rglob("*")):
        if not path.is_file() or not _inside(path, workdir) or path.name == "run.json":
            continue
        relative = path.relative_to(workdir).as_posix()
        role = "input" if relative == "input.json" or relative.startswith("attachments/") else "output"
        items.append(
            {
                "path": relative,
                "bytes": path.stat().st_size,
                "role": role,
                "download_url": None,
            }
        )
        if len(items) >= max_items:
            break
    return items


def resolve_run_artifact(run_id: str, relative_path: str) -> Path:
    safe_run = "".join(ch for ch in str(run_id) if ch.isalnum() or ch in "-_")
    if not safe_run or safe_run != str(run_id):
        raise ModuleSandboxError("Invalid module run id")
    run_root = (private(RUNS_ROOT) / safe_run).resolve()
    if run_root != private(RUNS_ROOT).resolve() / safe_run or not run_root.is_dir():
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
    data = read_object(path)
    if data is None:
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


def _trusted_roots() -> list[Path]:
    roots = [BUILTIN_MODULES_ROOT.resolve()]
    configured = os.environ.get("NRV_TRUSTED_MODULES_ROOT", "").strip()
    if configured:
        path = Path(configured).expanduser().resolve()
        for writable in (STORAGE_ROOT, MODULES_ROOT):
            if _inside(path, writable) or _inside(writable, path):
                raise ModuleSandboxError(
                    "Trusted modules need an operator-managed directory outside NRV storage"
                )
        roots.append(path)
    return roots


def discover_modules() -> dict[str, Any]:
    items = []
    seen: set[str] = set()
    for root in _trusted_roots():
        for manifest_path in sorted(root.glob("*/module.json")):
            if not _inside(manifest_path, root) or manifest_path.resolve().parent != manifest_path.parent:
                continue
            manifest = _load_manifest(manifest_path)
            if not manifest or manifest["id"] != manifest_path.parent.name or manifest["id"] in seen:
                continue
            module_dir = manifest_path.parent
            executable = (module_dir / str(manifest.get("executable") or "")).resolve()
            valid = (
                bool(manifest.get("executable")) and _inside(executable, module_dir) and executable.is_file()
            )
            if os.name == "nt" and manifest["execution_mode"] != "python":
                valid = valid and executable.suffix.lower() == ".exe"
            seen.add(manifest["id"])
            items.append(
                {
                    **manifest,
                    "executable_path": str(executable),
                    "available": valid,
                    "validation_errors": []
                    if valid
                    else ["Executable is missing, unsupported or escapes the trusted module directory"],
                }
            )
    return {
        "root": str(BUILTIN_MODULES_ROOT),
        "items": items,
        "contract": {
            "manifest": "<module-folder>/module.json",
            "isolation_mode": "process",
            "note": "Operator-registered modules only. Import third-party calculators through Elastic scattering.",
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
    if not path.is_file():
        return {"missing_output": filename}
    if path.stat().st_size > 16 << 20:
        raise ModuleSandboxError("Module output exceeds the size limit")
    if mode == "text_file":
        return path.read_text(encoding="utf-8", errors="replace")
    if mode == "binary_file":
        return {"path": str(path), "bytes": path.stat().st_size}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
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
            logging.getLogger(__name__).debug("Лимит открытых файлов", exc_info=True)

    return apply


def run_module(
    module_id: str,
    payload: dict[str, Any],
    *,
    timeout_seconds: float | None = None,
    keep_workdir: bool = True,
    input_files: list[tuple[str, bytes]] | None = None,
) -> dict[str, Any]:
    module = get_module(module_id)
    if not module.get("available"):
        raise ModuleSandboxError("Module executable is unavailable")
    if module_id == "nrv-fresco-elastic":
        if "fresco_executable" in payload:
            raise ModuleSandboxError(
                "FRESCO executable paths are configured by the operator, not in the request"
            )
        if payload.get("run_fresco") and not os.getenv("FRESCO_EXECUTABLE", "").strip():
            raise ModuleSandboxError(
                "Configure a trusted FRESCO_EXECUTABLE or use run_fresco=false to generate input only"
            )
    try:
        effective_timeout = float(
            timeout_seconds if timeout_seconds is not None else module["timeout_seconds"]
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise ModuleSandboxError("Invalid module timeout") from exc
    if not math.isfinite(effective_timeout) or not 0 < effective_timeout <= MAX_TIMEOUT:
        raise ModuleSandboxError(
            f"Module timeout must be greater than zero and at most {MAX_TIMEOUT} seconds"
        )
    if input_files and sum(len(content) for _, content in input_files) > MODULE_INPUT_FILES_MAX_BYTES:
        raise ModuleSandboxError(f"Input files exceed {MODULE_INPUT_FILES_MAX_BYTES} bytes")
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
        seen: set[str] = set()
        for original_name, content in input_files:
            safe_name = _safe_uploaded_name(original_name)
            if safe_name.casefold() in seen:
                stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
                index = 2
                while f"{stem}-{index}{suffix}".casefold() in seen:
                    index += 1
                safe_name = f"{stem}-{index}{suffix}"
            seen.add(safe_name.casefold())
            destination = (attachments / safe_name).resolve()
            if not _inside(destination, attachments):
                raise ModuleSandboxError("Uploaded input file escaped the attachments directory")
            destination.write_bytes(content)
            uploaded_files.append(
                {"name": safe_name, "path": f"attachments/{safe_name}", "bytes": len(content)}
            )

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
        "output": str(
            (workdir / str((module.get("output") or {}).get("filename") or "output.json")).resolve()
        ),
    }
    for item in uploaded_files:
        context[f"file:{item['name']}"] = str((workdir / item["path"]).resolve())
    rendered_args = [_render_arg(arg, context) for arg in (module.get("args") or [])]
    command = (
        [sys.executable, str(executable)] if module.get("execution_mode") == "python" else [str(executable)]
    ) + rendered_args
    for path_value in command[1:]:
        # После подстановки аргумент может оказаться путём за пределами рабочего каталога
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
    # Без этих переменных Python под Windows может не найти системные библиотеки
    for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        if key in os.environ:
            env[key] = os.environ[key]
    if module_id == "nrv-fresco-elastic" and os.getenv("FRESCO_EXECUTABLE"):
        env["FRESCO_EXECUTABLE"] = os.environ["FRESCO_EXECUTABLE"]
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
            preexec_fn=_posix_limits(effective_timeout),
        )
    except subprocess.TimeoutExpired as exc:
        raise ModuleSandboxError(f"Module exceeded its time limit: {exc}") from exc
    except OSError as exc:
        hint = (
            " On Windows use a native executable or a module with runtime='python' and an in-bundle entrypoint."
            if os.name == "nt"
            else ""
        )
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
            "isolation_mode": "process",
            "network_isolation": False,
            "read_only_root": False,
            "resource_limits": True if os.name != "nt" else "timeout only on Windows process mode",
            "filesystem_contract": "trusted code only; declared NRV input/output paths are constrained to the per-run directory",
        },
    }
    result["artifacts"] = _collect_artifacts(workdir)
    for item in result["artifacts"]:
        item["download_url"] = f"/api/modules/runs/{run_id}/files/{quote(item['path'])}"
    (workdir / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if not keep_workdir and completed.returncode == 0:
        shutil.rmtree(workdir, ignore_errors=True)
        result["working_directory"] = None
    return result
