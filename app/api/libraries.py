from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services.external_resources import resource_registry
from app.services.kb_store import (
    read_systematics_reports,
)
from app.services.ripl4 import RIPL4Error
from app.services.systematics import (
    SystematicsError,
    benchmark_systematics,
    build_applicability_map,
)

from .dependencies import ripl4
from .run_records import _run_reference, _safe_create_run
from .schemas import SystematicsBatchRequest, SystematicsBenchmarkRequest

router = APIRouter()


@router.get("/ripl4/summary")
def ripl4_summary():
    try:
        return ripl4.summary()
    except RIPL4Error as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/ripl4/sync")
def ripl4_sync():
    try:
        return ripl4.sync()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"RIPL-4 sync failed: {exc}") from exc


@router.get("/ripl4/diagnostics")
def ripl4_diagnostics(check_remote: bool = False):
    try:
        return ripl4.diagnostics(check_remote=check_remote)
    except RIPL4Error as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/ripl4/candidates")
def ripl4_candidates(
    projectile: str,
    target: str,
    energy_mev: float,
    include_external: bool = True,
    limit: int = 50,
):
    try:
        return {
            "query": {"projectile": projectile, "target": target, "energy_mev": energy_mev},
            "items": ripl4.candidates(
                projectile=projectile,
                target=target,
                energy_mev=energy_mev,
                include_external=include_external,
                limit=max(1, min(limit, 200)),
            ),
        }
    except RIPL4Error as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/ripl4/deformations")
def ripl4_deformations(target: str, limit: int = 200):
    try:
        return {
            "target": target,
            "items": ripl4.deformation_levels(target, limit=max(1, min(limit, 2000))),
            "solver_route": "coupled_channels_external",
            "builtin_spherical_solver": False,
        }
    except RIPL4Error as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/ripl4/potentials/{library_id}")
def ripl4_potential(library_id: int, projectile: str, target: str, energy_mev: float):
    try:
        return ripl4.evaluate(library_id, projectile=projectile, target=target, energy_mev=energy_mev)
    except RIPL4Error as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/systematics/benchmark")
def systematics_benchmark(req: SystematicsBenchmarkRequest):
    try:
        result = benchmark_systematics(**req.model_dump())
        result["research_run"] = _run_reference(
            _safe_create_run(kind="systematics", inputs=req.model_dump(), result=result)
        )
        return result
    except (SystematicsError, RIPL4Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/systematics/applicability-map")
def systematics_applicability_map(req: SystematicsBatchRequest):
    try:
        return build_applicability_map(**req.model_dump())
    except (SystematicsError, RIPL4Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/systematics/reports")
def systematics_reports(limit: int = 50):
    return {"items": read_systematics_reports(max(1, min(limit, 500)))}


@router.get("/external/resources")
def external_resources():
    return resource_registry()
