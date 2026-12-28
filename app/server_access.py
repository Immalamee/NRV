"""Server-only HTTP boundary. Bind the visitor before FastAPI resolves dependencies."""

import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path

from starlette.requests import ClientDisconnect
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import compile_path

from app import sessions

POLICY = json.loads(Path(__file__).with_name("server_routes.json").read_text())
ROUTES = [(rule.split()[0], compile_path(rule.split()[1])[0], access) for rule, access in POLICY.items()]
MAX_BODY = int(os.getenv("NRV_MAX_BODY", "11534336"))
MAX_REQUESTS = int(os.getenv("NRV_RATE_MINUTE", "60"))
_rates = defaultdict(deque)
log = logging.getLogger("uvicorn.error")


def category(method, path):
    return next(
        (access for verb, regex, access in ROUTES if method == verb and regex.fullmatch(path)), "LOCAL"
    )


def limited(key):
    now = time.monotonic()
    if key not in _rates:
        for old in [k for k, values in _rates.items() if not values or values[-1] <= now - 60]:
            del _rates[old]
    hits = _rates[key]
    while hits and hits[0] <= now - 60:
        hits.popleft()
    if len(hits) >= MAX_REQUESTS:
        return True
    hits.append(now)
    return False


def refusal(code, detail, retry=None):
    headers = {"Cache-Control": "no-store"}
    if retry:
        headers["Retry-After"] = str(retry)
    return JSONResponse({"detail": detail}, status_code=code, headers=headers)


def failure(reason, status=500):
    event = secrets.token_hex(8)
    log.error("NRV event %s: %s", event, reason, exc_info=isinstance(reason, Exception))
    return refusal(status, f"Request failed ({event})", 2 if status == 503 else None)


async def server_access(request, call_next):
    path = request.url.path
    access = category(request.method, path)
    host = request.headers.get("host", "")
    default = os.getenv("NRV_SERVER_HOST", "127.0.0.1") + ":" + os.getenv("NRV_SERVER_PORT", "18181")
    if host not in (os.getenv("NRV_SERVER_HOSTS") or default).split(",") or access == "LOCAL":
        return refusal(403, "Operation unavailable")
    write = request.method not in {"GET", "HEAD"}
    if write and (
        request.headers.get("origin") != f"{request.url.scheme}://{host}"
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return refusal(403, "Invalid request origin")
    uid = cookie = None
    if access == "SESSION" or path == "/":
        try:
            uid, cookie = await run_in_threadpool(
                sessions.identify,
                request.cookies.get(sessions.COOKIE, ""),
                create=path == "/",
                touch=write or path == "/",
            )
        except sqlite3.Error as exc:
            return failure(exc, 503)
        if not uid:
            return refusal(401, "Session expired")
        request.state.tag = hashlib.sha256(uid.encode()).hexdigest()[:24]
        if request.headers.get("x-nrv-session", request.state.tag) != request.state.tag:
            return refusal(401, "Session changed")
        expensive = (
            path.startswith("/api/exfor/")
            or path == "/api/evaluated/search"
            or write
            and (
                path.endswith(("/retry", "/repeat", "/resume", "/confirm"))
                or path
                in {
                    "/api/jobs",
                    "/api/hub/ask",
                    "/api/hub/upload",
                    "/api/kb/route",
                    "/api/datasets/import-table",
                    "/api/optical/calculate",
                    "/api/optical/workflow",
                    "/api/input/resolve",
                    "/api/input/reaction",
                    "/api/reactions/discover",
                }
            )
        )
        if expensive and limited(uid):
            return refusal(429, "Too many requests", 60)
    if write:
        try:
            declared_size = int(request.headers.get("content-length", 0))
        except ValueError:
            return refusal(400, "Invalid content length")
        if declared_size > MAX_BODY:
            return refusal(413, "Request too large")
        body = bytearray()
        try:
            async for part in request.stream():
                if len(body) + len(part) > MAX_BODY:
                    return refusal(413, "Request too large")
                body.extend(part)
        except ClientDisconnect:
            return refusal(400, "Upload interrupted")
        request._body = bytes(body)
    token = sessions.owner.set(uid or "")
    try:
        response = await call_next(request)
        if response.status_code == 404:
            return refusal(404, "Not found")
        if response.status_code >= 500 or response.status_code in (400, 409, 422):
            raw = b"".join([part async for part in response.body_iterator]).decode(errors="replace")
            if response.status_code >= 500 or re.search(
                r"(?i)([a-z]:[\\/]|traceback|file \x22|/users/|/home/|/tmp/)", raw
            ):
                return failure(raw[:1200], response.status_code)
            return JSONResponse(
                json.loads(raw), status_code=response.status_code, headers={"Cache-Control": "no-store"}
            )
        if cookie:
            response.set_cookie(
                sessions.COOKIE,
                cookie,
                max_age=sessions.LIFETIME,
                httponly=True,
                secure=request.url.scheme == "https" or os.getenv("NRV_SECURE") == "1",
                samesite="strict",
                path="/",
            )
        response.headers["Cache-Control"] = "private, no-store"
        return response
    except Exception as exc:
        return failure(exc)
    finally:
        sessions.owner.reset(token)
