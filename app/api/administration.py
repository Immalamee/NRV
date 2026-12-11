from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.services.mass_table import sync_mass_table
from app.services.mass_table import table_summary as mass_table_summary
from app.services.optman import run_optman
from app.services.optman import status as optman_status
from app.services.rule_manager import edit_rule, managed_rules, review_rule

from .local_access import _require_local_module_access
from .nuclear_data import invalidate_chart_cache
from .run_records import _run_reference, _safe_create_run
from .schemas import OptmanTextRequest, RuleEditRequest, RuleReviewRequest

router = APIRouter()


@router.get("/mass-table")
def mass_table():
    return mass_table_summary()


@router.post("/mass-table/sync")
def mass_table_sync():
    try:
        result = sync_mass_table()
        invalidate_chart_cache()
        return result
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/rules/governance")
def rules_governance(limit: int = 500, stale_days: int = 365):
    return managed_rules(limit=max(1, min(limit, 2000)), stale_days=max(1, stale_days))


@router.post("/rules/{rule_id}/edit")
def rules_edit(rule_id: str, req: RuleEditRequest):
    return edit_rule(rule_id, req.changes, req.note)


@router.post("/rules/{rule_id}/review")
def rules_review(rule_id: str, req: RuleReviewRequest):
    return review_rule(rule_id, req.status, req.note, req.links)


@router.get("/optman/status")
def get_optman_status():
    return optman_status()


@router.post("/optman/run-text")
def optman_run_text(req: OptmanTextRequest, request: Request):
    _require_local_module_access(request)
    try:
        result = run_optman(
            req.input_text, input_filename=req.input_filename, timeout=req.timeout, keep_files=req.keep_files
        )
        result["research_run"] = _run_reference(
            _safe_create_run(kind="optman", inputs=req.model_dump(exclude={"input_text"}), result=result)
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/optman/run-file")
async def optman_run_file(request: Request, file: UploadFile = File(...), timeout: float | None = Form(None)):
    _require_local_module_access(request)
    limit = 16 << 20
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, detail="OPTMAN input exceeds the upload limit")
    try:
        return await run_in_threadpool(
            run_optman,
            content.decode("utf-8", errors="replace"),
            input_filename=file.filename or "optman.inp",
            timeout=timeout,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
