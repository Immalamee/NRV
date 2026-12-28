from __future__ import annotations

from contextlib import ExitStack
import logging
import json
import math
import threading
import time
import uuid
import subprocess
import sys
import os
import queue
import re
from app import sessions
from app.sessions import SERVER, private
from fastapi import HTTPException
from pathlib import Path
from typing import Any, Callable

from app.config import JOBS_ROOT, NRV_JOB_WORKERS

_LOCK = threading.RLock()
_QUEUE = queue.Queue()
_WORKERS: list[threading.Thread] = []
_STOP = threading.Event()
_PROCESSES: dict[str, subprocess.Popen] = {}
_READY = threading.Condition(_LOCK)
_WAITING: list[tuple[str, str]] = []
_ACTIVE: set[str] = set()
SERVER_JOB_KINDS = frozenset({"optical_calculation", "optical_workflow", "workflow_resume"})
JOB_TIMEOUT = float(os.getenv("NRV_JOB_TIMEOUT", "1800"))
PER_OWNER = int(os.getenv("NRV_WAIT_PER_OWNER", "3"))
TOTAL_WAIT = int(os.getenv("NRV_WAIT_TOTAL", "30"))


def _all_jobs():
    if not SERVER:
        yield from list_jobs(100000)
        return
    for uid in sessions.owners():
        token = sessions.owner.set(uid)
        try:
            yield from list_jobs(100000)
        finally:
            sessions.owner.reset(token)


def _take():
    with _READY:
        while not _STOP.is_set():
            for i, (uid, ident) in enumerate(_WAITING):
                if uid in _ACTIVE:
                    continue
                _WAITING.pop(i)
                sessions.owner.set(uid)
                if not sessions.active(uid):
                    cancel(ident)
                    sessions.owner.set("")
                    break
                _ACTIVE.add(uid)
                return ident
            else:
                _READY.wait(0.25)
        raise queue.Empty


def expire():
    with _LOCK:
        expiry = sessions.owners()
        for uid, ident in _WAITING.copy():
            if expiry.get(uid, 0) <= time.time():
                token = sessions.owner.set(uid)
                try:
                    cancel(ident)
                finally:
                    sessions.owner.reset(token)
        busy = _ACTIVE.copy()
    sessions.collect(expiry, busy)


def start() -> None:
    with _LOCK:
        if any(t.is_alive() for t in _WORKERS):
            return
        _STOP.clear()
        _WORKERS.clear()
        _WAITING.clear()
        _ACTIVE.clear()
        while not _QUEUE.empty():
            try:
                _QUEUE.get_nowait()
            except queue.Empty:
                break
        for job in _all_jobs():
            if job.get("status") in {"queued", "running"}:
                job.update(
                    status="cancelled",
                    cancel_requested=True,
                    stage="interrupted",
                    message="Interrupted by server restart",
                    finished_at=int(time.time()),
                )
                _path(job["id"]).with_suffix(".cancel").touch()
                _write_summary(job)
        for index in range(max(1, NRV_JOB_WORKERS)):
            t = threading.Thread(target=_worker, name=f"nrv-job-{index}", daemon=True)
            _WORKERS.append(t)
            t.start()


