from contextlib import asynccontextmanager
from pathlib import Path
import re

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
    # Older web-agent runs may have saved article extractions before immediate
    # KB ingestion was introduced. The migration is idempotent.
    sync_article_extractions_to_kb(0)
    from app.services import job_queue
    job_queue.start()
    try:
        yield
    finally:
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
    """Never let an old NRV JS/CSS bundle survive a scientific patch update.

    The legacy frontend keeps stable asset names (/static/app.js, /static/styles.css).
    Browsers can therefore reuse a months-old bundle even while the backend is current.
    This middleware makes frontend resources non-cacheable. The index route additionally
    adds a build query parameter, so the *first* load after installing this patch also
    bypasses any already cached /static/app.js response.
    """
    response = await call_next(request)
    path = request.url.path
    if path == "/" and not re.fullmatch(r"[A-Za-z0-9_-]{43}", request.cookies.get("nrv_hub_session", "")):
        from secrets import token_urlsafe
        response.set_cookie("nrv_hub_session", token_urlsafe(32), httponly=True,
                            samesite="strict", secure=request.url.scheme == "https")
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["X-NRV-Frontend-Build"] = FRONTEND_BUILD
    return response


@app.get("/", response_class=HTMLResponse)
def index():
    index_path = Path(FRONTEND_ROOT) / "index.html"
    html = index_path.read_text(encoding="utf-8")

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
