from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.sessions import SERVER, private
from app.config import RESEARCH_RUNS_ROOT
from app.services.json_files import read_object
from app.services.workspace import get_workspace

_LOCK = threading.RLock()
COUNTER = RESEARCH_RUNS_ROOT / "counter.json"


class LegacyAgentRepeatRetired(ValueError):
    """Сохранённый расчёт можно открыть, но повторный запуск старого агента больше недоступен"""


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    if path.name.startswith("RUN-") and path.stem[4:].isdigit():
        meta = path.with_suffix(".meta.json")
        compact = {k: v for k, v in data.items() if k != "result"}
        meta_tmp = meta.with_suffix(f".{uuid.uuid4().hex}.tmp")
        meta_tmp.write_text(json.dumps(compact, ensure_ascii=False), encoding="utf8")
        meta_tmp.replace(meta)


def _next_id() -> str:
    if SERVER:
        return f"RUN-{time.time_ns()}{uuid.uuid4().int % 10**8:08d}"
    with _LOCK:
        value = 0
        if COUNTER.exists():
            try:
                value = int((read_object(COUNTER) or {}).get("value", 0))
            except (TypeError, ValueError, OverflowError):
                value = 0
        value += 1
        _write(COUNTER, {"value": value})
        return f"RUN-{value:06d}"


def create_run(
    *,
    name: str | None = None,
    kind: str,
    inputs: dict[str, Any],
    result: dict[str, Any] | None = None,
    status: str = "completed",
    workspace: dict[str, Any] | None = None,
    parent_id: str | None = None,
) -> dict[str, Any]:
    ident = _next_id()
    now = int(time.time())
    ws = workspace or get_workspace()
    if SERVER:
        ws = {
            **ws,
            **{
                k: inputs[k]
                for k in ("projectile", "target", "energy_mev", "energy_frame", "dataset_frame_id")
                if k in inputs
            },
        }
    safe_inputs = json.loads(json.dumps(inputs, ensure_ascii=False, default=str))
    safe_result = (
        json.loads(json.dumps(result, ensure_ascii=False, default=str)) if result is not None else None
    )
    safe_workspace = json.loads(json.dumps(ws, ensure_ascii=False, default=str))
    record = {
        "id": ident,
        "name": name or f"{ws.get('projectile')} + {ws.get('target')} · {ws.get('energy_mev')} МэВ",
        "kind": kind,
        "status": status,
        "workspace": safe_workspace,
        "inputs": safe_inputs,
        "result": safe_result,
        "summary": summarize(safe_result or {}),
        "parent_id": parent_id,
        "created_at": now,
        "updated_at": now,
    }
    _write(private(RESEARCH_RUNS_ROOT) / f"{ident}.json", record)
    return record


def summarize(value: Any) -> dict[str, Any]:
    found: dict[str, Any] = {}
    keys = {
        "chi2",
        "chi2_per_point",
        "weighted_chi2_per_point",
        "rmse",
        "q_value_mev",
        "threshold_lab_mev",
        "capture_cross_section_mb",
        "sigma_reaction_mb",
        "sigma_elastic_mb",
        "dataset_frame_id",
        "solver",
        "solver_mode",
        "potential_type",
    }

    def walk(obj: Any):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in keys and isinstance(v, (str, int, float, bool, type(None))):
                    found.setdefault(k, v)
                elif isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(obj, list):
            for item in obj[:20]:
                walk(item)

    walk(value)
    return found


def get_run(run_id: str) -> dict[str, Any] | None:
    if SERVER and not (run_id.startswith("RUN-") and run_id[4:].isdigit()):
        return None
    path = private(RESEARCH_RUNS_ROOT) / f"{run_id}.json"
    return read_object(path)


def list_runs(limit: int = 100) -> list[dict[str, Any]]:
    items = []
    if private(RESEARCH_RUNS_ROOT).exists():
        paths = [p for p in private(RESEARCH_RUNS_ROOT).glob("RUN-*.json") if p.stem[4:].isdigit()]
        paths.sort(key=lambda p: int(p.stem[4:]), reverse=True)
        for p in paths[: max(0, limit)]:
            try:
                meta = p.with_suffix(".meta.json")
                if meta.is_file():
                    item = json.loads(meta.read_text(encoding="utf8"))
                else:
                    with p.open(encoding="utf8") as stream:
                        prefix = stream.read(262144)
                    decoder = json.JSONDecoder()
                    cursor = prefix.index("{") + 1
                    item = {"id": p.stem, "created_at": int(p.stat().st_mtime), "summary": {}}
                    while cursor < len(prefix):
                        cursor += len(prefix[cursor:]) - len(prefix[cursor:].lstrip(" \r\n\t,"))
                        key, cursor = decoder.raw_decode(prefix, cursor)
                        cursor = prefix.index(":", cursor) + 1
                        cursor += len(prefix[cursor:]) - len(prefix[cursor:].lstrip())
                        if key == "result":
                            break
                        value, cursor = decoder.raw_decode(prefix, cursor)
                        item[key] = value
                items.append(item)
            except (OSError, ValueError):
                continue
    items.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return items[:limit]


