"""Каждая пара «участник - сценарий» начинает с чистого сеанса"""

import csv
import hashlib
import json
import math
import os
import platform
import statistics
import time
from unittest.mock import patch

from app.services import adaptive_optical_workflow as wf, fit_core
from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
from nrv_opticmod.runner import status

PIN = "227430265ce4609e0aafbe71fb27e73ff6052cbf167e587e0d8248e1aa2ca1f4"
MODES = ["standard", "nrv_ai", "smart"]
FIXED = ["v0", "r0", "a", "w0", "surface_w0"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(manifest, criteria):
    if sha(criteria) != PIN:
        raise ValueError("Unapproved criteria")
    rules = json.loads(criteria.read_text())
    if sha(manifest) != rules["manifest_sha256"]:
        raise ValueError("Unexpected manifest")
    data = json.loads(manifest.read_text())
    if {s["binary"] for s in data["series"]} != {status()["binary_sha256"]}:
        raise ValueError("Unexpected NRV1 binary")
    return data, rules


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf8")


def dataset(s):
    return dict(
        id=s["id"],
        projectile="p",
        target=s["reaction"].split("+")[1].strip(),
        energy_mev=s["key"][2],
        energy_frame=s["key"][3],
        observable=s["key"][4],
        angle_frame=s["frame"],
        value_frame=s["frame"],
        y_unit=s["unit"],
        points=[
            dict(
                id=p["point_id"],
                angle_deg=p["angle_deg"],
                value=p["value"],
                uncertainty=p["sigma"],
            )
            for p in s["points"]
        ],
    )


def score(s, curve):
    if len(curve) != len(s["points"]):
        raise ValueError("Point count mismatch")
    return math.fsum(((p["value"] - v) / p["sigma"]) ** 2 for p, v in zip(s["points"], curve)) / len(curve)


def trial(s, scenario, mode, cap=500, disable_cache=False):
    data = dataset(s)
    identity = {k: data[k] for k in ("projectile", "target", "energy_mev", "energy_frame")}
    engine = "nrv_legacy" if mode == "standard" else "nrv_ai"
    auto = scenario == "auto_same_candidates"
    meter = fit_core.Budget(
        None if mode == "standard" else cap,
        reserve=31 if auto and mode == "smart" else int(mode == "smart"),
    )
    meter.disable_cache = disable_cache
    meter.workflow = auto
    row = dict(
        id=s["id"],
        scenario=scenario,
        mode=mode,
        engine=engine,
        kernel="native_legacy" if mode == "standard" else "scipy_trf",
        solver=s["binary"],
        reaction=s["reaction"],
        energy=data["energy_mev"],
        sigma=s["sigma_source"],
        split=s["split"],
        accepted=False,
        physical=None,
        reason=None,
        groups=[],
        start=None,
        final=None,
        parameters=None,
        initial=None,
        quality=None,
    )
    started = time.perf_counter()

    def capture(baseline):
        curve = baseline["series"]["calculated_before_at_experiment"]
        row.update(
            start=curve,
            initial=score(s, curve),
            start_parameters=baseline["input"],
            start_calls=meter.spent,
        )

    original = wf.physical_fit_decision.choose_baseline

    def select(items, candidate_id):
        winner, decision = original(items, candidate_id)
        if row["start"] is None:
            capture(winner["calculation"])
            row["omp"] = winner["candidate_id"]
        return winner, decision

    with (
        fit_core.scope(meter),
        patch.object(wf.physical_fit_decision, "choose_baseline", select),
    ):
        try:
            if auto:
                confirmed = wf.ConfirmedOpticalInputs(
                    dataset=data,
                    omp_shortlist=[{"id": cid, "name": cid} for cid in s["candidates"]],
                )
                res = wf.run_adaptive_optical_workflow(
                    **identity,
                    dataset_id=s["id"],
                    confirmed=confirmed,
                    candidate_limit=len(s["candidates"]),
                    fit_engine=engine,
                    fit_strategy="smart" if mode == "smart" else None,
                    solver_mode="nrv_original",
                    save_state=False,
                )
                selected = res["result"]["selected"]
                count = row.get("start_calls")
                capture(selected["calculation"])
                row["start_calls"] = count or meter.spent
                row["omp"] = selected["candidate_id"]
                row["screening"] = [(t["candidate_id"], t.get("error")) for t in res["result"]["screening"]]
                accepted = res.get("accepted_fit")
                result = (accepted or {}).get("calculation") or selected["calculation"]
                row["groups"] = [t.get("selected_parameters") for t in res["fit_trials"]]
                row["accepted"] = bool(accepted)
                row["reason"] = res["execution_trace"][-1].get("decision")
                row["parameters"] = res["final_parameters"]
            else:
                g = json.loads(s["native_start"]["integration"])
                model = OpticalModelInput(
                    **identity,
                    **s["start"],
                    experimental_points=data["points"],
                    experimental_angle_frame=s["frame"],
                    experimental_value_frame=s["frame"],
                    experimental_observable=data["observable"],
                    dataset_frame_id=s["id"],
                    fit=True,
                    fit_parameters=FIXED,
                    fit_engine=engine,
                    fit_max_nfev=50,
                    fit_strategy="smart" if mode == "smart" else None,
                    fit_parallel_workers=1,
                    auto_integration_grid=False,
                    output_angle_min_deg=g[5],
                    output_angle_max_deg=g[6],
                    output_angle_step_deg=g[7],
                    rmax=g[0],
                    radial_step=g[1],
                    lmax=g[8],
                )
                result = calculate_elastic_scattering(model)
                capture(result)
                row["start_calls"] = 1 if mode != "standard" else None
                fit = result["fit"]
                row.update(
                    accepted=bool(fit["accepted"]),
                    reason=fit.get("message"),
                    parameters=fit.get("parameters"),
                    groups=fit.get("search", {}).get("groups", [FIXED]),
                )
            after = result["series"].get("calculated_after_at_experiment")
            if row["accepted"] and after is None:
                raise ValueError("No verified comparison curve")
            row["physical"] = ((result.get("fit") or {}).get("physical_assessment") or {}).get("ok")
            row["final"] = after if row["accepted"] else row["start"]
            row["quality"] = score(s, row["final"])
        except fit_core.BudgetLimit:
            row["reason"] = "No completed final verification within budget"
            row.update(final=row["start"], quality=row["initial"], budget_exhausted=True)
        except Exception as exc:
            row.update(error=type(exc).__name__ + ": " + str(exc), accepted=False)
        finally:
            row.update(
                seconds=time.perf_counter() - started,
                launches=meter.spent,
                calls=None if mode == "standard" else meter.spent,
            )
    return row


def run(manifest, criteria, out):
    data, rules = checked(manifest, criteria)
    out.mkdir(parents=True, exist_ok=False)
    write(
        out / "metadata.json",
        dict(
            criteria=PIN,
            manifest=sha(manifest),
            cpu=platform.processor(),
            platform=platform.platform(),
            python=platform.python_version(),
            workers=os.environ.get("NRV_FIT_WORKERS"),
            cache="local to one participant",
        ),
    )
    write(out / "manifest.json", data)
    for scenario in data["scenarios"]:
        for s in data["series"]:
            for mode in MODES:
                one(out, s, scenario, mode, "main")
    for flag in ["reverse", "cold"]:
        for mode in reversed(MODES):
            one(out, data["series"][0], data["scenarios"][0], mode, flag)


def one(out, s, scenario, mode, flag):
    row = trial(s, scenario, mode, disable_cache=flag == "cold")
    row["run"] = flag
    path = out / f"{flag}-{scenario}-{s['id']}-{mode}.json"

    def clean(x):
        if isinstance(x, float) and not math.isfinite(x):
            return None
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items()}
        if isinstance(x, (tuple, list)):
            return [clean(v) for v in x]
        return x

    write(path, clean(row))
    print(
        path.name,
        row["calls"],
        row["initial"],
        row["quality"],
        row["accepted"],
        row.get("error", ""),
        flush=True,
    )


