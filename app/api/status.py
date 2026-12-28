from __future__ import annotations

from fastapi import APIRouter

from app.config import PALETTE
from app.services.local_llm import status as llm_status

router = APIRouter()


@router.get("/health")
def health():
    from app.main import FRONTEND_BUILD

    from app.sessions import SERVER
    from app.config import STORAGE_ROOT

    components = {}
    if SERVER:
        from nrv_opticmod import runner

        components = {
            "ripl4": all(
                (STORAGE_ROOT / "external/ripl4" / name).is_file()
                for name in ("om-index.txt", "om-parameter-u.dat")
            ),
            "ame": (STORAGE_ROOT / "external/ame2020/mass_1.mas20.txt").is_file(),
            "opticmod": runner.status()["ready"],
        }
    return {
        "components": components,
        "ok": True,
        "service": "NRV Research Platform",
        "version": FRONTEND_BUILD,
        "release_version": FRONTEND_BUILD,
        "palette": PALETTE,
        "kb": {
            "status": "available"
            if not SERVER or all(components[k] for k in ("ripl4", "ame"))
            else "incomplete",
            "details_endpoint": "/api/kb/summary",
        },
        "llm": {"status": "check-on-demand", "details_endpoint": "/api/llm/status"},
    }


@router.get("/llm/status")
def get_llm_status():
    return llm_status()
