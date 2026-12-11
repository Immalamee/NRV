"""Для сохранения ссылок на файлы расчёта подключайте роутер с префиксом /api"""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from . import OriginalRequest, run, preview, status, OriginalBackendError
from .runner import artifact, partial_waves

router = APIRouter(prefix="/original", tags=["OpticMod"])


@router.get("/status")
def get_status():
    return status()


@router.get("/schema")
def schema():
    return OriginalRequest.model_json_schema()


@router.post("/preview")
def preview_input(request: OriginalRequest):
    return preview(request)


@router.post("/calculate")
def calculate(request: OriginalRequest):
    try:
        return run(request)
    except OriginalBackendError as e:
        raise HTTPException(502, str(e)) from e


partial_router = APIRouter()


@partial_router.post("/partial")
def calculate_partial_waves(request: OriginalRequest):
    if (
        request.fit_mode != "forward"
        or request.potential.spin2 != 0
        or request.folding is not None
        or request.experiment is not None
        or request.wavefunctions.spatial_3d
        or request.wavefunctions.partial_l != [0]
    ):
        raise HTTPException(422, "Expected a spin-zero forward request for L=0.")
    try:
        return {"call_id": run(request)["call_id"]}
    except (ValueError, OriginalBackendError) as e:
        raise HTTPException(422, str(e)) from e


@partial_router.get("/calls/{call_id}/partial")
def get_partial_waves(call_id: str, l: int | None = None):
    try:
        return partial_waves(call_id, l)
    except FileNotFoundError as e:
        raise HTTPException(404, "Partial wave data not found") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/calls/{call_id}/artifacts/{name}")
def download(call_id: str, name: str):
    try:
        return FileResponse(artifact(call_id, name), filename=name)
    except FileNotFoundError as e:
        raise HTTPException(404, "Artifact not found") from e
