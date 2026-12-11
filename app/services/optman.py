from __future__ import annotations

import re
import shlex
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from app.config import OPTMAN_COMMAND_TEMPLATE, OPTMAN_EXECUTABLE, OPTMAN_TIMEOUT


def status() -> dict[str, Any]:
    path = Path(OPTMAN_EXECUTABLE) if OPTMAN_EXECUTABLE else None
    available = bool(path and path.exists() and path.is_file())
    return {
        "configured": bool(OPTMAN_EXECUTABLE),
        "available": available,
        "executable": str(path) if path else None,
        "timeout_seconds": OPTMAN_TIMEOUT,
        "mode": "external coupled-channels solver",
        "input_generation": "validated OPTMAN template or prepared input file",
        "known_limitation": "Automatic generation of all deformation levels is not performed; provide them in a validated OPTMAN template.",
        "known_limitation_ru": "Автоматическая генерация всех деформационных уровней не выполняется: они должны быть заданы в проверенном шаблоне OPTMAN.",
    }


def _numeric_series(text: str) -> list[dict[str, float]]:
    rows = []
    for line in text.splitlines():
        nums = re.findall(r"[-+]?\d+(?:\.\d*)?(?:[EeDd][-+]?\d+)?", line)
        if len(nums) >= 2:
            try:
                x = float(nums[0].replace("D", "E").replace("d", "e"))
                y = float(nums[1].replace("D", "E").replace("d", "e"))
            except ValueError:
                continue
            if 0 <= x <= 180.5:
                rows.append({"angle_deg": x, "value": y})
    ded = {round(r["angle_deg"], 8): r for r in rows}
    return list(ded.values())


def run_optman(
    input_text: str,
    *,
    input_filename: str = "optman.inp",
    args: list[str] | None = None,
    timeout: float | None = None,
    keep_files: bool = False,
) -> dict[str, Any]:
    st = status()
    if not st["available"]:
        raise RuntimeError(
            "OPTMAN is not configured. Set OPTMAN_EXECUTABLE. / OPTMAN не настроен; укажите OPTMAN_EXECUTABLE."
        )
    exe = Path(OPTMAN_EXECUTABLE).resolve()
    if exe.suffix.lower() in {".bat", ".cmd"}:
        raise ValueError("Configure the OPTMAN executable directly, without a batch wrapper")
    started = time.time()
    tmp_obj = None
    if keep_files:
        work = Path(tempfile.mkdtemp(prefix="nrv_optman_"))
    else:
        tmp_obj = tempfile.TemporaryDirectory(prefix="nrv_optman_")
        work = Path(tmp_obj.name)
    inp = work / Path(input_filename).name
    inp.write_text(input_text, encoding="utf-8")
    template = OPTMAN_COMMAND_TEMPLATE or '"{executable}"'
    # Разбираем шаблон до подстановки, чтобы путь с пробелами остался одним аргументом
    arguments = [
        part.format(executable=str(exe), input=str(inp), workdir=str(work))
        for part in shlex.split(template, posix=True)
    ]
    if not arguments or arguments[0] != str(exe):
        raise ValueError("OPTMAN_COMMAND_TEMPLATE must start with {executable}")
    with inp.open("rb") as stdin:
        proc = subprocess.run(
            arguments + list(args or []),
            cwd=work,
            stdin=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout or OPTMAN_TIMEOUT,
            check=False,
            shell=False,
        )
    files = []
    best = []
    for p in sorted(work.iterdir()):
        if not p.is_file() or p == inp:
            continue
        raw = p.read_bytes()
        text = raw.decode("utf-8", errors="replace") if len(raw) < 10_000_000 else ""
        series = _numeric_series(text)
        if len(series) > len(best):
            best = series
        files.append({"name": p.name, "size": len(raw), "series_points": len(series), "preview": text[:2000]})
    result = {
        "ok": proc.returncode == 0,
        "return_code": proc.returncode,
        "elapsed_seconds": round(time.time() - started, 3),
        "stdout": proc.stdout.decode("utf-8", errors="replace")[-8000:],
        "stderr": proc.stderr.decode("utf-8", errors="replace")[-8000:],
        "angular_distribution": best,
        "files": files,
        "working_directory": str(work) if keep_files else None,
    }
    if tmp_obj is not None:
        tmp_obj.cleanup()
    return result