def clone_run(run_id: str, name: str | None = None) -> dict[str, Any]:
    original = get_run(run_id)
    if not original:
        raise FileNotFoundError(run_id)
    return create_run(
        name=name or f"Копия: {original.get('name')}",
        kind=original.get("kind", "unknown"),
        inputs=original.get("inputs") or {},
        result=None,
        status="draft",
        workspace=original.get("workspace"),
        parent_id=run_id,
    )


def compare_runs(first_id: str, second_id: str) -> dict[str, Any]:
    first = get_run(first_id)
    second = get_run(second_id)
    if not first or not second:
        raise FileNotFoundError("Исследовательский запуск не найден.")
    a = first.get("summary") or {}
    b = second.get("summary") or {}
    keys = sorted(set(a) | set(b))
    rows = []
    for key in keys:
        av = a.get(key)
        bv = b.get(key)
        delta = None
        if isinstance(av, (int, float)) and isinstance(bv, (int, float)):
            delta = bv - av
        rows.append({"metric": key, "first": av, "second": bv, "delta": delta})
    return {"first": first, "second": second, "metrics": rows}


def export_run(run_id: str) -> Path:
    record = get_run(run_id)
    if not record:
        raise FileNotFoundError(run_id)
    path = private(RESEARCH_RUNS_ROOT) / f"{run_id}_export.json"
    _write(path, record)
    return path


def repeat_run(run_id: str) -> dict[str, Any]:
    original = get_run(run_id)
    if not original:
        raise FileNotFoundError(run_id)
    from app.services.fit_core.history import parent

    token = parent.set((original.get("result") or {}).get("fit_session_id"))
    try:
        return _repeat_run(run_id, original)
    finally:
        parent.reset(token)


def _repeat_run(run_id, original):
    from app.services.job_queue import wait_result

    kind = original.get("kind")
    if kind == "agent":
        raise LegacyAgentRepeatRetired(
            "Этот результат доступен в истории. Для нового расчёта подготовьте и подтвердите план в чате NRV."
        )
    inputs = dict(original.get("inputs") or {})
    if kind == "reaction":
        from app.services.q_value import reaction_from_input

        result = reaction_from_input(**inputs)
    elif kind == "fusion":
        from app.services.q_value import fusion_analysis

        result = fusion_analysis(**inputs)
    elif kind == "optical":
        from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering

        if "solver_mode" not in inputs:
            inputs["solver_mode"] = (original.get("result") or {}).get("input", {}).get(
                "solver_mode"
            ) or "numerov"
        inputs.setdefault("fit_engine", (original.get("result") or {}).get("fit_engine") or "nrv_ai")
        result = (
            wait_result("optical_calculation", inputs)
            if SERVER
            else calculate_elastic_scattering(OpticalModelInput(**inputs))
        )
    elif kind == "systematics":
        from app.services.systematics import benchmark_systematics

        inputs.setdefault("solver_mode", (original.get("result") or {}).get("solver_mode") or "fast")
        result = benchmark_systematics(**inputs)
    elif kind in {"optical_workflow", "optical_workflow_resume"}:
        from app.api.schemas import OpticalWorkflowRequest
        from app.services.adaptive_optical_workflow import run_adaptive_optical_workflow

        saved = (original.get("result") or {}).get("inputs") or {}
        request = OpticalWorkflowRequest.model_validate(
            {**inputs, **saved, "fit_engine": saved.get("fit_engine") or inputs.get("fit_engine") or "nrv_ai"}
        )
        inputs = request.model_dump()
        inputs.update(
            workflow_id=None,
            resume=False,
            resume_from_stage=None,
            interventions={},
            solver_mode=request.solver_mode or "numerov",
        )
        result = (
            wait_result("optical_workflow", inputs) if SERVER else run_adaptive_optical_workflow(**inputs)
        )
    else:
        raise ValueError(f"Повтор для типа {kind} пока не поддержан.")
    return create_run(
        name=f"Повтор: {original.get('name')}",
        kind=kind,
        inputs=inputs,
        result=result,
        parent_id=run_id,
        workspace=original.get("workspace"),
    )
