"""Загруженные калькуляторы запускаются в заранее установленном образе Linux"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from zipfile import BadZipFile, ZipFile

from app.config import PROJECT_ROOT
from app.services.calculator_adapter import CalculatorError, _path_in

MAX_ARTIFACT_BYTES = 16 << 20
MAX_RESULT_BYTES = 3 * MAX_ARTIFACT_BYTES + (64 << 10)
MAX_RUNNER_ERROR_BYTES = 128 << 10
DESKTOP_IMAGE = "nrv-calculator-runner:local"
_DESKTOP_SETUP_LOCK = Lock()


class CalculatorRunnerUnavailable(CalculatorError):
    pass


def _docker(*args: str, timeout: int = 6) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


@dataclass(frozen=True)
class ContainerRunner:
    image: str
    architecture: str

    @classmethod
    def configured(cls) -> ContainerRunner:
        image = os.environ.get("NRV_CALCULATOR_IMAGE", "").strip()
        if not image or image.startswith("-"):
            raise CalculatorRunnerUnavailable(
                "Isolated calculator runner is not configured (NRV_CALCULATOR_IMAGE)"
            )
        try:
            result = _docker("image", "inspect", "--format", "{{.Id}} {{.Os}} {{.Architecture}}", image)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CalculatorRunnerUnavailable("Isolated calculator runner is unavailable (Docker)") from exc
        fields = result.stdout.split()
        if (
            result.returncode
            or len(fields) != 3
            or fields[1] != "linux"
            or fields[2] not in {"amd64", "arm64"}
        ):
            raise CalculatorRunnerUnavailable(
                "Isolated calculator runner needs a local Linux amd64 or arm64 image"
            )
        return cls(fields[0], fields[2])

    @classmethod
    def for_import(cls) -> ContainerRunner:
        try:
            return cls.configured()
        except CalculatorRunnerUnavailable:
            if (
                os.name != "nt"
                or os.getenv("NRV_CALCULATOR_DESKTOP_SETUP") != "1"
                or os.getenv("NRV_CALCULATOR_IMAGE") != DESKTOP_IMAGE
            ):
                raise
        with _DESKTOP_SETUP_LOCK:
            # Пока ждали блокировку, образ мог собрать соседний процесс
            try:
                return cls.configured()
            except CalculatorRunnerUnavailable:
                _prepare_desktop_image()
        return cls.configured()

    def command(self) -> list[str]:
        return [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65532:65532",
            "--cpus=1",
            "--memory=512m",
            "--memory-swap=512m",
            "--pids-limit=64",
            "--log-driver=none",
            "--tmpfs=/work:rw,nosuid,nodev,noexec,size=64m,mode=1777",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=48m,mode=1777",
            "--env=HOME=/tmp",
            "--env=OPENBLAS_NUM_THREADS=1",
            "--env=OMP_NUM_THREADS=1",
        ]

    def _python(self, script: str, *arguments: str) -> subprocess.CompletedProcess:
        args = self.command()[1:] + ["--entrypoint=python3", self.image, "-I", "-c", script, *arguments]
        try:
            result = _docker(*args, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CalculatorRunnerUnavailable("Isolated calculator runner could not start") from exc
        if result.returncode:
            raise CalculatorRunnerUnavailable("Isolated calculator runner could not start Python 3")
        return result

    def verify(self) -> None:
        self._python("pass")

    def missing_python(self, names: list[str]) -> list[str]:
        if not names:
            return []
        script = "from importlib.util import find_spec; import sys; print(' '.join(n for n in sys.argv[1:] if find_spec(n) is None))"
        return self._python(script, *names).stdout.split()


def _prepare_desktop_image() -> None:
    try:
        engine = _docker("info", "--format", "{{.OSType}}")
        if engine.returncode:
            _docker("desktop", "start", "--timeout", "45", timeout=50)
            engine = _docker("info", "--format", "{{.OSType}}")
        if engine.returncode or engine.stdout.strip() != "linux":
            raise CalculatorRunnerUnavailable("Docker Desktop must be running with Linux containers")
        scripts = PROJECT_ROOT / "scripts"
        result = _docker(
            "build",
            "--file",
            str(scripts / "calculator-runner.Dockerfile"),
            "--tag",
            DESKTOP_IMAGE,
            str(scripts),
            timeout=180,
        )
        if result.returncode:
            raise CalculatorRunnerUnavailable("Docker Desktop could not prepare the calculator runner image")
    except FileNotFoundError as exc:
        raise CalculatorRunnerUnavailable("Docker Desktop is missing") from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CalculatorRunnerUnavailable("Docker Desktop could not prepare the calculator runner") from exc


def _bind(path: Path, target: str) -> list[str]:
    path = path.resolve()
    if any(ch in str(path) for ch in ',"\r\n'):
        raise CalculatorRunnerUnavailable("The isolated runner needs local paths without quotes or commas")
    return ["--mount", f"type=bind,src={path},dst={target},readonly"]


def run_imported(profile, work: Path, native_input: Path, native_arguments, cancel) -> Path:
    from app.services.calculator_adapter import _execute

    if not os.environ.get("NRV_ORIGINAL_PARENT_JOB_ID"):
        raise CalculatorRunnerUnavailable("Imported calculators must run through the calculation queue")
    runner = ContainerRunner.configured()
    if runner.architecture != profile.architecture:
        raise CalculatorRunnerUnavailable("The installed package targets a different worker architecture")
    missing = runner.missing_python(list(profile.python_packages))
    if missing:
        raise CalculatorRunnerUnavailable("Missing worker Python packages: " + ", ".join(missing))

    root = profile.package_root
    run_dir = work.parent
    launch, out = profile.input["launch"], profile.output
    input_name = launch.get("filename", "")
    output_name = out["source"].get("path", "")
    filename = "/work/" + input_name
    args = [filename if isinstance(arg, dict) else arg for arg in native_arguments]
    name = "nrv-" + run_dir.name
    command = runner.command() + [
        "--name",
        name,
        *_bind(root, "/package"),
        *_bind(native_input, "/nrv-input"),
        *_bind(Path(__file__).with_name("calculator_worker.py"), "/nrv-runner.py"),
        "--entrypoint=python3",
        runner.image,
        "-I",
        "/nrv-runner.py",
        str(profile.timeout),
        launch["delivery"],
        input_name,
        output_name,
        "/package/" + profile.executable.relative_to(root).as_posix(),
        *args,
    ]
    with TemporaryDirectory(prefix="worker-", dir=run_dir) as temporary:
        capture = Path(temporary)
        try:
            _execute(
                command,
                work,
                None,
                profile.timeout + 12,
                cancel,
                capture_dir=capture,
                capture_limits=(MAX_RESULT_BYTES, MAX_RUNNER_ERROR_BYTES),
            )
        except CalculatorError as exc:
            for filename in ("stderr.txt", "exit-code.txt"):
                artifact = capture / filename
                if artifact.exists():
                    with artifact.open("rb") as source:
                        (run_dir / filename).write_bytes(source.read(MAX_RUNNER_ERROR_BYTES))
            raise CalculatorRunnerUnavailable(f"Isolated runner failed: {exc}") from exc
        finally:
            # Если клиент Docker завершится, за временем всё ещё следит сам обработчик
            try:
                _docker("rm", "-f", name)
            except (OSError, subprocess.TimeoutExpired):
                logging.getLogger(__name__).debug("Удаление контейнера", exc_info=True)
        return _collect_result(capture, work, output_name, profile.timeout)


def _collect_result(capture: Path, work: Path, output_name: str, timeout: float) -> Path:
    run_dir = work.parent
    output = run_dir / "stdout.txt"
    try:
        bundle = capture / "stdout.txt"
        if bundle.stat().st_size > MAX_RESULT_BYTES:
            raise CalculatorError("Calculator result exceeds the worker output limit")
        with ZipFile(bundle) as result:
            required = {"stdout.txt", "stderr.txt", "exit-code.txt"}
            allowed = required | ({"output"} if output_name else set())
            members = result.namelist()
            if not required <= set(members) <= allowed or len(members) != len(set(members)):
                raise CalculatorError("Unexpected or duplicate calculator result artifacts")
            for member in ("stdout.txt", "stderr.txt", "exit-code.txt"):
                _copy_artifact(result, member, run_dir / member)
            code = (run_dir / "exit-code.txt").read_text(encoding="ascii").strip()
            if code == "timeout":
                raise CalculatorError(f"Calculator timed out after {timeout:g} seconds")
            if code != "0":
                raise CalculatorError(f"Calculator exited with code {int(code)}; see stderr.txt")
            if output_name:
                if "output" not in result.namelist():
                    raise CalculatorError("Missing or invalid calculator output file")
                output = _path_in(work.resolve(), output_name)
                output.parent.mkdir(parents=True, exist_ok=True)
                _copy_artifact(result, "output", output)
    except (BadZipFile, KeyError) as exc:
        raise CalculatorRunnerUnavailable("Isolated runner did not return valid artifacts") from exc
    return output


def _copy_artifact(archive: ZipFile, member: str, destination: Path) -> None:
    if archive.getinfo(member).file_size > (32 if member == "exit-code.txt" else MAX_ARTIFACT_BYTES):
        raise CalculatorError("Calculator artifact exceeds the worker output limit")
    with archive.open(member) as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target)
