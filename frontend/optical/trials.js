import { state } from "../core/state.js";
import { $, esc, localizedText, setExactField, setOpticalField, toast } from "../core/controls.js";
import { closeModal, showPage } from "../core/navigation.js";
import { tr } from "../core/language.js";
import { fmt, opticalNumber } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import { drawPotential } from "../charts/potential.js";
import { scheduleScientificRefresh } from "../charts/interaction.js";
import { calculatorProfiles, manualSolverMode, renderCalculatorFields } from "./calculators.js";
import {
  clearInitialPotential,
  schedulePotentialPreview,
  updateComponentStates,
  updateGeometryReadout,
} from "./parameters.js";
import { opticalSeriesForDisplay } from "./request.js";
import { opticalObservableLabel } from "./decision.js";
import {
  agentActionsHtml,
  driftNoticeHtml,
  fitNormalizationEnabled,
  normalizationNoticeHtml,
  opticalParameterMatrixHtml,
  physicalNoticeHtml,
  qualityMetrics,
  resolvedDriftAssessment,
  summaryTableHtml,
} from "./summary.js";

function autofitQualityValue(trial) {
  const q = trial.after_quality || trial.quality || trial.before_quality || {};
  for (const key of ["chi2_per_point", "chi2", "weighted_rmse", "rmse", "robust_score"]) {
    const value = Number(q[key]);
    if (Number.isFinite(value)) return value;
  }
  return Number.POSITIVE_INFINITY;
}

function setAutofitSort(value) {
  state.autofitSort = value || "chi2_asc";
  renderAutofitTrialList();
}

function orderedAutofitIndices() {
  const indices = state.autofitTrials.map((_, index) => index);
  if (state.autofitSort === "chi2_asc")
    indices.sort(
      (a, b) =>
        autofitQualityValue(state.autofitTrials[a]) - autofitQualityValue(state.autofitTrials[b]) || a - b,
    );
  return indices;
}

function renderAutofitTrialList() {
  const ordered = orderedAutofitIndices();
  $("autofitTrialList").innerHTML =
    ordered
      .map((index, rank) => {
        const trial = state.autofitTrials[index],
          q = trial.after_quality || trial.quality || trial.before_quality || {},
          stage = trial.stage?.name || trial.stage?.id || trial.trial_kind,
          accepted = trial.comparison?.accepted,
          drift = resolvedDriftAssessment(trial);
        return (
          `<button class="selection-item ${state.selectedAutofitTrial === index ? "active" : ""}"` +
          ` data-click="selectAutofitTrial" data-arg="${index}">` +
          `<span class="trial-rank">${rank + 1}</span><b>${esc(trial.omp_selection?.name || trial.candidate?.name || trial.candidate_id || "OMP")}</b>` +
          `<small>${esc(stage || "")} · χ²/N ${fmt(q.chi2_per_point ?? q.chi2 ?? q.rmse)}${
            accepted === undefined ? "" : ` · ${accepted ? esc(tr("accepted")) : esc(tr("rejected"))}`
          }${drift.severity ? ` · ${esc(tr(`drift_${drift.severity}`))}` : ""}</small></button>`
        );
      })
      .join("") ||
    `<div class="empty">${esc(state.activeOpticalJob ? tr("workflow_running") : tr("no_trials"))}</div>`;
}

function gridCheckHtml(protocol, stage, name = "", outcome = "") {
  const change = protocol?.maximum_relative_curve_change,
    threshold = protocol?.threshold;
  if (
    !protocol?.convergence_checked ||
    protocol.convergence_error ||
    !Number.isFinite(change) ||
    !Number.isFinite(threshold)
  )
    return "";
  const warning = change > threshold;
  const description = tr("grid_curve_change")
    .replace("{change}", opticalNumber(change * 100))
    .replace("{threshold}", opticalNumber(threshold * 100));
  const ending = outcome && (warning || outcome !== "grid_fit_continued") ? ` ${tr(outcome)}` : "";
  const heading = [tr(stage), name].filter(Boolean).join(" · ");
  return `<p class="${warning ? "notice optical-grid-check optical-grid-warning" : "optical-grid-check"}"><b>${esc(heading)}.</b> ${esc(description + ending)}</p>`;
}

