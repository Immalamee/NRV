from __future__ import annotations

from functools import lru_cache
import json
import os
from tempfile import SpooledTemporaryFile
from pathlib import Path
import threading
import time
from math import isfinite
from typing import Annotated, Literal
import zipfile

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as FormFile
from starlette.formparsers import MultiPartException, MultiPartParser
from pydantic import BaseModel, Field

from app.config import PALETTE
from app.services.calculator_adapter import CalculatorSelection
from app.services.adaptive_optical_workflow import run_adaptive_optical_workflow, get_optical_workflow
from app.services.article_agent import parse_article_file, parse_article_text
from app.services.omp_article_parser import extract_omp_systematics, read_omp_systematic_extractions
from app.services.article_harvester import (
    create_job as create_harvest_job,
    list_jobs as list_harvest_jobs,
    manifest_summary as harvest_manifest_summary,
    read_job as read_harvest_job,
    start_job as start_harvest_job,
)
from app.services.web_article_agent import (
    create_web_job,
    list_web_jobs,
    read_web_job,
    start_web_job,
    web_manifest_summary,
    web_source_status,
)
from app.services.dataset_frame import best_match
from app.services.custom_experiment_import import parse_experiment_table
from app.services.exfor import ExforClient, ExforError, demo_dataset, flexible_metadata_search, search_partial_angular_distribution
from app.services.presentation_cases import list_presentation_cases, presentation_case
from app.services.presentation_dataset_hydrator import resolve_presentation_dataset, point_fingerprint
from app.services.evaluated_data import EvaluatedDataClient
from app.services.kb import KnowledgeBase
from app.services.kb_store import (
    accept_article_extractions,
    article_review_map,
    append_dataset_frame,
    append_validation_report,
    overview,
    read_agent_runs,
    read_article_extractions,
    read_dataset_frames,
    read_generated_frames,
    read_publications,
    read_rules,
    read_validation_reports,
    read_systematics_reports,
    review_article_extraction,
    sync_article_extractions_to_kb,
)
from app.services.legacy_io import parse_legacy_experimental, parse_legacy_input
from app.services.executable_sandbox import (MAX_TIMEOUT as MODULE_MAX_TIMEOUT, MODULE_INPUT_FILES_MAX_BYTES,
                                               ModuleSandboxError, discover_modules,
                                               get_module, resolve_run_artifact, run_module)
from app.services.external_resources import resource_registry
from app.services.global_omp import evaluate_global_omp, initial_global_omp, list_global_omp_candidates
from app.services.published_nucleon_omps import reference_article_path
from app.services.input_resolver import resolve_nuclear_token, resolve_reaction_input
from app.services.integration_defaults import recommended_integration_parameters
from app.services.janis_audit import janis_capability_audit
from app.services.local_llm import status as llm_status, generate_json, LocalLLMError
from app.services.nuclides import nuclide_card
from app.services.decay_data import evaluated_decay_card
from app.services.omp_presets import choose_preset, list_presets
from app.services.optical_model import DEFAULT_FIT_TOLERANCE, FitEngine, OpticalModelInput, calculate_elastic_scattering, calculate_potential_preview
from nrv_opticmod.runner import OriginalBackendError
from app.services.sample_case import ensure_sample_dataset, sample_dataset, sample_profile
from app.services.q_value import fusion_estimate, q_value_estimate, fusion_analysis, reaction_calculation, reaction_from_input, discover_reaction_channels
from app.services.ripl4 import RIPL4Error, RIPL4Library
from app.services.systematics import SystematicsError, benchmark_systematics, build_applicability_map
from app.services.validation import validate_cross_section, validate_potential
from app.services.workspace import get_workspace, update_workspace
from app.services.workflow_store import WorkflowStateError, list_workflows
from app.services.dataset_catalog import list_datasets as catalog_list_datasets, set_status as catalog_set_status, select as catalog_select, merge as catalog_merge
from app.services.run_manager import LegacyAgentRepeatRetired, create_run as _create_run, list_runs, get_run, clone_run, compare_runs, repeat_run
from app.services.json_safety import json_safe, strict_json_bytes
from app.services.job_queue import (STANDARD_JOB_PREFIX, submit as submit_job, list_jobs as unified_list_jobs,
                                    get_job as unified_get_job, cancel as cancel_job, retry as retry_job)
from app.services.rule_manager import managed_rules, edit_rule, review_rule
from app.services.mass_table import table_summary as mass_table_summary, sync_mass_table, nuclide_chart
from app.services.optman import status as optman_status, run_optman
from app.services.systematic_selector import recommend_systematics
from app.services.hub_router import public_sections, route_hub_query, normalize_nuclide_card
from app.services.nuclear_data_gateway import ensdf_bundle, merge_ensdf_into_hub_payload, source_registry as nuclear_source_registry
from app.services.alpha_decay import calculate_alpha_decay


router = APIRouter()
kb = KnowledgeBase()
ripl4 = RIPL4Library()

def _safe_create_run(*args, **kwargs):
    """Prevent NaN/Infinity from entering newly persisted research runs."""
    if "inputs" in kwargs:
        kwargs["inputs"] = json_safe(kwargs["inputs"])
    if "result" in kwargs:
        kwargs["result"] = json_safe(kwargs["result"])
    return json_safe(_create_run(*args, **kwargs))

def _run_reference(record: dict) -> dict:
    return json_safe({key: value for key, value in record.items() if key != "result"})


def _article_result_text(result: object, *, limit: int = 2_000_000) -> str:
    """Recover parsed article text without coupling the OMP layer to one parser schema."""
    preferred_keys = {
        "text", "raw_text", "full_text", "article_text", "extracted_text",
        "content", "body", "markdown", "plain_text", "chunks", "pages",
    }
    pieces: list[str] = []

    def visit(value: object, key: str = "") -> None:
        if sum(len(piece) for piece in pieces) >= limit:
            return
        if isinstance(value, str):
            if key.lower() in preferred_keys and len(value.strip()) >= 20:
                pieces.append(value.strip())
            return
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(child, str(child_key))
            return
        if isinstance(value, (list, tuple)) and key.lower() in preferred_keys:
            for child in value:
                if isinstance(child, str) and len(child.strip()) >= 20:
                    pieces.append(child.strip())
                elif isinstance(child, dict):
                    visit(child, key)

    visit(result)
    unique: list[str] = []
    seen: set[str] = set()
    for piece in pieces:
        marker = piece[:500]
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(piece)
    return "\n\n".join(unique)[:limit]


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=2)
    use_llm: bool = True


class ArticleTextRequest(BaseModel):
    text: str = Field(..., min_length=10)
    use_llm: bool = True
    save: bool = True
    source_name: str = "manual_text"


class ArticleHarvestRequest(BaseModel):
    path: str = Field(..., min_length=1)
    recursive: bool = True
    use_llm: bool = True
    max_files: int = Field(0, ge=0, le=10000)
    force: bool = False


class WebArticleSearchRequest(BaseModel):
    objective: str = Field(..., min_length=3, max_length=1000)
    sources: list[str] = Field(default_factory=lambda: ["openalex", "crossref", "arxiv"])
    from_year: int | None = Field(None, ge=1800, le=2100)
    to_year: int | None = Field(None, ge=1800, le=2100)
    open_access_only: bool = False
    analyze_full_text: bool = False
    use_llm: bool = True
    search_rounds: int = Field(1, ge=1, le=2)
    limit_per_query: int = Field(12, ge=1, le=50)
    max_articles: int = Field(12, ge=1, le=100)
    min_relevance: float = Field(1.0, ge=-10.0, le=100.0)
    force: bool = False
    domain_filter: bool = True
    performance_mode: str = Field("fast", pattern="^(fast|balanced|deep)$")
    max_llm_articles: int | None = Field(None, ge=0, le=100)


class ArticleReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(accepted|rejected|pending)$")
    note: str = ""


class DatasetRequest(BaseModel):
    frame: dict
    source: str = "manual"


class QValueRequest(BaseModel):
    reactants: list[str]
    products: list[str]


class ReactionDiscoveryRequest(BaseModel):
    projectile: str
    target: str
    beam_energy_mev: float | None = Field(None, ge=0)
    max_channels: int = Field(20, ge=1, le=100)


class FusionRequest(BaseModel):
    projectile: str
    target: str


class InputResolveRequest(BaseModel):
    value: str = Field(..., min_length=1)
    role: str = "participant"
    use_llm: bool = True


class ReactionInputRequest(BaseModel):
    expression: str = Field(..., min_length=1)
    use_llm: bool = True


class HubRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=4000)
    history: list[dict] = Field(default_factory=list)
    context: dict = Field(default_factory=dict)
    optical_fit_preferences: dict = Field(default_factory=dict)
    use_llm: bool = True
    locale: str = Field("ru", pattern="^(en|ru)$")
    conversation_id: str = Field("default", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    workspace_potential: dict = Field(default_factory=dict, max_length=40)
    request_id: str | None = Field(None, pattern=r"^[a-f0-9-]{36}$")


class HubPlanScope(BaseModel):
    conversation_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


class HubPlanConfirmation(HubPlanScope):
    revision: int = Field(ge=1)


class HubStageConfirmation(HubPlanConfirmation):
    stage: Literal['data', 'potential'] | None = None


class HubExecutionModeChoice(HubPlanConfirmation):
    mode: Literal['automatic', 'semi_automatic']


class HubOmpChoice(HubPlanConfirmation):
    candidate_id: str = Field(min_length=1, max_length=80)


class HubBaselineContinuation(HubPlanConfirmation):
    job_id: str = Field(pattern=r'^JOB-HUB-STANDARD-[a-f0-9]{24}$')


class HubReactionEdit(HubPlanConfirmation):
    projectile: str = Field(max_length=32)
    target: str = Field(max_length=32)
    channel: Literal['elastic', 'inelastic', 'transfer'] | None
    energies: list[Annotated[float, Field(gt=0, allow_inf_nan=False)]] = Field(max_length=5)
    frame: Literal['lab', 'cm', 'per_nucleon']


class AlphaDecayRequest(BaseModel):
    notation: str = Field(..., min_length=2, max_length=16)
    q_alpha_mev: float | None = Field(None, gt=0)
    V0_mev: float | None = None
    r0_fm: float | None = Field(None, gt=0.1, lt=5.0)
    a_fm: float | None = Field(None, gt=0.01, lt=5.0)
    L: int | None = Field(None, ge=0, le=40)
    I: float | None = Field(None, ge=0, le=30)
    P: int | None = None
    include_curves: bool = True


class AutoOpticalRequest(BaseModel):
    projectile: str
    target: str
    energy_mev: float
    energy_frame: str = Field("lab", pattern="^(lab|cm|per_nucleon)$")
    fit: bool = True
    solver_mode: str = Field("nrv_original", pattern="^(nrv_original|numerov|fast)$")


class OpticalWorkflowRequest(BaseModel):
    projectile: str
    target: str
    energy_mev: float = Field(..., gt=0)
    energy_frame: str = Field("lab", pattern="^(lab|cm|per_nucleon)$")
    dataset_id: str | None = None
    source_mode: str = Field("auto", pattern="^(auto|ripl|formula|manual)$")
    candidate_id: str | None = None
    manual_parameters: dict = Field(default_factory=dict)
    external_calculator: CalculatorSelection | None = None
    solver_mode: str | None = Field(None, pattern="^(nrv_original|numerov|fast|external)$")
    candidate_limit: int = Field(4, ge=1, le=12)
    auto_fit: bool = True
    fit_engine: FitEngine | None = None
    legacy_fit_steps: int | None = Field(None, ge=1, le=100)
    legacy_fit_accuracy: float | None = Field(None, ge=0.001, le=1)
    # Explicit fit sets sent by the calculator UI. Keeping this field in the
    # API model is important for direct/resumed workflows; older versions
    # silently discarded it at the HTTP boundary.
    fit_parameter_sets: list[list[str]] | None = None
    fit_max_steps: int = Field(50, ge=1, le=50)
    fit_stop_relative: float = Field(DEFAULT_FIT_TOLERANCE, gt=0, le=0.1)
    max_parameter_change: float = Field(0.10, ge=0, le=5.0)
    fit_profile_normalization: bool = False
    limit_parameter_drift: bool = False
    enforce_physical_bounds: bool = True
    agent_parameter_control: bool = True
    stop_after_stage: str | None = Field(None, pattern="^(experiment|global_omp|baseline|fit)$")
    locale: str = Field("en", pattern="^(en|ru)$")
    workflow_id: str | None = None
    resume: bool = False
    interventions: dict = Field(default_factory=dict)
    resume_from_stage: str | None = Field(None, pattern="^(experiment|global_omp|baseline|fit)$")
    save_state: bool = True
    trace_level: str = Field("full", pattern="^(summary|standard|full)$")


class ModuleRunRequest(BaseModel):
    payload: dict = Field(default_factory=dict)
    timeout_seconds: float | None = Field(None, gt=0, le=MODULE_MAX_TIMEOUT)
    keep_workdir: bool = True


class SystematicsBenchmarkRequest(BaseModel):
    projectile: str
    target: str
    energy_mev: float = Field(..., gt=0)
    dataset_id: str | None = None
    fetch_exfor: bool = True
    import_exfor: bool = True
    max_systematics: int = Field(12, ge=1, le=50)
    solver_mode: str = Field("nrv_original", pattern="^(nrv_original|numerov|fast)$")
    allow_demo: bool = False
    include_external: bool = True
    save: bool = True


class SystematicsBatchRequest(BaseModel):
    max_cases: int = Field(25, ge=1, le=250)
    max_systematics: int = Field(6, ge=1, le=25)
    solver_mode: str = Field("nrv_original", pattern="^(nrv_original|numerov|fast)$")
    allow_demo: bool = False
    save: bool = True




class WorkspaceRequest(BaseModel):
    projectile: str | None = None
    target: str | None = None
    energy_mev: float | None = Field(None, gt=0)
    energy_frame: str | None = Field(None, pattern="^(lab|cm|per_nucleon)$")
    channel: str | None = None
    dataset_frame_id: str | None = None
    label: str | None = None

class ReactionCalculationRequest(BaseModel):
    reactants: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    expression: str | None = None
    use_llm: bool = True
    projectile_index: int = Field(0, ge=0)
    beam_energy_mev: float | None = Field(None, ge=0)
    save_run: bool = True

class FusionAdvancedRequest(BaseModel):
    projectile: str
    target: str
    energy_lab_mev: float | None = Field(None, gt=0)
    energy_min_mev: float | None = Field(None, gt=0)
    energy_max_mev: float | None = Field(None, gt=0)
    energy_points: int = Field(60, ge=5, le=400)
    radius_scale_fm: float = Field(1.2, gt=0)
    barrier_curvature_mev: float = Field(4.0, gt=0)
    lmax: int | None = Field(None, ge=0, le=300)
    experimental_points: list[dict] | None = None
    save_run: bool = True

class DatasetStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(active|archived|deleted)$")
    note: str = ""

class DatasetMergeRequest(BaseModel):
    dataset_ids: list[str] = Field(..., min_length=2)
    title: str | None = None

class RunCloneRequest(BaseModel):
    name: str | None = None

class RunCompareRequest(BaseModel):
    first_id: str
    second_id: str

class UnifiedJobRequest(BaseModel):
    kind: str
    payload: dict = Field(default_factory=dict)
    title: str | None = None

class RuleEditRequest(BaseModel):
    changes: dict
    note: str = ""

class RuleReviewRequest(BaseModel):
    status: str = "active"
    note: str = ""
    links: dict = Field(default_factory=dict)

class OptmanTextRequest(BaseModel):
    input_text: str = Field(..., min_length=10)
    input_filename: str = "optman.inp"
    timeout: float | None = Field(None, gt=0)
    keep_files: bool = False

@router.get("/health")
def health():
    from app.main import FRONTEND_BUILD
    return {
        "ok": True,
        "service": "NRV Research Platform",
        "version": FRONTEND_BUILD,
        "release_version": FRONTEND_BUILD,
        "palette": PALETTE,
        "kb": {'status': 'available', 'details_endpoint': '/api/kb/summary'},
        "llm": {'status': 'check-on-demand', 'details_endpoint': '/api/llm/status'},
    }


@router.get("/llm/status")
def get_llm_status():
    return llm_status()




@router.get("/hub/sections")
def hub_sections():
    return public_sections()


def _hub_scope(request, conversation_id, response=None):
    from secrets import token_urlsafe
    from re import fullmatch

    session = request.cookies.get('nrv_hub_session', '')
    if not fullmatch(r'[A-Za-z0-9_-]{43}', session):
        if response is None:
            raise HTTPException(status_code=403, detail='No chat session.')
        session = token_urlsafe(32)
        response.set_cookie('nrv_hub_session', session, httponly=True, samesite='strict', secure=request.url.scheme == 'https')
    return session, conversation_id


@router.get('/hub/plans/capabilities')
def hub_plan_capabilities():
    from app.services.hub_plans import REGISTRY
    return REGISTRY


@router.post('/hub/plans/close')
def hub_plan_close(req: HubPlanScope, request: Request, response: Response):
    from app.services import hub_plans
    try:
        hub_plans.close(_hub_scope(request, req.conversation_id, response))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {'closed': True}


@router.post('/hub/plans/{plan_id}/confirm')
def hub_plan_confirm(plan_id: str, req: HubStageConfirmation, request: Request):
    from app.services import hub_plans
    try:
        return hub_plans.confirm(_hub_scope(request, req.conversation_id), plan_id, req.revision, stage=req.stage)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post('/hub/plans/{plan_id}/mode')
def hub_plan_mode(plan_id: str, req: HubExecutionModeChoice, request: Request):
    from app.services import hub_plans
    try:
        return {'plan': hub_plans.prepare(_hub_scope(request, req.conversation_id), '', False,
                                         mode_edit=(plan_id, req.revision, req.mode))}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post('/hub/plans/{plan_id}/omp-choice')
def hub_plan_choose_omp(plan_id: str, req: HubOmpChoice, request: Request):
    from app.services import hub_plans
    try:
        return {'plan': hub_plans.prepare(_hub_scope(request, req.conversation_id), '', False,
                                         omp_edit=(plan_id, req.revision, req.candidate_id))}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post('/hub/plans/{plan_id}/continue')
def hub_plan_continue(plan_id: str, req: HubBaselineContinuation, request: Request):
    from app.services import hub_plans
    try:
        return hub_plans.continue_standard(_hub_scope(request, req.conversation_id), plan_id, req.revision, req.job_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post('/hub/plans/{plan_id}/reaction')
def hub_plan_edit_reaction(plan_id: str, req: HubReactionEdit, request: Request):
    from app.services import hub_plans
    fields = req.model_dump(exclude={'conversation_id', 'revision'})
    try:
        plan = hub_plans.prepare(_hub_scope(request, req.conversation_id), '', False,
                                 reaction_edit=(plan_id, req.revision, fields))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {'plan': plan}


class HubDatasetChoice(HubPlanConfirmation):
    dataset_key: str = Field(min_length=1, max_length=80)


@router.post('/hub/plans/{plan_id}/dataset-choice')
def hub_plan_choose_dataset(plan_id: str, req: HubDatasetChoice, request: Request):
    from app.services import hub_plans

    try:
        plan = hub_plans.prepare(_hub_scope(request, req.conversation_id), '', False,
                                 dataset_edit=(plan_id, req.revision, req.dataset_key))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {'plan': plan}


@router.post('/hub/plans/{plan_id}/discard')
def hub_plan_discard(plan_id: str, req: HubPlanConfirmation, request: Request):
    from app.services import hub_plans
    try:
        hub_plans.discard(_hub_scope(request, req.conversation_id), plan_id, req.revision)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {'discarded': True}


class HubWorkflowResume(HubPlanScope):
    interventions: dict = Field(default_factory=dict, max_length=12)
    stage: str | None = Field(None, pattern="^(experiment|global_omp|baseline|fit)$")


@router.post('/hub/jobs/{job_id}/resume/{workflow_id}')
def hub_workflow_resume(job_id: str, workflow_id: str, req: HubWorkflowResume, request: Request):
    from app.services import hub_plans
    try:
        return hub_plans.resume(_hub_scope(request, req.conversation_id), job_id, workflow_id, req.interventions, req.stage)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get('/hub/plans/{plan_id}/jobs/{job_id}')
def hub_standard_status(plan_id: str, job_id: str, revision: int, conversation_id: str, request: Request,
                        summary: bool = True, variant: str | None = None, curve_only: bool = False):
    from app.services import hub_plans
    try:
        job = hub_plans.standard_job(_hub_scope(request, conversation_id), plan_id, revision, job_id,
                                     summary=summary and variant is None)
        if variant is not None:
            return hub_plans.standard_variant(job, variant, curve_only=curve_only)
        return job if summary else hub_plans.standard_result(job)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post('/hub/plans/{plan_id}/jobs/{job_id}/cancel')
def hub_standard_cancel(plan_id: str, job_id: str, req: HubPlanConfirmation, request: Request):
    from app.services import hub_plans
    try:
        hub_plans.standard_job(_hub_scope(request, req.conversation_id), plan_id, req.revision, job_id, summary=True)
        return {'status': cancel_job(job_id)['status']}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/hub/ask")
def hub_ask(req: HubRequest, request: Request, response: Response):
    from app.services.hub_assistant import answer_hub, wants_research_result
    from app.services import hub_plans, research_analysis
    try:
        scope = _hub_scope(request, req.conversation_id, response)
        reference = hub_plans.variant_reference(scope, req.query, req.context)
        if reference is not None:
            answer = ('Уточните номер доступного варианта.' if not reference else 'Выбран сохранённый вариант.') if req.locale == 'ru' else (
                'Specify the number of an available variant.' if not reference else 'Saved variant selected.')
            if reference.get('failure'):
                answer = ('Кривая не получена. ' if req.locale == 'ru' else 'No curve was produced. ') + reference['failure']
            return {'answer': answer, 'variant_reference': reference}
        research = hub_plans.research_context(scope, req.context)
        if research_analysis.intent(req.query, bool(req.context.get('research_memory'))) and (
                research or req.context.get('standard_run') or req.context.get('research_memory')
                or req.context.get('standard_draft') or wants_research_result(req.query)):
            return research_analysis.answer(scope, req.query, research, req.context, history=req.history,
                                            use_llm=req.use_llm, locale=req.locale, request_id=req.request_id)
        plan = hub_plans.prepare(scope, req.query, req.use_llm,
                                 req.workspace_potential or None, req.context.get('dataset_id'), req.context,
                                 req.optical_fit_preferences)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if plan is not None:
        return {'answer': 'План научной задачи' if req.locale == 'ru' else 'Scientific task plan', 'plan': plan}
    result = answer_hub(
        req.query,
        history=req.history,
        context=req.context,
        research=research,
        use_llm=req.use_llm,
        locale=req.locale,
    )
    if result.get("notation") or (result.get("data") or {}).get("nuclide"):
        return result
    # Recover an explicitly written reaction without forcing the language model.
    # This lets the hub hand validated reaction fields to the calculator.
    try:
        reaction = resolve_reaction_input(expression=req.query, use_llm=False)
        if isinstance(reaction, dict):
            result["reaction"] = reaction if len(reaction.get('reactants') or []) >= 2 else None
    except Exception:
        result["reaction"] = None
    return result


@router.get('/hub/research/progress/{request_id}')
def hub_research_progress(request_id: str, request: Request, conversation_id: str):
    from app.services.research_analysis import progress
    return {'skills': progress(_hub_scope(request, conversation_id), request_id)}


@router.get('/hub/plans/{plan_id}/jobs/{job_id}/journal')
def hub_research_journal(plan_id: str, job_id: str, request: Request, conversation_id: str, revision: int,
                         skill: Literal['experiment', 'omp', 'fit', 'physical'] | None = None,
                         ref_id: Annotated[str | None, Query(max_length=180)] = None,
                         offset: Annotated[int, Query(ge=0, le=2400)] = 0,
                         limit: Annotated[int, Query(ge=1, le=30)] = 12):
    from app.services.research_analysis import RunReference, journal_page
    try:
        ref = RunReference(plan_id=plan_id, revision=revision, job_id=job_id)
        return journal_page(_hub_scope(request, conversation_id), ref, skill=skill,
                            ref_id=ref_id, offset=offset, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail='Research is unavailable in this conversation.') from exc


@router.get('/hub/plans/{plan_id}/dataset')
def hub_plan_dataset(plan_id: str, conversation_id: str, key: str, request: Request,
                     job_id: str | None = None, revision: int | None = None):
    from app.services import hub_plans
    scope = _hub_scope(request, conversation_id)
    dataset = hub_plans.plan_dataset(scope, plan_id, key)
    if dataset is None and job_id and revision:
        dataset = hub_plans.saved_plan_dataset(scope, plan_id, revision, job_id, key)
    if dataset is None:
        raise HTTPException(status_code=404, detail='Dataset is unavailable for this plan.')
    return dataset


@router.get("/hub/nuclear-data/sources")
def hub_nuclear_data_sources():
    return {"sources": nuclear_source_registry()}


@router.post('/hub/upload')
async def hub_upload(file: UploadFile = File(...), projectile: str = Form(''), target: str = Form(''),
                     energy_mev: float | None = Form(None), unit: str = Form('')):
    from app.services.chat_upload import import_chat_file, MAX_BYTES
    try:
        data = await file.read(MAX_BYTES + 1)
        return await run_in_threadpool(import_chat_file, file.filename or '', data, projectile=projectile,
                                       target=target, energy_mev=energy_mev, unit=unit)
    except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()


@router.post('/hub/nuclear-data/tunl/import')
def hub_tunl_import(payload: dict):
    from app.services.tunl import import_evaluation
    try:
        return import_evaluation(payload)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get('/hub/nuclear-data/tunl/{notation}')
def hub_tunl(notation: str):
    from app.services.tunl import bundle
    try:
        return bundle(notation)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/alpha-decay/calculate")
def alpha_decay_calculate(req: AlphaDecayRequest):
    try:
        return calculate_alpha_decay(
            req.notation,
            q_alpha_mev=req.q_alpha_mev,
            V0_mev=req.V0_mev,
            r0_fm=req.r0_fm,
            a_fm=req.a_fm,
            L=req.L,
            I=req.I,
            P=req.P,
            card_provider=evaluated_decay_card,
            include_curves=req.include_curves,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


from app.services.chart_decay import metadata as chart_metadata

_HUB_CHART_LOCK = threading.Lock()
_HUB_CHART_CACHE: dict[str, object] = {"payload": None, "building": False, "error": None}
_HUB_CHART_PATH = Path(__file__).resolve().parents[2] / "data" / "cache" / "hub_chart_measured_v266.json"


def hub_chart_metadata():
    from app.services.chart_decay import nrv1_map
    return {**chart_metadata(), "decay_display_source": nrv1_map()[1]}


def _build_hub_chart_cache():
    try:
        # The main chart follows the offline NRV reference population.
        payload = nuclide_chart(z_min=0,z_max=118,nrv1_display=True)
        payload.update(hub_chart_metadata())
        _HUB_CHART_PATH.parent.mkdir(parents=True,exist_ok=True)
        tmp = _HUB_CHART_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf-8")
        tmp.replace(_HUB_CHART_PATH)
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE.update(payload=payload,error=None)
    except Exception as exc:
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE["error"] = str(exc)
    finally:
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE["building"] = False


@router.get("/hub/nuclides/chart-fast")
def hub_nuclide_chart_fast(z_min: int=0,z_max: int=118):
    # A cold start responds immediately with {building:true}. Polling frontend
    # renders a lightweight preview while a single background worker fills disk cache.
    with _HUB_CHART_LOCK:
        payload = _HUB_CHART_CACHE["payload"]
        if payload is None and _HUB_CHART_PATH.is_file():
            try:
                payload=json.loads(_HUB_CHART_PATH.read_text(encoding="utf-8"))
                if not isinstance(payload, dict) or any(payload.get(k) != v for k,v in hub_chart_metadata().items()):
                    payload = None
                _HUB_CHART_CACHE["payload"]=payload
            except (OSError,ValueError):
                pass
        if payload is None and not _HUB_CHART_CACHE["building"] and not _HUB_CHART_CACHE["error"]:
            _HUB_CHART_CACHE["building"]=True
            threading.Thread(target=_build_hub_chart_cache,name="NRV-chart-cache",daemon=True).start()
        error=_HUB_CHART_CACHE["error"]
    if payload is None:
        return {"items": [], "building": not bool(error), "error": error, "preview": True}
    items=payload if isinstance(payload,list) else next((payload[k] for k in ("items","nuclides","chart","data","records") if isinstance(payload.get(k),list)),[])
    left,right=max(0,z_min),min(118,z_max)
    def matched(item):
        if not isinstance(item,dict):
            return False
        try:
            z=int(item.get("z", item.get("Z", item.get("protons", -1))))
            return left<=z<=right
        except (TypeError,ValueError):
            return False
    return {"items":[item for item in items if matched(item)],"building":False,"source":"local_disk_cache",**hub_chart_metadata()}


@router.get("/hub/nuclides/{notation}")
def hub_nuclide(notation: str, live: bool = False, view: str = "", retry: bool = False):
    from app.services.hub_assistant import nuclear_card
    try:
        if view == 'card':
            from app.services.nuclide_panel import panel_card
            return panel_card(notation, live=live, retry=retry)
        if view == 'diagnostic':
            from app.services.nuclear_data_gateway import read_ensdf_snapshot
            card = nuclear_card(notation, live=False)
            card.setdefault('external', {})['ensdf'] = read_ensdf_snapshot(notation)
            return card
        return nuclear_card(notation, live=live)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/hub/nuclides/{notation}/levels")
def hub_nuclide_levels(notation: str, offset: int = Query(ge=0, le=10000)):
    from app.services.nuclide_panel import panel_levels
    try:
        return panel_levels(notation, offset)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail='Levels request timed out') from exc
    except OSError as exc:
        raise HTTPException(status_code=502, detail='Levels source unavailable') from exc


@router.get("/nuclides/chart")
def get_nuclide_chart(z_min: int = 0, z_max: int = 118, include_estimated: bool = True):
    try:
        return nuclide_chart(z_min=max(0, z_min), z_max=min(118, z_max), include_estimated=include_estimated)
    except ValueError as exc:
        raise HTTPException(503, detail=str(exc)) from exc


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
def optical_systematics_recommend(projectile: str, target: str, energy_mev: float, limit: int = 20, include_external: bool = True):
    try:
        return recommend_systematics(projectile, target, energy_mev, limit=max(1, min(limit, 100)), include_external=include_external)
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
        result["research_run"] = _run_reference(_safe_create_run(kind="reaction", inputs=req.model_dump(exclude={"save_run"}), result=result))
    return result

@router.post("/reactions/discover")
def discover_reactions(req: ReactionDiscoveryRequest):
    return discover_reaction_channels(req.projectile, req.target, beam_energy_mev=req.beam_energy_mev, max_channels=req.max_channels)

@router.post("/fusion/estimate")
def calculate_fusion(req: FusionRequest):
    return fusion_estimate(req.projectile, req.target)

@router.post("/fusion/analyze")
def calculate_fusion_advanced(req: FusionAdvancedRequest):
    payload=req.model_dump(exclude={"save_run"})
    result=fusion_analysis(**payload)
    if req.save_run and result.get("ok"):
        result["research_run"] = _run_reference(_safe_create_run(kind="fusion", inputs=payload, result=result))
    return result


@router.get("/kb/summary")
def kb_summary():
    kb.reload()
    return kb.summary()


@router.post("/kb/route")
def kb_route(req: QueryRequest):
    kb.reload()
    result = kb.route_query(req.query)
    weak = result.get("task_type") == "OUT_OF_SCOPE" or not (result.get("entities") or {}).get("reactions")
    if req.use_llm and weak and llm_status().get("configured_model_installed"):
        try:
            parsed = generate_json(
                prompt=(
                    "Parse this nuclear-physics request. Return JSON only with fields: "
                    "normalized_query, projectile, target, energy_mev, channel, task_hint. "
                    "Accept English and Russian, including colloquial language. Never invent missing values; use null. Request: " + req.query
                ),
                system="You are the NRV router. Normalize nuclear notation, preserve explicit mass numbers, and do not solve the task numerically.",
                schema={
                    "type": "object",
                    "properties": {
                        "normalized_query": {"type": "string"},
                        "projectile": {"type": ["string", "null"]},
                        "target": {"type": ["string", "null"]},
                        "energy_mev": {"type": ["number", "null"]},
                        "channel": {"type": ["string", "null"]},
                        "task_hint": {"type": ["string", "null"]},
                    },
                    "required": ["normalized_query"],
                },
                max_retries=1,
                num_predict=280,
                timeout=90,
            )
            normalized = str(parsed.get("normalized_query") or req.query)
            p, t, e = parsed.get("projectile"), parsed.get("target"), parsed.get("energy_mev")
            if p and t and "+" not in normalized:
                normalized += f" {p} + {t}"
            if e is not None and "мэв" not in normalized.lower() and "mev" not in normalized.lower():
                normalized += f" at {e} MeV"
            second = kb.route_query(normalized)
            if second.get("task_type") != "OUT_OF_SCOPE" or (second.get("entities") or {}).get("reactions"):
                result = second
            result["language_analysis"] = {"mode": "local_llm_assisted", "normalized_query": normalized, "extracted": parsed}
        except (LocalLLMError, Exception) as exc:
            result["language_analysis"] = {"mode": "deterministic_fallback", "warning": str(exc)}
    else:
        result["language_analysis"] = {"mode": "deterministic", "reason": "request structure recognized without the language model" if not weak else "the local language model is disabled or unavailable",
            "reason_ru": "структура запроса распознана без модели" if not weak else "локальная модель отключена или недоступна"}
    return result


@router.get("/kb/overview")
def kb_overview():
    return overview()


@router.get("/kb/rules")
def kb_rules(limit: int = 100):
    return {"items": read_rules(max(1, min(limit, 5000))), "review_required": False}


@router.post("/kb/sync-articles")
def kb_sync_articles(limit: int = 0):
    return sync_article_extractions_to_kb(max(0, min(limit, 100000)))


@router.get("/kb/datasets")
def kb_datasets(limit: int = 100):
    return {"items": read_dataset_frames(limit)}


@router.get("/kb/frames")
def kb_frames(limit: int = 100):
    return {"items": read_generated_frames(limit)}


@router.get("/kb/runs")
def kb_runs(limit: int = 100):
    return {"items": read_agent_runs(limit)}


@router.get("/kb/publications")
def kb_publications(limit: int = 100):
    return {"items": read_publications(limit)}


@router.post("/kb/datasets")
def add_dataset(req: DatasetRequest):
    return append_dataset_frame(req.frame, source=req.source)


@router.post("/datasets/import-table")
async def datasets_import_table(
    file: UploadFile = File(...),
    projectile: str = Form(""),
    target: str = Form(""),
    energy_mev: float | None = Form(None),
    energy_frame: str = Form("lab"),
    angle_frame: str = Form("cm"),
    value_frame: str = Form("cm"),
    use_llm: bool = Form(True),
    save: bool = Form(True),
):
    """Import a user CSV/TSV/text angular distribution into a DatasetFrame.

    Deterministic column detection runs first.  The local Article/LLM agent is
    used only to resolve ambiguous headers and metadata; it cannot invent a
    projectile, target, energy, observable or unit.
    """
    try:
        parsed = parse_experiment_table(
            file.filename or "experiment.csv",
            await file.read(),
            projectile_hint=projectile,
            target_hint=target,
            energy_hint=energy_mev,
            energy_frame_hint=energy_frame,
            angle_frame_hint=angle_frame,
            value_frame_hint=value_frame,
            use_llm=use_llm,
        )
        frame = parsed["dataset_frame"]
        storage = append_dataset_frame(frame, source="user_csv") if save else None
        record = storage.get("record") if isinstance(storage, dict) else None
        return {**parsed, "storage": storage, "record": record or frame}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/kb/datasets/match")
def match_dataset(projectile: str, target: str, energy_mev: float | None = None, reaction_type: str = "elastic"):
    frames = read_dataset_frames(2000)
    return {
        "best": best_match(frames, projectile=projectile, target=target, energy_mev=energy_mev, reaction_type=reaction_type),
        "frames_checked": len(frames),
    }


@router.get("/exfor/discover")
def exfor_discover(projectile: str = "", target: str = "", channel: str = "elastic", max_results: int = 100, use_cache: bool = True):
    try:
        return flexible_metadata_search(projectile=projectile, target=target, channel=channel, max_results=max(1, min(max_results, 500)), use_cache=use_cache)
    except ExforError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/exfor/search")
def exfor_search(
    projectile: str = "",
    target: str = "",
    energy_mev: float | None = None,
    channel: str = "elastic",
    max_datasets: int = 4,
    use_cache: bool = True,
):
    projectile = projectile.strip()
    target = target.strip()
    if not projectile and not target:
        raise HTTPException(status_code=400, detail="Specify a projectile, a target, or both. Energy may be left empty. / Укажите налетающую частицу, мишень или оба поля; энергию можно оставить пустой.")
    if projectile and target:
        return ExforClient().search_angular_distribution(
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            channel=channel,
            max_datasets=max_datasets,
            use_cache=use_cache,
        )
    try:
        return search_partial_angular_distribution(
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            channel=channel,
            max_datasets=max(1, min(max_datasets, 50)),
            use_cache=use_cache,
        )
    except ExforError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/evaluated/search")
def evaluated_search(
    projectile: str,
    target: str,
    energy_mev: float,
    channel: str = "elastic",
    max_datasets: int = 8,
    use_cache: bool = True,
):
    try:
        return EvaluatedDataClient().search_angular_distribution(
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            channel=channel,
            max_datasets=max(1, min(max_datasets, 20)),
            use_cache=use_cache,
        )
    except ExforError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/exfor/import")
def exfor_import(
    projectile: str = "",
    target: str = "",
    energy_mev: float | None = None,
    channel: str = "elastic",
    max_datasets: int = 4,
):
    if not projectile.strip() or not target.strip():
        raise HTTPException(status_code=400, detail="Specify both projectile and target for EXFOR import; energy is optional. / Для импорта EXFOR укажите налетающую частицу и мишень; энергия необязательна.")
    found = ExforClient().search_angular_distribution(
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        channel=channel,
        max_datasets=max_datasets,
    )
    saved = [append_dataset_frame(frame, source="exfor_api") for frame in found.get("dataset_frames", [])]
    return {"search": found, "saved": saved, "saved_count": sum(1 for item in saved if item.get("saved"))}


@router.get("/presentation/cases")
def presentation_cases():
    items = []
    for item in list_presentation_cases():
        enriched = dict(item)
        case_id = str(enriched.get("id") or "")
        base = presentation_case(case_id) if case_id else None
        if isinstance(base, dict):
            enriched["built_in_points_count"] = len(base.get("points") or [])
            enriched["built_in_point_fingerprint"] = point_fingerprint(base)
            enriched["dataset_policy"] = "resolve_real_reference"
        items.append(enriched)
    return {"items": items, "dataset_policy": "real local/legacy data first, then EXFOR, demo fallback only when unavailable"}


@router.post("/presentation/cases/{case_id}")
def load_presentation_case(case_id: str, save: bool = True, refresh: bool = False):
    base_frame = presentation_case(case_id)
    if not base_frame:
        raise HTTPException(status_code=404, detail="Presentation case not found")
    resolved = resolve_presentation_dataset(
        case_id,
        base_frame,
        local_frames=read_dataset_frames(2000),
        allow_remote=True,
        refresh_remote=refresh,
    )
    frame = resolved["frame"]
    source = str(frame.get("source") or ("presentation_demo" if resolved["audit"].get("used_fallback") else "presentation_reference"))
    storage = append_dataset_frame(frame, source=source) if save else None
    record = (storage or {}).get("record") or frame
    return {
        "frame": record,
        "storage": storage,
        "resolution": resolved["audit"],
        "remote_status": (resolved.get("remote_search") or {}).get("status"),
    }


@router.post("/datasets/demo")
def create_demo_dataset(projectile: str, target: str, energy_mev: float = 5.0, save: bool = True):
    frame = demo_dataset(projectile, target, energy_mev)
    return {"frame": frame, "storage": append_dataset_frame(frame, source="demo_synthetic") if save else None}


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
def global_omp_candidates(projectile: str, target: str, energy_mev: float, limit: int = 40, include_external: bool = True):
    try:
        return list_global_omp_candidates(projectile, target, energy_mev, limit=max(1, min(limit, 100)), include_external=include_external)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc




@router.get("/global-omp/initial")
def global_omp_initial(projectile: str, target: str, energy_mev: float,
                       energy_frame: Literal["lab", "cm", "per_nucleon"] = "lab",
                       source_mode: Literal["auto", "ripl", "formula"] = "auto"):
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
def global_omp_evaluate(candidate_id: str, projectile: str, target: str, energy_mev: float,
                        energy_frame: Literal["lab", "cm", "per_nucleon"] = "lab"):
    from app.services.optical_model import _energy_frames, parse_system

    try:
        energy_lab = (energy_mev if energy_frame == "lab" else
                      _energy_frames(energy_mev, energy_frame, parse_system(projectile, target))["energy_lab_mev"])
        if not isfinite(energy_lab) or energy_lab <= 0:
            raise ValueError("Projectile energy must be positive and finite")
        return {**evaluate_global_omp(candidate_id, projectile, target, energy_lab), "energy_lab_mev": energy_lab}
    except (ValueError, RIPL4Error) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/optical/workflow")
def optical_workflow(req: OpticalWorkflowRequest):
    try:
        payload = req.model_dump()
        # NRV 2.5.14: observable scaling is no longer a fit option.  Keep the
        # legacy API field readable for old workspaces, but never execute it.
        payload["fit_profile_normalization"] = False
        if req.external_calculator is not None:
            return submit_job("optical_workflow", payload)
        result = run_adaptive_optical_workflow(**payload)
        result["research_run"] = _run_reference(_safe_create_run(kind="optical_workflow", inputs=payload, result=result))
        return result
    except (ValueError, RIPL4Error) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/optical/workflows")
def optical_workflow_list(limit: int = 50):
    return {"items": list_workflows(max(1, min(limit, 500)))}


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
        if saved["inputs"].get("external_calculator"):
            return submit_job("workflow_resume", {"workflow_id": workflow_id, "request": req.model_dump()})
        return _resume_optical_workflow(workflow_id, req)
    except OriginalBackendError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, RIPL4Error, WorkflowStateError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _resume_optical_workflow(workflow_id: str, req: OpticalWorkflowRequest, **callbacks):
    payload = req.model_dump()
    payload.update({"workflow_id": workflow_id, "resume": True, "fit_profile_normalization": False})
    result = run_adaptive_optical_workflow(**payload, **callbacks)
    result["research_run"] = _run_reference(_safe_create_run(kind="optical_workflow_resume", inputs=payload, result=result))
    return result


def _direct_local_request(request: Request) -> bool:
    local = {"localhost", "127.0.0.1", "::1"}
    origin = request.headers.get("origin")
    return (request.client is not None and request.client.host in local
            and request.url.hostname in local
            and not any(header in request.headers for header in
                        ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto"))
            and request.headers.get("sec-fetch-site") not in {"cross-site", "same-site"}
            and (origin is None or origin == f"{request.url.scheme}://{request.url.netloc}"))


def _require_local_module_access(request: Request) -> None:
    if not _direct_local_request(request):
        raise HTTPException(403, detail="Module operations are available on the local NRV instance only")


@router.get("/modules")
def modules_list(request: Request):
    _require_local_module_access(request)
    try:
        return discover_modules()
    except ModuleSandboxError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/modules/upload")
def modules_upload():
    raise HTTPException(403, detail="Legacy module upload is disabled. Use Add calculator in Elastic scattering.")


@router.post("/modules/example")
def modules_example(request: Request):
    _require_local_module_access(request)
    try:
        return {"manifest": get_module("echo-json-example"), "registry": discover_modules()}
    except ModuleSandboxError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/modules/{module_id}/run")
def modules_run(module_id: str, req: ModuleRunRequest, request: Request):
    _require_local_module_access(request)
    try:
        result = run_module(module_id, req.payload, timeout_seconds=req.timeout_seconds, keep_workdir=req.keep_workdir)
        result["research_run"] = _run_reference(_safe_create_run(kind="external_module", inputs={"module_id": module_id, **req.model_dump()}, result=result))
        return result
    except ModuleSandboxError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/modules/{module_id}/run-upload")
async def modules_run_upload(module_id: str, request: Request):
    _require_local_module_access(request)
    class UploadLimit(MultiPartException):
        pass

    try:
        if not get_module(module_id)["available"]:
            raise ModuleSandboxError("Module executable is unavailable")
        # Bound actual body bytes before multipart parsing, including requests without Content-Length.
        async def bounded(stream):
            total = 0
            async for chunk in stream:
                total += len(chunk)
                if total > MODULE_INPUT_FILES_MAX_BYTES + (1 << 20):
                    raise UploadLimit("Module request exceeds the upload limit")
                yield chunk

        def parse_bool(value: str) -> bool:
            if value.lower() in {"true", "1"}:
                return True
            if value.lower() in {"false", "0"}:
                return False
            raise ModuleSandboxError("Invalid keep_workdir flag")

        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
            raise HTTPException(415, detail="Expected multipart/form-data")
        form = await MultiPartParser(request.headers, bounded(request.stream()), max_files=32, max_fields=3).parse()
        try:
            payload = json.loads(form.get("payload_json", "{}"))
            if not isinstance(payload, dict):
                raise ModuleSandboxError("payload_json must contain a JSON object")
            timeout = form.get("timeout_seconds")
            files = form.getlist("files")
            if any(not isinstance(item, FormFile) for item in files) or any(
                not isinstance(form[key], str) for key in ("payload_json", "timeout_seconds", "keep_workdir") if key in form
            ):
                raise ModuleSandboxError("Invalid multipart module input")
            if sum(item.size or 0 for item in files) > MODULE_INPUT_FILES_MAX_BYTES:
                raise HTTPException(413, detail="Module input files exceed the upload limit")
            attachments = [(item.filename or "input.bin", await item.read()) for item in files]
            result = await run_in_threadpool(
                run_module, module_id, payload, timeout_seconds=float(timeout) if timeout else None,
                keep_workdir=parse_bool(form.get("keep_workdir", "true")), input_files=attachments,
            )
        finally:
            await form.close()
        result["research_run"] = _run_reference(_safe_create_run(
            kind="external_module",
            inputs={"module_id": module_id, "payload": payload, "input_files": [name for name, _ in attachments]},
            result=result,
        ))
        return result
    except UploadLimit as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except (ModuleSandboxError, MultiPartException, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/modules/runs/{run_id}/files/{relative_path:path}")
def modules_run_file(run_id: str, relative_path: str, request: Request):
    _require_local_module_access(request)
    try:
        path = resolve_run_artifact(run_id, relative_path)
        return FileResponse(path, filename=path.name, media_type="application/octet-stream",
                            headers={"X-Content-Type-Options": "nosniff"})
    except ModuleSandboxError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _calculate_optical_http(req: OpticalModelInput) -> dict:
    try:
        return calculate_elastic_scattering(req)
    except OriginalBackendError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _calculator_import_allowed(request: Request) -> bool:
    return os.getenv("NRV_CALCULATOR_IMPORT") == "local" and _direct_local_request(request)


@router.post("/optical/calculators/import")
async def optical_import_calculator(request: Request, filename: Annotated[str, Query(min_length=1, max_length=200)],
                                    replace: Annotated[list[str] | None, Query()] = None):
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
    result = _calculate_optical_http(safe_req)
    if save_run:
        result["research_run"] = _run_reference(_safe_create_run(kind="optical", inputs=safe_req.model_dump(), result=result))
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
        recommendation = recommend_systematics(req.projectile, req.target, energy_lab, limit=12, include_external=False)
        for candidate in recommendation.get("recommended") or []:
            if candidate.get("adapter_status") not in {"native", "adapted"}:
                continue
            evaluated = ripl4.evaluate(int(candidate["library_id"]), projectile=req.projectile, target=req.target, energy_mev=energy_lab)
            candidate_fields = {key: value for key, value in (evaluated.get("payload") or {}).items() if key in OpticalModelInput.model_fields}
            if candidate_fields:
                fields = candidate_fields
                selected_systematic = {"candidate": candidate, "evaluated": evaluated}
                selection_warnings = evaluated.get("warnings") or []
                break
    except Exception as exc:
        selection_warnings.append(f"Automatic RIPL-4 selection failed: {exc}. / Автоматический выбор RIPL-4 не выполнен: {exc}")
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
    return {"heuristic_preset": heuristic, "selected_systematic": selected_systematic, "selection_warnings": selection_warnings, "dataset": dataset, "calculation": calculation, "research_run": run}


@router.post("/articles/parse-text")
def article_text(req: ArticleTextRequest):
    result = parse_article_text(req.text, use_llm=req.use_llm, save=req.save, source_name=req.source_name)
    result["omp_systematics"] = extract_omp_systematics(req.text, source_name=req.source_name, save=req.save)
    return result


@router.post("/articles/omp-systematics/parse-text")
def article_omp_systematics(req: ArticleTextRequest):
    return extract_omp_systematics(req.text, source_name=req.source_name, save=req.save)


@router.get("/articles/omp-systematics/extractions")
def article_omp_systematic_extractions(limit: int = 100):
    return {"items": read_omp_systematic_extractions(max(1, min(limit, 2000)))}


@router.post("/articles/parse-file")
async def article_file(file: UploadFile = File(...), use_llm: bool = Form(True), save: bool = Form(True)):
    filename = file.filename or "article"
    content = await file.read()
    result = parse_article_file(filename, content, use_llm=use_llm, save=save)
    article_text = _article_result_text(result)
    if not article_text and filename.lower().endswith((".txt", ".md", ".tex", ".csv")):
        article_text = content.decode("utf-8", errors="ignore")
    if article_text:
        result["omp_systematics"] = extract_omp_systematics(article_text, source_name=filename, save=save)
    else:
        result["omp_systematics"] = {
            "source_name": filename,
            "review_required": True,
            "executable": False,
            "formula_count": 0,
            "coefficient_count": 0,
            "warnings": ["The generic article parser did not expose contiguous text for deterministic OMP extraction."],
        }
    return result


@router.get("/articles/extractions")
def article_extractions(limit: int = 50):
    items = []
    for item in read_article_extractions(max(1, min(limit, 2000))):
        items.append({
            **item,
            "review_status": "not_required",
            "review_required": False,
            "kb_status": "visible",
        })
    return {"items": items, "review_required": False}


@router.post("/articles/accept")
def article_accept(limit: int = 20):
    return accept_article_extractions(limit)


@router.post("/articles/{article_id}/review")
def article_review(article_id: str, req: ArticleReviewRequest):
    result = review_article_extraction(article_id, req.status, req.note)
    if not result.get("ok"):
        raise HTTPException(status_code=404 if result.get("error") == "Article extraction not found" else 400, detail=result)
    return result


@router.post("/articles/harvest/start")
def article_harvest_start(req: ArticleHarvestRequest):
    try:
        job = create_harvest_job(**req.model_dump())
        start_harvest_job(job["id"])
        return job
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/articles/harvest/jobs")
def article_harvest_jobs(limit: int = 30):
    return {"items": list_harvest_jobs(max(1, min(limit, 200)))}


@router.get("/articles/harvest/jobs/{job_id}")
def article_harvest_job(job_id: str):
    job = read_harvest_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Harvest job not found")
    return job


@router.get("/articles/harvest/manifest")
def article_harvest_manifest(limit: int = 100):
    return harvest_manifest_summary(max(1, min(limit, 1000)))


@router.get("/articles/web-search/sources")
def article_web_search_sources():
    return web_source_status()


@router.post("/articles/web-search/start")
def article_web_search_start(req: WebArticleSearchRequest):
    try:
        job = create_web_job(**req.model_dump())
        start_web_job(job["id"])
        return job
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/articles/web-search/jobs")
def article_web_search_jobs(limit: int = 30):
    return {"items": list_web_jobs(max(1, min(limit, 200)))}


@router.get("/articles/web-search/jobs/{job_id}")
def article_web_search_job(job_id: str):
    job = read_web_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Web article search job not found")
    return job


@router.get("/articles/web-search/manifest")
def article_web_search_manifest(limit: int = 100):
    return web_manifest_summary(max(1, min(limit, 1000)))


@router.post("/legacy/parse-input")
async def legacy_parse_input(file: UploadFile = File(...)):
    return parse_legacy_input(file.filename or "legacy_input.txt", await file.read())


@router.post("/legacy/parse-experimental")
async def legacy_parse_experimental(
    file: UploadFile = File(...),
    projectile: str | None = Form(None),
    target: str | None = Form(None),
    energy_mev: float | None = Form(None),
    save: bool = Form(True),
):
    parsed = parse_legacy_experimental(file.filename or "legacy.els", await file.read(), projectile, target, energy_mev)
    if save and parsed.get("dataset_frame"):
        parsed["storage"] = append_dataset_frame(parsed["dataset_frame"], source="legacy_experimental")
    return parsed


@router.post("/legacy/validate-cross-section")
async def legacy_validate_cross_section(
    file: UploadFile = File(...),
    projectile: str = Form("n"),
    target: str = Form("Fe-56"),
    energy_mev: float = Form(5.0),
    model_json: str = Form("{}"),
    normalize: bool = Form(True),
    save: bool = Form(True),
):
    import json
    overrides = json.loads(model_json or "{}")
    model_input = OpticalModelInput(projectile=projectile, target=target, energy_mev=energy_mev, **overrides)
    report = validate_cross_section(file.filename or "crsect.dat", await file.read(), model_input, normalize)
    if save:
        report["storage"] = append_validation_report(report)
    return report


@router.post("/legacy/validate-potential")
async def legacy_validate_potential(
    file: UploadFile = File(...),
    projectile: str = Form("n"),
    target: str = Form("Fe-56"),
    energy_mev: float = Form(5.0),
    model_json: str = Form("{}"),
    save: bool = Form(True),
):
    import json
    overrides = json.loads(model_json or "{}")
    model_input = OpticalModelInput(projectile=projectile, target=target, energy_mev=energy_mev, **overrides)
    report = validate_potential(file.filename or "Pot.txt", await file.read(), model_input)
    if save:
        report["storage"] = append_validation_report(report)
    return report


@router.get("/legacy/validation-reports")
def validation_reports(limit: int = 50):
    return {"items": read_validation_reports(limit)}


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
        result=benchmark_systematics(**req.model_dump())
        result["research_run"] = _run_reference(_safe_create_run(kind="systematics", inputs=req.model_dump(), result=result))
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


@router.get("/workspace")
def workspace_get():
    return get_workspace()

@router.put("/workspace")
def workspace_update(req: WorkspaceRequest):
    try: return update_workspace({k:v for k,v in req.model_dump().items() if v is not None})
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@router.get("/datasets/catalog")
def datasets_catalog(query: str="", projectile: str="", target: str="", reaction_type: str="", status: str="active", limit: int=500):
    return catalog_list_datasets(query=query,projectile=projectile,target=target,reaction_type=reaction_type,status=status,limit=max(1,min(limit,2000)))

@router.post("/datasets/{dataset_id}/status")
def dataset_status(dataset_id: str, req: DatasetStatusRequest):
    try: return catalog_set_status(dataset_id,req.status,req.note)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@router.post("/datasets/{dataset_id}/select")
def dataset_select(dataset_id: str): return catalog_select(dataset_id)

@router.post("/datasets/clear-selection")
def dataset_clear_selection(): return catalog_select(None)

@router.post("/datasets/merge")
def dataset_merge(req: DatasetMergeRequest):
    try: return catalog_merge(req.dataset_ids,title=req.title)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@router.get("/research-runs")
def research_runs(limit: int = 100):
    # Old runs may contain NaN/Infinity written by numerical diagnostics.  Keep
    # them readable and return null for those individual undefined numbers.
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
        raise HTTPException(status_code=409, detail={"code": "legacy_agent_repeat_retired", "message": str(exc)}) from exc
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

@router.post("/jobs")
def unified_job_submit(req: UnifiedJobRequest):
    if req.kind == 'hub_plan':
        raise HTTPException(status_code=403, detail='Chat plans require confirmation.')
    try:return submit_job(req.kind,req.payload,req.title)
    except ValueError as exc:raise HTTPException(status_code=400,detail=str(exc)) from exc

@router.get("/jobs")
def unified_jobs(limit: int=100):
    return {"items": unified_list_jobs(max(1,min(limit,1000)), include_standard=False)}

@router.get("/jobs/{job_id}")
def unified_job(job_id: str, summary: bool = False):
    if job_id.startswith(STANDARD_JOB_PREFIX):
        raise HTTPException(status_code=404, detail="Job not found.")
    from app.services.job_queue import _read_summary
    item=_read_summary(job_id) if summary else unified_get_job(job_id)
    if not item:raise HTTPException(status_code=404,detail="Job not found. / Задание не найдено")
    return item

@router.post("/jobs/{job_id}/cancel")
def unified_job_cancel(job_id: str):
    if job_id.startswith(STANDARD_JOB_PREFIX):
        raise HTTPException(status_code=404, detail="Job not found.")
    try:return cancel_job(job_id)
    except FileNotFoundError:raise HTTPException(status_code=404,detail="Job not found. / Задание не найдено")

@router.post("/jobs/{job_id}/retry")
def unified_job_retry(job_id: str):
    if job_id.startswith(STANDARD_JOB_PREFIX):
        raise HTTPException(status_code=404, detail="Job not found.")
    try:return retry_job(job_id)
    except FileNotFoundError:raise HTTPException(status_code=404,detail="Job not found. / Задание не найдено")
    except ValueError as exc:raise HTTPException(status_code=409,detail=str(exc)) from exc

@router.get("/mass-table")
def mass_table():return mass_table_summary()

@router.post("/mass-table/sync")
def mass_table_sync():
    try:
        result = sync_mass_table()
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE.update(payload=None, error=None)
            _HUB_CHART_PATH.unlink(missing_ok=True)
        return result
    except Exception as exc:raise HTTPException(status_code=502,detail=str(exc)) from exc

@router.get("/rules/governance")
def rules_governance(limit: int=500,stale_days: int=365):return managed_rules(limit=max(1,min(limit,2000)),stale_days=max(1,stale_days))

@router.post("/rules/{rule_id}/edit")
def rules_edit(rule_id: str,req: RuleEditRequest):return edit_rule(rule_id,req.changes,req.note)

@router.post("/rules/{rule_id}/review")
def rules_review(rule_id: str,req: RuleReviewRequest):return review_rule(rule_id,req.status,req.note,req.links)

@router.get("/optman/status")
def get_optman_status():return optman_status()

@router.post("/optman/run-text")
def optman_run_text(req: OptmanTextRequest, request: Request):
    _require_local_module_access(request)
    try:
        result=run_optman(req.input_text,input_filename=req.input_filename,timeout=req.timeout,keep_files=req.keep_files)
        result["research_run"]=_run_reference(_safe_create_run(kind="optman",inputs=req.model_dump(exclude={"input_text"}),result=result))
        return result
    except Exception as exc:raise HTTPException(status_code=400,detail=str(exc)) from exc

@router.post("/optman/run-file")
async def optman_run_file(request: Request, file: UploadFile=File(...), timeout: float|None=Form(None)):
    _require_local_module_access(request)
    limit = 16 << 20
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, detail="OPTMAN input exceeds the upload limit")
    try:
        return await run_in_threadpool(run_optman, content.decode("utf-8", errors="replace"),
                                       input_filename=file.filename or "optman.inp", timeout=timeout)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
