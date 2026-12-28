import { state } from "../core/state.js";
import { $, esc, localizedText, setOpticalField, val } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { fitModes } from "../fit-modes.js";
import { fmt } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import {
  applyWorkspace,
  renderCurrentDatasetState,
  setCurrentDatasetLocal,
} from "../experiments/workspace.js";
import { datasetSourceUrl } from "../experiments/search.js";
import { datasetById } from "../experiments/datasets.js";
import { additionalSeriesIds, renderSeriesPicker } from "../experiments/series.js";
import { renderCalculatorFields, selectedCalculator } from "./calculators.js";
import { opticalSeriesForDisplay } from "./request.js";
import { renderExternalTrials, renderOpticalResult } from "./results.js";
import { summaryTableHtml } from "./summary.js";
import { applyOpticalPayloadToCalculator } from "./trials.js";
import { renderTrace } from "../history/workflows.js";

function updateWorkflowStatus(workflow) {
  state.workflow = workflow || state.workflow;
  state.workflowId = workflow?.workflow_id || state.workflowId || null;
  if ($("workflowId"))
    $("workflowId").textContent = state.workflowId ? `workflow ${state.workflowId}` : "workflow -";
  const status = workflow?.status || "";
  const current = workflow?.current_stage || workflow?.paused_after || "";
  if ($("workflowState")) $("workflowState").textContent = [status, current].filter(Boolean).join(" · ");
  if ($("resumeWorkflowBtn"))
    $("resumeWorkflowBtn").disabled =
      !state.workflowId || status === "complete" || status === "completed" || status === "failed";
  updateAgentProgress(workflow);
}

function updateElasticContext() {
  const projectile = val("wsProjectile") || "-",
    target = val("wsTarget") || "-",
    energy = val("wsEnergy"),
    frame = val("wsEnergyFrame") || "lab";
  if ($("elasticReactionLabel")) $("elasticReactionLabel").textContent = `${projectile} + ${target}`;
  if ($("elasticEnergyLabel"))
    $("elasticEnergyLabel").textContent = `${Number.isFinite(Number(energy)) ? energy : "-"} MeV · ${frame}`;
}

function updateAgentProgress(workflow) {
  const order = ["experiment", "global_omp", "baseline", "fit", "complete"],
    trace = Array.isArray(workflow?.execution_trace) ? workflow.execution_trace : state.trace || [];
  const status = String(workflow?.status || "").toLowerCase(),
    current = String(workflow?.current_stage || workflow?.paused_after || "").toLowerCase();
  const canonical = (s) => {
    const x = String(s || "").toLowerCase();
    if (x.includes("experiment") || x.includes("dataset")) return "experiment";
    if (x.includes("omp") || x.includes("global")) return "global_omp";
    if (x.includes("baseline") || x.includes("no_fit") || x.includes("no-fit")) return "baseline";
    if (x.includes("fit")) return "fit";
    if (x.includes("complete") || x.includes("final")) return "complete";
    return "";
  };
  const completed = new Set(
    trace
      .filter((t) =>
        ["done", "completed", "complete", "success"].includes(String(t.status || "").toLowerCase()),
      )
      .map((t) => canonical(t.id || t.stage || t.title)),
  );
  if (status === "complete" || status === "completed") order.forEach((x) => completed.add(x));
  let active = canonical(current);
  if (!active && status && status !== "idle" && status !== "complete" && status !== "completed")
    active = canonical(
      trace[trace.length - 1]?.id || trace[trace.length - 1]?.stage || trace[trace.length - 1]?.title,
    );
  const activeIndex = Math.max(0, order.indexOf(active));
  const reported =
      workflow?.progress === null || workflow?.progress === undefined ? NaN : Number(workflow.progress),
    percent =
      status === "complete" || status === "completed"
        ? 100
        : Number.isFinite(reported)
          ? Math.round(reported)
          : 0;
  $("agentProgress")?.classList.toggle("indeterminate", status === "running" && !Number.isFinite(reported));
  if ($("agentProgressFill")) $("agentProgressFill").style.width = `${Math.min(100, Math.max(0, percent))}%`;
  if ($("agentProgressPercent"))
    $("agentProgressPercent").textContent =
      status === "running" && !Number.isFinite(reported) ? "…" : `${Math.min(100, Math.max(0, percent))}%`;
  const stageKey = active === "global_omp" ? "progress_omp" : "progress_" + active;
  const stageLabel =
    status === "paused"
      ? tr("workflow_paused")
      : status === "cancelled"
        ? tr("workflow_stopped")
        : status === "failed"
          ? tr("progress_failed")
          : status === "complete" || status === "completed"
            ? tr("progress_complete_state")
            : active
              ? tr("progress_running") + " · " + tr(stageKey)
              : status === "running"
                ? tr("progress_running")
                : tr("progress_idle");
  if ($("agentProgressStage")) $("agentProgressStage").textContent = stageLabel;
}

