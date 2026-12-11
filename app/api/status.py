from __future__ import annotations

from fastapi import APIRouter

from app.config import PALETTE
from app.services.local_llm import status as llm_status

router = APIRouter()


@router.get("/health")
def health():
    from app.main import FRONTEND_BUILD

    return {
        "ok": True,
        "service": "NRV Research Platform",
        "version": FRONTEND_BUILD,
        "release_version": FRONTEND_BUILD,
        "palette": PALETTE,
        "kb": {"status": "available", "details_endpoint": "/api/kb/summary"},
        "llm": {"status": "check-on-demand", "details_endpoint": "/api/llm/status"},
    }


@router.get("/llm/status")
def get_llm_status():
    return llm_status()
