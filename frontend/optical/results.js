import { state } from "../core/state.js";
import { $, esc, localizedText, setOpticalField, setExactField, toast } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { fitModes } from "../fit-modes.js";
import { fmt, opticalNumber } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import { drawPotential } from "../charts/potential.js";
import { scheduleScientificRefresh } from "../charts/interaction.js";
import { datasetById, datasetSystem } from "../experiments/datasets.js";
import { drawExperimentOnly } from "../experiments/workspace.js";
import { renderSolverComparison } from "./workflow.js";
import { opticalSolverLabel } from "./calculators.js";
import {
  potentialPreviewTimer,
  schedulePotentialPreview,
  updateComponentStates,
  updateGeometryReadout,
} from "./parameters.js";
import { opticalSeriesForDisplay, selectedDatasetForCalculation } from "./request.js";
import { opticalObservableLabel, physicalDecisionHtml } from "./decision.js";
import {
  driftNoticeHtml,
  normalizationNoticeHtml,
  physicalNoticeHtml,
  qualityMetrics,
  renderLegacyResultTable,
  renderParameterComparison,
  seriesQualityHtml,
} from "./summary.js";
import { calculationJournalHtml, opticalInputMap, selectedGridJournalHtml } from "./trials.js";
import { opticalFitTrial, refreshOmpCurvesButton } from "./comparison.js";
import {
  describeOpticalExperiment,
  experimentDescriptionHtml,
  opticalOutcome,
  opticalOutcomeHtml,
} from "../hub/fit-summary.js";
import { renderHubOpticalTabs } from "../hub/plan-workspace.js";
import { syncOpticalDiagnostics } from "../optical-diagnostics.js";

function renderExternalTrials(workflow) {
  $("externalTrialDetails")?.remove();
  const baseline = workflow.artifacts?.baseline?.selected?.calculation?.external_result?.input?.options || {};
  const final = workflow.final_calculation?.external_result?.input?.options || {};
  const changed = Object.entries(final).filter(
    ([name, value]) => Object.hasOwn(baseline, name) && baseline[name] !== value,
  );
  if (changed.length) {
    const list = document.createElement("dl");
    list.className = "external-parameter-changes";
    for (const [name, value] of changed) {
      const label = document.createElement("dt"),
        data = document.createElement("dd");
      label.textContent = name;
      data.textContent = `${typeof baseline[name] === "number" ? fmt(baseline[name]) : baseline[name]} / ${typeof value === "number" ? fmt(value) : value}`;
      list.append(label, data);
    }
    $("opticalSummary").append(list);
  }
  const details = document.createElement("details");
  details.id = "externalTrialDetails";
  const title = document.createElement("summary");
  title.textContent = tr("results_starting_curves_and_trials");
  details.append(title);
  const showCurve = (series) => {
    const modal = $("chartModal");
    $("chartModalTitle").textContent = tr("results_candidate_curve");
    const canvas = $("chartModalContent");
    canvas.className = "chart enlarged";
    modal.classList.remove("hidden");
    requestAnimationFrame(() =>
      drawCrossSection("chartModalContent", series.angles, [], [], [], series.calculated, {
        externalCurve: true,
        xLabel: series.angle_label,
        yLabel: series.value_label,
        afterLabel: tr("calculator_result"),
      }),
    );
  };
  const make = (key, value) => {
    const row = document.createElement("li");
    row.append(key + ", " + value);
    return row;
  };
  const candidates = document.createElement("ul");
  for (const item of workflow.screening || []) {
    const row = make(
      item.candidate?.name || item.candidate_id,
      item.error ||
        item.comparison_error ||
        (item.quality?.available ? `χ² ${opticalNumber(item.quality.chi2)}` : tr("results_curve_evaluated")),
    );
    if (item.calculation) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "small";
      button.textContent = tr("results_curve");
      button.onclick = () => showCurve(item.calculation.series);
      row.append(" ", button);
    }
    candidates.append(row);
  }
  for (const item of workflow.artifacts?.global_omp?.exclusions || []) {
    candidates.append(make(item.id || item.source, item.reason));
  }
  for (const trial of workflow.fit_trials || []) {
    const row = make(trial.candidate_id, trial.error || trial.comparison?.reason || "");
    if (trial.calculation) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "small";
      button.textContent = tr("results_fit_curve");
      button.onclick = () => showCurve(trial.calculation.series);
      row.append(" ", button);
    }
    candidates.append(row);
  }
  details.append(candidates);
  const journal = document.createElement("details");
  const journalTitle = document.createElement("summary");
  journalTitle.textContent = tr("results_external_call_journal");
  journal.append(journalTitle);
  const rows = document.createElement("ol");
  for (const probe of workflow.external_probes || []) {
    const row = document.createElement("li"),
      entry = document.createElement("details");
    const heading = document.createElement("summary");
    heading.textContent = [
      probe.stage,
      probe.candidate_id,
      probe.status,
      Number.isFinite(probe.chi2) ? `χ² ${opticalNumber(probe.chi2)}` : null,
    ]
      .filter(Boolean)
      .join(" / ");
    entry.append(heading);
    if (probe.reason) {
      const reason = document.createElement("p");
      reason.textContent = probe.reason;
      entry.append(reason);
    }
    const values = Object.entries(probe.options || {});
    if (values.length) {
      const table = document.createElement("table"),
        body = document.createElement("tbody");
      for (const [name, value] of values) {
        const tr = document.createElement("tr"),
          key = document.createElement("th");
        key.scope = "row";
        key.textContent = name;
        tr.append(key);
        for (const text of [value, probe.sources?.[name] || "-"]) {
          const cell = document.createElement("td");
          cell.textContent = text;
          tr.append(cell);
        }
        body.append(tr);
      }
      table.append(body);
      entry.append(table);
    }
    if (probe.artifacts?.input) {
      const link = document.createElement("a");
      link.href = probe.artifacts.input;
      link.textContent = tr("results_native_input");
      entry.append(link);
    }
    if (probe.artifacts?.stderr) {
      const link = document.createElement("a");
      link.href = probe.artifacts.stderr;
      link.textContent = tr("results_program_diagnostics");
      entry.append(" ", link);
    }
    row.append(entry);
    rows.append(row);
  }
  journal.append(rows);
  details.append(journal);
  const audit = workflow.artifacts?.baseline?.comparison_audit;
  if (audit) {
    const points = document.createElement("details"),
      title = document.createElement("summary");
    title.textContent = localText(
      `Точки сравнения (${audit.point_ids.length})`,
      `Comparison points (${audit.point_ids.length})`,
    );
    const entries = document.createElement("ul");
    for (const id of audit.point_ids) entries.append(make(id, audit.uncertainty[id]));
    for (const { id, reason } of audit.excluded) entries.append(make(id, reason));
    points.append(title, entries);
    details.append(points);
  }
  $("opticalSummary").append(details);
}