def assess(pairs, rules):
    limits = rules["smart"]
    complete = len(pairs) == rules["primary"] and all(p["delta"] is not None for p in pairs)
    wins = sum(p["delta"] is not None and p["delta"] < -p["tolerance"] for p in pairs)
    losses = sum(p["delta"] is not None and p["delta"] > p["tolerance"] for p in pairs)
    violations = sum(p["physical"] is not True for p in pairs)
    cheaper = sum((p["cost_delta"] or 0) < 0 for p in pairs)
    dearer = sum((p["cost_delta"] or 0) > 0 or p.get("target_lost", False) for p in pairs)
    quality = wins >= limits["quality_wins_required"]
    cost = cheaper >= limits["cost_wins_required"] and dearer <= limits["cost_losses_allowed"]
    promote = (
        complete
        and violations <= rules["physical_violations_allowed"]
        and losses <= limits["regressions_allowed"]
        and (quality or cost)
    )
    return dict(
        complete=complete,
        quality_wins=wins,
        regressions=losses,
        violations_or_unverified=violations,
        cost_wins=cheaper,
        cost_losses=dearer,
        quality_pass=quality,
        cost_pass=cost,
        promote=promote,
    )


def table(out, name, rows):
    with (out / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                    for k, v in row.items()
                }
            )


