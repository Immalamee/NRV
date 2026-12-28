from __future__ import annotations

import hashlib
import json
import time
from contextvars import ContextVar
from pathlib import Path
from threading import Lock
from typing import Any

from app.sessions import SERVER, private
from app.config import KB_ROOT
from app.services.dataset_frame import canonical_dataset_frame, normalize_dataset_observable
from app.services.json_files import records

DIRS = {
    "inbox": KB_ROOT / "inbox",
    "datasets": KB_ROOT / "datasets",
    "rules": KB_ROOT / "rules",
    "frames": KB_ROOT / "frames_generated",
    "validation": KB_ROOT / "validation",
    "runs": KB_ROOT / "runs",
    "publications": KB_ROOT / "publications",
    "cache": KB_ROOT / "cache",
    "systematics": KB_ROOT / "systematics",
    "reviews": KB_ROOT / "reviews",
}
for directory in DIRS.values():
    directory.mkdir(parents=True, exist_ok=True)

PATHS = {
    "articles": DIRS["inbox"] / "article_extractions.jsonl",
    "datasets": DIRS["datasets"] / "dataset_frames.jsonl",
    "rules": DIRS["rules"] / "accepted_rules.jsonl",
    "frames": DIRS["frames"] / "knowledge_frames.jsonl",
    "validation": DIRS["validation"] / "legacy_validation_reports.jsonl",
    "runs": DIRS["runs"] / "agent_runs.jsonl",
    "publications": DIRS["publications"] / "publications.jsonl",
    "systematics": DIRS["systematics"] / "systematics_reports.jsonl",
    "article_reviews": DIRS["reviews"] / "article_reviews.jsonl",
    "dataset_events": DIRS["datasets"] / "dataset_events.jsonl",
    "rule_events": DIRS["rules"] / "rule_events.jsonl",
    "article_ingestion_events": DIRS["cache"] / "article_ingestion_events.jsonl",
}

_COUNT_CACHE: dict[str, tuple[int, int, int]] = {}
_DATASET_WRITE_LOCK = Lock()
frozen_series = ContextVar("frozen_series", default=None)


def _count_records(path: Path) -> int:
    path = private(path)
    if not path.is_file():
        return 0
    stat = path.stat()
    key = str(path)
    cached = _COUNT_CACHE.get(key)
    if cached and cached[:2] == (stat.st_size, stat.st_mtime_ns):
        return cached[2]
    count = 0
    last = b""
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            count += chunk.count(b"\n")
            last = chunk[-1:]
    count += int(bool(last and last != b"\n"))
    _COUNT_CACHE[key] = (stat.st_size, stat.st_mtime_ns, count)
    return count


def _append(path: Path, record: dict[str, Any]) -> dict[str, Any]:
    path = private(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stored = {"saved_at": int(time.time()), **record}
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(stored, ensure_ascii=False) + "\n")
    return stored


def _read(path: Path, limit: int = 100) -> list[dict[str, Any]]:
    sources = [private(path)]
    if SERVER and path == PATHS["datasets"]:
        sources.insert(0, KB_ROOT / "published" / "dataset_frames.jsonl")
    lines = [
        line
        for source in sources
        if source.exists()
        for line in source.read_text(encoding="utf-8").splitlines()
    ]
    if limit > 0:
        lines = lines[-limit:]
    rows = list(records(reversed(lines)))
    snapshot = frozen_series.get()
    if snapshot and path in (PATHS["datasets"], PATHS["dataset_events"]):
        frames = path == PATHS["datasets"]
        key = "id" if frames else "dataset_id"
        fixed = snapshot["datasets"] if frames else snapshot["events"]
        rows = fixed + [row for row in rows if row.get(key) not in snapshot["ids"]]
    return rows


def _contains_id(path: Path, record_id: str) -> bool:
    return any(str(item.get("id")) == str(record_id) for item in _read(path, limit=0))


def _stable_id(prefix: str, *parts: Any) -> str:
    payload = "|".join(str(part or "").strip().lower() for part in parts)
    return f"{prefix}-{hashlib.sha1(payload.encode('utf-8')).hexdigest()[:16]}"


