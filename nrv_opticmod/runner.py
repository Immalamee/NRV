from __future__ import annotations
import logging
import contextlib, hashlib, json, os, re, shutil, signal, subprocess, time, uuid
from pathlib import Path
from contextvars import ContextVar
from .config import PROJECT_ROOT, STORAGE_ROOT
from .contracts import OriginalRequest
from .native_io import serialize, read_angular, read_smatrix, read_fit_summary, NativeFormatError


class OriginalBackendError(RuntimeError):
    pass


native_call_observer = ContextVar("native_call_observer", default=None)

ROOT = STORAGE_ROOT / "original_nrv"
CONFIG = PROJECT_ROOT / "nrv_original.local.json"
BUNDLED_BINARY = Path(__file__).resolve().parent / "bin/OpticMod.exe"
KNOWN_OPTICMOD2_SHA256 = "79cd71acb46abaaa6628a3f64279409bdacf89a6f79b1657624ef73281604ae4"
KNOWN_3DWF_SHA256 = "c205f49b812b7dd12419d5024d57a33c5e30e776d853c25612cc74c891132b6c"
KNOWN_ORIGINAL_SHA256 = "d64f8d839fcf0c61238a1ee075b25c10859e11112cb2b83fc57a2ed77e9f05f7"
ARTIFACT_NAMES = {
    "elastic.txt",
    "expdata.els",
    "crsect.dat",
    "smatrix.dat",
    "fitpar0.txt",
    "error.txt",
    "stdout.log",
    "stderr.log",
    "request.json",
    "result.json",
    "failure.json",
    "effective_input.json",
    "elastic2.txt",
    "fitpar1.txt",
    "crsc_fit.dat",
    "smtr_fit.dat",
    "3d_wf.dat",
    "progress.dat",
    "wave_stdout.log",
    "wave_stderr.log",
    "wave_process.json",
}


def settings():
    path = Path(os.getenv("NRV_ORIGINAL_CONFIG", str(CONFIG))).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not path.is_file():
        if (
            not os.getenv("NRV_ORIGINAL_CONFIG")
            and BUNDLED_BINARY.is_file()
            and digest(BUNDLED_BINARY) == KNOWN_ORIGINAL_SHA256
        ):
            return {
                "configured": True,
                "config_file": str(path),
                "configuration_source": "bundled_original",
                "executable": str(BUNDLED_BINARY),
                "command_prefix": [],
                "timeout_seconds": 120,
                "max_parallel": 1,
            }
        return {"configured": False, "config_file": str(path)}
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(d, dict):
            raise ValueError("Configuration must be an object")
        executable = Path(d["executable"]).expanduser()
        if not executable.is_absolute():
            executable = (PROJECT_ROOT / executable).resolve()
        prefix = d.get("command_prefix", [])
        if not isinstance(prefix, list) or any(not isinstance(x, str) or not x for x in prefix):
            raise ValueError("command_prefix must be an argument list")
        timeout = float(d.get("timeout_seconds", 120))
        parallel = int(d.get("max_parallel", 1))
        if not 1 <= timeout <= 600 or not 1 <= parallel <= 8:
            raise ValueError("timeout_seconds: 1..600; max_parallel: 1..8")
        if "success_exit_codes" in d:
            success_codes(d, "")
        return {
            **d,
            "configuration_source": "local_config",
            "configured": True,
            "config_file": str(path),
            "executable": str(executable),
            "command_prefix": prefix,
            "timeout_seconds": timeout,
            "max_parallel": parallel,
        }
    except (ValueError, KeyError, TypeError) as e:
        raise OriginalBackendError("Invalid nrv_original.local.json: " + str(e)) from e


def is_pe(path):
    try:
        with Path(path).open("rb") as stream:
            head = stream.read(64)
            if len(head) < 64 or head[:2] != b"MZ":
                return False
            stream.seek(int.from_bytes(head[60:64], "little"))
            return stream.read(4) == b"PE\0\0"
    except OSError:
        return False


def success_codes(config, binary_hash):
    values = config.get("success_exit_codes")
    if values is None:
        return [0, 1] if binary_hash in {KNOWN_ORIGINAL_SHA256, KNOWN_OPTICMOD2_SHA256} else [0]
    if (
        not isinstance(values, list)
        or not values
        or len(values) > 8
        or any(type(x) is not int or not 0 <= x <= 255 for x in values)
    ):
        raise OriginalBackendError("success_exit_codes must be a nonempty list of process codes 0..255")
    return values


