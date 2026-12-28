from __future__ import annotations

import zipfile
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from app.services.hub_router import (
    public_sections,
)
from app.services.input_resolver import resolve_reaction_input
from app.services.job_queue import cancel as cancel_job
from app.services.nuclear_data_gateway import source_registry as nuclear_source_registry

from .schemas import (
    HubBaselineContinuation,
    HubExecutionModeChoice,
    HubOmpChoice,
    HubPlanConfirmation,
    HubPlanScope,
    HubReactionEdit,
    HubRequest,
    HubStageConfirmation,
)

router = APIRouter()


@router.get("/hub/sections")
def hub_sections():
    return public_sections()


def _hub_scope(request, conversation_id, response=None):
    from re import fullmatch
    from secrets import token_urlsafe

    from app.sessions import SERVER, current

    if SERVER:
        scope = current(), conversation_id
        if plan_id := request.path_params.get("plan_id"):
            from app.services.hub_plans import _scope_key
            from app.services.hub_plan_store import read

            plan = read(_scope_key(scope), plan_id)
            if not plan or plan.get("id") != plan_id:
                raise HTTPException(404, "Not found")
        return scope
    session = request.cookies.get("nrv_hub_session", "")
    if not fullmatch(r"[A-Za-z0-9_-]{43}", session):
        if response is None:
            raise HTTPException(status_code=403, detail="No chat session.")
        session = token_urlsafe(32)
        response.set_cookie(
            "nrv_hub_session", session, httponly=True, samesite="strict", secure=request.url.scheme == "https"
        )
    return session, conversation_id


@router.get("/hub/plans/capabilities")
def hub_plan_capabilities():
    from app.services.hub_plans import REGISTRY

    return REGISTRY


@router.post("/hub/plans/close")
def hub_plan_close(req: HubPlanScope, request: Request, response: Response):
    from app.services import hub_plans

    try:
        hub_plans.close(_hub_scope(request, req.conversation_id, response))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"closed": True}


