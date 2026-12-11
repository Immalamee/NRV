from __future__ import annotations

import hashlib
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from app.config import ARTICLES_ROOT, OLLAMA_MODEL
from app.services.article_agent import parse_article_file
from app.services.json_files import append_record, latest_records, read_object, write_object

SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md", ".html", ".htm"}
MAX_FILE_BYTES = 80 * 1024 * 1024

JOBS_DIR = ARTICLES_ROOT / "jobs"
CACHE_DIR = ARTICLES_ROOT / "cache"
FAILED_DIR = ARTICLES_ROOT / "failed"
PROCESSED_DIR = ARTICLES_ROOT / "processed"
MANIFEST_PATH = ARTICLES_ROOT / "harvest_manifest.jsonl"

for directory in (ARTICLES_ROOT, JOBS_DIR, CACHE_DIR, FAILED_DIR, PROCESSED_DIR):
    directory.mkdir(parents=True, exist_ok=True)

_LOCK = threading.Lock()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def discover_files(path: str | Path, *, recursive: bool = True) -> list[Path]:
    root = Path(path).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"Путь не найден: {root}")
    if root.is_file():
        return [root] if root.suffix.lower() in SUPPORTED_SUFFIXES else []
    iterator: Iterable[Path] = root.rglob("*") if recursive else root.glob("*")
    return sorted(item for item in iterator if item.is_file() and item.suffix.lower() in SUPPORTED_SUFFIXES)


def create_job(
    path: str,
    *,
    recursive: bool = True,
    use_llm: bool = True,
    max_files: int = 0,
    force: bool = False,
) -> dict[str, Any]:
    resolved = str(Path(path).expanduser().resolve())
    job_id = f"HARVEST-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    job = {
        "id": job_id,
        "status": "queued",
        "path": resolved,
        "recursive": bool(recursive),
        "use_llm": bool(use_llm),
        "model": OLLAMA_MODEL,
        "max_files": max(0, int(max_files)),
        "force": bool(force),
        "created_at": int(time.time()),
        "started_at": None,
        "finished_at": None,
        "total": 0,
        "processed": 0,
        "skipped": 0,
        "failed": 0,
        "current_file": None,
        "results": [],
        "errors": [],
    }
    write_object(JOBS_DIR / f"{job_id}.json", job)
    return job


def read_job(job_id: str) -> dict[str, Any] | None:
    return read_object(JOBS_DIR / f"{job_id}.json")


def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    jobs = []
    for path in sorted(JOBS_DIR.glob("HARVEST-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        item = read_object(path)
        if item:
            jobs.append(item)
        if len(jobs) >= max(1, limit):
            break
    return jobs


def _save_job(job: dict[str, Any]) -> None:
    write_object(JOBS_DIR / f"{job['id']}.json", job)


def _record_manifest(item: dict[str, Any]) -> None:
    with _LOCK:
        append_record(MANIFEST_PATH, item)


def run_job(job_id: str) -> dict[str, Any]:
    job = read_job(job_id)
    if not job:
        raise FileNotFoundError(f"Harvest job {job_id} not found")

    job["status"] = "running"
    job["started_at"] = int(time.time())
    _save_job(job)

    try:
        files = discover_files(job["path"], recursive=job.get("recursive", True))
        if job.get("max_files", 0) > 0:
            files = files[: int(job["max_files"])]
        job["total"] = len(files)
        _save_job(job)

        known = latest_records(MANIFEST_PATH, "sha256")
        for path in files:
            job["current_file"] = str(path)
            _save_job(job)
            try:
                size = path.stat().st_size
                if size > MAX_FILE_BYTES:
                    raise ValueError(f"Файл больше {MAX_FILE_BYTES // (1024 * 1024)} MB")
                sha = _file_sha256(path)
                previous = known.get(sha)
                if previous and previous.get("status") == "processed" and not job.get("force"):
                    job["skipped"] += 1
                    job["results"].append(
                        {
                            "path": str(path),
                            "sha256": sha,
                            "status": "skipped_duplicate",
                            "article_id": previous.get("article_id"),
                        }
                    )
                    _save_job(job)
                    continue

                content = path.read_bytes()
                result = parse_article_file(
                    path.name,
                    content,
                    use_llm=bool(job.get("use_llm", True)),
                    save=True,
                    source_path=str(path),
                    source_sha256=sha,
                )
                manifest_item = {
                    "timestamp": int(time.time()),
                    "status": "processed",
                    "path": str(path),
                    "sha256": sha,
                    "size_bytes": size,
                    "article_id": result.get("id"),
                    "task_type": result.get("task_type"),
                    "rules_count": len(result.get("rules") or []),
                    "confidence": result.get("confidence"),
                    "model": result.get("llm", {}).get("model"),
                    "mode": result.get("mode"),
                }
                _record_manifest(manifest_item)
                known[sha] = manifest_item
                job["processed"] += 1
                job["results"].append(manifest_item)
            except Exception as exc:
                error = {
                    "timestamp": int(time.time()),
                    "status": "failed",
                    "path": str(path),
                    "error": str(exc),
                }
                job["failed"] += 1
                job["errors"].append(error)
                _record_manifest(error)
            _save_job(job)

        job["status"] = "completed" if job["failed"] == 0 else "completed_with_errors"
    except Exception as exc:
        job["status"] = "failed"
        job["errors"].append({"timestamp": int(time.time()), "error": str(exc)})
    finally:
        job["current_file"] = None
        job["finished_at"] = int(time.time())
        _save_job(job)
    return job


def start_job(job_id: str) -> dict[str, Any]:
    job = read_job(job_id)
    if not job:
        raise FileNotFoundError(f"Harvest job {job_id} not found")
    thread = threading.Thread(target=run_job, args=(job_id,), daemon=True, name=job_id)
    thread.start()
    return job


def manifest_summary(limit: int = 100) -> dict[str, Any]:
    latest = list(latest_records(MANIFEST_PATH, "sha256").values())
    latest.sort(key=lambda item: int(item.get("timestamp") or 0), reverse=True)
    return {
        "manifest": str(MANIFEST_PATH),
        "supported_extensions": sorted(SUPPORTED_SUFFIXES),
        "unique_files": len(latest),
        "processed": sum(1 for item in latest if item.get("status") == "processed"),
        "failed": sum(1 for item in latest if item.get("status") == "failed"),
        "items": latest[: max(1, limit)],
    }
