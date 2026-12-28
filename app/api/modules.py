from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as FormFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.services.executable_sandbox import (
    MODULE_INPUT_FILES_MAX_BYTES,
    ModuleSandboxError,
    discover_modules,
    get_module,
    resolve_run_artifact,
    run_module,
)

from .local_access import _require_local_module_access
from .run_records import _run_reference, _safe_create_run
from .schemas import ModuleRunRequest

router = APIRouter()


@router.get("/modules")
def modules_list(request: Request):
    _require_local_module_access(request)
    try:
        return discover_modules()
    except ModuleSandboxError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/modules/upload")
def modules_upload():
    raise HTTPException(
        403, detail="Legacy module upload is disabled. Use Add calculator in Elastic scattering."
    )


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
        result = run_module(
            module_id, req.payload, timeout_seconds=req.timeout_seconds, keep_workdir=req.keep_workdir
        )
        result["research_run"] = _run_reference(
            _safe_create_run(
                kind="external_module", inputs={"module_id": module_id, **req.model_dump()}, result=result
            )
        )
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

        # У потока может не быть Content-Length, поэтому считаем байты до разбора multipart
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
        form = await MultiPartParser(
            request.headers, bounded(request.stream()), max_files=32, max_fields=3
        ).parse()
        try:
            payload = json.loads(form.get("payload_json", "{}"))
            if not isinstance(payload, dict):
                raise ModuleSandboxError("payload_json must contain a JSON object")
            timeout = form.get("timeout_seconds")
            files = form.getlist("files")
            if any(not isinstance(item, FormFile) for item in files) or any(
                not isinstance(form[key], str)
                for key in ("payload_json", "timeout_seconds", "keep_workdir")
                if key in form
            ):
                raise ModuleSandboxError("Invalid multipart module input")
            if sum(item.size or 0 for item in files) > MODULE_INPUT_FILES_MAX_BYTES:
                raise HTTPException(413, detail="Module input files exceed the upload limit")
            attachments = [(item.filename or "input.bin", await item.read()) for item in files]
            result = await run_in_threadpool(
                run_module,
                module_id,
                payload,
                timeout_seconds=float(timeout) if timeout else None,
                keep_workdir=parse_bool(form.get("keep_workdir", "true")),
                input_files=attachments,
            )
        finally:
            await form.close()
        result["research_run"] = _run_reference(
            _safe_create_run(
                kind="external_module",
                inputs={
                    "module_id": module_id,
                    "payload": payload,
                    "input_files": [name for name, _ in attachments],
                },
                result=result,
            )
        )
        return result
    except UploadLimit as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except (ModuleSandboxError, MultiPartException, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/modules/runs/{run_id}/files/{relative_path:path}")
def modules_run_file(run_id: str, relative_path: str, request: Request):
    from app.sessions import SERVER

    if not SERVER:
        _require_local_module_access(request)
    try:
        path = resolve_run_artifact(run_id, relative_path)
        return FileResponse(
            path,
            filename=path.name,
            media_type="application/octet-stream",
            headers={"X-Content-Type-Options": "nosniff"},
        )
    except ModuleSandboxError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