@router.post("/hub/plans/{plan_id}/confirm")
def hub_plan_confirm(plan_id: str, req: HubStageConfirmation, request: Request):
    from app.services import hub_plans

    try:
        return hub_plans.confirm(
            _hub_scope(request, req.conversation_id), plan_id, req.revision, stage=req.stage
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _edit_plan(request: Request, conversation_id: str, **edit) -> dict:
    from app.services import hub_plans

    try:
        scope = _hub_scope(request, conversation_id)
        return {"plan": hub_plans.prepare(scope, "", False, **edit)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/hub/plans/{plan_id}/mode")
def hub_plan_mode(plan_id: str, req: HubExecutionModeChoice, request: Request):
    return _edit_plan(request, req.conversation_id, mode_edit=(plan_id, req.revision, req.mode))


@router.post("/hub/plans/{plan_id}/omp-choice")
def hub_plan_choose_omp(plan_id: str, req: HubOmpChoice, request: Request):
    return _edit_plan(request, req.conversation_id, omp_edit=(plan_id, req.revision, req.candidate_id))


@router.post("/hub/plans/{plan_id}/continue")
def hub_plan_continue(plan_id: str, req: HubBaselineContinuation, request: Request):
    from app.services import hub_plans

    try:
        return hub_plans.continue_standard(
            _hub_scope(request, req.conversation_id), plan_id, req.revision, req.job_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/hub/plans/{plan_id}/reaction")
def hub_plan_edit_reaction(plan_id: str, req: HubReactionEdit, request: Request):
    fields = req.model_dump(exclude={"conversation_id", "revision"})
    return _edit_plan(request, req.conversation_id, reaction_edit=(plan_id, req.revision, fields))


class HubDatasetChoice(HubPlanConfirmation):
    dataset_key: str = Field(min_length=1, max_length=80)


@router.post("/hub/plans/{plan_id}/dataset-choice")
def hub_plan_choose_dataset(plan_id: str, req: HubDatasetChoice, request: Request):
    return _edit_plan(request, req.conversation_id, dataset_edit=(plan_id, req.revision, req.dataset_key))


@router.post("/hub/plans/{plan_id}/discard")
def hub_plan_discard(plan_id: str, req: HubPlanConfirmation, request: Request):
    from app.services import hub_plans

    try:
        hub_plans.discard(_hub_scope(request, req.conversation_id), plan_id, req.revision)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"discarded": True}


class HubWorkflowResume(HubPlanScope):
    interventions: dict = Field(default_factory=dict, max_length=12)
    stage: str | None = Field(None, pattern="^(experiment|global_omp|baseline|fit)$")


@router.post("/hub/jobs/{job_id}/resume/{workflow_id}")
def hub_workflow_resume(job_id: str, workflow_id: str, req: HubWorkflowResume, request: Request):
    from app.services import hub_plans

    try:
        return hub_plans.resume(
            _hub_scope(request, req.conversation_id), job_id, workflow_id, req.interventions, req.stage
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/hub/plans/{plan_id}/jobs/{job_id}")
def hub_standard_status(
    plan_id: str,
    job_id: str,
    revision: int,
    conversation_id: str,
    request: Request,
    summary: bool = True,
    variant: str | None = None,
    curve_only: bool = False,
):
    from app.services import hub_plans

    try:
        job = hub_plans.standard_job(
            _hub_scope(request, conversation_id),
            plan_id,
            revision,
            job_id,
            summary=summary and variant is None,
        )
        if variant is not None:
            return hub_plans.standard_variant(job, variant, curve_only=curve_only)
        return job if summary else hub_plans.standard_result(job)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/hub/plans/{plan_id}/jobs/{job_id}/cancel")
def hub_standard_cancel(plan_id: str, job_id: str, req: HubPlanConfirmation, request: Request):
    from app.services import hub_plans

    try:
        hub_plans.standard_job(
            _hub_scope(request, req.conversation_id), plan_id, req.revision, job_id, summary=True
        )
        return {"status": cancel_job(job_id)["status"]}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/hub/ask")
def hub_ask(req: HubRequest, request: Request, response: Response):
    from app.services import hub_plans, research_analysis
    from app.services.hub_assistant import answer_hub, wants_research_result

    try:
        scope = _hub_scope(request, req.conversation_id, response)
        reference = hub_plans.variant_reference(scope, req.query, req.context)
        if reference is not None:
            answer = (
                ("Уточните номер доступного варианта." if not reference else "Выбран сохранённый вариант.")
                if req.locale == "ru"
                else (
                    "Specify the number of an available variant."
                    if not reference
                    else "Saved variant selected."
                )
            )
            if reference.get("failure"):
                answer = (
                    "Кривая не получена. " if req.locale == "ru" else "No curve was produced. "
                ) + reference["failure"]
            return {"answer": answer, "variant_reference": reference}
        research = hub_plans.research_context(scope, req.context)
        if research_analysis.intent(req.query, bool(req.context.get("research_memory"))) and (
            research
            or req.context.get("standard_run")
            or req.context.get("research_memory")
            or req.context.get("standard_draft")
            or wants_research_result(req.query)
        ):
            return research_analysis.answer(
                scope,
                req.query,
                research,
                req.context,
                history=req.history,
                use_llm=req.use_llm,
                locale=req.locale,
                request_id=req.request_id,
            )
        plan = hub_plans.prepare(
            scope,
            req.query,
            req.use_llm,
            req.workspace_potential or None,
            req.context.get("dataset_id"),
            req.context,
            req.optical_fit_preferences,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if plan is not None:
        return {
            "answer": "План научной задачи" if req.locale == "ru" else "Scientific task plan",
            "plan": plan,
        }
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
    # Реакцию вида p + ⁴⁰Ca разбираем и при выключенной языковой модели
    try:
        reaction = resolve_reaction_input(expression=req.query, use_llm=False)
        if isinstance(reaction, dict):
            result["reaction"] = reaction if len(reaction.get("reactants") or []) >= 2 else None
    except Exception:
        result["reaction"] = None
    return result


@router.get("/hub/research/progress/{request_id}")
def hub_research_progress(request_id: str, request: Request, conversation_id: str):
    from app.services.research_analysis import progress

    return {"skills": progress(_hub_scope(request, conversation_id), request_id)}


@router.get("/hub/plans/{plan_id}/jobs/{job_id}/journal")
def hub_research_journal(
    plan_id: str,
    job_id: str,
    request: Request,
    conversation_id: str,
    revision: int,
    skill: Literal["experiment", "omp", "fit", "physical"] | None = None,
    ref_id: Annotated[str | None, Query(max_length=180)] = None,
    offset: Annotated[int, Query(ge=0, le=2400)] = 0,
    limit: Annotated[int, Query(ge=1, le=30)] = 12,
):
    from app.services.research_analysis import RunReference, journal_page

    try:
        ref = RunReference(plan_id=plan_id, revision=revision, job_id=job_id)
        return journal_page(
            _hub_scope(request, conversation_id), ref, skill=skill, ref_id=ref_id, offset=offset, limit=limit
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Research is unavailable in this conversation.") from exc


@router.get("/hub/plans/{plan_id}/dataset")
def hub_plan_dataset(
    plan_id: str,
    conversation_id: str,
    key: str,
    request: Request,
    job_id: str | None = None,
    revision: int | None = None,
):
    from app.services import hub_plans

    scope = _hub_scope(request, conversation_id)
    dataset = hub_plans.plan_dataset(scope, plan_id, key)
    if dataset is None and job_id and revision:
        dataset = hub_plans.saved_plan_dataset(scope, plan_id, revision, job_id, key)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset is unavailable for this plan.")
    return dataset


@router.get("/hub/nuclear-data/sources")
def hub_nuclear_data_sources():
    return {"sources": nuclear_source_registry()}


@router.post("/hub/upload")
async def hub_upload(
    file: UploadFile = File(...),
    projectile: str = Form(""),
    target: str = Form(""),
    energy_mev: float | None = Form(None),
    unit: str = Form(""),
):
    from app.services.chat_upload import MAX_BYTES, import_chat_file

    try:
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "File too large")
        return await run_in_threadpool(
            import_chat_file,
            file.filename or "",
            data,
            projectile=projectile,
            target=target,
            energy_mev=energy_mev,
            unit=unit,
        )
    except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()


@router.post("/hub/nuclear-data/tunl/import")
def hub_tunl_import(payload: dict):
    from app.services.tunl import import_evaluation

    try:
        return import_evaluation(payload)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/hub/nuclear-data/tunl/{notation}")
def hub_tunl(notation: str):
    from app.services.tunl import bundle

    try:
        return bundle(notation)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
