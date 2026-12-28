from contextlib import asynccontextmanager
from pathlib import Path
import re
import asyncio
from app.sessions import SERVER

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.api.beta_routes import router as beta_router
from app.config import FRONTEND_ROOT, PROJECT_ROOT
from app.services.kb_store import sync_article_extractions_to_kb
from app.services.json_safety import StrictJSONResponse
from nrv_opticmod.api import partial_router

FRONTEND_BUILD = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
if not re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", FRONTEND_BUILD):
    raise RuntimeError("Invalid NRV version in VERSION")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # В старых запусках статьи сохранялись отдельно от базы знаний
    if not SERVER:
        sync_article_extractions_to_kb(0)
    from app.services import job_queue

    async def maintenance():
        while True:
            await asyncio.sleep(2)
            try:
                await asyncio.to_thread(job_queue.expire)
            except OSError:
                import logging

                logging.getLogger("uvicorn.error").exception("Session cleanup will retry")

    job_queue.start()
    cleanup = asyncio.create_task(maintenance()) if SERVER else None
    try:
        yield
    finally:
        if cleanup:
            cleanup.cancel()
        job_queue.shutdown()


app = FastAPI(
    title="NRV Research Platform",
    version=FRONTEND_BUILD,
    lifespan=lifespan,
    default_response_class=StrictJSONResponse,
    description="NRV research platform: transparent agents, experimental data, optical-model systematics, fitting, and executable scientific modules.",
)
app.include_router(router, prefix="/api")
app.include_router(beta_router, prefix="/api")
app.include_router(partial_router, prefix="/api/original")
app.mount("/static", StaticFiles(directory=str(FRONTEND_ROOT)), name="static")


@app.middleware("http")
async def disable_frontend_cache(request: Request, call_next):
    """У файлов интерфейса постоянные имена, поэтому после обновления браузер может смешать две версии"""
    response = await call_next(request)
    path = request.url.path
    if (
        not SERVER
        and path == "/"
        and not re.fullmatch(r"[A-Za-z0-9_-]{43}", request.cookies.get("nrv_hub_session", ""))
    ):
        from secrets import token_urlsafe

        response.set_cookie(
            "nrv_hub_session",
            token_urlsafe(32),
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
        )
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["X-NRV-Frontend-Build"] = FRONTEND_BUILD
    return response


if SERVER:
    from app.server_access import server_access

    app.middleware("http")(server_access)


@app.get("/", response_class=HTMLResponse)
def index(request: Request = None):
    index_path = Path(FRONTEND_ROOT) / "index.html"
    html = index_path.read_text(encoding="utf-8")
    if SERVER:
        html = html.replace("<head>", f'<head><meta name="nrv-session" content="{request.state.tag}">', 1)

    html = re.sub(
        r"""(?P<asset>/static/[^"'?\s]+\.(?:css|js))(?:\?v=[^"'\s]*)?(?=["'])""",
        lambda match: f"{match['asset']}?v={FRONTEND_BUILD}",
        html,
    )

    marker = f'<meta name="nrv-frontend-build" content="{FRONTEND_BUILD}"/>'
    if "nrv-frontend-build" not in html:
        html = html.replace("<head>", "<head>\n" + marker, 1)

    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
            "X-NRV-Frontend-Build": FRONTEND_BUILD,
        },
    )
