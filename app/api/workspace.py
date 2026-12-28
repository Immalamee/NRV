from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services.dataset_catalog import list_datasets as catalog_list_datasets
from app.services.dataset_catalog import merge as catalog_merge
from app.services.dataset_catalog import select as catalog_select
from app.services.dataset_catalog import set_status as catalog_set_status
from app.services.dataset_catalog import working_dataset
from app.services.workspace import get_workspace, update_workspace
from app.sessions import SERVER

from .schemas import (
    DatasetMergeRequest,
    DatasetSeriesRequest,
    DatasetStatusRequest,
    WorkspaceRequest,
)

router = APIRouter()


@router.get("/workspace")
def workspace_get():
    return get_workspace()


@router.put("/workspace")
def workspace_update(req: WorkspaceRequest):
    try:
        values = req.model_dump(exclude_unset=True, exclude_none=True)
        if SERVER and "dataset_frame_id" in req.model_fields_set:
            values["dataset_frame_id"] = req.dataset_frame_id
        return update_workspace(values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/datasets/catalog")
def datasets_catalog(
    query: str = "",
    projectile: str = "",
    target: str = "",
    reaction_type: str = "",
    status: str = "active",
    limit: int = 500,
    calculation: bool = False,
):
    return catalog_list_datasets(
        query=query,
        projectile=projectile,
        target=target,
        reaction_type=reaction_type,
        status=status,
        limit=max(1, min(limit, 2000)),
        calculation=calculation,
    )


@router.post("/datasets/{dataset_id}/status")
def dataset_status(dataset_id: str, req: DatasetStatusRequest):
    try:
        return catalog_set_status(dataset_id, req.status, req.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/select")
def dataset_select(dataset_id: str):
    return catalog_select(dataset_id)


@router.post("/datasets/clear-selection")
def dataset_clear_selection():
    return catalog_select(None)


@router.post("/datasets/merge")
def dataset_merge(req: DatasetMergeRequest):
    try:
        return catalog_merge(req.dataset_ids, title=req.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/validate-series")
def dataset_validate_series(req: DatasetSeriesRequest):
    try:
        dataset = working_dataset(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    meta = dataset["metadata"]
    return {
        "compatible": True,
        "original_points": meta.get("original_points", dataset["points_count"]),
        "duplicates": meta.get("duplicates", {}),
        "preview": {
            **meta["series"][0],
            "id": "combined",
            "points": dataset["points"],
            **{k: dataset[k] for k in ("observable", "x_unit", "y_unit", "angle_frame")},
        }
        if req.stitch_series
        else None,
        "selected_points": dataset["points_count"],
    }