def _worker() -> None:
    while not _STOP.is_set():
        try:
            job_id = _take() if SERVER else _QUEUE.get(timeout=0.2)
        except queue.Empty:
            continue
        try:
            job = _read_summary(job_id)
            if not job or job.get("cancel_requested") or _STOP.is_set():
                continue
            log_path = _path(job_id).with_suffix(".log")
            with log_path.open("w", encoding="utf8") as output, ExitStack() as lifetime:
                env = dict(
                    os.environ,
                    NRV_JOBS_ROOT=str(JOBS_ROOT),
                    NRV_ORIGINAL_PARENT_JOB_ID=job_id,
                    NRV_ORIGINAL_CANCEL_FILE=str(_path(job_id).with_suffix(".cancel").resolve()),
                )
                if SERVER:
                    uid = sessions.current()
                    env.update(
                        NRV_JOB_OWNER=uid,
                        NRV_LLM_ENABLED="0",
                        NRV_ORIGINAL_WORK_ROOT=str(sessions.ROOT / "native" / uid),
                    )
                executable = sys.executable
                if os.name == "nt" and sys.prefix != sys.base_prefix:
                    # Под Windows запуск через venv может породить дочерний процесс до привязки к Job Object
                    executable = sys._base_executable
                    env["PYTHONPATH"] = (
                        str(Path(sys.prefix) / "Lib" / "site-packages")
                        + os.pathsep
                        + env.get("PYTHONPATH", "")
                    )
                with _LOCK:
                    if _STOP.is_set():
                        continue
                    process = subprocess.Popen(
                        [executable, "-m", "app.services.job_worker", job_id],
                        cwd=str(Path(__file__).resolve().parents[2]),
                        env=env,
                        stdout=output,
                        stderr=output,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    from app.services.process_lifecycle import own_process, owned_calculation

                    if SERVER:
                        lifetime.enter_context(owned_calculation(process))
                    else:
                        own_process(process)
                    _PROCESSES[job_id] = process
                deadline = time.monotonic() + JOB_TIMEOUT
                timed_out = False
                while process.poll() is None:
                    if SERVER and time.monotonic() >= deadline:
                        # Файл отмены привёл бы к гонке между статусами «отменено» и «тайм-аут».
                        timed_out = True
                        process.terminate()
                        break
                    if _STOP.wait(0.1) or _path(job_id).with_suffix(".cancel").exists():
                        # Даём обработчику прочитать файл отмены и остановить OpticMod
                        try:
                            process.wait(
                                timeout=2.5 if job["kind"] in {"optical_workflow", "workflow_resume"} else 0.6
                            )
                        except subprocess.TimeoutExpired:
                            process.terminate()
                        break
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
                with _LOCK:
                    _PROCESSES.pop(job_id, None)
                    job = _read_summary(job_id) or job
                    if SERVER and job.get("status") in {"completed", "failed"} and not timed_out:
                        continue
                    if timed_out and job.get("status") in {"queued", "running"}:
                        job.update(
                            status="failed",
                            stage="timeout",
                            error="Calculation timeout",
                            result=None,
                            finished_at=int(time.time()),
                        )
                        _write_summary(job)
                    elif job.get("cancel_requested") or _STOP.is_set():
                        job.update(
                            status="cancelled",
                            cancel_requested=True,
                            stage="stopped",
                            result=None,
                            finished_at=int(time.time()),
                        )
                        _write_summary(job)
                        if workflow_id := (job.get("result_preview") or {}).get("workflow_id"):
                            from app.services.workflow_store import mark_cancelled

                            mark_cancelled(workflow_id)
                    elif job.get("status") in {"queued", "running"}:
                        job.update(
                            status="failed",
                            stage="error",
                            error=f"Calculation failed ({job_id})"
                            if SERVER
                            else f"Worker exited with code {process.returncode}; see {log_path.name}",
                            finished_at=int(time.time()),
                        )
                        _write_summary(job)
        except Exception as exc:
            with _LOCK:
                _PROCESSES.pop(job_id, None)
                job = _read_summary(job_id)
                if job:
                    logging.exception("Worker failure %s", job_id)
                    job.update(
                        status="failed",
                        error=f"Calculation failed ({job_id})" if SERVER else str(exc),
                        finished_at=int(time.time()),
                    )
                    _write_summary(job)
        finally:
            if SERVER:
                with _READY:
                    _ACTIVE.discard(sessions.current())
                    _READY.notify_all()
                sessions.owner.set("")
            else:
                _QUEUE.task_done()


def shutdown() -> None:
    with _LOCK:
        _STOP.set()
        _READY.notify_all()
        processes = list(_PROCESSES.values())
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for job in _all_jobs():
            if job.get("status") in {"queued", "running"}:
                job.update(
                    status="cancelled",
                    cancel_requested=True,
                    stage="shutdown",
                    message="Server is stopping",
                    finished_at=int(time.time()),
                )
                _path(job["id"]).with_suffix(".cancel").touch()
                _write_summary(job)
    for worker in _WORKERS:
        worker.join(timeout=2.5)
    from app.services.process_lifecycle import close_owned_processes

    close_owned_processes()


STANDARD_JOB_PREFIX = "JOB-HUB-STANDARD-"


def _path(job_id: str) -> Path:
    if SERVER and not re.fullmatch(r"JOB-[A-Za-z0-9_-]{1,125}", job_id):
        raise HTTPException(404, "Not found")
    return private(JOBS_ROOT) / f"{job_id}.json"


def _replace(tmp: Path, path: Path) -> None:
    # Под Windows файл может ненадолго остаться открытым у читателя или антивируса
    for attempt in range(50):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(0.01)


_SUMMARY_FIELDS = {
    "id",
    "kind",
    "title",
    "status",
    "stage",
    "message",
    "progress",
    "error",
    "created_at",
    "updated_at",
    "started_at",
    "finished_at",
    "elapsed_seconds",
    "cancel_requested",
    "hub_owner",
    "hub_plan_id",
    "hub_revision",
    "hub_checkpoint",
    "attempt",
    "parent_id",
    "child_job_id",
}


def _write_summary(job: dict) -> None:
    path = _path(job["id"]).with_suffix(".meta.json")
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    summary = {k: v for k, v in job.items() if k in _SUMMARY_FIELDS}
    preview = job.get("result_preview")
    if isinstance(preview, dict):
        summary["result_preview"] = {
            k: v
            for k, v in preview.items()
            if k
            in {"stage", "current_stage", "progress", "message", "status", "workflow_id", "selected_grid"}
        }
    tmp.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf8")
    _replace(tmp, path)


def _read_job_json(path: Path) -> dict:
    # Другой процесс мог заменить файл между проверкой и чтением
    for attempt in range(4):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (PermissionError, FileNotFoundError):
            if attempt == 3:
                raise
            time.sleep(0.01)


def _read_summary(job_id: str) -> dict | None:
    """Для списка заданий читаем сводку, полный расчёт с кривыми может занимать сотни мегабайт"""
    with _LOCK:
        path = _path(job_id)
        meta = path.with_suffix(".meta.json")
        try:
            if meta.is_file():
                return _read_job_json(meta)
            with path.open(encoding="utf8") as stream:
                prefix = stream.read(65536)
            decoder = json.JSONDecoder()
            cursor = prefix.index("{") + 1
            summary = {"id": job_id, "created_at": int(path.stat().st_mtime)}
            try:
                summary["created_at"] = int(job_id.split("-")[1])
            except (ValueError, IndexError):
                logging.getLogger(__name__).debug("Время создания задания", exc_info=True)
            while cursor < len(prefix):
                cursor += len(prefix[cursor:]) - len(prefix[cursor:].lstrip(" \r\n\t,"))
                key, cursor = decoder.raw_decode(prefix, cursor)
                cursor = prefix.index(":", cursor) + 1
                cursor += len(prefix[cursor:]) - len(prefix[cursor:].lstrip())
                if key in {"payload", "result", "result_preview"}:
                    break
                value, cursor = decoder.raw_decode(prefix, cursor)
                if key in _SUMMARY_FIELDS:
                    summary[key] = value
            return summary
        except (OSError, ValueError):
            return None


def _json_safe(value: Any) -> Any:
    # В диагностике неудачных попыток встречаются NaN и Inf, браузер такой JSON не прочитает
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _write(job: dict[str, Any]) -> None:
    with _LOCK:
        private(JOBS_ROOT).mkdir(parents=True, exist_ok=True)
        job["updated_at"] = int(time.time())
        if job.get("started_at"):
            job["elapsed_seconds"] = max(0, int(time.time()) - int(job["started_at"]))
        p = _path(job["id"])
        tmp = p.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_text(
            json.dumps(_json_safe(job), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
        )
        _replace(tmp, p)
        _write_summary(job)


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        p = _path(job_id)
        if not p.exists():
            return None
        try:
            job = _read_job_json(p)
            cancelled = p.with_suffix(".cancel").exists()
            if cancelled:
                job["cancel_requested"] = True
            if cancelled or (SERVER and job.get("status") in {"queued", "running"}):
                meta = _read_summary(job_id)
                if meta and meta.get("status") in {"cancelled", "failed"}:
                    job.update(meta)
                    job["result"] = None
            return job
        except (OSError, ValueError):
            return None


def list_jobs(
    limit: int = 100, *, include_standard: bool = True, standard_owner: str | None = None
) -> list[dict[str, Any]]:
    items = []
    if private(JOBS_ROOT).exists():
        for p in private(JOBS_ROOT).glob("JOB-*.json"):
            if p.name.endswith(".meta.json") or (
                not include_standard and p.name.startswith(STANDARD_JOB_PREFIX)
            ):
                continue
            item = _read_summary(p.stem)
            if item and (
                standard_owner is None
                or (
                    item.get("hub_owner") == standard_owner
                    and item.get("status") == "completed"
                    and not item.get("hub_checkpoint")
                )
            ):
                items.append(item)
    items.sort(
        key=lambda x: (x.get("created_at", 0), x.get("hub_revision", 0), x.get("finished_at") or 0),
        reverse=True,
    )
    return items[:limit]


class JobContext:
    def __init__(self, job_id: str):
        self.job_id = job_id

    def update(
        self,
        progress: float | None = None,
        stage: str | None = None,
        message: str | None = None,
        result_preview: Any = None,
    ):
        with _LOCK:
            job = get_job(self.job_id)
            if not job or job.get("cancel_requested"):
                return
            if progress is not None:
                job["progress"] = max(0, min(100, round(float(progress), 2)))
            if stage is not None:
                job["stage"] = stage
            if message is not None:
                job["message"] = message
            if result_preview is not None:
                job["result_preview"] = result_preview
            _write(job)

    def cancelled(self) -> bool:
        return _path(self.job_id).with_suffix(".cancel").exists() or bool(
            (get_job(self.job_id) or {}).get("cancel_requested")
        )

    def check(self):
        if self.cancelled():
            raise InterruptedError("The job was stopped by the user. / Задание остановлено пользователем.")


def _handler(kind: str) -> Callable[[dict[str, Any], JobContext], Any]:
    if kind == "hub_plan":
        from app.services.hub_plans import execute

        return execute
    if kind == "article_search":

        def article(payload, ctx):
            from app.services.web_article_agent import (
                create_web_job,
                run_web_job,
                read_web_job,
                cancel_web_job,
            )

            child = create_web_job(**payload)
            child_id = child["id"]
            job = get_job(ctx.job_id) or {}
            job["child_job_id"] = child_id
            _write(job)
            import threading

            result_box = {}
            t = threading.Thread(
                target=lambda: result_box.setdefault("value", run_web_job(child_id)), daemon=True
            )
            t.start()
            while t.is_alive():
                child_state = read_web_job(child_id) or {}
                total = max(1, int(child_state.get("progress_total") or child_state.get("selected") or 1))
                current = int(child_state.get("progress_current") or child_state.get("processed_total") or 0)
                ctx.update(
                    current / total * 95,
                    str(child_state.get("phase") or "publication search"),
                    str(child_state.get("progress_message") or child_state.get("current_article") or ""),
                )
                if ctx.cancelled():
                    cancel_web_job(child_id)
                time.sleep(0.5)
            return result_box.get("value") or read_web_job(child_id)

        return article
    if kind == "systematics_map":

        def sysmap(payload, ctx):
            from app.services.systematics import build_applicability_map

            def progress(cur, total, msg):
                ctx.update(5 + 90 * cur / max(total, 1), "applicability map", msg)

            return build_applicability_map(
                **payload, progress_callback=progress, cancel_callback=ctx.cancelled
            )

        return sysmap
    if kind in {"workflow_resume", "optical_workflow"}:

        def optical_workflow(payload, ctx):
            from app.services.adaptive_optical_workflow import run_adaptive_optical_workflow

            workflow_id = payload.get("workflow_id")

            def progress(event):
                nonlocal workflow_id
                ctx.check()
                workflow_id = event.get("workflow_id") or workflow_id
                ctx.update(
                    event.get("progress"),
                    str(event.get("stage") or "optical workflow"),
                    str(event.get("message") or ""),
                    result_preview=event | {"workflow_id": workflow_id},
                )

            if kind == "workflow_resume":
                from app.api.optical_workflows import _resume_optical_workflow
                from app.api.schemas import OpticalWorkflowRequest

                ctx.check()
                return _resume_optical_workflow(
                    payload["workflow_id"],
                    OpticalWorkflowRequest(**payload["request"]),
                    progress_callback=progress,
                    cancel_callback=ctx.cancelled,
                )
            return run_adaptive_optical_workflow(
                **{"fit_engine": "nrv_ai", **payload},
                progress_callback=progress,
                cancel_callback=ctx.cancelled,
            )

        return optical_workflow
    if kind == "optical_calculation":

        def optical(payload, ctx):
            from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering

            ctx.update(10, "preparation", "Validating optical-model parameters")
            ctx.check()
            request = OpticalModelInput(**{"fit_engine": "nrv_ai", **payload})
            result = calculate_elastic_scattering(request, cancel=ctx.cancelled)
            ctx.check()
            ctx.update(95, "saving", "Preparing the result")
            return result

        return optical
    if kind == "mass_fitting":

        def batch(payload, ctx):
            from app.services.kb_store import read_dataset_frames
            from app.services.omp_presets import choose_preset
            from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering

            frames = read_dataset_frames(100000)[: int(payload.get("max_cases", 20))]
            results = []
            for i, frame in enumerate(frames, 1):
                ctx.check()
                p = frame.get("projectile") or {}
                t = frame.get("target") or {}
                projectile = p.get("normalized") or p.get("raw")
                target = t.get("normalized") or t.get("raw")
                energy = frame.get("energy_mev")
                if not projectile or not target or energy is None:
                    continue
                ctx.update(
                    (i - 1) / max(len(frames), 1) * 95,
                    "batch fitting",
                    f"{projectile} + {target}, {energy} MeV",
                )
                preset = choose_preset(projectile, target, float(energy))
                fields = {k: v for k, v in preset.items() if k in OpticalModelInput.model_fields}
                try:
                    inp = OpticalModelInput(
                        projectile=projectile,
                        target=target,
                        energy_mev=float(energy),
                        energy_frame=frame.get("energy_frame") or "lab",
                        solver_mode=payload.get("solver_mode", "nrv_original"),
                        experimental_points=frame.get("points"),
                        experimental_angle_frame=frame.get("angle_frame") or "cm",
                        experimental_value_frame=frame.get("value_frame") or None,
                        experimental_observable=frame.get("observable"),
                        dataset_frame_id=frame.get("id"),
                        fit=True,
                        **fields,
                    )
                    calc = calculate_elastic_scattering(inp)
                    results.append(
                        {"dataset_id": frame.get("id"), "system": f"{projectile} + {target}", "result": calc}
                    )
                except InterruptedError:
                    raise
                except Exception as exc:
                    results.append({"dataset_id": frame.get("id"), "error": str(exc)})
            return {"items": results, "count": len(results)}

        return batch
    raise ValueError(f"Unknown job type: {kind}. / Неизвестный тип задания: {kind}")


def submit(
    kind: str,
    payload: dict[str, Any],
    title: str | None = None,
    parent_id: str | None = None,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    if SERVER and kind != "hub_plan" and kind not in SERVER_JOB_KINDS:
        raise HTTPException(403, "Operation unavailable")
    snapshot_data = None
    if SERVER and kind != "hub_plan":
        from app.services.dataset_catalog import require_series

        data = payload
        if kind == "workflow_resume":
            from app.api.schemas import OpticalWorkflowRequest

            data = OpticalWorkflowRequest.model_validate(payload.get("request")).model_dump()
            payload = {"workflow_id": payload.get("workflow_id"), "request": data}
        ids = data.get("dataset_series_ids") or []
        if not isinstance(ids, list):
            raise ValueError("Invalid series")
        ids = ids + [data[k] for k in ("dataset_frame_id", "dataset_id") if data.get(k)]
        if ids:
            snapshot_data = require_series(ids)
        external = data.get("external_calculator")
        if external and (
            not isinstance(external, dict)
            or external.get("calculator_id")
            not in set(os.getenv("NRV_ALLOWED_CALCULATORS", "").split(",")) - {""}
        ):
            raise HTTPException(403, "External calculators are not enabled")
        if kind == "workflow_resume" or payload.get("workflow_id"):
            from app.services.workflow_store import load_workflow, WorkflowStateError

            try:
                load_workflow(str(payload["workflow_id"]))
            except WorkflowStateError:
                raise HTTPException(404, "Not found")
    if kind == "agent_request":
        raise ValueError("Legacy agent requests are retired. Prepare and confirm a plan in the NRV chat.")
    if kind in {"optical_calculation", "optical_workflow"}:
        from app.services.fit_core import resolve_request

        payload = resolve_request(payload)
        if payload.get("fit_kernel") == "smart_fit_rc":
            from app.services.opticmod_fit import snapshot

            if kind == "optical_calculation":
                payload = snapshot(payload)
            else:
                data = snapshot(
                    dict(
                        payload,
                        fit=True,
                        dataset_frame_id=payload.get("dataset_id"),
                        series_locale=payload.get("locale", "en"),
                    )
                )
                payload["fit_data"] = {
                    key: data[key]
                    for key in (
                        "experimental_points",
                        "fit_series",
                        "experimental_energy_mev",
                        "experimental_energy_frame",
                        "experimental_observable",
                        "experimental_angle_frame",
                        "experimental_value_frame",
                        "dataset_frame_id",
                    )
                }
    selection = payload.get("external_calculator")
    if kind == "optical_workflow" and selection is not None:
        from app.services.profile_optical_workflow import (
            ProfileCurves,
            candidate_error,
            pin_external_selection,
            prepare_candidates,
            read_external_experiment,
        )

        selected = payload.get("dataset_id")
        snapshot = read_external_experiment(selected) if selected else None
        payload = {
            **payload,
            "external_calculator": pin_external_selection(selection),
            "fit_engine": payload.get("fit_engine") or "nrv_ai",
            "source_mode": payload.get("source_mode") or "auto",
            "_external_experiment": {"id": selected, "dataset": snapshot} if selected else None,
        }
        backend = ProfileCurves(
            payload["external_calculator"],
            payload | {"energy_frame": payload.get("energy_frame", "lab")},
            None,
            [],
        )
        starts, exclusions = prepare_candidates(backend, payload)
        if not starts:
            raise ValueError(candidate_error(exclusions))
    if kind in {"optical_calculation", "optical_workflow"}:
        from app.services.optical_model import DEFAULT_FIT_ENGINE

        engine = payload.get("fit_engine") or ("nrv_ai" if parent_id or selection else DEFAULT_FIT_ENGINE)
        if engine not in ("nrv_ai", "nrv_legacy"):
            raise ValueError("Unknown optical fitting module.")
        fitting = (
            payload.get("fit", False) if kind == "optical_calculation" else payload.get("auto_fit", True)
        )
        if (
            fitting
            and not selection
            and engine == "nrv_legacy"
            and (payload.get("solver_mode") or "nrv_original") != "nrv_original"
        ):
            raise ValueError("NRV Legacy requires the NRV1 (OpticMod) solver. Choose NRV1 or select NRV-AI.")
        payload = {**payload, "fit_engine": engine}
    if (
        kind == "optical_calculation"
        and isinstance(selection, dict)
        and not selection.get("profile_revision")
    ):
        from app.services.calculator_adapter import CalculatorRegistry

        identifier = selection.get("calculator_id")
        if isinstance(identifier, str):
            profile = CalculatorRegistry().profiles.get(identifier)
            if profile and profile.revision:
                payload = {
                    **payload,
                    "external_calculator": {**selection, "profile_revision": profile.revision},
                }
    if SERVER and kind == "optical_calculation":
        title = "{projectile} + {target} · {energy_mev} MeV · {energy_frame}".format_map(
            {**dict(projectile="?", target="?", energy_mev="?", energy_frame="lab"), **payload}
        )
    start()
    now = int(time.time())
    job = {
        "id": f"JOB-{int(time.time())}-{uuid.uuid4().hex[:8]}",
        "kind": kind,
        "title": title or kind,
        "status": "queued",
        "stage": "queue",
        "message": "Waiting to start",
        "progress": 0,
        "payload": payload,
        "result": None,
        "error": None,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "finished_at": None,
        "elapsed_seconds": 0,
        "cancel_requested": False,
        "attempt": 1,
        "parent_id": parent_id,
    }
    with _LOCK:
        if _STOP.is_set():
            raise RuntimeError("Server is stopping")
        if idempotency_key:
            prefix = STANDARD_JOB_PREFIX if payload.get("standard") else "JOB-HUB-"
            job["id"] = f"{prefix}{idempotency_key}"
            if payload.get("standard") or (SERVER and kind == "hub_plan"):
                job["hub_owner"] = payload["owner"]
            if payload.get("standard"):
                job.update(
                    hub_plan_id=payload["plan_id"],
                    hub_revision=payload["revision"],
                    hub_checkpoint=payload.get("checkpoint"),
                )
            existing = get_job(job["id"])
            if existing:
                return existing
        if SERVER:
            uid = sessions.current()
            if not sessions.active(uid):
                raise HTTPException(401, "Session expired")
            queued = sum(key == uid for key, _ in _WAITING)
            # Пока поток просыпается, первая готовая задача уже занимает свободный слот.
            slots = max(0, len(_WORKERS) - len(_ACTIVE))
            reserved = list(dict.fromkeys(key for key, _ in _WAITING if key not in _ACTIVE))[:slots]
            direct = uid not in _ACTIVE and not queued and len(reserved) < slots
            if not direct and queued - int(uid in reserved) >= PER_OWNER:
                raise HTTPException(429, "Your queue is full", headers={"Retry-After": "2"})
            if not direct and len(_WAITING) - len(reserved) >= TOTAL_WAIT:
                raise HTTPException(503, "Server queue is full", headers={"Retry-After": "2"})
            from app.services.fit_core.history import parent

            if ancestor := parent.get():
                job["parent_fit_session"] = ancestor
            if snapshot_data:
                job["source_series"] = snapshot_data
            _write(job)
            _WAITING.append((uid, job["id"]))
            _READY.notify_all()
        else:
            _write(job)
            _QUEUE.put(job["id"])
    job.pop("source_series", None)
    return job


def wait_result(kind, payload):
    """Preserve synchronous API responses while using the same execution slots."""
    job = submit(kind, payload)
    while True:
        status = _read_summary(job["id"])["status"]
        if status == "completed":
            return get_job(job["id"])["result"]
        if status in {"failed", "cancelled"}:
            raise HTTPException(409, "Calculation " + status)
        time.sleep(0.1)


def _run(job_id: str):
    with _LOCK:
        job = get_job(job_id)
        if not job:
            return
        if job.get("cancel_requested") or _STOP.is_set():
            job["status"] = "cancelled"
            job["finished_at"] = int(time.time())
            _write(job)
            return
        job.update(status="running", stage="start", message="Job started", started_at=int(time.time()))
        _write(job)
    ctx = JobContext(job_id)
    try:
        from app.services.kb_store import frozen_series
        from app.services.fit_core.history import parent

        parent_token = parent.set(job.get("parent_fit_session"))
        snapshot_token = frozen_series.set(job.get("source_series"))
        try:
            result = _handler(job["kind"])(job.get("payload") or {}, ctx)
        finally:
            frozen_series.reset(snapshot_token)
            parent.reset(parent_token)
        job = get_job(job_id) or job
        if job.get("cancel_requested"):
            job.update(status="cancelled", stage="stopped", message="Stopped by the user")
        else:
            job.update(
                status="completed", stage="completed", message="Job completed", progress=100, result=result
            )
    except InterruptedError as exc:
        job = get_job(job_id) or job
        job.update(status="cancelled", stage="stopped", message=str(exc))
    except Exception as exc:
        job = get_job(job_id) or job
        if SERVER:
            import traceback

            traceback.print_exc()
        job.update(
            status="failed",
            stage="error",
            message="Job failed",
            error=f"Calculation failed ({job_id})" if SERVER else f"{type(exc).__name__}: {exc}",
        )
        if job.get("kind") == "hub_plan" and (job.get("payload") or {}).get("standard"):
            from app.services.hub_plans import StandardResearchFailure

            if isinstance(exc, StandardResearchFailure):
                job["result"] = exc.result
    with _LOCK:
        latest = get_job(job_id) or job
        if latest.get("cancel_requested") or ctx.cancelled():
            job.update(
                status="cancelled",
                cancel_requested=True,
                stage="stopped",
                result=None,
                message=latest.get("message", "Stopped"),
            )
        job["finished_at"] = int(time.time())
        _write(job)


def cancel(job_id: str) -> dict[str, Any]:
    with _LOCK:
        job = _read_summary(job_id)
        if not job:
            raise FileNotFoundError(job_id)
        if job.get("status") in {"completed", "failed", "cancelled"}:
            return job
        if SERVER and (sessions.current(), job_id) in _WAITING:
            _WAITING.remove((sessions.current(), job_id))
            _READY.notify_all()
        job["cancel_requested"] = True
        job["message"] = "Stop requested"
        _path(job_id).with_suffix(".cancel").touch()
        if job.get("status") == "queued":
            job.update(status="cancelled", finished_at=int(time.time()))
        _write_summary(job)
        return job


def retry(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job:
        raise FileNotFoundError(job_id)
    if job["kind"] == "hub_plan":
        raise ValueError("Chat plans require a new confirmation before retrying.")
    return submit(job["kind"], job.get("payload") or {}, title=f"Retry: {job.get('title')}", parent_id=job_id)