function selectedGridJournalHtml(workflow) {
  const selected = workflow?.selected || workflow?.artifacts?.baseline?.selected;
  if (selected?.calculation?.input?.solver_mode !== "nrv_original") return "";
  const name = selected.omp_selection?.name || selected.candidate?.name || selected.candidate_id;
  const fit = workflow.accepted_fit || workflow.artifacts?.fit?.accepted;
  const decision = workflow.artifacts?.fit?.physical_decision;
  const fittedName = fit?.omp_selection?.name || fit?.candidate_id || name;
  const fitted =
    fit?.numerical_protocol?.fitted_solution_convergence ||
    decision?.finalists?.find((row) => row.candidate_id === selected.candidate_id && row.numerical_protocol)
      ?.numerical_protocol.fitted_solution_convergence;
  const stage = workflow.inputs?.auto_fit === false ? "progress_baseline" : "grid_before_fit";
  return (
    gridCheckHtml(selected.calculation.numerical_protocol, stage, name, fit ? "grid_fit_continued" : "") +
    gridCheckHtml(
      fitted,
      "grid_after_fit",
      fittedName,
      fit
        ? "grid_fit_accepted"
        : decision?.status === "review"
          ? "grid_fit_review"
          : "grid_baseline_retained",
    )
  );
}

function calculationJournalHtml(title, contents, open) {
  return `<details class="es-result-diagnostics"${open ? " open" : ""}><summary>${esc(title)}</summary>${contents}</details>`;
}

