from __future__ import annotations

from app.sessions import SERVER
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.custom_experiment_import import parse_experiment_table
from app.services.dataset_frame import best_match
from app.services.evaluated_data import EvaluatedDataClient
from app.services.exfor import (
    ExforClient,
    ExforError,
    demo_dataset,
    flexible_metadata_search,
    search_partial_angular_distribution,
)
from app.services.kb_store import (
    append_dataset_frame,
    read_dataset_frames,
)
from app.services.presentation_cases import list_presentation_cases, presentation_case
from app.services.presentation_dataset_hydrator import (
    point_fingerprint,
    resolve_presentation_dataset,
)

router = APIRouter()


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
    """Импорт углового распределения из CSV, TSV или текста в DatasetFrame

    Модель подключается только при неоднозначных заголовках или метаданных
    Недостающие параметры реакции и единицы измерения она не подставляет
    """
    try:
        data = await file.read()
        if SERVER:
            if len(data) > 10 * 1024**2:
                raise HTTPException(413, "File too large")
            if not (file.filename or "").lower().endswith((".txt", ".csv", ".dat", ".tsv")):
                raise HTTPException(415, "Unsupported table type")
        parsed = await run_in_threadpool(
            parse_experiment_table,
            file.filename or "experiment.csv",
            data,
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
def match_dataset(
    projectile: str, target: str, energy_mev: float | None = None, reaction_type: str = "elastic"
):
    frames = read_dataset_frames(2000)
    return {
        "best": best_match(
            frames, projectile=projectile, target=target, energy_mev=energy_mev, reaction_type=reaction_type
        ),
        "frames_checked": len(frames),
    }


@router.get("/exfor/discover")
def exfor_discover(
    projectile: str = "",
    target: str = "",
    channel: str = "elastic",
    max_results: int = 100,
    use_cache: bool = True,
):
    try:
        return flexible_metadata_search(
            projectile=projectile,
            target=target,
            channel=channel,
            max_results=max(1, min(max_results, 500)),
            use_cache=use_cache,
        )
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
        raise HTTPException(
            status_code=400,
            detail=(
                "Specify a projectile, a target, or both. Energy may be left empty. / Укажите "
                "налетающую частицу, мишень или оба поля; энергию можно оставить пустой."
            ),
        )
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
        raise HTTPException(
            status_code=400,
            detail=(
                "Specify both projectile and target for EXFOR import; energy is optional. / Для "
                "импорта EXFOR укажите налетающую частицу и мишень; энергия необязательна."
            ),
        )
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
    return {
        "items": items,
        "dataset_policy": "real local/legacy data first, then EXFOR, demo fallback only when unavailable",
    }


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
    source = str(
        frame.get("source")
        or ("presentation_demo" if resolved["audit"].get("used_fallback") else "presentation_reference")
    )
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