function renderCalculatorResult(result) {
  const { external_result: curve, series, external_analysis: analysis } = result;
  const labels = [series.angle_label, series.value_label];
  const before = analysis?.fit_applied ? series.calculated_before || [] : [];
  const drawTheory = () =>
    drawCrossSection(
      "opticalCrossChart",
      series.angles,
      series.experimental || [],
      series.experimental_uncertainty || [],
      before,
      series.calculated,
      {
        xLabel: labels[0],
        yLabel: labels[1],
        afterLabel: tr(analysis?.fit_applied ? "after_fit" : "calculator_result"),
        externalCurve: true,
        angleUnit: series.angle_unit || curve.angle.unit,
        beforeAngles: before.length ? series.before_angles : undefined,
        experimentalAngles: series.experimental_angles,
        measurements: result.experimental_measurements,
        experimentalSeries: result.experimental_series,
      },
    );
  drawTheory();
  const quality = result.quality_after || result.quality_before;
  $("opticalSummary").textContent = curve.label;
  $("opticalSummary").insertAdjacentHTML("beforeend", seriesQualityHtml(result, quality));
  if (result.experimental_warning) {
    const reference = result.experimental_reference || datasetById(result.input.dataset_frame_id);
    const status = document.createElement("div");
    status.className = "calculator-experiment";
    const label = document.createElement("span");
    label.textContent = reference
      ? localText(
          `Серия ${datasetSystem(reference)} несовместима с расчётом ${datasetSystem(result.input)}.`,
          `The ${datasetSystem(reference)} dataset is incompatible with the ${datasetSystem(result.input)} calculation.`,
        )
      : tr("results_the_selected_dataset_is_incompatible_with");
    label.title = result.experimental_warning;
    status.append(label);
    if (reference?.points?.length) {
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "small";
      toggle.id = "externalPlotToggle";
      toggle.title = result.experimental_warning;
      let showingDataset = true;
      const draw = () => {
        toggle.textContent = showingDataset ? tr("results_show_calculation") : tr("results_show_experiment");
        if (showingDataset) drawExperimentOnly("opticalCrossChart", reference);
        else drawTheory();
      };
      toggle.onclick = () => {
        showingDataset = !showingDataset;
        draw();
      };
      draw();
      (
        $("opticalCrossChart").closest(".es-chart-card")?.querySelector(".panel-head .toolbar") || status
      ).append(toggle);
    }
    $("opticalSummary").append(status);
  }
  if (analysis) {
    if (analysis.reason !== result.experimental_warning) {
      const note = document.createElement("p");
      note.textContent = localizedText(analysis.reason);
      $("opticalSummary").append(note);
    }
    if (quality?.available) {
      const metric = document.createElement("span");
      const final = opticalNumber(quality.chi2);
      metric.textContent = `χ² ${analysis.fit_applied ? `${opticalNumber(result.quality_before?.chi2)} / ` : ""}${final}`;
      $("opticalSummary").append(metric);
      if (quality.normalization) {
        const normalization = document.createElement("p");
        normalization.textContent = `${tr("results_exfor_normalization")} ×${fmt(quality.normalization.scale)}`;
        $("opticalSummary").append(normalization);
      }
    }
  }
  $("chiBadge").textContent = quality?.available ? "χ²/N " + opticalNumber(quality.chi2_per_point) : "χ² -";
  $("fitBadge").classList.add("hidden");
  syncOpticalDiagnostics?.();
  renderSolverComparison(null);
  $("parameterComparison")?.replaceChildren();
  $("legacyResultTable")?.replaceChildren();
  const header = labels.map((label) => `<th scope="col">${esc(label)}</th>`).join("");
  const rows = series.angles
    .map((angle, index) => `<tr><td>${esc(angle)}</td><td>${esc(series.calculated[index])}</td></tr>`)
    .join("");
  const options = Object.entries(curve.input.options)
    .map(([name, value]) => `<tr><th scope="row">${esc(name)}</th><td>${esc(value)}</td></tr>`)
    .join("");
  const extra = (curve.additional_tables || [])
    .map((table) => {
      const heading = table.columns
        .map((col) => `<th scope="col">${esc(col.label)} (${esc(col.unit)})</th>`)
        .join("");
      const body = table.rows
        .map((row) => `<tr>${row.map((value) => `<td>${esc(value)}</td>`).join("")}</tr>`)
        .join("");
      return `<details><summary>${esc(table.label)}</summary><div class="table-scroll">
      <table><thead><tr>${heading}</tr></thead><tbody>${body}</tbody></table></div></details>`;
    })
    .join("");
  state.resultDetailHtml =
    (analysis && options ? `<table><tbody>${options}</tbody></table>` : "") +
    `<div class="table-scroll"><table><thead><tr>${header}</tr></thead><tbody>${rows}</tbody></table></div>` +
    extra;
}