function numericalProtocolHtml(trial) {
  const protocol =
    trial.numerical_protocol ||
    trial.calculation?.numerical_protocol ||
    trial.calculation?.fit?.numerical_protocol;
  if (!protocol) return "";
  const attempts = protocol.attempts || protocol.fit_attempt?.attempts || [];
  const convergence = protocol.baseline_convergence || protocol;
  const rows = attempts
    .map(
      (item) =>
        `<tr><td>${esc(item.attempt)}</td><td>${esc(item.action || "-")}</td>` +
        `<td>${fmt(item.radial_step_fm)}</td><td>${fmt(item.rmax_fm)}</td>` +
        `<td>${esc(item.status || "-")}</td></tr>`,
    )
    .join("");
  const fitted = protocol.fitted_solution_convergence || {};
  const native = trial.calculation?.input?.solver_mode === "nrv_original";
  const baselineGrid = native && gridCheckHtml(convergence, "grid_before_fit");
  const fittedLine = Object.keys(fitted).length
    ? (native && gridCheckHtml(fitted, "grid_after_fit")) ||
      `<div class="notice"><b>Fitted solution h/2:</b> ${
        fitted.convergence_checked ? (fitted.converged ? "converged" : "not converged") : "not checked"
      } · max Δ=${fmt(fitted.maximum_relative_curve_change)} · ${esc(fitted.decision || fitted.convergence_error || "")}</div>`
    : "";
  return (
    `<details class="numerical-protocol"><summary>${esc(tr("numerical_protocol"))}</summary>${
      rows
        ? `<table><thead><tr><th>#</th><th>Action</th><th>h, fm</th><th>Rmax, fm</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table>`
        : ""
    }` +
    (baselineGrid ||
      `<div class="notice"><b>Starting OMP h/2:</b> ${
        convergence.convergence_checked
          ? convergence.converged
            ? "converged"
            : "not converged"
          : "not checked"
      } · max Δ=${fmt(convergence.maximum_relative_curve_change)} · ${esc(convergence.decision || "")}</div>`) +
    `${fittedLine}</details>`
  );
}

function opticalInputMap() {
  return {
    real_form: "realForm",
    imaginary_form: "imagForm",
    solver_mode: "solverMode",
    v0: "v0",
    r0: "r0",
    a: "a0",
    surface_v0: "surfaceV0",
    surface_w0: "surfaceW0",
    surface_real_r0: "surfaceRealR0",
    surface_real_a: "surfaceRealA",
    surface_imag_r0: "surfaceImagR0",
    surface_imag_a: "surfaceImagA",
    w0: "w0",
    imag_r0: "imagR0",
    imag_a: "imagA",
    projectile_radius_r0: "projectileRadiusR0",
    target_radius_r0: "targetRadiusR0",
    coulomb_r0: "coulombR0",
    projectile_spin: "projectileSpin",
    spin_orbit_v0: "soV0",
    spin_orbit_w0: "soW0",
    spin_orbit_real_r0: "soR0",
    spin_orbit_real_a: "soA",
    rmax: "rmax",
    radial_step: "radialStep",
    lcut: "lcut",
    lmax: "lmax",
    output_angle_min_deg: "angleMin",
    output_angle_max_deg: "angleMax",
    output_angle_step_deg: "angleStep",
  };
}

function applyOpticalPayloadToCalculator(payload, { preview = true, initial = false, exact = false } = {}) {
  if (!initial) clearInitialPotential();
  if (payload?.external_calculator) {
    const solver = "external:" + payload.external_calculator.calculator_id;
    if (calculatorProfiles.has(solver)) {
      $("solverMode").value = solver;
      renderCalculatorFields(payload.external_calculator);
    }
    return;
  }
  // При пустом поле радиус и диффузность должны совпасть с теми, что возьмёт решатель
  const fallback = {
    imag_r0: "r0",
    imag_a: "a",
    surface_real_r0: "surface_r0",
    surface_real_a: "surface_a",
    surface_imag_r0: "surface_r0",
    surface_imag_a: "surface_a",
    spin_orbit_real_r0: "spin_orbit_r0",
    spin_orbit_real_a: "spin_orbit_a",
  };
  Object.entries(opticalInputMap()).forEach(([key, id]) => {
    const value = payload?.[key] ?? (fallback[key] ? payload?.[fallback[key]] : payload?.[key]);
    if (exact && $(id)?.type === "number" && value != null) setExactField(id, value);
    else if (value !== undefined && $(id))
      setOpticalField(id, id === "solverMode" ? manualSolverMode(value) : value);
  });
  if (initial && payload.projectile_spin == null) setOpticalField("projectileSpin", "");
  updateComponentStates();
  updateGeometryReadout();
  if (preview) {
    state.potentialChartMode = "preview";
    schedulePotentialPreview(0);
  }
}

function applyAutofitStartingParameters(index) {
  const trial = state.autofitTrials[index] || {},
    starting =
      trial.starting_parameters ||
      trial.stage_input_parameters ||
      trial.parameters ||
      trial.calculation?.requested_input ||
      trial.calculation?.input;
  if (!starting) return toast(tr("no_data"));
  applyOpticalPayloadToCalculator(starting, { exact: Boolean(trial.calculation?.smart_fit) });
  if (trial.calculation?.smart_fit) $("realForm").dispatchEvent(new Event("input", { bubbles: true }));
  closeModal("autofitModal");
  showPage("optical");
  toast(tr("starting_parameters_loaded"));
}

function openAutofitDetails() {
  if (!state.autofitTrials.length && !state.activeOpticalJob) return toast(tr("no_trials"));
  $("autofitModalTitle").textContent = tr("autofit_intermediate");
  $("autofitSort").value = state.autofitSort || "chi2_asc";
  $("autofitModal").classList.remove("hidden");
  renderAutofitTrialList();
  if (state.autofitTrials.length) selectAutofitTrial(orderedAutofitIndices()[0]);
  else {
    $("autofitTrialDetail").innerHTML = `<div class="notice">${esc(tr("workflow_running"))}</div>`;
    $("autofitCrossChart").innerHTML = "";
    $("autofitPotentialChart").innerHTML = "";
  }
}

function applyTrialSelection(index) {
  state.selectedAutofitTrial = index;
  renderAutofitTrialList();
  const trial = state.autofitTrials[index] || {},
    calc = trial.calculation || {},
    q = trial.after_quality || trial.quality || trial.before_quality || {},
    params = trial.selected_parameters || trial.stage?.parameters || [],
    reason = trial.comparison?.reason || trial.error || "",
    selection = trial.omp_selection || calc.omp_selection || {},
    norm = calc.fit?.normalization_diagnostics || {};
  const rows = [
    [tr("global_omp"), selection.name || trial.candidate?.name || trial.candidate_id || "OMP"],
    [tr("source"), selection.source || trial.candidate?.source || "-"],
    [tr("real_form"), selection.real_form || calc.input?.real_form || "-"],
    [tr("imag_form"), selection.imaginary_form || calc.input?.imaginary_form || "-"],
    [tr("reference"), selection.reference || trial.candidate?.reference || "-"],
    [tr("agent_variant"), trial.agent_variant || "-"],
  ];
  if (fitNormalizationEnabled(calc.fit || {}))
    rows.push([tr("normalization"), norm.fitted_scale ?? calc.metrics?.normalization_after]);
  const fixed = trial.parameters_fixed_at_bounds || [],
    starting =
      trial.starting_parameters || trial.stage_input_parameters || trial.parameters || calc.input || {};
  const applicability = trial.applicability || trial.candidate?.applicability || {};
  const applicabilityNotice = applicability.hard_incompatible
    ? `<div class="notice">This OMP is incompatible with the selected projectile and was not calculated.</div>`
    : "";
  $("autofitTrialDetail").innerHTML =
    `<div class="autofit-detail-actions"><button class="accent" ${Object.keys(starting).length ? "" : "disabled"} data-click="applyAutofitStartingParameters"` +
    ` data-arg="${index}">${esc(tr("load_starting_parameters"))}</button>` +
    `<span class="pill">χ²/N ${fmt(q.chi2_per_point ?? q.chi2 ?? q.rmse)}</span></div>` +
    `<h3>${esc(selection.name || trial.candidate_id || "OMP")}</h3>${summaryTableHtml(rows)}` +
    `<p><b>${esc(tr("parameters_used"))}:</b> ${esc(params.join(", ") || "-")}</p>${
      fixed.length ? `<p><b>${esc(tr("bound_parameters"))}:</b> ${esc(fixed.join(", "))}</p>` : ""
    }${applicabilityNotice}${
      trial.agent_variant_reason
        ? `<div class="notice">${esc(localizedText(trial.agent_variant_reason))}</div>`
        : ""
    }${agentActionsHtml(trial.agent_actions || [])}${
      reason ? `<div class="notice">${esc(localizedText(reason))}</div>` : ""
    }${numericalProtocolHtml(trial)}${driftNoticeHtml(trial)}${physicalNoticeHtml(trial)}${normalizationNoticeHtml(calc)}${
      Object.keys(starting).length
        ? opticalParameterMatrixHtml(starting, calc.fit?.parameters || {})
        : `<div class="notice">No parameter table is available because this candidate was not evaluated.</div>`
    }${qualityMetrics(q)}`;
  const series = opticalSeriesForDisplay(calc);
  drawCrossSection(
    "autofitCrossChart",
    series.angles_deg || [],
    series.experimental || [],
    series.experimental_uncertainty || [],
    series.calculated_before || [],
    series.calculated_after || [],
    {
      yLabel: opticalObservableLabel(series.observable),
      experimentalAngles: series.experimental_angles_deg || series.angles_deg,
    },
  );
  drawPotential("autofitPotentialChart", calc.potential, calc.potential_after);
}

function selectAutofitTrial(index) {
  applyTrialSelection(index);
  const fit = state.autofitTrials[index]?.calculation?.fit;
  if (fit) {
    const details = document.createElement("details");
    details.innerHTML = `<summary>Fit status / solver metadata</summary><pre>${esc(JSON.stringify(fit, null, 2))}</pre>`;
    $("autofitTrialDetail")?.append(details);
  }
  scheduleScientificRefresh();
}

export {
  applyAutofitStartingParameters,
  applyOpticalPayloadToCalculator,
  calculationJournalHtml,
  gridCheckHtml,
  openAutofitDetails,
  opticalInputMap,
  renderAutofitTrialList,
  selectedGridJournalHtml,
  selectAutofitTrial,
  setAutofitSort,
};