def _article_ingestion_signature(record: dict[str, Any]) -> str:
    payload = {
        "id": record.get("id"),
        "rules": record.get("rules") or [],
        "dataset_frames": record.get("dataset_frames") or [],
        "knowledge_frame": record.get("knowledge_frame") or {},
        "publication": record.get("publication") or {},
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _article_ingestion_index() -> dict[str, str]:
    result: dict[str, str] = {}
    for event in _read(PATHS["article_ingestion_events"], 0):
        article_id = str(event.get("article_id") or "")
        if article_id and article_id not in result:
            result[article_id] = str(event.get("signature") or "")
    return result


def append_article_extraction(record: dict[str, Any]) -> dict[str, Any]:
    return _append(PATHS["articles"], record)


def read_article_extractions(limit: int = 50) -> list[dict[str, Any]]:
    return _read(PATHS["articles"], limit)


def append_rule(record: dict[str, Any], source: str = "manual") -> dict[str, Any]:
    rule = {**record, "source": source}
    rule.setdefault("id", f"RULE-{int(time.time() * 1000)}")
    rule["status"] = "active"
    rule["governance_status"] = "active"
    rule["review_required"] = False
    if _contains_id(PATHS["rules"], str(rule["id"])):
        return {"saved": False, "duplicate": True, "record": rule}
    return {"saved": True, "record": _append(PATHS["rules"], rule)}


def read_rules(limit: int = 100) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    history_count: dict[str, int] = {}
    for event in _read(PATHS["rule_events"], 0):
        ident = str(event.get("rule_id") or "")
        if not ident:
            continue
        history_count[ident] = history_count.get(ident, 0) + 1
        latest.setdefault(ident, event)
    out = []
    for rule in _read(PATHS["rules"], 0):
        ident = str(rule.get("id") or "")
        event = latest.get(ident) or {}
        projected = {**rule, **(event.get("changes") or {})}
        status = event.get("status") or "active"
        if status in {"archived", "deleted", "rejected"}:
            continue
        projected["status"] = status
        projected["governance_status"] = status
        projected["review_required"] = False
        projected["version"] = 1 + history_count.get(ident, 0)
        out.append(projected)
    return out[:limit] if limit > 0 else out


def append_dataset_frame(record: dict[str, Any], source: str = "manual") -> dict[str, Any]:
    frame = canonical_dataset_frame(record, source=source)
    if SERVER and source == "user_csv":
        frame["id"] = _stable_id("DS", frame["id"], json.dumps(frame["points"], sort_keys=True))
    with _DATASET_WRITE_LOCK:
        existing = {str(item.get("id")): item for item in _read(PATHS["datasets"], 0)}
        previous = existing.get(str(frame["id"]))
        if previous is not None and not record.get("id"):
            keys = ("points", "energy_frame", "value_frame", "x_unit", "y_unit")
            if any(previous.get(key) != frame.get(key) for key in keys):
                payload = json.dumps([frame[key] for key in keys], sort_keys=True, ensure_ascii=False)
                frame["id"] = _stable_id("DS", frame["id"], payload)
                previous = existing.get(frame["id"])
        if previous is not None:
            return {"saved": False, "duplicate": True, "record": previous}
        return {"saved": True, "record": _append(PATHS["datasets"], frame)}


def read_dataset_frames(
    limit: int = 100, include_archived: bool = False, include_deleted: bool = False
) -> list[dict[str, Any]]:
    states: dict[str, str] = {}
    for event in _read(PATHS["dataset_events"], 0):
        ident = str(event.get("dataset_id") or "")
        if ident and ident not in states:
            states[ident] = str(event.get("status") or "active")
    out = []
    for frame in _read(PATHS["datasets"], 0):
        status = states.get(str(frame.get("id") or ""), "active")
        if status == "archived" and not include_archived:
            continue
        if status == "deleted" and not include_deleted:
            continue
        out.append({**normalize_dataset_observable(frame), "catalog_status": status})
    return out[:limit] if limit > 0 else out


def append_generated_frame(record: dict[str, Any], source: str = "article_agent") -> dict[str, Any]:
    item = {
        "id": record.get("id")
        or _stable_id("FRAME", record.get("source_article_id"), record.get("summary"), record.get("title")),
        "source": source,
        **record,
    }
    if _contains_id(PATHS["frames"], str(item["id"])):
        return {"saved": False, "duplicate": True, "record": item}
    return {"saved": True, "record": _append(PATHS["frames"], item)}


def read_generated_frames(limit: int = 100) -> list[dict[str, Any]]:
    return _read(PATHS["frames"], limit)


def append_validation_report(record: dict[str, Any]) -> dict[str, Any]:
    item = {"id": record.get("id") or f"VAL-{int(time.time() * 1000)}", **record}
    return {"saved": True, "record": _append(PATHS["validation"], item)}


def read_validation_reports(limit: int = 100) -> list[dict[str, Any]]:
    return _read(PATHS["validation"], limit)


def read_agent_runs(limit: int = 100) -> list[dict[str, Any]]:
    return _read(PATHS["runs"], limit)


def append_publication(record: dict[str, Any]) -> dict[str, Any]:
    item = {
        "id": record.get("id")
        or _stable_id(
            "PUB",
            record.get("doi"),
            record.get("url"),
            record.get("title"),
            record.get("year"),
            record.get("source_article_id"),
        ),
        **record,
    }
    if _contains_id(PATHS["publications"], str(item["id"])):
        return {"saved": False, "duplicate": True, "record": item}
    return {"saved": True, "record": _append(PATHS["publications"], item)}


def read_publications(limit: int = 100) -> list[dict[str, Any]]:
    return _read(PATHS["publications"], limit)


def append_systematics_report(record: dict[str, Any]) -> dict[str, Any]:
    item = {"id": record.get("id") or f"SYS-{int(time.time() * 1000)}", **record}
    return {"saved": True, "record": _append(PATHS["systematics"], item)}


def read_systematics_reports(limit: int = 100) -> list[dict[str, Any]]:
    return _read(PATHS["systematics"], limit)


def append_article_review(record: dict[str, Any]) -> dict[str, Any]:
    item = {
        "id": record.get("id") or f"REVIEW-{int(time.time() * 1000)}",
        "article_id": record.get("article_id"),
        "status": record.get("status", "pending"),
        "note": record.get("note", ""),
        **record,
    }
    return {"saved": True, "record": _append(PATHS["article_reviews"], item)}


def read_article_reviews(limit: int = 100) -> list[dict[str, Any]]:
    return _read(PATHS["article_reviews"], limit)


def article_review_map() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in reversed(read_article_reviews(0)):
        article_id = str(item.get("article_id") or "")
        if article_id:
            result[article_id] = item
    return result


def find_article_extraction(article_id: str) -> dict[str, Any] | None:
    for item in read_article_extractions(0):
        if str(item.get("id")) == str(article_id):
            return item
    return None


def review_article_extraction(article_id: str, status: str, note: str = "") -> dict[str, Any]:
    extraction = find_article_extraction(article_id)
    if not extraction:
        return {"ok": False, "error": "Article extraction not found", "article_id": article_id}
    normalized = status.strip().lower()
    if normalized not in {"accepted", "rejected", "pending"}:
        return {"ok": False, "error": "Unsupported review status", "status": status}

    accepted = {"rules": 0, "datasets": 0, "frames": 0, "publications": 0, "duplicates": 0}
    if normalized == "accepted":
        for rule in extraction.get("rules") or []:
            saved = append_rule(rule, source="article_agent_reviewed")
            accepted["rules" if saved.get("saved") else "duplicates"] += 1
        for frame in extraction.get("dataset_frames") or []:
            saved = append_dataset_frame(frame, source="article_agent_reviewed")
            accepted["datasets" if saved.get("saved") else "duplicates"] += 1
        knowledge_frame = extraction.get("knowledge_frame") or {}
        if knowledge_frame:
            append_generated_frame(knowledge_frame, source="article_agent_reviewed")
            accepted["frames"] += 1
        publication = extraction.get("publication") or {}
        if publication and any(value not in (None, "", []) for value in publication.values()):
            append_publication({**publication, "source_article_id": article_id})
            accepted["publications"] += 1

    review = append_article_review(
        {
            "article_id": article_id,
            "status": normalized,
            "note": note,
            "accepted": accepted,
        }
    )
    return {
        "ok": True,
        "article_id": article_id,
        "status": normalized,
        "accepted": accepted,
        "review": review,
    }


def ingest_article_extraction(
    record: dict[str, Any], *, source: str = "article_agent_auto"
) -> dict[str, Any]:
    article_id = str(
        record.get("id") or _stable_id("ARTICLE", record.get("source_sha256"), record.get("source_name"))
    )
    signature = _article_ingestion_signature(record)
    if _article_ingestion_index().get(article_id) == signature:
        return {
            "ok": True,
            "article_id": article_id,
            "status": "already_in_kb",
            "review_required": False,
            "accepted": {"rules": 0, "datasets": 0, "frames": 0, "publications": 0, "duplicates": 0},
        }
    totals = {"rules": 0, "datasets": 0, "frames": 0, "publications": 0, "duplicates": 0}
    for index, rule in enumerate(record.get("rules") or []):
        if not isinstance(rule, dict):
            continue
        enriched = {
            **rule,
            "id": rule.get("id") or f"{article_id}-RULE-{index + 1}",
            "status": "active",
            "governance_status": "active",
            "review_required": False,
            "visibility": "immediate",
            "source_article_id": article_id,
        }
        saved = append_rule(enriched, source=source)
        totals["rules" if saved.get("saved") else "duplicates"] += 1
    for frame in record.get("dataset_frames") or []:
        if not isinstance(frame, dict):
            continue
        saved = append_dataset_frame({**frame, "source_article_id": article_id}, source=source)
        totals["datasets" if saved.get("saved") else "duplicates"] += 1
    knowledge_frame = record.get("knowledge_frame") or {}
    if isinstance(knowledge_frame, dict) and knowledge_frame:
        saved = append_generated_frame({**knowledge_frame, "source_article_id": article_id}, source=source)
        totals["frames" if saved.get("saved") else "duplicates"] += 1
    publication = record.get("publication") or {}
    if isinstance(publication, dict) and any(value not in (None, "", []) for value in publication.values()):
        saved = append_publication(
            {
                **publication,
                "id": publication.get("id") or f"{article_id}-PUBLICATION",
                "source_article_id": article_id,
                "ingestion_mode": "automatic",
            }
        )
        totals["publications" if saved.get("saved") else "duplicates"] += 1
    _append(
        PATHS["article_ingestion_events"],
        {
            "article_id": article_id,
            "signature": signature,
            "source": source,
            "counts": totals,
        },
    )
    return {
        "ok": True,
        "article_id": article_id,
        "status": "added_to_kb",
        "review_required": False,
        "accepted": totals,
    }


def sync_article_extractions_to_kb(limit: int = 0) -> dict[str, Any]:
    """Повторная синхронизация не должна создавать вторую запись для той же статьи"""
    totals = {
        "articles_checked": 0,
        "rules": 0,
        "datasets": 0,
        "frames": 0,
        "publications": 0,
        "duplicates": 0,
    }
    for extraction in read_article_extractions(limit):
        result = ingest_article_extraction(extraction, source="article_extraction_backfill")
        totals["articles_checked"] += 1
        accepted = result.get("accepted") or {}
        for key in ("rules", "datasets", "frames", "publications", "duplicates"):
            totals[key] += int(accepted.get(key) or 0)
    totals["ok"] = True
    totals["review_required"] = False
    return totals


def accept_article_extractions(limit: int = 20) -> dict[str, Any]:
    """Старое имя метода сохранилось для клиентов, вызов не означает одобрения статьи"""
    return sync_article_extractions_to_kb(limit)


def overview(*, synchronize: bool = True) -> dict[str, Any]:
    sync_result = sync_article_extractions_to_kb(0) if synchronize and not SERVER else None
    return {
        "storage": "SQL-free YAML + JSONL",
        "counts": {
            "article_inbox": len(read_article_extractions(0)),
            "rules": len(read_rules(0)),
            "datasets": len(read_dataset_frames(0)),
            "generated_frames": len(read_generated_frames(0)),
            "validations": len(read_validation_reports(0)),
            "agent_runs": _count_records(PATHS["runs"]),
            "publications": len(read_publications(0)),
            "systematics_reports": len(read_systematics_reports(0)),
            "article_reviews": len(read_article_reviews(0)),
        },
        "automatic_ingestion": sync_result,
        "review_gate": False,
        "paths": {key: str(value.relative_to(KB_ROOT.parent.parent)) for key, value in PATHS.items()},
    }
