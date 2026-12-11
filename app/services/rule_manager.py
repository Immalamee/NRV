from __future__ import annotations

import json
import re
import time
from typing import Any

from app.config import KB_ROOT
from app.services.kb_store import PATHS, _append, _read

EVENTS = KB_ROOT / "rules" / "rule_events.jsonl"


def _norm(value: Any) -> str:
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return re.sub(r"\W+", " ", str(value or "").lower()).strip()


def _events() -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for event in _read(EVENTS, 0):
        result.setdefault(str(event.get("rule_id") or ""), []).append(event)
    return result


def managed_rules(limit: int = 500, stale_days: int = 365) -> dict[str, Any]:
    rules = _read(PATHS["rules"], 0)
    events = _events()
    now = int(time.time())
    items = []
    for rule in rules:
        rid = str(rule.get("id") or "")
        history = events.get(rid, [])
        projected = dict(rule)
        # В журнале свежие события идут первыми
        for event in reversed(history):
            projected.update(event.get("changes") or {})
            if event.get("status"):
                projected["governance_status"] = event["status"]
        reviewed = max(
            [int(e.get("saved_at") or 0) for e in history if e.get("event") == "review"]
            + [int(rule.get("saved_at") or 0)]
        )
        projected["version"] = 1 + sum(1 for e in history if e.get("event") == "edit")
        projected["history"] = history
        projected["last_reviewed_at"] = reviewed or None
        projected["stale"] = bool(reviewed and now - reviewed > stale_days * 86400)
        projected["signature_if"] = _norm(
            projected.get("if") or projected.get("condition") or projected.get("when")
        )
        projected["signature_then"] = _norm(
            projected.get("then") or projected.get("action") or projected.get("recommendation")
        )
        items.append(projected)
    groups: dict[str, list[str]] = {}
    for r in items:
        sig = r["signature_if"] + "|" + r["signature_then"]
        groups.setdefault(sig, []).append(r.get("id"))
    duplicates = [ids for ids in groups.values() if len(ids) > 1]
    by_if: dict[str, list[dict[str, Any]]] = {}
    for r in items:
        if r["signature_if"]:
            by_if.setdefault(r["signature_if"], []).append(r)
    conflicts = []
    for cond, group in by_if.items():
        actions = {r["signature_then"] for r in group if r["signature_then"]}
        if len(actions) > 1:
            conflicts.append(
                {"condition": cond, "rule_ids": [r.get("id") for r in group], "actions": list(actions)}
            )
    return {
        "items": items[:limit],
        "duplicates": duplicates,
        "conflicts": conflicts,
        "stale_count": sum(1 for r in items if r["stale"]),
    }


def edit_rule(rule_id: str, changes: dict[str, Any], note: str = "") -> dict[str, Any]:
    return _append(EVENTS, {"rule_id": rule_id, "event": "edit", "changes": changes, "note": note})


def review_rule(
    rule_id: str, status: str = "active", note: str = "", links: dict[str, Any] | None = None
) -> dict[str, Any]:
    return _append(
        EVENTS,
        {
            "rule_id": rule_id,
            "event": "review",
            "status": status,
            "note": note,
            "changes": {"links": links or {}},
        },
    )
