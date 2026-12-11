from __future__ import annotations

from fastapi import HTTPException, Request


def _direct_local_request(request: Request) -> bool:
    local = {"localhost", "127.0.0.1", "::1"}
    origin = request.headers.get("origin")
    return (
        request.client is not None
        and request.client.host in local
        and request.url.hostname in local
        and not any(
            header in request.headers
            for header in ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto")
        )
        and request.headers.get("sec-fetch-site") not in {"cross-site", "same-site"}
        and (origin is None or origin == f"{request.url.scheme}://{request.url.netloc}")
    )


def _require_local_module_access(request: Request) -> None:
    if not _direct_local_request(request):
        raise HTTPException(403, detail="Module operations are available on the local NRV instance only")