function renderOpticalTables(r) {
  fitModes.report(r);
  $("externalPlotToggle")?.remove();
  state.potentialChartMode = "result";
  clearTimeout(potentialPreviewTimer);
  state.potentialPreviewSequence++;
  if (state.potentialPreviewController) {
    state.potentialPreviewController.abort();
    state.potentialPreviewController = null;
  }
  if (r.external_result) {
    renderCalculatorResult(r);
    return;
  }
  const s = opticalSeriesForDisplay(r),
    yLabel = opticalObservableLabel(s.observable);
  const before = s.calculated_before || [];
  drawCrossSection(
    "opticalCrossChart",
    s.angles_deg || [],
    s.experimental || [],
    s.experimental_uncertainty || [],
    before,
    s.calculated_after || [],
    {
      yLabel,
      experimentalAngles: s.experimental_angles_deg || s.angles_deg,
      measurements: r.experimental_series ? r.experimental_measurements : undefined,
      experimentalSeries: r.experimental_series,
    },
  );
  drawPotential("opticalPotentialChart", r.potential, r.potential_after);
  syncOpticalDiagnostics?.();
  const q = r.quality_after || r.quality_before || {};
  $("chiBadge").textContent = Number.isFinite(q.chi2_per_point)
    ? "χ²/N " + opticalNumber(q.chi2_per_point)
    : "χ² -";
  $("fitBadge").classList.add("hidden");
  if ($("autoIntegrationGrid")?.checked && r.input) {
    if (Number.isFinite(Number(r.input.rmax))) setOpticalField("rmax", r.input.rmax);
    if (Number.isFinite(Number(r.input.radial_step))) setOpticalField("radialStep", r.input.radial_step);
    if (Number.isFinite(Number(r.input.lmax))) setOpticalField("lmax", r.input.lmax);
  }
  const dataset = r.experimental_series
    ? null
    : describeOpticalExperiment(r, selectedDatasetForCalculation() || state.hub.opticalRun?.dataset);
  const experiment = experimentDescriptionHtml(dataset);
  const outcome = opticalOutcome(r);
  const rc = r.smart_fit;
  const branch =
    rc?.winner === "auto" ? localText("автоматический подбор", "automatic selection") : "Standard";
  const warning = rc?.early
    ? (rc.early === "numerical"
        ? localText("Численная ошибка", "Numerical error")
        : localText("Ошибка решателя", "Solver error")) +
      ". " +
      localText("Подбор остановлен досрочно", "Fit stopped early") +
      ". " +
      (rc.recovered
        ? localText("Восстановление подтверждено", "Recovery verified")
        : localText("Выбран Standard", "Standard selected"))
    : "";
  const resultText = rc
    ? `<p>${rc.mode === "Smart" ? "Smart Fit (" + branch + ")" : "Standard"}, ${localText("решений", "solutions")} ${rc.solves}</p>${warning ? `<p>${esc(warning)}</p>` : ""}`
    : opticalOutcomeHtml(outcome);
  const protocol = physicalDecisionHtml(r.physical_fit_decision, r.physical_omp_decision);
  const overview =
    experiment || resultText || protocol
      ? `<div class="es-result-overview">
    ${
      resultText || protocol
        ? `<section class="es-fit-description"><h3>${esc(tr("results_calculation_outcome"))}</h3>
      ${resultText}${protocol}</section>`
        : ""
    }
    ${experiment ? `<section class="es-experiment-description"><h3>${esc(tr("results_experimental_data"))}</h3>${experiment}</section>` : ""}</div>`
      : "";
  if (warning) toast(warning);
  const reason = r.fit?.quality_decision?.reason || r.fit?.message;
  const warnings = [...(r.curve_diagnostics?.warnings || []), ...(r.curve_diagnostics_after?.warnings || [])];
  const notices =
    driftNoticeHtml(r) +
    physicalNoticeHtml(r) +
    normalizationNoticeHtml(r) +
    warnings.map((w) => `<p>${esc(localizedText(w))}</p>`).join("");
  const solver = opticalSolverLabel(r);
  const adjustments = (r.integration_adjustments || []).map(({ field, requested, used }) => {
    const digits = field === "rmax" ? 3 : 2;
    return `${field}: ${opticalNumber(requested, digits)} / ${opticalNumber(used, digits)}`;
  });
  const outputAngles = r.data_card?.effective_series_angle_range_deg || r.data_card?.output_angle_range_deg;
  const angularRange =
    outputAngles?.length === 2
      ? `θ (CM) ${opticalNumber(outputAngles[0])}-${opticalNumber(outputAngles[1])}°`
      : "";
  const gridJournal = state.ompComparisonRun?.result === r ? selectedGridJournalHtml(state.workflow) : "";
  const journalOpen = $("opticalSummary").querySelector(".es-result-diagnostics")?.open;
  const diagnostics =
    solver || q.available || reason || warnings.length || gridJournal
      ? calculationJournalHtml(
          solver || tr("results_calculation_and_checks"),
          `${gridJournal}${angularRange ? `<p>${esc(angularRange)}</p>` : ""}${adjustments.length ? `<p>${esc(adjustments.join(", "))}</p>` : ""}${qualityMetrics(q)}
          ${reason ? `<p>${esc(localizedText(reason))}</p>` : ""}`,
          journalOpen,
        )
      : "";
  const solverName = solver ? `<strong class="es-solver-name">${esc(solver)}</strong>` : "";
  $("opticalSummary").innerHTML = overview + seriesQualityHtml(r, q) + solverName + notices + diagnostics;
  renderParameterComparison(r);
  renderLegacyResultTable(r);
  updateComponentStates();
  updateGeometryReadout();
  renderSolverComparison(r.solver_comparison);
}

