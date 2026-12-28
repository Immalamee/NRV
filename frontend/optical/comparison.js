import { palette, state } from "../core/state.js";
import { $, esc, toast } from "../core/controls.js";
import { closeModal } from "../core/navigation.js";
import { localText, tr } from "../core/language.js";
import { experimentColor, experimentSeriesLabel, opticalNumber } from "../charts/axes.js";
import { scientificLabel } from "../charts/interaction.js";
import { drawLinearSeries } from "../charts/series.js";
import { pointUncertainty } from "../experiments/search.js";
import { opticalSeriesForDisplay } from "./request.js";
import { opticalObservableLabel } from "./decision.js";
import { hubResultEnergy } from "../hub/plan-data.js";

function opticalFitTrial(result) {
  return {
    trial_kind: result.fit ? "fit" : "baseline",
    candidate_id: "Manual",
    calculation: result,
    starting_parameters: result.requested_input || result.input,
    selected_parameters: result.fit?.selected_parameters || result.input?.fit_parameters || [],
    before_quality: result.quality_before,
    after_quality: result.quality_after,
    comparison: { accepted: result.fit?.accepted, reason: result.fit?.message },
  };
}

function ompComparisonTrials(result) {
  const active = result?.input;
  if (!active) return [];
  const hubRun = state.hub.opticalRun;
  const source = hubRun?.results.includes(result)
    ? hubRun.trials
    : state.ompComparisonRun?.result === result
      ? state.ompComparisonRun.trials
      : [...(result.omp_trials || []), ...(result.adaptive_fit_trials || [])];
  const byPotential = new Map();
  const context = ["projectile", "target", "energy_mev", "energy_frame"];
  const observable = result.series?.observable || "absolute";
  for (const trial of [...source, { calculation: result }]) {
    const calc = trial.calculation;
    if (result.external_result) {
      if (
        trial.trial_kind !== "baseline" ||
        !calc?.external_result ||
        trial.error ||
        !context.every((key) => calc.input?.[key] === active[key])
      )
        continue;
      byPotential.set(trial.candidate_id, trial);
      continue;
    }
    if (
      !calc?.series?.calculated_before?.length ||
      trial.error ||
      !context.every((key) => calc.input?.[key] === active[key]) ||
      (calc.series.observable || "absolute") !== observable
    )
      continue;
    const omp = trial.omp_selection || calc.omp_selection || trial.candidate;
    const id = omp?.candidate_id || trial.candidate_id || omp?.name;
    if (!id) continue;
    const present = byPotential.get(id);
    if (
      !present ||
      calc === result ||
      (!present.calculation.series.calculated_after?.length && calc.series.calculated_after?.length)
    ) {
      byPotential.set(id, { ...trial, omp_selection: omp, candidate_id: id });
    }
  }
  return [...byPotential.values()];
}

function refreshOmpCurvesButton() {
  const button = $("ompCurvesButton");
  button.textContent = tr("comparison_omp_curves");
  button.hidden = ompComparisonTrials(state.ompComparisonResult).length < 2;
}

const ompColorIndex = new Map();

