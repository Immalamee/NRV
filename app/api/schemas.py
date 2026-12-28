from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.services.calculator_adapter import CalculatorSelection
from app.services.executable_sandbox import MAX_TIMEOUT as MODULE_MAX_TIMEOUT
from app.services.fit_core import FitOptions
from app.services.optical_model import (
    DEFAULT_FIT_TOLERANCE,
    FitEngine,
)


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
    stage: Literal["data", "potential"] | None = None


class HubExecutionModeChoice(HubPlanConfirmation):
    mode: Literal["automatic", "semi_automatic"]


class HubOmpChoice(HubPlanConfirmation):
    candidate_id: str = Field(min_length=1, max_length=80)


class HubBaselineContinuation(HubPlanConfirmation):
    job_id: str = Field(pattern=r"^JOB-HUB-STANDARD-[a-f0-9]{24}$")


class HubReactionEdit(HubPlanConfirmation):
    projectile: str = Field(max_length=32)
    target: str = Field(max_length=32)
    channel: Literal["elastic", "inelastic", "transfer"] | None
    energies: list[Annotated[float, Field(gt=0, allow_inf_nan=False)]] = Field(max_length=5)
    frame: Literal["lab", "cm", "per_nucleon"]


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


class OpticalWorkflowRequest(FitOptions):
    projectile: str
    target: str
    energy_mev: float = Field(..., gt=0)
    energy_frame: str = Field("lab", pattern="^(lab|cm|per_nucleon)$")
    dataset_id: str | None = None
    dataset_series_ids: list[str] | None = None
    stitch_series: bool | None = None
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
    # Без этого поля при продолжении расчёта теряется выбор параметров для каждого этапа
    fit_parameter_sets: list[list[str]] | None = None
    fit_max_steps: int = Field(50, ge=1, le=50)
    fit_stop_relative: float = Field(DEFAULT_FIT_TOLERANCE, gt=0, le=0.1)
    max_parameter_change: float = Field(1.0, ge=0, le=5.0)
    fit_profile_normalization: bool = False
    limit_parameter_drift: bool | None = None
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
    series_ids: list[str] | None = None
    stitch_series: bool | None = None
    base: dict | None = None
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


class DatasetSeriesRequest(BaseModel):
    dataset_ids: list[str] = Field(min_length=2)
    projectile: str
    target: str
    energy_mev: float = Field(gt=0)
    energy_frame: str
    locale: str = "en"
    stitch_series: bool = False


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
