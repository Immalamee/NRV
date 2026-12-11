from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services.job_queue import STANDARD_JOB_PREFIX
from app.services.job_queue import cancel as cancel_job
from app.services.job_queue import get_job as unified_get_job
from app.services.job_queue import list_jobs as unified_list_jobs
from app.services.job_queue import retry as retry_job
from app.services.job_queue import submit as submit_job

from .schemas import UnifiedJobRequest

router = APIRouter()


@router.post("/jobs")
def unified_job_submit(req: UnifiedJobRequest):
    if req.kind == "hub_plan":
        raise HTTPException(status_code=403, detail="Chat plans require confirmation.")
    try:
        return submit_job(req.kind, req.payload, req.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/jobs")
def unified_jobs(limit: int = 100):
    return {"items": unified_list_jobs(max(1, min(limit, 1000)), include_standard=False)}


@router.get("/jobs/{job_id}")
def unified_job(job_id: str, summary: bool = False):
    if job_id.startswith(STANDARD_JOB_PREFIX):
        raise HTTPException(status_code=404, detail="Job not found.")
    from app.services.job_queue import _read_summary

    item = _read_summary(job_id) if summary else unified_get_job(job_id)
    if not item:
        raise HTTPException(status_code=404, detail="Job not found. / Задание не найдено")
    return item


@router.post("/jobs/{job_id}/cancel")
def unified_job_cancel(job_id: str):
    if job_id.startswith(STANDARD_JOB_PREFIX):
        raise HTTPException(status_code=404, detail="Job not found.")
    try:
        return cancel_job(job_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Job not found. / Задание не найдено")


@router.post("/jobs/{job_id}/retry")
def unified_job_retry(job_id: str):
    if job_id.startswith(STANDARD_JOB_PREFIX):
        raise HTTPException(status_code=404, detail="Job not found.")
    try:
        return retry_job(job_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Job not found. / Задание не найдено")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
