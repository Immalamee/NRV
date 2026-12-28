from __future__ import annotations

import json
import math
import time
import uuid
from pathlib import Path
from typing import Any

from app.sessions import private
from app.config import STORAGE_ROOT
from app.services.json_files import read_object

WORKFLOW_ROOT = STORAGE_ROOT / "workflows"
WORKFLOW_ROOT.mkdir(parents=True, exist_ok=True)

STAGE_ORDER = ["experiment", "global_omp", "baseline", "fit"]


class WorkflowStateError(RuntimeError):
    pass


def _json_safe(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _path(workflow_id: str) -> Path:
    safe = "".join(ch for ch in str(workflow_id) if ch.isalnum() or ch in "-_")
    if not safe or safe != str(workflow_id):
        raise WorkflowStateError("Invalid workflow id")
    return private(WORKFLOW_ROOT) / f"{safe}.json"


def new_workflow(inputs: dict[str, Any], *, locale: str = "en") -> dict[str, Any]:
    now = time.time()
    return {
        "workflow_id": f"WF-{int(now)}-{uuid.uuid4().hex[:8]}",
        "schema": "nrv-optical-workflow-v2.5",
        "locale": locale,
        "status": "created",
        "current_stage": None,
        "paused_after": None,
        "created_at": now,
        "updated_at": now,
        "revision": 1,
        "inputs": inputs,
        "interventions": [],
        "execution_trace": [],
        "artifacts": {},
    }


def save_workflow(state: dict[str, Any]) -> dict[str, Any]:
    from app.services.fit_core import metrics

    if state.get("inputs", {}).get("fit_strategy") and (usage := metrics()):
        from app.services.fit_core import FIELDS, history

        history.checkpoint(state)
        state["fit_configuration"] = {key: state["inputs"].get(key) for key in FIELDS}
        state["fit_usage"] = usage
    state = dict(state)
    state["updated_at"] = time.time()
    path = _path(str(state["workflow_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    temp.write_text(
        json.dumps(_json_safe(state), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    temp.replace(path)
    return state


def load_workflow(workflow_id: str) -> dict[str, Any]:
    path = _path(workflow_id)
    if not path.exists():
        raise WorkflowStateError(f"Workflow {workflow_id!r} was not found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise WorkflowStateError(f"Workflow {workflow_id!r} is corrupted: {exc}") from exc


def mark_cancelled(workflow_id: str) -> None:
    try:
        state = load_workflow(workflow_id)
        if state.get("status") in {"created", "running", "paused"}:
            state.update(status="cancelled", error="The optical workflow was stopped by the user.")
            save_workflow(state)
    except (WorkflowStateError, OSError):
        return


def list_workflows(limit: int = 50) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(
        private(WORKFLOW_ROOT).glob("WF-*.json"), key=lambda p: p.stat().st_mtime, reverse=True
    ):
        item = read_object(path)
        if item is None:
            continue
        rows.append(
            {
                "workflow_id": item.get("workflow_id"),
                "status": item.get("status"),
                "current_stage": item.get("current_stage"),
                "paused_after": item.get("paused_after"),
                "created_at": item.get("created_at"),
                "updated_at": item.get("updated_at"),
                "revision": item.get("revision"),
                "inputs": item.get("inputs"),
                "hub_checkpoint": bool(item.get("hub_checkpoint")),
            }
        )
        if len(rows) >= max(1, limit):
            break
    return rows


def next_stage(stage: str | None) -> str:
    if stage is None:
        return STAGE_ORDER[0]
    try:
        index = STAGE_ORDER.index(stage)
    except ValueError:
        return STAGE_ORDER[0]
    return STAGE_ORDER[min(index + 1, len(STAGE_ORDER) - 1)]


def invalidate_from(state: dict[str, Any], stage: str) -> None:
    try:
        index = STAGE_ORDER.index(stage)
    except ValueError:
        index = 0
    artifacts = state.setdefault("artifacts", {})
    for name in STAGE_ORDER[index:]:
        artifacts.pop(name, None)
    state["execution_trace"] = [
        item for item in state.get("execution_trace", []) if item.get("id") not in set(STAGE_ORDER[index:])
    ]
    state["current_stage"] = STAGE_ORDER[index - 1] if index > 0 else None
    state["paused_after"] = state["current_stage"]
    state["status"] = "paused" if state["current_stage"] else "created"


def record_intervention(
    state: dict[str, Any], changes: dict[str, Any], *, restart_from: str, note: str = ""
) -> None:
    state.setdefault("interventions", []).append(
        {
            "timestamp": time.time(),
            "changes": changes,
            "restart_from": restart_from,
            "note": note,
        }
    )
    state["revision"] = int(state.get("revision") or 0) + 1
