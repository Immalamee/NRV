from __future__ import annotations

import os
from tempfile import SpooledTemporaryFile
from typing import Annotated

from app.sessions import SERVER
from app.services.job_queue import wait_result
from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from app.services.dataset_frame import best_match
from app.services.kb_store import (
    read_dataset_frames,
)
from app.services.omp_presets import choose_preset
from app.services.optical_model import (
    OpticalModelInput,
    calculate_elastic_scattering,
    calculate_potential_preview,
)
from app.services.systematic_selector import recommend_systematics
from nrv_opticmod.runner import OriginalBackendError

from .dependencies import ripl4
from .local_access import _direct_local_request
from .run_records import _run_reference, _safe_create_run
from .schemas import AutoOpticalRequest, OpticalWorkflowRequest

router = APIRouter()


def _calculate_optical_http(req: OpticalModelInput) -> dict:
    try:
        if req.fit_kernel == "smart_fit_rc" and (req.dataset_series_ids or req.stitch_series):
            from app.services.opticmod_fit import snapshot

            req = OpticalModelInput.model_validate(snapshot(req.model_dump()))
        return calculate_elastic_scattering(req)
    except OriginalBackendError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _calculator_import_allowed(request: Request) -> bool:
    return os.getenv("NRV_CALCULATOR_IMPORT") == "local" and _direct_local_request(request)


@router.post("/optical/calculators/import")
async def optical_import_calculator(
    request: Request,
    filename: Annotated[str, Query(min_length=1, max_length=200)],
    replace: Annotated[list[str] | None, Query()] = None,
):
    from app.services.calculator_adapter import CalculatorError
    from app.services.calculator_container import CalculatorRunnerUnavailable
    from app.services.calculator_packages import MAX_UPLOAD_BYTES, import_archive

    if not _calculator_import_allowed(request):
        raise HTTPException(403, detail="Calculator import is available to the local server operator only")
    if request.headers.get("content-type") != "application/zip":
        raise HTTPException(415, detail="Choose a ZIP archive")
    try:
        size = 0
        with SpooledTemporaryFile(max_size=4 << 20) as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, detail="The ZIP exceeds the upload size limit")
                await run_in_threadpool(stream.write, chunk)
            stream.seek(0)
            return await run_in_threadpool(import_archive, stream, filename, replace or [])
    except CalculatorRunnerUnavailable as exc:
        raise HTTPException(503, detail=str(exc)) from exc
    except CalculatorError as exc:
        raise HTTPException(422, detail=str(exc)) from exc


@router.get("/optical/calculators")
def optical_calculators():
    from app.services.calculator_adapter import CalculatorRegistry

    try:
        return {"items": [profile.public() for profile in CalculatorRegistry().profiles.values()]}
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/optical/calculators/readiness")
def optical_calculator_readiness(req: OpticalWorkflowRequest):
    from app.services.profile_optical_workflow import profile_task_readiness

    if not req.external_calculator:
        raise HTTPException(422, detail="Choose an external calculator")
    try:
        return profile_task_readiness(req.model_dump())
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc


@router.post("/optical/calculate")
def optical_calculate(req: OpticalModelInput, save_run: bool = True):
    safe_req = req.model_copy(update={"fit_profile_normalization": False})
    result = (
        wait_result("optical_calculation", safe_req.model_dump())
        if SERVER
        else _calculate_optical_http(safe_req)
    )
    if save_run:
        result["research_run"] = _run_reference(
            _safe_create_run(kind="optical", inputs=safe_req.model_dump(), result=result)
        )
    return result


@router.post("/optical/potential-preview")
def optical_potential_preview(req: OpticalModelInput):
    try:
        if req.external_calculator is not None:
            raise ValueError("The external calculator contract returns an angular curve")
        return calculate_potential_preview(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/optical/auto")
def optical_auto(req: AutoOpticalRequest):
    from app.services.optical_model import _energy_frames, parse_system

    try:
        system = parse_system(req.projectile, req.target)
        energy_lab = float(_energy_frames(req.energy_mev, req.energy_frame, system)["energy_lab_mev"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    heuristic = choose_preset(req.projectile, req.target, energy_lab)
    selected_systematic = None
    selection_warnings: list[str] = []
    fields = {key: value for key, value in heuristic.items() if key in OpticalModelInput.model_fields}
    try:
        recommendation = recommend_systematics(
            req.projectile, req.target, energy_lab, limit=12, include_external=False
        )
        for candidate in recommendation.get("recommended") or []:
            if candidate.get("adapter_status") not in {"native", "adapted"}:
                continue
            evaluated = ripl4.evaluate(
                int(candidate["library_id"]),
                projectile=req.projectile,
                target=req.target,
                energy_mev=energy_lab,
            )
            candidate_fields = {
                key: value
                for key, value in (evaluated.get("payload") or {}).items()
                if key in OpticalModelInput.model_fields
            }
            if candidate_fields:
                fields = candidate_fields
                selected_systematic = {"candidate": candidate, "evaluated": evaluated}
                selection_warnings = evaluated.get("warnings") or []
                break
    except Exception as exc:
        selection_warnings.append(
            f"Automatic RIPL-4 selection failed: {exc}. / Автоматический выбор RIPL-4 не выполнен: {exc}"
        )
    dataset = best_match(
        read_dataset_frames(2000),
        projectile=req.projectile,
        target=req.target,
        energy_mev=energy_lab,
        reaction_type="elastic",
    )
    payload = OpticalModelInput(
        projectile=req.projectile,
        target=req.target,
        energy_mev=req.energy_mev,
        energy_frame=req.energy_frame,
        solver_mode=req.solver_mode,
        experimental_points=dataset.get("points") if dataset else None,
        experimental_angle_frame=(dataset or {}).get("angle_frame") or "cm",
        experimental_value_frame=(dataset or {}).get("value_frame") or None,
        dataset_frame_id=dataset.get("id") if dataset else None,
        experimental_observable=dataset.get("observable") if dataset else None,
        fit=bool(req.fit and dataset),
        **fields,
    )
    calculation = _calculate_optical_http(payload)
    calculation.setdefault("selection", {})["systematic"] = selected_systematic
    calculation["selection"]["warnings"] = selection_warnings
    run = _run_reference(_safe_create_run(kind="optical", inputs=payload.model_dump(), result=calculation))
    return {
        "heuristic_preset": heuristic,
        "selected_systematic": selected_systematic,
        "selection_warnings": selection_warnings,
        "dataset": dataset,
        "calculation": calculation,
        "research_run": run,
    }