def platform_error(config):
    if os.name != "nt" and not config.get("command_prefix") and is_pe(config["executable"]):
        return "Этот OpticMod.exe - программа Windows (x86). Запустите NRV под Windows или явно настройте совместимый runtime."
    return None


def status():
    try:
        d = settings()
        exists = bool(d.get("configured") and Path(d["executable"]).is_file())
        error = platform_error(d) if exists else "Укажите путь к OpticMod.exe в nrv_original.local.json."
        checksum = digest(d["executable"]) if exists else None
        return {
            "backend_id": "nrv_original",
            "configured": d.get("configured", False),
            "ready": exists and not error,
            "configuration_file": d["config_file"],
            "configuration_source": d.get("configuration_source"),
            "executable": d.get("executable"),
            "binary_sha256": checksum,
            "known_archive_binary": checksum == KNOWN_ORIGINAL_SHA256,
            "success_exit_codes": success_codes(d, checksum or ""),
            "capabilities": {
                "woods_saxon": True,
                "modern_fit": True,
                "native_forward": True,
                "legacy_fit": True,
                "folding": True,
                "proximity": True,
                "partial_wavefunctions": True,
                "s_matrix": True,
                "wavefunction_3d": True,
            },
            "contract_verification": "108 cases byte-matched against actual PHP writer",
            "calibration": "pending_real_binary_benchmark",
            "error": error,
            "fallback": None,
        }
    except OriginalBackendError as e:
        return {
            "backend_id": "nrv_original",
            "configured": False,
            "ready": False,
            "error": str(e),
            "fallback": None,
        }


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def _save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def preview(request):
    files, effective = serialize(request)
    return {
        "backend_id": "nrv_original",
        "requested_input": request.model_dump(),
        "effective_input": effective,
        "files": {n: b.decode("ascii") for n, b in files.items()},
        "fit_mode": request.fit_mode,
        "legacy_fit_enabled": request.fit_mode == "legacy",
    }


def work_root():
    value = os.getenv("NRV_ORIGINAL_WORK_ROOT")
    return Path(value).expanduser().resolve() if value else ROOT


def _cancelled():
    f = os.getenv("NRV_ORIGINAL_CANCEL_FILE")
    return bool(f and Path(f).exists())


def stop_process(process):
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            process.terminate()
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        try:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=2)
        except OSError:
            logging.getLogger(__name__).debug("Ожидание остановки расчёта", exc_info=True)


