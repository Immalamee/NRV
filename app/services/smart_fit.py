"""Запуск поставляемого координатора OpticMod. Рабочие файлы ветвей остаются закрыты."""

import hashlib
import os
import subprocess
import time
from uuid import uuid4

from app.sessions import private
from app.config import PROJECT_ROOT, STORAGE_ROOT, NRV_JOB_WORKERS
from app.services.process_lifecycle import owned_calculation

VERSION = "SmartFit-v1.0-RC"
PACKAGE = PROJECT_ROOT / "nrv_opticmod" / VERSION
RUNS = STORAGE_ROOT / "smart_fit"
SLOTS = os.getenv("OPTICMOD_SLOTS", str(max(1, min(2, NRV_JOB_WORKERS, os.cpu_count() or 1))))
HASHES = {
    "SmartFit.exe": "2b3f33ee69dd0da2476ba25c7ac9c565b39c425632742ab89be0d70a6dd65799",
    "gate/guard.exe": "8586a63efdde183d2776fcdab871d3440e8deaca1bbe3714aa06c66009f8df3d",
    "gate/candidate.exe": "6f364668164650d55e47d6756c669819541d7535f86d26bc61f0064557e33d58",
}


def check_installation():
    if os.name != "nt" or SLOTS not in ("1", "2"):
        raise ValueError("Smart Fit environment unavailable")
    for name, digest in HASHES.items():
        path = PACKAGE / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError("Smart Fit module unavailable")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Smart Fit integrity check failed")


def launch(mode, files, cancel=None):
    if mode not in ("Standard", "Smart") or set(files) != {"elastic.txt", "expdata.els", "points.txt"}:
        raise ValueError("Invalid Smart Fit request")
    task = private(RUNS) / uuid4().hex
    source, output = task / "input", task / "output"
    start = time.monotonic()
    try:
        check_installation()
        source.mkdir(parents=True)
        for name, data in files.items():
            (source / name).write_bytes(data)
        with (
            (task / "launch.log").open("xb") as log,
            subprocess.Popen(
                [PACKAGE / "SmartFit.exe", mode, source, output],
                cwd=task,
                env=dict(os.environ, OPTICMOD_SLOTS=SLOTS),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as process,
            owned_calculation(process),
        ):
            while process.poll() is None:
                if cancel and cancel() and output.is_dir():
                    (output / "cancel").touch()
                if time.monotonic() - start > 120:
                    raise ValueError("Smart Fit timed out")
                time.sleep(0.03)
        if cancel and cancel():
            raise ValueError("Calculation cancelled")
        if process.returncode == 2:
            status = (output / "status.txt").read_text("ascii").strip()
            if status == "cancelled":
                raise ValueError("Calculation cancelled")
            if status == "no_valid_result":
                raise ValueError("No valid fit result")
        if process.returncode:
            raise ValueError("Smart Fit request or protection check failed")
        if any((source / name).read_bytes() != data for name, data in files.items()):
            raise ValueError("Smart Fit integrity check failed")
    except OSError as exc:
        raise ValueError("Smart Fit environment unavailable") from exc
    return task, time.monotonic() - start