def physical_errors(s, row, parameters):
    from app.services.fit_protocol import (
        build_physical_fit_policy,
        assess_physical_result,
    )

    data = dataset(s)
    policy = build_physical_fit_policy(
        data["projectile"],
        data["target"],
        data["energy_mev"],
        protocol_hint=row.get("omp") or "auto",
    )
    report = assess_physical_result(policy=policy, parameters=parameters)
    return [check["id"] for check in report["errors"]]


def compare(results, criteria, out):
    meta = json.loads((results / "metadata.json").read_text())
    manifest = json.loads((results / "manifest.json").read_text(encoding="utf8"))
    rules = json.loads(criteria.read_text())
    if sha(criteria) != PIN or meta["criteria"] != PIN or meta["manifest"] != rules["manifest_sha256"]:
        raise ValueError("Invalid run metadata")
    canonical = json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)
    if (
        hashlib.sha256(canonical.replace("\n", "\r\n").encode()).hexdigest() != meta["manifest"]
        and hashlib.sha256(canonical.encode()).hexdigest() != meta["manifest"]
    ):
        raise ValueError("Changed benchmark")
    out.mkdir(parents=True, exist_ok=False)
    checkpoints = []
    points = []
    pairs = []
    runs = []
    repeats = []
    stats = []
    gates = {}

    def tol(v):
        return max(rules["chi2_N"]["absolute"], rules["chi2_N"]["relative"] * v)

    for scenario in manifest["scenarios"]:
        for s in manifest["series"]:
            sid = s["id"]
            target = rules["targets"][sid]
            base = dict(
                scenario=scenario,
                id=sid,
                reaction=s["reaction"],
                energy_mev=s["key"][2],
                source_id=s["key"][1],
                sigma_source=s["sigma_source"],
                split=s["split"],
            )
            values = {}
            for mode in MODES:
                suffix = f"{scenario}-{sid}-{mode}.json"
                row = json.loads((results / ("main-" + suffix)).read_text(encoding="utf8"))
                if (
                    row["id"] != sid
                    or row["mode"] != mode
                    or row["scenario"] != scenario
                    or row["solver"] != s["binary"]
                ):
                    raise ValueError("Mismatched paired run")
                for key, metric in [("start", "initial"), ("final", "quality")]:
                    if row[key] is not None and not math.isclose(
                        score(s, row[key]), row[metric], rel_tol=1e-10, abs_tol=1e-10
                    ):
                        raise ValueError("Metric mismatch")
                if row["calls"] is not None and row["calls"] > max(rules["budgets"]):
                    raise ValueError("Budget overrun")
                first = None
                for budget in rules["budgets"]:
                    q = None
                    status = "unavailable"
                    if mode != "standard" and not row.get("error"):
                        if row["start"] and row["start_calls"] <= budget:
                            q = row["initial"]
                            status = "baseline"
                        if row["calls"] <= budget and row["quality"] is not None:
                            q = row["quality"]
                            status = "accepted" if row["accepted"] else "baseline"
                    if q is not None and q <= target + tol(target) and first is None:
                        first = budget
                    checkpoints.append(
                        base
                        | dict(
                            mode=mode,
                            budget=budget,
                            chi2_N=q,
                            status=status,
                            target=target,
                            spent=None if mode == "standard" else min(budget, row["calls"]),
                        )
                    )
                start = row.get("start_parameters") or {}
                proposed = start | (row.get("parameters") or {})
                outcome = proposed if row["accepted"] else start
                errors = physical_errors(s, row, outcome) if start else None
                values[mode] = row | dict(first=first, output_errors=errors)
                info = base | dict(
                    mode=mode,
                    kernel=row["kernel"],
                    launches=row["launches"],
                    calls=row["calls"],
                    seconds=row["seconds"],
                    initial=row["initial"],
                    chi2_N=row["quality"],
                    historical=target,
                    first=first,
                    accepted=row["accepted"],
                    physical_check=row["physical"],
                    outcome_errors=errors,
                    proposed_errors=physical_errors(s, row, proposed) if row.get("parameters") else None,
                    archived_delta=None if row["quality"] is None else row["quality"] - target,
                    status_detail="unverified_budget"
                    if row.get("budget_exhausted")
                    else "physical_rejection"
                    if row["physical"] is False
                    else "see_decision",
                    initial_archive=math.fsum(p["chi2_initial"] for p in s["points"]) / len(s["points"]),
                    status="error" if row.get("error") else "accepted" if row["accepted"] else "baseline",
                    reason=row.get("error") or row["reason"],
                    omp=row.get("omp", s["omp"]),
                    groups=row["groups"],
                    start_parameters=row.get("start_parameters"),
                    attempt_parameters=row.get("parameters"),
                    outcome_parameters=outcome,
                )
                runs.append(info)
                for i, p in enumerate(s["points"]):

                    def at(key):
                        return row[key][i] if row[key] is not None else None

                    y = at("final")
                    points.append(
                        base
                        | dict(
                            mode=mode,
                            point_id=p["point_id"],
                            angle_deg=p["angle_deg"],
                            unit=s["unit"],
                            value=p["value"],
                            sigma=p["sigma"],
                            reported_sigma=p["reported_sigma"],
                            before=at("start"),
                            after=y,
                            chi2_start=((at("start") - p["value"]) / p["sigma"]) ** 2
                            if at("start") is not None
                            else None,
                            chi2=((y - p["value"]) / p["sigma"]) ** 2 if y is not None else None,
                            historical_chi2=p["chi2_final"],
                        )
                    )
                if scenario == manifest["scenarios"][0] and s == manifest["series"][0]:
                    for flag in ["reverse", "cold"]:
                        repeat = json.loads((results / (flag + "-" + suffix)).read_text(encoding="utf8"))
                        repeats.append(
                            base
                            | dict(
                                mode=mode,
                                run=flag,
                                main=row["quality"],
                                repeat=repeat["quality"],
                                stable=repeat["quality"] is not None
                                and row["quality"] is not None
                                and abs(row["quality"] - repeat["quality"]) <= tol(row["quality"])
                                and row["accepted"] == repeat["accepted"],
                                launches=repeat["launches"],
                                seconds=repeat["seconds"],
                            )
                        )
            a, b = values["nrv_ai"], values["smart"]
            valid = (
                a["quality"] is not None
                and b["quality"] is not None
                and not a.get("error")
                and not b.get("error")
            )
            cost_delta = b["first"] - a["first"] if b["first"] and a["first"] else None
            if a["first"] and not b["first"]:
                cost_delta = None  # Если порог не достигнут, интерполировать переход нельзя
            pairs.append(
                base
                | dict(
                    current=a["quality"],
                    smart=b["quality"],
                    standard=values["standard"]["quality"],
                    delta=b["quality"] - a["quality"] if valid else None,
                    tolerance=tol(a["quality"]) if valid else None,
                    physical=bool(
                        valid and b["output_errors"] == [] and (not b["accepted"] or b["physical"] is True)
                    ),
                    current_first=a["first"],
                    smart_first=b["first"],
                    cost_delta=cost_delta,
                    target_lost=bool(a["first"] and not b["first"]),
                    same_start=bool(a["start"] and a["start"] == b["start"]),
                )
            )
        primary = [p for p in pairs if p["scenario"] == scenario and p["split"] == "test"]
        gates[scenario] = assess(primary, rules)
        for source in sorted({s["sigma_source"] for s in manifest["series"]}):
            subset = [
                p
                for p in pairs
                if p["scenario"] == scenario and p["sigma_source"] == source and p["delta"] is not None
            ]
            for mode in MODES:
                group = [
                    r
                    for r in runs
                    if r["scenario"] == scenario and r["sigma_source"] == source and r["mode"] == mode
                ]
                deltas = [p["delta"] for p in subset]
                costs = [r["first"] for r in group if r["first"] is not None]
                stats.append(
                    dict(
                        scenario=scenario,
                        sigma=source,
                        mode=mode,
                        n=len(group),
                        accepted_fraction=sum(r["accepted"] for r in group) / len(group),
                        returns=sum(r["status"] == "baseline" for r in group),
                        errors=sum(r["status"] == "error" for r in group),
                        target_fraction=len(costs) / len(group) if mode != "standard" else None,
                        median_cost_on_success=statistics.median(costs) if costs else None,
                        median_delta=statistics.median(deltas) if deltas and mode == "smart" else None,
                        worst_delta=max(deltas) if deltas and mode == "smart" else None,
                    )
                )
    for name, rows in [
        ("runs", runs),
        ("points", points),
        ("checkpoints", checkpoints),
        ("paired", pairs),
        ("summary", stats),
        ("repeat", repeats),
    ]:
        table(out, name, rows)
    for reaction in sorted({s["reaction"] for s in manifest["series"]}):
        rows = []
        index = {(r["scenario"], r["id"], r["mode"]): r for r in runs if r["reaction"] == reaction}
        for p in points:
            key = p["scenario"], p["id"], p["mode"]
            if key not in index:
                continue
            r = index[key]
            parameters = r["outcome_parameters"] or {}
            rows.append(
                p
                | {
                    k: r[k]
                    for k in (
                        "kernel",
                        "accepted",
                        "status",
                        "chi2_N",
                        "initial",
                        "calls",
                        "historical",
                        "omp",
                    )
                }
                | {k: parameters.get(k) for k in manifest["series"][0]["start"]}
            )
        table(out, reaction.replace(" + ", "_"), rows)
    write(out / "verdict.json", gates)
    return gates
