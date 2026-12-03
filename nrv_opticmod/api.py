"""Optional router; include with prefix='/api' to preserve artifact URLs."""
from fastapi import APIRouter,HTTPException
from fastapi.responses import FileResponse
from . import OriginalRequest,run,preview,status,OriginalBackendError
from .runner import artifact
router=APIRouter(prefix='/original',tags=['OpticMod'])
@router.get('/status')
def get_status():return status()
@router.get('/schema')
def schema():return OriginalRequest.model_json_schema()
@router.post('/preview')
def preview_input(request:OriginalRequest):return preview(request)
@router.post('/calculate')
def calculate(request:OriginalRequest):
    try:return run(request)
    except OriginalBackendError as e:raise HTTPException(502,str(e)) from e
@router.get('/calls/{call_id}/artifacts/{name}')
def download(call_id:str,name:str):
    try:return FileResponse(artifact(call_id,name),filename=name)
    except FileNotFoundError as e:raise HTTPException(404,'Artifact not found') from e
