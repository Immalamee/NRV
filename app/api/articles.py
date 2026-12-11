from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.article_agent import extract_text, parse_article_text
from app.services.article_harvester import create_job as create_harvest_job
from app.services.article_harvester import list_jobs as list_harvest_jobs
from app.services.article_harvester import manifest_summary as harvest_manifest_summary
from app.services.article_harvester import read_job as read_harvest_job
from app.services.article_harvester import start_job as start_harvest_job
from app.services.kb_store import (
    accept_article_extractions,
    read_article_extractions,
    review_article_extraction,
)
from app.services.omp_article_parser import (
    extract_omp_systematics,
    read_omp_systematic_extractions,
)
from app.services.web_article_agent import (
    create_web_job,
    list_web_jobs,
    read_web_job,
    start_web_job,
    web_manifest_summary,
    web_source_status,
)

from .schemas import (
    ArticleHarvestRequest,
    ArticleReviewRequest,
    ArticleTextRequest,
    WebArticleSearchRequest,
)

router = APIRouter()


@router.post("/articles/parse-text")
def article_text(req: ArticleTextRequest):
    result = parse_article_text(req.text, use_llm=req.use_llm, save=req.save, source_name=req.source_name)
    result["omp_systematics"] = extract_omp_systematics(req.text, source_name=req.source_name, save=req.save)
    return result


@router.post("/articles/omp-systematics/parse-text")
def article_omp_systematics(req: ArticleTextRequest):
    return extract_omp_systematics(req.text, source_name=req.source_name, save=req.save)


@router.get("/articles/omp-systematics/extractions")
def article_omp_systematic_extractions(limit: int = 100):
    return {"items": read_omp_systematic_extractions(max(1, min(limit, 2000)))}


@router.post("/articles/parse-file")
async def article_file(file: UploadFile = File(...), use_llm: bool = Form(True), save: bool = Form(True)):
    filename = file.filename or "article"
    content = await file.read()
    text, pages = extract_text(filename, content)
    result = parse_article_text(text, source_name=filename, use_llm=use_llm, save=save)
    result.update(chars_extracted=len(text), pages=pages, pages_count=len(pages))
    result["omp_systematics"] = extract_omp_systematics(text, source_name=filename, save=save)
    return result


@router.get("/articles/extractions")
def article_extractions(limit: int = 50):
    items = []
    for item in read_article_extractions(max(1, min(limit, 2000))):
        items.append(
            {
                **item,
                "review_status": "not_required",
                "review_required": False,
                "kb_status": "visible",
            }
        )
    return {"items": items, "review_required": False}


@router.post("/articles/accept")
def article_accept(limit: int = 20):
    return accept_article_extractions(limit)


@router.post("/articles/{article_id}/review")
def article_review(article_id: str, req: ArticleReviewRequest):
    result = review_article_extraction(article_id, req.status, req.note)
    if not result.get("ok"):
        raise HTTPException(
            status_code=404 if result.get("error") == "Article extraction not found" else 400, detail=result
        )
    return result


@router.post("/articles/harvest/start")
def article_harvest_start(req: ArticleHarvestRequest):
    try:
        job = create_harvest_job(**req.model_dump())
        start_harvest_job(job["id"])
        return job
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/articles/harvest/jobs")
def article_harvest_jobs(limit: int = 30):
    return {"items": list_harvest_jobs(max(1, min(limit, 200)))}


@router.get("/articles/harvest/jobs/{job_id}")
def article_harvest_job(job_id: str):
    job = read_harvest_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Harvest job not found")
    return job


@router.get("/articles/harvest/manifest")
def article_harvest_manifest(limit: int = 100):
    return harvest_manifest_summary(max(1, min(limit, 1000)))


@router.get("/articles/web-search/sources")
def article_web_search_sources():
    return web_source_status()


@router.post("/articles/web-search/start")
def article_web_search_start(req: WebArticleSearchRequest):
    try:
        job = create_web_job(**req.model_dump())
        start_web_job(job["id"])
        return job
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/articles/web-search/jobs")
def article_web_search_jobs(limit: int = 30):
    return {"items": list_web_jobs(max(1, min(limit, 200)))}


@router.get("/articles/web-search/jobs/{job_id}")
def article_web_search_job(job_id: str):
    job = read_web_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Web article search job not found")
    return job


@router.get("/articles/web-search/manifest")
def article_web_search_manifest(limit: int = 100):
    return web_manifest_summary(max(1, min(limit, 1000)))
