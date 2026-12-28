from __future__ import annotations

from math import isfinite
from typing import Literal

from app.sessions import SERVER
from app.services.job_queue import wait_result
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services.adaptive_optical_workflow import (
    get_optical_workflow,
    run_adaptive_optical_workflow,
)
from app.services.global_omp import (
    evaluate_global_omp,
    initial_global_omp,
    list_global_omp_candidates,
)
from app.services.integration_defaults import recommended_integration_parameters
from app.services.job_queue import submit as submit_job
from app.services.omp_presets import choose_preset, list_presets
from app.services.published_nucleon_omps import reference_article_path
from app.services.ripl4 import RIPL4Error
from app.services.sample_case import (
    ensure_sample_dataset,
    sample_dataset,
    sample_profile,
)
from app.services.workflow_store import WorkflowStateError, list_workflows
from app.services.workspace import get_workspace, update_workspace
from nrv_opticmod.runner import OriginalBackendError

from .run_records import _run_reference, _safe_create_run
from .schemas import OpticalWorkflowRequest

router = APIRouter()


@router.get("/optical/presets")
def optical_presets():
    return {"items": list_presets()}


@router.get("/optical/preset")
def optical_preset(projectile: str, target: str, energy_mev: float):
    return choose_preset(projectile, target, energy_mev)


@router.post("/sample/load")
def load_sample():
    storage = ensure_sample_dataset()
    profile = sample_profile()
    update_workspace(profile["workspace"])
    return {"profile": profile, "dataset": sample_dataset(), "storage": storage, "workspace": get_workspace()}


@router.get("/sample")
def get_sample():
    return {"profile": sample_profile(), "dataset": sample_dataset()}


@router.get("/optical/integration-defaults")
def optical_integration_defaults(projectile: str, target: str, energy_mev: float, energy_frame: str = "lab"):
    try:
        return recommended_integration_parameters(projectile, target, energy_mev, energy_frame=energy_frame)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/global-omp/candidates")
def global_omp_candidates(
    projectile: str, target: str, energy_mev: float, limit: int = 40, include_external: bool = True
):
    try:
        return list_global_omp_candidates(
            projectile, target, energy_mev, limit=max(1, min(limit, 100)), include_external=include_external
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/global-omp/initial")
def global_omp_initial(
    projectile: str,
    target: str,
    energy_mev: float,
    energy_frame: Literal["lab", "cm", "per_nucleon"] = "lab",
    source_mode: Literal["auto", "ripl", "formula"] = "auto",
):
    from app.services.optical_model import _energy_frames, parse_system

    try:
        system = parse_system(projectile, target)
        energy_lab = _energy_frames(energy_mev, energy_frame, system)["energy_lab_mev"]
        if not isfinite(energy_lab) or energy_lab <= 0:
            raise ValueError("Projectile energy must be positive and finite")
        return initial_global_omp(projectile, target, energy_lab, source_mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/global-omp/reference-article/{article_id}")
def global_omp_reference_article(article_id: str):
    path = reference_article_path(article_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Bundled OMP reference article not found")
    return FileResponse(path, filename=path.name, media_type="application/pdf")


@router.get("/global-omp/evaluate/{candidate_id:path}")
def global_omp_evaluate(
    candidate_id: str,
    projectile: str,
    target: str,
    energy_mev: float,
    energy_frame: Literal["lab", "cm", "per_nucleon"] = "lab",
):
    from app.services.optical_model import _energy_frames, parse_system

    try:
        energy_lab = (
            energy_mev
            if energy_frame == "lab"
            else _energy_frames(energy_mev, energy_frame, parse_system(projectile, target))["energy_lab_mev"]
        )
        if not isfinite(energy_lab) or energy_lab <= 0:
            raise ValueError("Projectile energy must be positive and finite")
        return {
            **evaluate_global_omp(candidate_id, projectile, target, energy_lab),
            "energy_lab_mev": energy_lab,
        }
    except (ValueError, RIPL4Error) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/optical/workflow")
def optical_workflow(req: OpticalWorkflowRequest):
    try:
        payload = req.model_dump()
        payload["fit_profile_normalization"] = False
        if req.external_calculator is not None:
            return submit_job("optical_workflow", payload)
        result = (
            wait_result("optical_workflow", payload) if SERVER else run_adaptive_optical_workflow(**payload)
        )
        result["research_run"] = _run_reference(
            _safe_create_run(kind="optical_workflow", inputs=payload, result=result)
        )
        return result
    except (ValueError, RIPL4Error) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/optical/workflows")
def optical_workflow_list(limit: int = 50):
    return {"items": list_workflows(max(1, min(limit, 500)))}


@router.get("/optical/fit-sessions/{session_id}")
def fit_protocol_events(session_id: str):
    from app.services.fit_core.history import read

    events = read(session_id)
    if not events:
        raise HTTPException(status_code=404, detail="Unknown fit session")
    return [
        dict(
            seq=e["seq"],
            action_id=e["action_id"],
            event_type=e["event_type"],
            payload={
                k: v
                for k, v in e["payload"].items()
                if k
                in {
                    "choice",
                    "source",
                    "features",
                    "score",
                    "excluded",
                    "objective",
                    "chi2",
                    "accepted",
                    "calls",
                    "reason",
                    "usage",
                    "solver",
                    "points",
                    "after",
                    "before",
                    "stop",
                    "physical",
                }
            },
        )
        for e in events
        if e["event_type"] != "session_started"
    ]


@router.get("/optical/workflows/{workflow_id}")
def optical_workflow_get(workflow_id: str):
    try:
        return get_optical_workflow(workflow_id)
    except WorkflowStateError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/optical/workflows/{workflow_id}/resume")
def optical_workflow_resume(workflow_id: str, req: OpticalWorkflowRequest):
    try:
        saved = get_optical_workflow(workflow_id)
        if SERVER:
            return wait_result("workflow_resume", {"workflow_id": workflow_id, "request": req.model_dump()})
        if saved["inputs"].get("external_calculator"):
            return submit_job("workflow_resume", {"workflow_id": workflow_id, "request": req.model_dump()})
        return _resume_optical_workflow(workflow_id, req)
    except OriginalBackendError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except WorkflowStateError as exc:
        raise HTTPException(404, "Not found") from exc
    except (ValueError, RIPL4Error) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _resume_optical_workflow(workflow_id: str, req: OpticalWorkflowRequest, **callbacks):
    payload = req.model_dump()
    payload.update({"workflow_id": workflow_id, "resume": True, "fit_profile_normalization": False})
    result = run_adaptive_optical_workflow(**payload, **callbacks)
    result["research_run"] = _run_reference(
        _safe_create_run(kind="optical_workflow_resume", inputs=payload, result=result)
    )
    return result