@contextlib.contextmanager
def _slot(limit, timeout):
    # All server workers share the solver limit, only the call directories are private.
    lockdir = (
        STORAGE_ROOT / "original_nrv" if os.getenv("NRV_PROFILE") == "server" else work_root()
    ) / "locks"
    lockdir.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    held = None
    while held is None:
        if _cancelled():
            raise InterruptedError("Расчёт отменён")
        for i in range(limit):
            stream = (lockdir / f"{i}.lock").open("a+b")
            if stream.tell() == 0:
                stream.write(b"1")
                stream.flush()
            stream.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = stream
                break
            except OSError:
                stream.close()
        if held is None:
            if time.monotonic() >= deadline:
                raise OriginalBackendError("Истекло ожидание свободного процесса OpticMod")
            time.sleep(0.05)
    try:
        yield
    finally:
        held.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(held.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(held.fileno(), fcntl.LOCK_UN)
        held.close()


def run(request: OriginalRequest):
    config = settings()
    if request.folding:
        config = extension_config(config, "opticmod2.exe")
    if not config.get("configured") or not Path(config["executable"]).is_file():
        raise OriginalBackendError("OpticMod не настроен. Укажите executable в nrv_original.local.json.")
    error = platform_error(config)
    if error:
        raise OriginalBackendError(error)
    files, effective = serialize(request)
    executable = Path(config["executable"])
    calls_root = work_root() / "calls"
    calls_root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(calls_root).free < 256 * 1024 * 1024:
        raise OriginalBackendError("Less than 256 MiB is available for native NRV1 calculation files.")
    call_id = "NRV-" + uuid.uuid4().hex
    folder = calls_root / call_id
    folder.mkdir(exist_ok=False)
    started = time.monotonic()
    process = None
    request_hash = hashlib.sha256(b"".join(n.encode() + b"\0" + files[n] for n in sorted(files))).hexdigest()
    _save(folder / "request.json", request.model_dump())
    _save(folder / "effective_input.json", effective)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    binary_hash = digest(executable)
    allowed_exit_codes = success_codes(config, binary_hash)
    command = [*config["command_prefix"], str(executable), str(folder.resolve()), "0"]
    try:
        with _slot(config["max_parallel"], min(60, config["timeout_seconds"])):
            if _cancelled():
                raise InterruptedError("Расчёт отменён")
            with (folder / "stdout.log").open("wb") as out, (folder / "stderr.log").open("wb") as err:
                from app.services.fit_core import launch

                process = launch(
                    subprocess.Popen,
                    command,
                    cwd=folder,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    start_new_session=os.name != "nt",
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                observer = native_call_observer.get()
                if observer is not None:
                    observer(call_id)
                from .process_lifecycle import own_process, release_process

                own_process(process)
                deadline = time.monotonic() + config["timeout_seconds"]
                try:
                    while process.poll() is None:
                        if _cancelled():
                            raise InterruptedError("Расчёт отменён")
                        if time.monotonic() > deadline:
                            raise OriginalBackendError("OpticMod превысил время ожидания")
                        if any(
                            (folder / name).stat().st_size > 50 * 1024 * 1024
                            for name in ["stdout.log", "stderr.log"]
                        ):
                            raise OriginalBackendError("OpticMod превысил ограничение размера журнала")
                        time.sleep(0.05)
                finally:
                    stop_process(process)
                    release_process(process)
            if process.returncode not in allowed_exit_codes:
                raise OriginalBackendError(
                    f"OpticMod завершился с кодом {process.returncode}; сохранены журналы {call_id}"
                )
            error = folder / "error.txt"
            if error.is_symlink():
                raise OriginalBackendError("Symbolic error.txt is not accepted")
            if error.is_file() and error.stat().st_size > 1048576:
                raise OriginalBackendError("OpticMod error.txt exceeds the size limit")
            if error.is_file() and error.read_bytes().strip():
                raise OriginalBackendError(
                    "OpticMod создал error.txt: " + error.read_text(errors="replace")[:1000]
                )
            angular = read_angular(folder / "crsect.dat")
            smatrix = read_smatrix(folder / "smatrix.dat", layout="opticmod2" if request.folding else "lmax")
            fit = read_fit_summary(folder / "fitpar0.txt")
            expected = len(request.legacy_fit.parameter_codes) if request.legacy_fit else 0
            if fit["parameter_count"] != expected:
                raise NativeFormatError("Native fit parameter count does not match request")
            fit_final = None
            if request.legacy_fit:
                fit_final = read_fit_summary(folder / "fitpar1.txt")
                for summary in [fit, fit_final]:
                    if (
                        summary["parameter_count"] != expected
                        or [v["code"] for v in summary["raw_parameters"]]
                        != request.legacy_fit.parameter_codes
                    ):
                        raise NativeFormatError("Native fit parameter codes mismatch")
                angular_final = read_angular(folder / "crsc_fit.dat")
                smatrix_final = read_smatrix(folder / "smtr_fit.dat")
                if (
                    angular_final["angles_deg"] != angular["angles_deg"]
                    or smatrix_final["lmax"] != smatrix["lmax"]
                ):
                    raise NativeFormatError("Fitted output grid mismatch")
            n = request.numerical_settings
            angles = angular["angles_deg"]
            expected_count = int((n.theta_max_deg - n.theta_min_deg) / n.theta_step_deg + 1e-7) + 1
            # На контрольной сетке OpticMod2 сдвигает углы на +0,000057°, исходные координаты сохраняем
            angle_tolerance = 1e-4 if request.folding and binary_hash == KNOWN_OPTICMOD2_SHA256 else 1e-5
            if len(angles) != expected_count or any(
                abs(a - (n.theta_min_deg + i * n.theta_step_deg)) > angle_tolerance
                for i, a in enumerate(angles)
            ):
                raise NativeFormatError("Native output does not match the requested angular grid")
            # При запросе 20 или 40 волн OpticMod2 на контрольном примере выдаёт 52
            extended_lmax = (
                request.folding
                and binary_hash == KNOWN_OPTICMOD2_SHA256
                and bool(smatrix.get("native_moduli"))
                and smatrix["declared_header"] > n.lmax
            )
            if (
                smatrix["lmax"] not in ({n.lmax - 1, n.lmax} if request.folding else {n.lmax})
                and not extended_lmax
            ):
                raise NativeFormatError("Native S matrix does not match requested LMAX")
            if request.folding:
                effective["folding_numerical_output"] = {
                    "requested_lmax": n.lmax,
                    "actual_lmax": smatrix["lmax"],
                    "actual_wave_count": smatrix["declared_header"],
                    "native_grid_extended": extended_lmax,
                }
                _save(folder / "effective_input.json", effective)
            if digest(executable) != binary_hash:
                raise OriginalBackendError("Executable changed during calculation")
        waves = {"partial": {}, "spatial": None}
        if request.wavefunctions.partial_l or request.wavefunctions.spatial_3d:
            from .extensions import read_partial, read_spatial

            for l in request.wavefunctions.partial_l:
                waves["partial"][str(l)] = read_partial(folder / f"partial{l}.dat")
            if request.wavefunctions.spatial_3d:
                wave_config = extension_config(settings(), "3dwf.exe")
                run_spatial(wave_config, folder)
                waves["spatial"] = read_spatial(folder / "3d_wf.dat")
        result = {
            "schema_version": "1.0",
            "status": "completed",
            "call_id": call_id,
            "parent_job_id": os.getenv("NRV_ORIGINAL_PARENT_JOB_ID"),
            "backend_id": "nrv_original",
            "binary_sha256": binary_hash,
            "process_exit_code": process.returncode,
            "accepted_exit_codes": allowed_exit_codes,
            "effective_input_sha256": request_hash,
            "requested_input": request.model_dump(),
            "effective_input": effective,
            "angular_distribution": angular,
            "s_matrices": smatrix,
            "native_fit_summary": fit,
            "integrals": {"available": False, "reason": "SIG/SIG_TOT definitions have not been calibrated"},
            "warnings": [
                "Native units, depth signs and spin-orbit convention require a real-binary benchmark.",
                "near/far are not nuclear/Rutherford components.",
            ],
            "timing": {"elapsed_seconds": round(time.monotonic() - started, 4)},
        }
        result["wavefunctions"] = waves
        result["native_fit_final"] = fit_final
        if request.legacy_fit:
            result["angular_distribution_initial"] = result["angular_distribution"]
            result["angular_distribution"] = angular_final
            result["s_matrices_initial"] = result["s_matrices"]
            result["s_matrices"] = smatrix_final
        result["raw_artifacts"] = [
            {
                "name": p.name,
                "size": p.stat().st_size,
                "sha256": digest(p),
                "url": f"/api/original/calls/{call_id}/artifacts/{p.name}",
            }
            for p in sorted(folder.iterdir())
            if p.is_file() and artifact_name(p.name)
        ]
        _save(folder / "result.json", result)
        return result
    except Exception as exc:
        if process is not None:
            stop_process(process)
        _save(
            folder / "failure.json",
            {
                "status": "cancelled" if isinstance(exc, InterruptedError) else "failed",
                "error": str(exc),
                "call_id": call_id,
                "process_started": process is not None,
                "process_exit_code": process.returncode if process is not None else None,
                "binary_sha256": binary_hash,
                "effective_input_sha256": request_hash,
                "elapsed_seconds": time.monotonic() - started,
            },
        )
        if isinstance(exc, InterruptedError):
            raise
        raise OriginalBackendError(str(exc) + f" [{call_id}]") from exc


def artifact(call_id, name):
    if not re.fullmatch(r"NRV-[a-f0-9]{32}", call_id) or not artifact_name(name):
        raise FileNotFoundError("Artifact not found")
    path = work_root() / "calls" / call_id / name
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise FileNotFoundError("Artifact not found")
    return path


def partial_waves(call_id, l=None):
    """Читаем парциальные волны для нулевого спина только из завершённого прямого расчёта"""
    saved = json.loads(artifact(call_id, "result.json").read_text(encoding="utf-8"))
    request = OriginalRequest.model_validate(saved["requested_input"])
    if saved.get("status") != "completed" or request.fit_mode != "forward" or request.potential.spin2 != 0:
        raise ValueError("Partial waves require a completed spin-zero forward calculation.")
    from .extensions import read_partial

    if l is not None:
        if not 0 <= l <= request.numerical_settings.lmax:
            raise FileNotFoundError("Partial wave not found")
        return read_partial(artifact(call_id, f"partial{l}.dat"))
    available = []
    for item in saved.get("raw_artifacts", []):
        match = re.fullmatch(r"partial(\d+)\.dat", item["name"])
        if match and 0 <= int(match[1]) <= request.numerical_settings.lmax:
            try:
                read_partial(artifact(call_id, item["name"]))
            except (FileNotFoundError, NativeFormatError):
                continue
            available.append(int(match[1]))
    return {"available_l": sorted(set(available))}


def artifact_name(name):
    return name in ARTIFACT_NAMES or bool(
        re.fullmatch(r"partial(?:[0-9]|[1-9][0-9]|[1-4][0-9]{2})\.dat", name)
    )


def extension_config(config, name):
    if not config.get("configured"):
        raise OriginalBackendError("Configure original backend first")
    key = {"opticmod2.exe": "executable_opticmod2", "3dwf.exe": "executable_3dwf"}[name]
    value = config.get(key)
    if value:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
    else:
        path = BUNDLED_BINARY.with_name(name)
        profiles = json.loads(path.with_name("EXTENSION_PROFILES.json").read_text())
        if not path.is_file() or digest(path) != profiles[name]["sha256"]:
            raise OriginalBackendError("Extension binary is missing or changed: " + name)
    return {**config, "configured": True, "executable": str(path)}


def run_spatial(config, folder):
    error = platform_error(config)
    if error:
        raise OriginalBackendError(error)
    binary = Path(config["executable"])
    checksum = digest(binary)
    command = [*config.get("command_prefix", []), str(binary), str(folder.resolve())]
    for name in ["3d_wf.dat", "progress.dat"]:
        path = folder / name
        if path.exists() or path.is_symlink():
            path.unlink()
    process = None
    started = time.monotonic()
    from .process_lifecycle import own_process, release_process

    try:
        with _slot(config.get("max_parallel", 1), 60):
            with (
                (folder / "wave_stdout.log").open("wb") as out,
                (folder / "wave_stderr.log").open("wb") as err,
            ):
                from app.services.fit_core import launch

                process = launch(
                    subprocess.Popen,
                    command,
                    cwd=folder,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    start_new_session=os.name != "nt",
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                own_process(process)
                while process.poll() is None:
                    if _cancelled():
                        raise InterruptedError("Расчёт отменён")
                    if time.monotonic() - started > config.get("timeout_seconds", 120):
                        raise OriginalBackendError("3dwf timeout")
                    if any(
                        (folder / n).stat().st_size > 50 * 1024 * 1024
                        for n in ["wave_stdout.log", "wave_stderr.log"]
                    ):
                        raise OriginalBackendError("3dwf log size exceeded")
                    time.sleep(0.05)
                codes = config.get("wave_success_exit_codes")
                if codes is not None and (
                    not isinstance(codes, list)
                    or not codes
                    or any(type(x) is not int or not 0 <= x <= 0x7FFFFFFF for x in codes)
                ):
                    raise OriginalBackendError("Invalid wave_success_exit_codes")
                if checksum == KNOWN_3DWF_SHA256 and codes is None:
                    # 3dwf оставляет в EAX случайное значение, поэтому проверяем и готовность файла, и прогресс 100%
                    from .extensions import read_spatial

                    read_spatial(folder / "3d_wf.dat")
                    progress = folder / "progress.dat"
                    if (
                        progress.is_symlink()
                        or not progress.is_file()
                        or progress.stat().st_size > 1024
                        or progress.read_text().strip().split()[0] != "100"
                    ):
                        raise OriginalBackendError("3dwf did not complete native progress")
                    if not 0 <= process.returncode < 0x80000000:
                        raise OriginalBackendError("3dwf abnormal exit " + str(process.returncode))
                elif process.returncode not in (codes or [0]):
                    raise OriginalBackendError("3dwf exit code " + str(process.returncode))
                error_file = folder / "error.txt"
                if (
                    error_file.is_symlink()
                    or error_file.is_file()
                    and (error_file.stat().st_size > 1048576 or error_file.read_bytes().strip())
                ):
                    raise OriginalBackendError("3dwf produced error.txt")
                if digest(binary) != checksum:
                    raise OriginalBackendError("3dwf binary changed during calculation")
    finally:
        if process is not None:
            stop_process(process)
            release_process(process)
        _save(
            folder / "wave_process.json",
            {
                "binary_sha256": checksum,
                "exit_code": process.returncode if process else None,
                "process_started": process is not None,
                "elapsed_seconds": time.monotonic() - started,
            },
        )
