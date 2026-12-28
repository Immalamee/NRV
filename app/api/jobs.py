from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from app.sessions import SERVER, current
from app.services.job_queue import SERVER_JOB_KINDS, STANDARD_JOB_PREFIX, _read_summary
from app.services.job_queue import cancel as cancel_job
from app.services.job_queue import get_job as unified_get_job
from app.services.job_queue import list_jobs as unified_list_jobs
from app.services.job_queue import retry as retry_job
from app.services.job_queue import submit as submit_job

from .schemas import UnifiedJobRequest

router = APIRouter()


@router.post("/jobs")
def unified_job_submit(req: UnifiedJobRequest):
    if SERVER and req.kind not in SERVER_JOB_KINDS:
        raise HTTPException(403, "Operation unavailable")
    if req.kind == "hub_plan":
        raise HTTPException(status_code=403, detail="Chat plans require confirmation.")
    try:
        return submit_job(req.kind, req.payload, req.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _visible(request, item):
    if not SERVER or not item or item.get("kind") != "hub_plan":
        return True
    from app.services.hub_plans import _scope_key

    dialog = request.headers.get("x-nrv-conversation")
    return bool(dialog and item.get("hub_owner") == _scope_key((current(), dialog)))


def _require_job(request, job_id):
    if job_id.startswith(STANDARD_JOB_PREFIX) or (SERVER and not _visible(request, _read_summary(job_id))):
        raise HTTPException(status_code=404, detail="Job not found.")


@router.get("/jobs")
def unified_jobs(request: Request, limit: int = 100):
    count = max(1, min(limit, 1000))
    items = unified_list_jobs(100000 if SERVER else count, include_standard=False)
    return {"items": [item for item in items if _visible(request, item)][:count]}


@router.get("/jobs/{job_id}")
def unified_job(request: Request, job_id: str, summary: bool = False):
    _require_job(request, job_id)

    item = _read_summary(job_id) if summary else unified_get_job(job_id)
    if not item:
        raise HTTPException(status_code=404, detail="Job not found. / Задание не найдено")
    item.pop("source_series", None)
    return item


@router.post("/jobs/{job_id}/cancel")
def unified_job_cancel(request: Request, job_id: str):
    _require_job(request, job_id)
    try:
        return cancel_job(job_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Job not found. / Задание не найдено")


@router.post("/jobs/{job_id}/retry")
def unified_job_retry(request: Request, job_id: str):
    _require_job(request, job_id)
    try:
        return retry_job(job_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Job not found. / Задание не найдено")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
