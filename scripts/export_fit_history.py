"""Выгрузка примеров для обучения из сохранённых расчётов без перезаписи исходных данных"""

import json
from app.services.workflow_store import WORKFLOW_ROOT


def history(state):
    if state.get("status") != "completed":
        return
    inputs = state["inputs"]
    artifacts = state.get("artifacts", {})
    data = state.get("dataset") or artifacts.get("experiment", {}).get("dataset") or {}
    points = data.get("points", [])
    target = data.get("target") or {}
    target = target.get("normalized") if isinstance(target, dict) else target
    external = inputs.get("external_calculator") or {}
    for i, t in enumerate(state.get("fit_trials") or [], 1):
        before, after = t.get("before_quality") or {}, t.get("after_quality") or {}
        comparison = t.get("comparison") or {}
        fit = (t.get("calculation") or {}).get("fit") or {}
        yield dict(
            workflow=state["workflow_id"],
            attempt=i,
            projectile=inputs.get("projectile"),
            target=target or inputs["target"],
            energy=data.get("energy_mev") or inputs["energy_mev"],
            frame=data.get("energy_frame") or inputs.get("energy_frame"),
            dataset=data.get("id"),
            source=data.get("source"),
            source_id=data.get("source_id"),
            n=len(points),
            errors_known=bool(points) and all((p.get("uncertainty") or 0) > 0 for p in points),
            engine=inputs.get("fit_engine") or "nrv_ai",
            solver=external.get("calculator_id") or inputs.get("solver_mode"),
            revision=external.get("profile_revision") or inputs.get("native_binary_sha256"),
            candidate=t.get("candidate_id"),
            stage=(t.get("stage") or {}).get("id"),
            action=t.get("selected_parameters") or t.get("free_parameters") or [],
            start=t.get("stage_input_parameters") or t.get("starting_parameters"),
            end=t.get("stage_fitted_parameters") or t.get("fitted_options"),
            before=before.get("chi2_per_point"),
            after=after.get("chi2_per_point"),
            evaluations=t.get("residual_evaluations") or fit.get("total_evaluations") or fit.get("nfev"),
            accepted=comparison.get("accepted"),
            reason=t.get("error") or comparison.get("reason"),
            physical_ok=(t.get("physical_assessment") or {}).get("ok"),
            advanced=t.get("hierarchy_update_accepted"),
        )


if __name__ == "__main__":
    output = WORKFLOW_ROOT.parent / "fit_history.jsonl"
    temp = output.with_suffix(".jsonl.tmp")
    with temp.open("w", encoding="utf8") as file:
        for path in sorted(WORKFLOW_ROOT.glob("WF-*.json")):
            with path.open(encoding="utf8") as fp:
                for row in history(json.load(fp)):
                    print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=file)
    temp.replace(output)
    print(output)
