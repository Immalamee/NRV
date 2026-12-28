from contextlib import contextmanager, closing
from contextvars import ContextVar
from datetime import datetime, timezone
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from app.sessions import private
from app.config import STORAGE_ROOT
from . import metrics

ROOT = STORAGE_ROOT / "fit_history"
_current = ContextVar("journal", default=None)
parent = ContextVar("repeat_parent", default=None)


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


@contextmanager
def database(root=None):
    path = root or private(ROOT)
    path.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path / "events.sqlite", timeout=30)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS events (
          session TEXT NOT NULL, seq INTEGER NOT NULL, id TEXT UNIQUE NOT NULL,
          body TEXT NOT NULL, PRIMARY KEY(session,seq))""")
        yield db


def read(sid=None, root=None):
    with database(root) as db:
        return [
            json.loads(row[0])
            for row in db.execute(
                "SELECT body FROM events WHERE ? IS NULL OR session=? ORDER BY session,seq",
                (sid, sid),
            )
        ]


class Journal:
    def __init__(self, sid=None, ancestor=None, root=None):
        self.id = sid or uuid4().hex
        self.parent = ancestor
        self.root = root
        self.pending = None
        self.best = None
        self.workflow = None
        self.dataset = None

    def emit(self, kind, data, *, event=None, action=None, expected=None):
        eid = event or uuid4().hex
        with database(self.root) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM events WHERE id=?", (eid,)).fetchone():
                return
            last = db.execute(
                "SELECT coalesce(max(seq),0) FROM events WHERE session=?", (self.id,)
            ).fetchone()[0]
            if expected is not None and last != expected:
                raise ValueError("Stale fit checkpoint")
            if kind in {"paused", "resumed", "failed", "cancelled", "session_finished"}:
                data = data | {"last_completed_seq": last}
            row = dict(
                schema_version=1,
                event_id=eid,
                session_id=self.id,
                parent_id=self.parent,
                seq=last + 1,
                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                event_type=kind,
                action_id=action,
                payload=data,
            )
            db.execute(
                "INSERT INTO events VALUES(?,?,?,?)",
                (self.id, last + 1, eid, encode(row)),
            )
            return last + 1

    def terminal(self, kind, reason=None, **extra):
        usage = metrics() or {}
        left = None if usage.get("limit") is None else usage["limit"] - usage["spent"]
        self.emit(
            kind,
            dict(
                checkpoint_version=1,
                usage=usage,
                remaining=left,
                best=self.best,
                workflow_id=self.workflow,
                reason=reason,
                **extra,
            ),
        )


def select(before, group, source, **context):
    log = _current.get()
    if not log:
        return
    if log.pending:
        raise RuntimeError("Unresolved fit decision")
    action = uuid4().hex
    usage = metrics() or {}
    payload = dict(
        before=before,
        choice=group,
        source=source,
        groups=[group],
        excluded=[],
        features={},
        score=None,
        usage=usage,
    )
    log.emit("action_selected", payload | context, action=action)
    log.pending = (action, time.monotonic(), usage.get("spent", 0), before)
    return action


def evaluated(trial, reason=None):
    log = _current.get()
    if not log or not log.pending:
        return
    action, start, spent, before = log.pending
    trial = trial or {}
    fit = (trial.get("calculation") or {}).get("fit") or {}
    quality = trial.get("after_quality") or {}
    decision = trial.get("comparison") or {}
    data = dict(
        before=before,
        after=trial.get("stage_fitted_parameters") or trial.get("fitted_options") or fit.get("parameters"),
        objective=quality.get("robust_score", quality.get("chi2")),
        chi2=quality.get("chi2"),
        chi2_N=quality.get("chi2_per_point"),
        calls=(metrics() or {}).get("spent", 0) - spent,
        seconds=time.monotonic() - start,
        stop=trial.get("stop") or fit.get("message"),
        physical=(trial.get("physical_assessment") or fit.get("physical_assessment") or {}).get("ok"),
        at_bounds=trial.get("parameters_fixed_at_bounds"),
        accepted=decision.get("accepted", False),
        advanced=trial.get("hierarchy_update_accepted"),
        reason=reason or trial.get("error") or decision.get("reason"),
        candidate=trial.get("candidate_id"),
    )
    log.emit("action_evaluated", data, action=action)
    log.pending = None
    trial["history_action_id"] = action


def checkpoint(state):
    log = _current.get()
    if log:
        state["fit_session_id"] = log.id
        log.workflow = state["workflow_id"]
        log.dataset = (state.get("artifacts", {}).get("experiment") or {}).get("dataset")


def fingerprint(state):
    return digest(
        {
            k: state.get(k)
            for k in (
                "inputs",
                "artifacts",
                "fit_usage",
                "paused_after",
                "fit_trials",
                "accepted_fit",
            )
        }
    )


def export(
    out,
    *,
    origin=None,
    solver=None,
    version=None,
    reaction=None,
    minimum=None,
    maximum=None,
    status=None,
    root=None,
):
    from itertools import groupby

    out = Path(out)
    out.mkdir(exist_ok=True, parents=True)
    fields = {
        "sessions": "session_id parent_id origin solver version reaction energy_mev status accepted dataset_sha256",
        "actions": "session_id action_id status choice source before after objective chi2 chi2_N calls seconds stop physical accepted reason",
        "points": "session_id dataset_sha256 id angle_deg unit value sigma before after chi2",
    }
    tables = {key: [] for key in fields}
    filters = dict(origin=origin, solver=solver, version=version, reaction=reaction, status=status)
    with (out / "events.jsonl").open("w", encoding="utf8") as file:
        for sid, items in groupby(read(root=root), lambda e: e["session_id"]):
            events = list(items)
            info = events[0]["payload"] | dict(
                session_id=sid,
                parent_id=events[0]["parent_id"],
                status=events[-1]["event_type"],
            )
            if any(v is not None and str(info.get(k)) != str(v) for k, v in filters.items()):
                continue
            energy = info.get("energy_mev")
            if (
                minimum is not None
                and (energy is None or energy < minimum)
                or maximum is not None
                and (energy is None or energy > maximum)
            ):
                continue
            actions = {}
            for e in events:
                print(encode(e), file=file)
                kind, data, aid = e["event_type"], e["payload"], e["action_id"]
                if kind == "action_selected":
                    actions[aid] = data | dict(session_id=sid, action_id=aid, status="incomplete")
                elif kind == "action_evaluated":
                    actions[aid].update(data, status="evaluated")
                elif kind == "verification_finished":
                    info.update(
                        accepted=data.get("accepted"),
                        dataset_sha256=data.get("dataset_sha256"),
                    )
                    tables["points"].extend(
                        p | dict(session_id=sid, dataset_sha256=info["dataset_sha256"])
                        for p in data.get("points", [])
                    )
            tables["sessions"].append(info)
            tables["actions"].extend(actions.values())
    for name, columns in fields.items():
        with (out / (name + ".csv")).open("w", encoding="utf8", newline="") as file:
            writer = csv.DictWriter(file, columns.split())
            writer.writeheader()
            for row in tables[name]:
                writer.writerow(
                    {
                        key: encode(v) if isinstance(v, (list, dict)) else v
                        for key in writer.fieldnames
                        if (v := row.get(key)) is not None
                    }
                )


def measurements(calc, dataset):
    s = calc.get("series") or {}
    points = (calc.get("data_card") or {}).get("comparison_points") or []
    before = s.get("calculated_before_at_experiment") or []
    after = s.get("calculated_after_at_experiment") or []
    if not points and s.get("experimental_angles"):
        import numpy as np

        angles = s["experimental_angles"]
        ids = calc.get("experimental_measurements") or dataset.get("points") or []
        by_angle = {p.get("angle_deg"): p.get("id") for p in ids}
        points = [
            dict(angle_deg=x, value=y, weight_uncertainty=e, point_id=by_angle.get(x))
            for x, y, e in zip(angles, s["experimental"], s["experimental_uncertainty"])
        ]

        def sample(key):
            grid = (s.get("before_angles") if key == "calculated_before" else None) or s.get("angles")
            if not s.get(key) or not grid or len(s[key]) != len(grid):
                return []
            return [float(np.interp(x, grid, s[key])) if grid[0] <= x <= grid[-1] else None for x in angles]

        before, after = sample("calculated_before"), sample("calculated")
    rows = []
    for i, p in enumerate(points):
        sigma = p.get("weight_uncertainty")
        v = after[i] if i < len(after) else None
        rows.append(
            dict(
                id=p.get("point_id") or str(i + 1),
                angle_deg=p["angle_deg"],
                unit=(calc.get("observable_audit") or {}).get("comparison_unit")
                or dataset.get("y_unit")
                or s.get("y_unit"),
                value=p["value"],
                sigma=sigma,
                before=before[i] if i < len(before) else None,
                after=v,
                chi2=((v - p["value"]) / sigma) ** 2 if v is not None and sigma and sigma > 0 else None,
            )
        )
    return rows


def complete(log, result, workflow, options):
    calc = (result.get("final_calculation") or {}) if workflow else result
    fit = calc.get("fit") or {}
    decision = calc.get("fit_comparison") or fit.get("quality_decision") or {}
    if log.pending:
        evaluated(
            dict(
                calculation=calc,
                comparison=decision,
                after_quality=calc.get("quality_after"),
            )
        )
    dataset = (
        (result.get("result") or {}).get("dataset")
        or log.dataset
        or {"points": options.get("experimental_points")}
    )
    chosen = result.get("accepted_fit") or {}
    accepted = bool(chosen) if workflow else fit.get("accepted", decision.get("accepted"))
    if accepted:
        log.best = result.get("final_parameters") or fit.get("parameters")
    log.emit(
        "verification_finished",
        dict(
            accepted=accepted,
            action=chosen.get("history_action_id"),
            candidates=[t.get("candidate_id") for t in result.get("fit_trials", [])],
            criteria=result.get("final_choice") or decision,
            reason=decision.get("reason") or (calc.get("external_analysis") or {}).get("reason"),
            before=calc.get("quality_before"),
            after=calc.get("quality_after"),
            dataset_sha256=digest(dataset.get("points")),
            points=measurements(calc, dataset),
            **({"smart_fit": calc["smart_fit"]} if calc.get("smart_fit") else {}),
        ),
    )
    log.terminal("session_finished")


def numeric(record):
    return {k: v for k, v in record.items() if isinstance(v, (int, float))}


@contextmanager
def recording(options, previous, workflow):
    sid = previous.get("fit_session_id")
    log = Journal(sid, parent.get())
    if sid:
        saved = previous["inputs"]
        if saved.get("solver_mode") == "nrv_original":
            from nrv_opticmod.runner import status

            if saved.get("native_binary_sha256") != status().get("binary_sha256"):
                raise ValueError("Incompatible fit binary")
        events = read(sid)
        if (
            not events
            or events[-1]["event_type"] != "paused"
            or events[-1]["payload"]["checkpoint"] != fingerprint(previous)
        ):
            raise ValueError("Incompatible fit checkpoint or session status")
        last = events[-1]
        log.parent = last["parent_id"]
        log.workflow = previous["workflow_id"]
        log.best = last["payload"]["best"]
        log.emit("resumed", last["payload"], expected=last["seq"])
    else:
        external = options.get("external_calculator") or {}
        version = external.get("profile_revision")
        solver = external.get("calculator_id") or options.get("solver_mode") or "nrv_original"
        if options.get("fit_kernel") == "smart_fit_rc":
            from app.services.smart_fit import VERSION

            version = VERSION
        elif solver == "nrv_original":
            from nrv_opticmod.runner import status

            version = status().get("binary_sha256")
        inputs = {
            k: v
            for k, v in options.items()
            if not k.startswith("_") and not callable(v) and k not in ("interventions", "note")
        }
        log.emit(
            "session_started",
            dict(
                origin="automatic" if workflow else "manual",
                solver=solver,
                version=version,
                reaction=f"{options.get('projectile')}+{options.get('target')}",
                energy_mev=options.get("energy_mev"),
                inputs=inputs,
                input_sha256=digest(inputs),
                dataset_sha256=digest(inputs.get("experimental_points")),
                initial=inputs.get("manual_parameters") if workflow else numeric(inputs),
                seed=inputs.get("seed"),
                budget=metrics(),
            ),
        )
    token = _current.set(log)
    try:
        if not workflow and options.get("fit") and options.get("fit_strategy") != "smart":
            select(numeric(options), options.get("fit_parameters"), "manual")
        yield log
    except Exception as exc:
        from . import BudgetLimit

        kind = (
            "cancelled"
            if isinstance(exc, InterruptedError) and not isinstance(exc, BudgetLimit)
            else "failed"
        )
        log.terminal(kind, type(exc).__name__)
        raise
    finally:
        _current.reset(token)


def import_legacy(records):
    root = private(ROOT) / "imported"
    for row in records:
        key = digest(row)
        log = Journal(sid=key, root=root)

        def put(kind, data, action=None):
            log.emit(kind, data, event=key + kind, action=action)

        put(
            "session_started",
            dict(
                origin="legacy",
                solver=row.get("solver"),
                version=row.get("revision"),
                energy_mev=row.get("energy"),
                reaction=f"{row.get('projectile')}+{row.get('target')}",
                training_eligible=False,
                unknown_reason="not recorded by legacy exporter",
                workflow_id=row.get("workflow"),
            ),
        )
        if row.get("action"):
            put(
                "action_selected",
                dict(choice=row["action"], before=row.get("start"), source="legacy"),
                key,
            )
            if row.get("after") is not None:
                put(
                    "action_evaluated",
                    dict(
                        after=row.get("end"),
                        chi2_N=row["after"],
                        accepted=row.get("accepted"),
                    ),
                    key,
                )
        put(
            "session_finished",
            dict(accepted=None, reason="legacy verification unavailable"),
        )
