import logging
from hashlib import sha256
from math import isfinite
import re
from urllib.parse import urlsplit


VERSION = 1
MAX_RECORDS = 2400
STATES = frozenset(
    {
        "selected",
        "available",
        "excluded",
        "failed",
        "not_verified",
        "insufficient_evidence",
        "limited",
        "rejected",
    }
)


def fields(source, keys):
    return {key: source[key] for key in keys if source.get(key) is not None}


def compact(value, depth=0):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value if isfinite(value) else None
    if isinstance(value, str):
        return " ".join(value.split())[:180]
    if depth < 4 and isinstance(value, dict):
        return {key: compact(item, depth + 1) for key, item in list(value.items())[:32]}
    if depth < 4 and isinstance(value, (list, tuple)):
        return [compact(item, depth + 1) for item in value[:32]]
    return None


def event(stage, ref, state, reason, *, discriminator="", **details):
    assert state in STATES
    stable = sha256(f"{stage}:{ref}:{reason}:{discriminator}".encode()).hexdigest()[:20]
    return {
        "version": VERSION,
        "id": f"{stage}-{stable}",
        "stage": stage,
        "ref": ref,
        "state": state,
        "reason": reason,
        **compact(details),
    }


def dataset_event(dataset, energy, state, reason, **details):
    meta = dataset.get("metadata") or {}
    source = fields(
        dataset,
        (
            "id",
            "source_id",
            "source",
            "projectile",
            "target",
            "reaction_type",
            "energy_mev",
            "energy_frame",
            "observable",
            "y_unit",
            "angle_frame",
            "value_frame",
        ),
    )
    source.update(fields(meta, ("reaction",)))
    link = dataset.get("source_url")
    if isinstance(link, str):
        try:
            parsed = urlsplit(link)
            if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username:
                source["source_url"] = (
                    link
                    if parsed.hostname in {"www-nds.iaea.org", "nds.iaea.org", "www.nndc.bnl.gov"}
                    else (parsed._replace(query="", fragment="").geturl())
                )
        except ValueError:
            logging.getLogger(__name__).debug("Очистка ссылки", exc_info=True)
    key = source.get("source_id") or source.get("id")
    return event(
        "experiment",
        f"{energy:g}:{source.get('source')}:{key}:{source.get('energy_mev')}",
        state,
        reason,
        dataset=source,
        **details,
    )


def unit(parameter):
    if parameter.endswith(("r0", "_a")) or parameter == "a":
        return "fm"
    if parameter.endswith(("v0", "w0")):
        return "MeV"
    return ""


def code(value):
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,80}", value)
        else "detail_unavailable"
    )


def _record_omp(output, row, trial):
    from app.services.omp_screening import SCOPE_FIELDS

    decision = output.get("physical_omp_decision") or {}
    alternate = next(
        (
            item
            for item in decision.get("alternatives", [])
            if item.get("candidate_id") == row.get("candidate_id")
        ),
        {},
    )
    applicability = trial.get("applicability") or {}
    comparison = alternate.get("comparison") or {}
    reason = (
        (trial.get("failure_code") or "solver_failed")
        if trial.get("error")
        else code(decision.get("reason"))
        if row["recommended"]
        else "baseline_not_verified"
        if alternate.get("usable") is False
        else "scope_tie_break"
        if comparison.get("classification") in {"close", "limited_close"}
        and decision.get("reason") == "scope_and_record_order"
        else "lower_baseline_rank"
        if alternate and decision.get("reason") == "best_baseline_score"
        else "researcher_choice"
        if alternate and decision.get("reason") == "researcher_choice"
        else "detail_unavailable"
    )
    parameters = trial.get("parameters") or {}
    from app.services.hub_plans import _POTENTIAL_FIELDS

    return event(
        "omp",
        row["id"],
        "failed" if trial.get("error") else "selected" if row["recommended"] else "available",
        reason,
        name=row.get("name"),
        source=row.get("source"),
        energy_mev=row.get("energy"),
        frame=row.get("frame"),
        scope=fields(applicability, SCOPE_FIELDS),
        reused_calculation_from=row.get("reused_calculation_from"),
        reference=(trial.get("omp_selection") or {}).get("reference"),
        profile=decision.get("profile"),
        parameters=fields(parameters, sorted(_POTENTIAL_FIELDS)),
        chi2_per_point=row.get("chi2"),
        comparison=comparison.get("classification"),
        curve=(row.get("curve_id") or row["id"]) if row["has_curve"] else None,
    )