function renderOpticalResult(result) {
  const input = result.input || {},
    context = JSON.stringify([
      input.projectile,
      input.target,
      input.energy_mev,
      input.energy_frame,
      input.dataset_frame_id,
    ]);
  const hubRun = state.hub.opticalRun;
  if (hubRun?.results.includes(result)) state.autofitTrials = hubRun.trials;
  else if (state.ompComparisonRun?.result === result) state.autofitTrials = state.ompComparisonRun.trials;
  else if (state.comparisonContext !== context) state.autofitTrials = [];
  if (result.smart_fit && state.opticalResult === result && state.staleOpticalResult !== result) {
    for (const [key, id] of Object.entries(opticalInputMap())) {
      if (Object.hasOwn(result.fit.parameters, key)) setExactField(id, result.fit.parameters[key]);
    }
  }
  state.comparisonContext = context;
  state.ompComparisonResult = result;
  renderOpticalTables(result);
  if (state.staleOpticalResult !== result) $("opticalStale")?.remove();
  else {
    if ($("opticalStale"))
      $("opticalStale").textContent = tr("results_parameters_changed_previous_result_shown_click");
    state.potentialChartMode = "preview";
    schedulePotentialPreview();
  }
  if (!state.autofitTrials.some((t) => t.calculation === result))
    state.autofitTrials = [...state.autofitTrials, opticalFitTrial(result)].slice(-24);
  document
    .querySelectorAll('[data-click="openAutofitDetails"]')
    .forEach((b) => (b.disabled = !state.autofitTrials.length));
  renderHubOpticalTabs(result);
  refreshOmpCurvesButton();
  scheduleScientificRefresh();
}

export { renderExternalTrials, renderOpticalResult };