function workflowCalc(workflow) {
  return (
    workflow?.final_calculation ||
    workflow?.provisional_calculation ||
    workflow?.selected?.calculation ||
    workflow?.selected_baseline?.calculation ||
    workflow?.artifacts?.fit?.final_calculation ||
    workflow?.artifacts?.baseline?.selected?.calculation ||
    null
  );
}

function consumeWorkflow(workflow) {
  if (!workflow) return;
  const journal = $("opticalSummary")?.querySelector(".es-result-diagnostics");
  if (journal && state.workflowId !== workflow.workflow_id && !state.activeOpticalJob) journal.open = false;
  updateWorkflowStatus(workflow);
  state.trace = workflow.execution_trace || [];
  state.selectedTrace = null;
  renderTrace();
  const dataset = workflow.dataset || workflow.artifacts?.experiment?.dataset;
  const calc = workflowCalc(workflow);
  if (calc) {
    const input = calc.input;
    if (calc.external_result && dataset && !input.dataset_frame_id) {
      input.dataset_frame_id = dataset.id;
      if (!calc.series.experimental?.length && !calc.experimental_reference) {
        calc.experimental_reference = dataset;
        calc.experimental_warning = workflow.artifacts?.baseline?.comparison_reason || tr("no_quality");
      }
    }
    $("wsProjectile").value = input.projectile;
    $("wsTarget").value = input.target;
    setOpticalField("wsEnergy", input.energy_mev);
    $("wsEnergyFrame").value = input.energy_frame;
    if (calc.smart_fit) {
      $("solverMode").value = input.solver_mode;
      renderCalculatorFields();
      const ids = input.dataset_series_ids || [];
      additionalSeriesIds.clear();
      for (const id of ids.slice(1)) additionalSeriesIds.add(id);
      state.stitchSeries = Boolean(input.stitch_series);
      setCurrentDatasetLocal(datasetById(ids[0] || input.dataset_frame_id) || dataset, {
        renderCharts: false,
        preview: false,
      });
      renderSeriesPicker();
    } else if (
      !val("wsDataset") &&
      dataset &&
      dataset.source !== "working_series" &&
      !workflow.artifacts?.experiment?.exfor
    ) {
      setCurrentDatasetLocal(dataset, { renderCharts: false, preview: false });
    } else renderCurrentDatasetState();
    if (!calc.external_result || selectedCalculator()?.id !== input.external_calculator?.calculator_id) {
      applyOpticalPayloadToCalculator(
        { ...input, ...workflow.final_parameters },
        { preview: false, exact: Boolean(calc.smart_fit) },
      );
    }
    updateElasticContext();
  } else if (dataset && !workflow.artifacts?.experiment?.exfor)
    setCurrentDatasetLocal(dataset, { syncSystem: true, renderCharts: false });
  const baselineTrials =
    workflow.screening ||
    workflow.result?.intermediate_results?.baseline_trials ||
    workflow.artifacts?.baseline?.screening ||
    [];
  const fitTrials =
    workflow.fit_trials ||
    workflow.result?.intermediate_results?.fit_trials ||
    workflow.artifacts?.fit?.trials ||
    [];
  const trials = [
    ...baselineTrials.map((x) => ({ ...x, trial_kind: "baseline" })),
    ...fitTrials.map((x) => ({ ...x, trial_kind: "fit" })),
  ];
  state.ompComparisonRun = {
    result: calc,
    trials,
    baseline: state.trace.find((node) => node.id === "baseline"),
  };
  if (calc) {
    if (workflow.fit_session_id) {
      calc.fit_session_id = workflow.fit_session_id;
      calc.fit_configuration = workflow.fit_configuration;
      calc.fit_usage = workflow.fit_usage;
      calc.fit_accepted = Boolean(workflow.accepted_fit);
    }
    if (calc.smart_fit) fitModes.restoreProfile(calc.input);
    else if (workflow.inputs?.auto_fit !== false || workflow.inputs?.solver_mode !== "nrv_original")
      fitModes.restore(workflow.inputs);
    state.opticalResult = calc;
    renderOpticalResult(calc);
  } else state.autofitTrials = trials;
  if (calc?.external_analysis) {
    renderExternalTrials(workflow);
    renderCalculatorExperiment(workflow);
  }
}