function openOmpComparison() {
  const result = state.ompComparisonResult;
  const trials = ompComparisonTrials(result);
  const includeFit = Boolean(result?.fit);
  if (trials.length < 2) return toast(tr("no_trials"));
  let modal = $("ompComparisonModal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "ompComparisonModal";
    modal.className = "modal hidden";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "ompComparisonTitle");
    modal.innerHTML =
      '<div class="modal-card wide">' +
      '<div class="panel-head"><h2 id="ompComparisonTitle"></h2>' +
      '<button class="icon" aria-label="Close comparison" data-click="closeModal:ompComparisonModal">×</button></div>' +
      '<div class="chart" id="ompComparisonChart"></div>' +
      '<div id="ompComparisonSources"></div></div>';
    document.body.append(modal);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal(modal.id);
    });
  }
  modal.querySelector("h2").textContent = tr("comparison_omp_curves");
  modal.querySelector("button").setAttribute("aria-label", tr("controls_close"));
  modal.classList.remove("hidden");
  const series = [],
    rows = [];
  const colors = ["#0d3a35", "#8355a0", "#a45626", "#3f6eaa", "#ab456e", "#36817c"];
  const externalColors = ["#0D3A35", "#276152", "#927344", "#656f9c", "#9b559e", "#558d87"];
  const colorFor = (id, fitted = false) => {
    const key = `${id}:${fitted}`;
    if (!ompColorIndex.has(key)) ompColorIndex.set(key, ompColorIndex.size);
    const index = ompColorIndex.get(key);
    return colors[index] || `hsl(${(index * 137.5) % 360} 58% 38%)`;
  };
  const first = trials[0].calculation,
    spec = first.series?.observable || "absolute";
  const external = Boolean(result.external_result),
    normalized = external && Boolean(result.series?.experimental?.length);
  const formLabel = (value) =>
    ({
      volume: tr("comparison_volume"),
      surface: tr("comparison_surface"),
      superposition: tr("superposition"),
    })[value] || value;
  $("ompComparisonChart").dataset.exportTitle = scientificLabel(
    `OMP comparison: ${first.input?.projectile} + ${first.input?.target}, ${first.input?.energy_mev} MeV (${first.input?.energy_frame})`,
  );
  for (const [index, trial] of trials.entries()) {
    const calc = trial.calculation;
    const name = trial.omp_selection?.name || trial.candidate?.name || trial.candidate_id || "Manual";
    if (external) {
      if (normalized && !trial.comparison_curve) continue;
      const curve = normalized ? trial.comparison_curve : calc.series;
      series.push({
        r: curve.angles,
        y: curve.calculated,
        label: name,
        color: externalColors[index % externalColors.length],
      });
      rows.push([name, trial.quality?.available ? opticalNumber(trial.quality.chi2) : "-"]);
      continue;
    }
    const s = opticalSeriesForDisplay(calc);
    if ((calc.series?.observable || "absolute") !== spec) continue;
    const hasFit = includeFit && s.calculated_after?.some((y) => Number.isFinite(y) && y > 0);
    series.push({
      r: s.angles_deg,
      y: s.calculated_before,
      label: localText(`Исходная ${index + 1}`, `Baseline ${index + 1}`),
      color: colorFor(trial.candidate_id),
      width: 2,
      dash: hasFit ? "5 3" : undefined,
    });
    if (hasFit)
      series.push({
        r: s.angles_deg,
        y: s.calculated_after,
        label: localText(`Подгонка ${index + 1}`, `Fit ${index + 1}`),
        color: colorFor(trial.candidate_id, true),
        width: 2.5,
      });
    rows.push([
      index + 1,
      name,
      formLabel(calc.input?.real_form),
      formLabel(calc.input?.imaginary_form),
      typeof calc.fit?.accepted === "boolean" ? tr(calc.fit.accepted ? "yes" : "no") : "-",
    ]);
  }
  const s = external ? result.series : opticalSeriesForDisplay(result);
  if (result.experimental_series && result.experimental_measurements) {
    const sources = result.experimental_series[0]?.display_series || result.experimental_series;
    for (const [index, row] of sources.entries()) {
      const points = result.experimental_measurements.filter(
        (point) => (point.display_series_id ?? point.series_id) === row.series_id,
      );
      if (points.length)
        series.push({
          r: points.map((point) => point.angle_deg),
          y: points.map((point) => point.value),
          errors: points.map(pointUncertainty),
          label: experimentSeriesLabel(row, sources),
          pointsOnly: true,
          color: index === 0 ? palette.deep : experimentColor(row.series_id),
        });
    }
  } else if (s.experimental?.length)
    series.push({
      r: external ? s.experimental_angles : s.experimental_angles_deg || s.angles_deg,
      y: s.experimental,
      errors: s.experimental_uncertainty,
      label: tr("hub_research_measurements"),
      pointsOnly: true,
      color: palette.deep,
    });
  const conditions = [
    scientificLabel([result.input.projectile, result.input.target].join(" + ")),
    hubResultEnergy(result.input.energy_mev, result.input.energy_frame),
  ]
    .filter(Boolean)
    .join(", ");
  const headings = external
    ? [tr("comparison_candidate"), "χ²"]
    : ["№", tr("comparison_omp"), "V", "W", tr("comparison_fit_accepted")];
  $("ompComparisonSources").innerHTML =
    `<p>${esc(conditions)}</p><table><thead><tr>${headings.map((label) => `<th>${esc(label)}</th>`).join("")}</tr></thead>` +
    `<tbody>${rows.map((row) => `<tr>${row.map((value) => `<td>${esc(value ?? "-")}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  requestAnimationFrame(() =>
    drawLinearSeries(
      "ompComparisonChart",
      series,
      external ? s.angle_label : "θ (CM), °",
      external ? s.value_label : opticalObservableLabel(spec),
      { logY: true, angleX: !external || normalized || result.external_result.angle.unit === "deg" },
    ),
  );
}

export { openOmpComparison, opticalFitTrial, refreshOmpCurvesButton };
