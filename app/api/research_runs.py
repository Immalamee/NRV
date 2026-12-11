from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.services.json_safety import json_safe, strict_json_bytes
from app.services.run_manager import (
    LegacyAgentRepeatRetired,
    clone_run,
    compare_runs,
    get_run,
    list_runs,
    repeat_run,
)

from .schemas import RunCloneRequest, RunCompareRequest

router = APIRouter()


@router.get("/research-runs")
def research_runs(limit: int = 100):
    # В старых расчётах встречаются NaN и Inf, которые браузер не разберёт как JSON
    return {"items": json_safe(list_runs(max(1, min(limit, 1000))))}


@router.get("/research-runs/{run_id}")
def research_run(run_id: str):
    item = get_run(run_id)
    if not item:
        raise HTTPException(status_code=404, detail="Run not found. / Запуск не найден")
    return json_safe(item)


@router.post("/research-runs/{run_id}/clone")
def research_run_clone(run_id: str, req: RunCloneRequest):
    try:
        return json_safe(clone_run(run_id, req.name))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Run not found. / Запуск не найден")


@router.post("/research-runs/{run_id}/repeat")
def research_run_repeat(run_id: str):
    try:
        return json_safe(repeat_run(run_id))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Run not found. / Запуск не найден")
    except LegacyAgentRepeatRetired as exc:
        raise HTTPException(
            status_code=409, detail={"code": "legacy_agent_repeat_retired", "message": str(exc)}
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/research-runs/compare")
def research_run_compare(req: RunCompareRequest):
    try:
        return json_safe(compare_runs(req.first_id, req.second_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/research-runs/{run_id}/export")
def research_run_export(run_id: str):
    item = get_run(run_id)
    if not item:
        raise HTTPException(status_code=404, detail="Run not found. / Запуск не найден")
    safe_name = "".join(ch for ch in run_id if ch.isalnum() or ch in {"-", "_"}) or "research-run"
    return Response(
        content=strict_json_bytes(item, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.json"'},
    )