def _record_fit(output, row, trial, number):
    decision = output.get("physical_fit_decision") or {}
    assessment = trial.get("physical_assessment") or {}
    policy = trial.get("physical_policy") or assessment.get("policy") or {}
    attempt = row.get("attempt_id") or number
    final = next((item for item in decision.get("finalists", []) if item.get("attempt_id") == attempt), {})
    local = trial.get("comparison") or {}
    final_comparison = final.get("comparison") or {}
    status = row.get("status")
    quality_rules = final_comparison.get("failed_rules") or local.get("failed_rules") or []
    statistical = trial.get("statistical_diagnostics") or {}
    drift = trial.get("parameter_drift_assessment") or {}
    reason = (
        "solver_failed"
        if trial.get("error")
        else code(decision.get("reason"))
        if row["recommended"]
        else "physical_bounds"
        if assessment.get("ok") is False
        else "verification_budget"
        if decision.get("budget_exhausted") and (not final or final.get("error")) and local.get("accepted")
        else "common_grid_unstable"
        if final.get("grid_stable") is False
        else "dominant_fallback_points"
        if final.get("dominant_fallback_angles")
        else "verification_failed"
        if final.get("error")
        else "lower_final_rank"
        if final.get("status") == "accepted"
        else "not_finalized"
        if status == "not_verified"
        else "parameter_drift"
        if drift.get("limit_exceeded")
        else "rank_deficient"
        if statistical.get("rank_deficient")
        else "ill_conditioned"
        if statistical.get("ill_conditioned")
        else "validation_failed"
        if (trial.get("validation_after") or {}).get("ok") is False
        else "quality_rejected"
        if quality_rules
        else code(final_comparison.get("reason_code") or local.get("reason_code"))
    )
    state = (
        "selected"
        if row["recommended"]
        else "failed"
        if trial.get("error")
        else "available"
        if final.get("status") == "accepted"
        else "rejected"
        if assessment.get("ok") is False or status in {"rejected", "baseline_retained"}
        else "not_verified"
    )
    params = trial.get("free_parameters") or trial.get("selected_parameters") or []
    initial = trial.get("candidate_starting_parameters") or trial.get("starting_parameters") or {}
    fitted = trial.get("fitted_parameters") or {}
    from app.services.hub_plans import _POTENTIAL_FIELDS

    before = fields(initial, sorted(_POTENTIAL_FIELDS))
    after = fields(fitted, sorted(_POTENTIAL_FIELDS))
    result = [
        event(
            "fit",
            row["id"],
            state,
            reason,
            attempt=attempt,
            name=row.get("name"),
            energy_mev=row.get("energy"),
            frame=row.get("frame"),
            profile=policy.get("id"),
            chi2_before=(trial.get("before_quality") or {}).get("chi2_per_point"),
            chi2_after=(trial.get("after_quality") or {}).get("chi2_per_point"),
            chi2_final=row.get("chi2") if final else None,
            local_reason=code(local.get("reason")),
            final_reason=code(final_comparison.get("reason")),
            varied=params,
            before=before,
            after=after,
            inherited=[key for key, value in before.items() if key not in params and after.get(key) == value],
            curve=row["id"] if row["has_curve"] else None,
        )
    ]
    for check in assessment.get("checks") or assessment.get("errors") or []:
        if check.get("ok") is not False and check.get("severity") != "not_evaluated":
            continue
        rule = check.get("id", "")
        parameter = rule.removeprefix("bound:") if rule.startswith("bound:") else None
        result.append(
            event(
                "fit_check",
                row["id"],
                "rejected" if check.get("severity") == "error" else "not_verified",
                rule or "detail_unavailable",
                attempt=attempt,
                parameter=parameter,
                profile=policy.get("id"),
                actual=check.get("value"),
                expected=check.get("expected"),
                unit=unit(parameter or ""),
                severity=check.get("severity"),
            )
        )
    for phase, comparison in (("local", local), ("final", final_comparison)):
        for check in comparison.get("failed_rules") or ():
            result.append(
                event(
                    "fit_check",
                    row["id"],
                    "rejected",
                    check["rule"],
                    discriminator=phase,
                    phase=phase,
                    attempt=attempt,
                    severity="error",
                    profile=(decision.get("profile") or {}).get("version"),
                    **fields(check, ("actual", "expected", "unit")),
                )
            )
    if not row["recommended"]:
        return result + [event("physical", row["id"], "not_verified", "no_saved_probe", attempt=attempt)]
    explanation = decision.get("explanation") or {}
    result.append(
        event(
            "physical",
            row["id"],
            "available" if explanation.get("probes") else "insufficient_evidence",
            code(explanation.get("status") or "no_saved_probe"),
            attempt=attempt,
            features=explanation.get("features"),
            confirmed=explanation.get("confirmed"),
            correlated_groups=explanation.get("correlated_groups"),
        )
    )
    for index, probe in enumerate(explanation.get("probes") or []):
        calculated = probe.get("status") == "calculated"
        result.append(
            event(
                "physical_probe",
                row["id"],
                "available" if calculated else "not_verified",
                "probe_calculated" if calculated else "probe_unavailable",
                discriminator=index,
                attempt=attempt,
                change=fields(
                    probe,
                    ("parameter", "kind", "start", "fitted", "requested", "effective", "unit", "metrics"),
                ),
                feature_ref=row["id"],
                saved_probe={"variant": row["id"], "index": index},
                held_fixed=[key for key in after if key != probe.get("parameter")],
            )
        )
    return result


def completed(payload, steps, variants, job_id):
    planned = payload.get("research_log") or {}
    events = list(planned.get("records") or [])
    for index, step in enumerate(steps):
        output = step.get("result") or {}
        for item in output.get("omp_exclusions") or []:
            events.append(
                event(
                    "omp",
                    f"{index}:catalog:{item['candidate_id']}",
                    "excluded",
                    item["reason"],
                    **fields(item, ("name", "source", "scope", "reference")),
                )
            )
        if step.get("status") == "failed":
            events.append(
                event(
                    "fit" if step.get("action") == "fit" else "omp",
                    f"step:{index}",
                    "failed",
                    "solver_failed",
                )
            )
        for row in variants:
            if row["step"] != index:
                continue
            number = int(row["id"].rsplit(":", 1)[1])
            if row["kind"] == "omp":
                events.append(_record_omp(output, row, output["omp_trials"][number]))
            else:
                events.extend(_record_fit(output, row, output["adaptive_fit_trials"][number], number + 1))
    unique = {item["id"]: item for item in events}
    if len(unique) > MAX_RECORDS:
        ordered = sorted(unique.values(), key=lambda row: row["reason"] == "reaction_mismatch")
    else:
        ordered = list(unique.values())
    return {
        "version": VERSION,
        "owner": payload["owner"],
        "plan_id": payload["plan_id"],
        "revision": payload["revision"],
        "job_id": job_id,
        "records": ordered[:MAX_RECORDS],
        "total": len(unique),
        "truncated": len(unique) > MAX_RECORDS,
    }