function renderCalculatorExperiment(workflow) {
  const artifact = workflow.artifacts?.experiment,
    audit = artifact?.exfor;
  if (!audit && !String(artifact?.dataset?.source || "").startsWith("exfor")) return;
  const row = document.createElement("div");
  row.className = "calculator-experiment";
  if (artifact.dataset) {
    const dataset = artifact.dataset;
    const link = document.createElement("a");
    link.href = datasetSourceUrl(dataset) || "https://www-nds.iaea.org/exfor/";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "EXFOR " + (audit?.selected?.subentry || dataset.source_id || "");
    const text = document.createElement("span");
    text.textContent = `${fmt(dataset.energy_mev)} MeV ${dataset.energy_frame?.toUpperCase() || ""}, ${dataset.points.length} ${tr("points")}`;
    row.append(link, text);
    if (val("wsDataset") !== dataset.id && audit) {
      const pin = document.createElement("button");
      pin.type = "button";
      pin.className = "small";
      pin.textContent = tr("workflow_pin_dataset");
      pin.onclick = () => {
        setCurrentDatasetLocal(dataset, { renderCharts: false, preview: false });
        pin.remove();
        link.focus();
        applyWorkspace({ quiet: true });
      };
      row.append(pin);
    }
  } else {
    const label = {
      unavailable: ["EXFOR недоступен", "EXFOR unavailable"],
      partial: ["EXFOR вернул неполные данные", "EXFOR returned partial data"],
      no_match: ["В EXFOR нет подходящей серии", "No compatible EXFOR series"],
    }[audit.status];
    row.textContent = label ? localText(...label) : audit.reason;
  }
  $("opticalSummary").prepend(row);
}

function solverRunCalculation(run) {
  return run?.optical_model || workflowCalc(run?.optical_workflow) || workflowCalc(run);
}

function solverDiagnostic(comparison, mode) {
  return comparison?.decision?.diagnostics?.[mode] || comparison?.diagnostics?.[mode] || {};
}

function solverAuditHtml(comparison, mode) {
  const diag = solverDiagnostic(comparison, mode),
    selected = comparison?.selected_solver === mode;
  if (!diag?.available) return `<div class="notice">${esc(diag?.reason || tr("no_data"))}</div>`;
  const error =
    diag.median_abs_log10_ratio === null ||
    diag.median_abs_log10_ratio === undefined ||
    diag.median_abs_log10_ratio === ""
      ? Number.NaN
      : Number(diag.median_abs_log10_ratio);
  const chi2 =
    diag.chi2_per_point === null || diag.chi2_per_point === undefined || diag.chi2_per_point === ""
      ? Number.NaN
      : Number(diag.chi2_per_point);
  const unit = diag.comparison_unit || comparison?.decision?.comparison_unit || "-";
  const rows = [
    [tr("solver_selected"), selected ? tr("yes") : tr("no")],
    [tr("solver_scale_error"), Number.isFinite(error) ? fmt(error) : "-"],
    [tr("chi2_point"), Number.isFinite(chi2) ? fmt(chi2) : "-"],
    [tr("solver_same_units"), unit],
    [tr("hidden_normalization"), diag.hidden_normalization_used ? tr("yes") : tr("no")],
  ];
  return (
    summaryTableHtml(rows.map(([label, value]) => [label, value, ""])) +
    (diag.scale_mismatch_suspected
      ? `<div class="notice"><b>${esc(state.lang === "ru" ? "Проверить масштаб" : "Check scale")}</b>: ${esc(
          state.lang === "ru" ? "расхождение не менее двух порядков" : "mismatch of at least two decades",
        )}</div>`
      : "")
  );
}

function drawSolverComparisonChart(id, run) {
  const calc = solverRunCalculation(run);
  if (!calc) {
    drawCrossSection(id, [], [], [], [], [], { experimentOnly: true });
    return;
  }
  const series = opticalSeriesForDisplay(calc),
    yLabel = String(series.observable || "").includes("ratio") ? "dσ/dσR" : "dσ/dΩ, mb/sr";
  drawCrossSection(
    id,
    series.angles_deg || [],
    series.experimental || [],
    series.experimental_uncertainty || [],
    series.calculated_before || [],
    series.calculated_after || [],
    { yLabel, experimentalAngles: series.experimental_angles_deg || series.angles_deg },
  );
}

function renderSolverComparison(comparison) {
  const panel = $("solverComparisonPanel");
  if (!comparison?.compared) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");
  drawSolverComparisonChart("solverFastChart", comparison.runs?.fast);
  drawSolverComparisonChart("solverNumerovChart", comparison.runs?.numerov);
  if ($("solverFastAudit")) $("solverFastAudit").innerHTML = solverAuditHtml(comparison, "fast");
  if ($("solverNumerovAudit")) $("solverNumerovAudit").innerHTML = solverAuditHtml(comparison, "numerov");
  const selected =
    comparison.selected_solver === "fast" ? tr("solver_fast_title") : tr("solver_numerov_title");
  if ($("solverSelectedBadge"))
    $("solverSelectedBadge").textContent = `${tr("solver_selected")}: ${selected}`;
  if ($("solverDecisionText"))
    $("solverDecisionText").innerHTML =
      `<b>${esc(selected)}</b><br>${esc(localizedText(comparison.decision?.summary || ""))}`;
}

export {
  consumeWorkflow,
  renderSolverComparison,
  updateAgentProgress,
  updateElasticContext,
  updateWorkflowStatus,
};
