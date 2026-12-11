from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services.input_resolver import resolve_nuclear_token, resolve_reaction_input
from app.services.janis_audit import janis_capability_audit
from app.services.nuclides import nuclide_card
from app.services.q_value import (
    discover_reaction_channels,
    fusion_analysis,
    fusion_estimate,
    q_value_estimate,
    reaction_from_input,
)
from app.services.ripl4 import RIPL4Error
from app.services.systematic_selector import recommend_systematics

from .run_records import _run_reference, _safe_create_run
from .schemas import (
    FusionAdvancedRequest,
    FusionRequest,
    InputResolveRequest,
    QValueRequest,
    ReactionCalculationRequest,
    ReactionDiscoveryRequest,
    ReactionInputRequest,
)

router = APIRouter()


@router.post("/input/resolve")
def input_resolve(req: InputResolveRequest):
    return resolve_nuclear_token(req.value, role=req.role, use_llm=req.use_llm)


@router.post("/input/reaction")
def input_reaction(req: ReactionInputRequest):
    return resolve_reaction_input(expression=req.expression, use_llm=req.use_llm)


@router.get("/janis/audit")
def janis_audit():
    return janis_capability_audit()


@router.get("/optical/systematics/recommend")
def optical_systematics_recommend(
    projectile: str, target: str, energy_mev: float, limit: int = 20, include_external: bool = True
):
    try:
        return recommend_systematics(
            projectile, target, energy_mev, limit=max(1, min(limit, 100)), include_external=include_external
        )
    except (ValueError, RIPL4Error) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/nuclides/{notation}")
def get_nuclide(notation: str):
    return nuclide_card(notation)


@router.post("/q-value")
def calculate_q_value(req: QValueRequest):
    return q_value_estimate(req.reactants, req.products)


@router.post("/reactions/calculate")
def calculate_reaction(req: ReactionCalculationRequest):
    result = reaction_from_input(
        reactants=req.reactants,
        products=req.products,
        expression=req.expression,
        projectile_index=req.projectile_index,
        beam_energy_mev=req.beam_energy_mev,
        use_llm=req.use_llm,
    )
    if req.save_run and result.get("ok"):
        result["research_run"] = _run_reference(
            _safe_create_run(kind="reaction", inputs=req.model_dump(exclude={"save_run"}), result=result)
        )
    return result


@router.post("/reactions/discover")
def discover_reactions(req: ReactionDiscoveryRequest):
    return discover_reaction_channels(
        req.projectile, req.target, beam_energy_mev=req.beam_energy_mev, max_channels=req.max_channels
    )


@router.post("/fusion/estimate")
def calculate_fusion(req: FusionRequest):
    return fusion_estimate(req.projectile, req.target)


@router.post("/fusion/analyze")
def calculate_fusion_advanced(req: FusionAdvancedRequest):
    payload = req.model_dump(exclude={"save_run"})
    result = fusion_analysis(**payload)
    if req.save_run and result.get("ok"):
        result["research_run"] = _run_reference(
            _safe_create_run(kind="fusion", inputs=payload, result=result)
        )
    return result
