from __future__ import annotations

from fastapi import APIRouter

from app.services.kb_store import (
    append_dataset_frame,
    overview,
    read_agent_runs,
    read_dataset_frames,
    read_generated_frames,
    read_publications,
    read_rules,
    sync_article_extractions_to_kb,
)
from app.services.local_llm import LocalLLMError, generate_json
from app.services.local_llm import status as llm_status

from .dependencies import kb
from .schemas import DatasetRequest, QueryRequest

router = APIRouter()


@router.get("/kb/summary")
def kb_summary():
    kb.reload()
    return kb.summary()


@router.post("/kb/route")
def kb_route(req: QueryRequest):
    kb.reload()
    result = kb.route_query(req.query)
    weak = result.get("task_type") == "OUT_OF_SCOPE" or not (result.get("entities") or {}).get("reactions")
    if req.use_llm and weak and llm_status().get("configured_model_installed"):
        try:
            parsed = generate_json(
                prompt=(
                    "Parse this nuclear-physics request. Return JSON only with fields: "
                    "normalized_query, projectile, target, energy_mev, channel, task_hint. "
                    "Accept English and Russian, including colloquial language. Never invent missing values; use null. Request: "
                    + req.query
                ),
                system="You are the NRV router. Normalize nuclear notation, preserve explicit mass numbers, and do not solve the task numerically.",
                schema={
                    "type": "object",
                    "properties": {
                        "normalized_query": {"type": "string"},
                        "projectile": {"type": ["string", "null"]},
                        "target": {"type": ["string", "null"]},
                        "energy_mev": {"type": ["number", "null"]},
                        "channel": {"type": ["string", "null"]},
                        "task_hint": {"type": ["string", "null"]},
                    },
                    "required": ["normalized_query"],
                },
                max_retries=1,
                num_predict=280,
                timeout=90,
            )
            normalized = str(parsed.get("normalized_query") or req.query)
            p, t, e = parsed.get("projectile"), parsed.get("target"), parsed.get("energy_mev")
            if p and t and "+" not in normalized:
                normalized += f" {p} + {t}"
            if e is not None and "мэв" not in normalized.lower() and "mev" not in normalized.lower():
                normalized += f" at {e} MeV"
            second = kb.route_query(normalized)
            if second.get("task_type") != "OUT_OF_SCOPE" or (second.get("entities") or {}).get("reactions"):
                result = second
            result["language_analysis"] = {
                "mode": "local_llm_assisted",
                "normalized_query": normalized,
                "extracted": parsed,
            }
        except (LocalLLMError, Exception) as exc:
            result["language_analysis"] = {"mode": "deterministic_fallback", "warning": str(exc)}
    else:
        result["language_analysis"] = {
            "mode": "deterministic",
            "reason": "request structure recognized without the language model"
            if not weak
            else "the local language model is disabled or unavailable",
            "reason_ru": "структура запроса распознана без модели"
            if not weak
            else "локальная модель отключена или недоступна",
        }
    return result


@router.get("/kb/overview")
def kb_overview():
    return overview()


@router.get("/kb/rules")
def kb_rules(limit: int = 100):
    return {"items": read_rules(max(1, min(limit, 5000))), "review_required": False}


@router.post("/kb/sync-articles")
def kb_sync_articles(limit: int = 0):
    return sync_article_extractions_to_kb(max(0, min(limit, 100000)))


@router.get("/kb/datasets")
def kb_datasets(limit: int = 100):
    return {"items": read_dataset_frames(limit)}


@router.get("/kb/frames")
def kb_frames(limit: int = 100):
    return {"items": read_generated_frames(limit)}


@router.get("/kb/runs")
def kb_runs(limit: int = 100):
    return {"items": read_agent_runs(limit)}


@router.get("/kb/publications")
def kb_publications(limit: int = 100):
    return {"items": read_publications(limit)}


@router.post("/kb/datasets")
def add_dataset(req: DatasetRequest):
    return append_dataset_frame(req.frame, source=req.source)
