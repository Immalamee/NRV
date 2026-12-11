"""Точка входа для отдельного сеанса Windows в режиме киоска"""

from app.main import app
from starlette.responses import JSONResponse


@app.middleware("http")
async def kiosk_boundaries(request, call_next):
    path = request.url.path
    if path in {"/docs", "/redoc", "/openapi.json"} or (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and (
            path.startswith("/api/modules")
            or path.startswith("/api/optman")
            or path == "/api/optical/calculators/import"
        )
    ):
        return JSONResponse({"detail": "Disabled in the NRV kiosk account"}, status_code=403)
    response = await call_next(request)
    response.headers["X-NRV-Kiosk"] = "1"
    return response
