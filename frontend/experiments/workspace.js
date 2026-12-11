import { state } from "../core/state.js";
import { $, esc, num, setOpticalField, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import { datasetById, datasetQuality, datasetSystem, normalizedParticle, particleText } from "./datasets.js";
import {
  additionalSeriesIds,
  renderSeriesPicker,
  selectedSeriesIds,
  validateSelectedSeries,
} from "./series.js";
import { pointUncertainty } from "./search.js";
import { renderSolverComparison, updateElasticContext } from "../optical/workflow.js";
import { scheduleCalculatorReadiness, selectedCalculator } from "../optical/calculators.js";
import {
  scheduleInitialPotential,
  schedulePotentialPreview,
  updateGeometryReadout,
} from "../optical/parameters.js";
import { applyAutoAngularWindow } from "../optical/request.js";
import { updateScientificFitAvailability } from "../optical/availability.js";

function workspace() {
  return {
    projectile: val("wsProjectile").trim(),
    target: val("wsTarget").trim(),
    energy_mev: num("wsEnergy"),
    energy_frame: val("wsEnergyFrame"),
    dataset_frame_id: val("wsDataset") || null,
    channel: "elastic",
  };
}

function syncWorkspaceFields() {
  ["expProjectile"].forEach((id) => ($(id).value = val("wsProjectile")));
  ["expTarget"].forEach((id) => ($(id).value = val("wsTarget")));
  ["expEnergy"].forEach((id) => ($(id).value = val("wsEnergy")));
}

function ensureDatasetOption(d) {
  const sel = $("wsDataset");
  if (!d?.id || [...sel.options].some((o) => String(o.value) === String(d.id))) return;
  const option = document.createElement("option");
  option.value = d.id;
  option.textContent = d.title || d.id;
  sel.appendChild(option);
}

function renderCurrentDatasetState() {
  renderSeriesPicker();
  const d =
    state.currentDataset && String(state.currentDataset.id) === String(val("wsDataset"))
      ? state.currentDataset
      : datasetById(val("wsDataset"));
  const chip = $("currentDatasetChip"),
    system = `${val("wsProjectile")} + ${val("wsTarget")}`;
  $("sidebarSystem").textContent = `${system} @ ${fmt(num("wsEnergy"))} MeV`;
  if (!d) {
    if (chip) {
      chip.className = "current-dataset-chip empty";
      chip.textContent = tr("no_dataset_selected");
    }
    $("sidebarDataset").textContent = tr("no_dataset_selected");
    return;
  }
  const q = datasetQuality(d),
    points = (d.points || []).length;
  if (chip) {
    chip.className = "current-dataset-chip";
    chip.title = `${d.id} · ${datasetSystem(d)} · ${d.energy_mev ?? "?"} MeV`;
    chip.textContent = `${tr("calculation_dataset")}: ${d.title || d.id} · ${points} ${tr("points")} · Q ${q.score}/100`;
  }
  $("sidebarDataset").textContent = `${d.id} · Q ${q.score}/100`;
}

function renderSelectedDatasetCharts(d) {
  $("opticalResultView")?.remove();
  $("opticalStale")?.remove();
  $("externalPlotToggle")?.remove();
  state.ompComparisonResult = null;
  $("ompCurvesButton").hidden = true;
  $("chiBadge").textContent = "χ² -";
  $("fitBadge").textContent = tr("no_fit");
  $("opticalSummary").innerHTML = d
    ? `<p class="es-dataset-status">${esc(tr("dataset_selected"))}: ${esc(d.title || d.id)}</p>`
    : "";
  $("parameterComparison").innerHTML = "";
  $("legacyResultTable").innerHTML = "";
  drawWorkspaceMeasurements(d);
}

function drawWorkspaceMeasurements(d) {
  const series = workspacePlotSeries();
  drawExperimentOnly("opticalCrossChart", series?.[0] || d, series);
}

function workspacePlotSeries() {
  const ids = selectedSeriesIds();
  if (ids.length < 2) return null;
  const rows = ids.map(datasetById);
  const primary = rows[0]?.calculation_series;
  if (!primary) return null;
  const ap = rows[0].projectile?.a,
    at = rows[0].target?.a;
  const frame = val("wsEnergyFrame"),
    energy = num("wsEnergy");
  const labEnergy =
    frame === "cm" && at ? (energy * (ap + at)) / at : frame === "per_nucleon" && ap ? energy * ap : energy;
  const energyMatches = (value, expected) =>
    state.stitchSeries || Math.abs(value - expected) <= Math.max(0.025, 0.005 * Math.max(value, expected));
  const projectile = normalizedParticle(val("wsProjectile")),
    target = normalizedParticle(val("wsTarget"));
  const absolute = "differential_cross_section",
    rutherford = "differential_cross_section_ratio_to_rutherford";
  const useAbsolute =
    primary.observable === absolute ||
    (primary.observable === rutherford &&
      primary.absolute_points &&
      rows.some((row) => {
        const data = row?.calculation_series;
        return (
          data?.observable === absolute &&
          data.normalization_key === primary.normalization_key &&
          energyMatches(data.energy_lab_mev, labEnergy) &&
          energyMatches(data.energy_lab_mev, primary.energy_lab_mev)
        );
      }));
  const energies = [labEnergy];
  const series = rows.flatMap((row) => {
    const data = row?.calculation_series;
    if (
      !data ||
      data.normalization_key !== primary.normalization_key ||
      !energies.every((value) => energyMatches(data.energy_lab_mev, value)) ||
      normalizedParticle(row.projectile) !== projectile ||
      normalizedParticle(row.target) !== target
    )
      return [];
    const points = useAbsolute
      ? data.observable === absolute
        ? data.points
        : data.absolute_points
      : data.observable === primary.observable
        ? data.points
        : null;
    if (!points) return [];
    energies.push(data.energy_lab_mev);
    return [
      {
        ...row,
        ...data,
        observable: useAbsolute ? absolute : data.observable,
        y_unit: useAbsolute ? "mb/sr" : data.y_unit,
        points: points.map((point, index) => ({ ...point, id: `${row.id}:${index + 1}` })),
      },
    ];
  });
  if (!state.stitchSeries || series.length < 2) return series;
  const observations = series
    .flatMap((row, index) => row.points.map((point) => ({ index, point })))
    .sort((a, b) => a.point.angle_deg - b.point.angle_deg);
  const retained = series.map(() => []);
  for (let start = 0; start < observations.length; ) {
    let stop = start + 1;
    while (
      stop < observations.length &&
      observations[stop].point.angle_deg - observations[start].point.angle_deg <= 1e-8
    )
      stop++;
    const group = observations.slice(start, stop);
    const score = (index) => series[index].quality_summary?.score ?? 0;
    const chosen = group.reduce(
      (best, row) =>
        score(row.index) > score(best) || (score(row.index) === score(best) && row.index < best)
          ? row.index
          : best,
      group[0].index,
    );
    retained[chosen].push(...group.filter((row) => row.index === chosen).map((row) => row.point));
    start = stop;
  }
  return series.map((row, index) => ({ ...row, points: retained[index] }));
}

function drawExperimentOnly(chartId, dataset, series = null) {
  const points = series
    ? series.flatMap((d) => d.points.map((point) => ({ ...point, series_id: d.id })))
    : dataset?.points || [];
  const angles = points.map((point) => Number(point.angle_deg ?? point.angle));
  const values = points.map((point) => Number(point.value ?? point.data)),
    errors = points.map(pointUncertainty);
  const observable = dataset?.observable || "";
  const yLabel = observable.includes("rutherford")
    ? "σ/σR"
    : observable.includes("mott")
      ? "σ/σM"
      : observable.includes("ratio")
        ? "ratio"
        : `dσ/dΩ, ${dataset?.y_unit || "?"}`;
  drawCrossSection(chartId, angles, values, errors, [], [], {
    experimentOnly: true,
    yLabel,
    experimentalAngles: angles,
    xLabel: `θ (${String(dataset?.angle_frame || "?").toUpperCase()}), ${dataset?.x_unit || "deg"}`,
    angleUnit: dataset?.x_unit,
    measurements: series ? points : null,
    experimentalSeries: series?.map((d) => ({ series_id: d.id, source_id: d.source_id, title: d.title })),
  });
}

function setCurrentDatasetLocal(
  d,
  { syncSystem = false, renderCharts = true, preview = true, initialPotential = true } = {},
) {
  state.currentDataset = d || null;
  if (d) {
    ensureDatasetOption(d);
    $("wsDataset").value = d.id || "";
    if (syncSystem) {
      $("wsProjectile").value = particleText(d.projectile) || val("wsProjectile");
      $("wsTarget").value = particleText(d.target) || val("wsTarget");
      if (Number.isFinite(Number(d.energy_mev))) setOpticalField("wsEnergy", d.energy_mev);
      if (d.energy_frame) $("wsEnergyFrame").value = d.energy_frame;
    }
    state.currentExperiment = d;
  } else {
    $("wsDataset").value = "";
    additionalSeriesIds.clear();
  }
  if (d) additionalSeriesIds.delete(String(d.id));
  syncWorkspaceFields();
  renderCurrentDatasetState();
  applyAutoAngularWindow();
  if (renderCharts) {
    state.opticalResult = null;
    renderSolverComparison(null);
    renderSelectedDatasetCharts(d);
  }
  updateScientificFitAvailability();
  if (syncSystem && initialPotential) scheduleInitialPotential();
  if (preview) {
    state.potentialChartMode = "preview";
    schedulePotentialPreview();
  }
  if (selectedCalculator()) scheduleCalculatorReadiness();
  void validateSelectedSeries();
}

function clearWorkspaceDataset() {
  state.opticalInputRevision = (state.opticalInputRevision || 0) + 1;
  setCurrentDatasetLocal(null);
  applyWorkspace({ quiet: true });
}

async function applyWorkspace({ quiet = false } = {}) {
  try {
    const selected = datasetById(val("wsDataset"));
    if (selected) state.currentDataset = selected;
    const ws = workspace();
    try {
      localStorage.setItem(
        "nrv.optical.workspace",
        JSON.stringify({ ...ws, series_ids: [...additionalSeriesIds], stitch_series: state.stitchSeries }),
      );
    } catch (error) {
      console.debug("Восстановление набора", error);
    }
    await api("/workspace", { method: "PUT", body: JSON.stringify(ws) });
    syncWorkspaceFields();
    renderCurrentDatasetState();
    updateElasticContext();
    if ($("workspaceHint"))
      $("workspaceHint").textContent =
        `${ws.projectile} + ${ws.target} @ ${ws.energy_mev} MeV (${ws.energy_frame})`;
    if (!quiet) toast(tr("workspace_updated"));
  } catch (e) {
    toast(e.message);
  }
}

async function restoreOpticalWorkspace(canRestore) {
  try {
    const local = JSON.parse(localStorage.getItem("nrv.optical.workspace") || "null");
    const saved = local || (await api("/workspace"));
    if (!canRestore()) return;
    if (!local && !saved?.dataset_frame_id) return;
    for (const [field, key] of [
      ["wsProjectile", "projectile"],
      ["wsTarget", "target"],
      ["wsEnergy", "energy_mev"],
      ["wsEnergyFrame", "energy_frame"],
    ]) {
      if (saved[key] != null) setOpticalField(field, saved[key]);
    }
    const selected = datasetById(saved.dataset_frame_id);
    if (selected && Array.isArray(saved.series_ids))
      saved.series_ids.forEach((id) => additionalSeriesIds.add(id));
    state.stitchSeries = Boolean(saved.stitch_series);
    setCurrentDatasetLocal(selected, { preview: false });
    if (!selected && saved.dataset_frame_id) {
      const option = new Option(saved.dataset_frame_id, saved.dataset_frame_id);
      $("wsDataset").append(option);
      $("wsDataset").value = saved.dataset_frame_id;
      $("opticalSummary").textContent = tr("workspace_the_saved_experiment_is_unavailable");
    }
  } catch (error) {
    toast(error.message);
  }
}

async function refreshDatasetSelector() {
  try {
    const data = await api("/datasets/catalog?status=active&limit=1000&calculation=true");
    state.datasets = data.items || [];
    const sel = $("wsDataset"),
      current = sel.value || state.currentDataset?.id || "";
    sel.innerHTML =
      `<option value="">${esc(tr("none"))}</option>` +
      state.datasets
        .map(
          (d) =>
            `<option value="${esc(d.id)}">${esc(d.title || d.id)} · ${esc(datasetSystem(d))} · ${esc(d.energy_mev ?? "?")} MeV</option>`,
        )
        .join("");
    if (state.currentDataset && !state.datasets.some((d) => String(d.id) === String(state.currentDataset.id)))
      ensureDatasetOption(state.currentDataset);
    if ([...sel.options].some((o) => String(o.value) === String(current))) sel.value = current;
    const selected = datasetById(sel.value);
    if (selected) state.currentDataset = selected;
    renderCurrentDatasetState();
  } catch (error) {
    console.debug("Обновление набора", error);
  }
}

async function handleDatasetSelectorChange() {
  const d = datasetById(val("wsDataset"));
  if (!d) {
    setCurrentDatasetLocal(null);
    await applyWorkspace({ quiet: true });
    return;
  }
  setCurrentDatasetLocal(d, { syncSystem: true });
  await applyWorkspace({ quiet: true });
  toast(tr("selected_for_calculation"));
}

async function handleWorkspaceIdentityChange(event) {
  const d = datasetById(val("wsDataset"));
  state.opticalResult = null;
  renderSelectedDatasetCharts(d);
  void validateSelectedSeries();
  scheduleInitialPotential();
  await applyWorkspace({ quiet: true });
  syncWorkspaceFields();
  renderCurrentDatasetState();
  updateElasticContext();
  if (["wsProjectile", "wsTarget"].includes(event?.target?.id)) await refreshParticipantGeometry();
  else updateGeometryReadout();
  schedulePotentialPreview();
}

async function refreshParticipantGeometry() {
  const pairs = [
    ["wsProjectile", "projectileRadiusR0"],
    ["wsTarget", "targetRadiusR0"],
  ];
  await Promise.all(
    pairs.map(async ([source, input]) => {
      const notation = val(source);
      try {
        const card = await api(`/nuclides/${encodeURIComponent(notation)}`);
        const a = Number(card?.nucleus?.a),
          radius = Number(card?.derived?.radius_fm_estimate);
        if (val(source) === notation && Number.isFinite(a) && a > 0 && Number.isFinite(radius))
          setOpticalField(input, radius / Math.cbrt(a));
      } catch (error) {
        console.debug("Пересчёт радиуса", error);
      }
    }),
  );
  updateGeometryReadout();
  schedulePotentialPreview();
}

async function useExperimentSearchSystem() {
  $("wsProjectile").value = val("expProjectile").trim();
  $("wsTarget").value = val("expTarget").trim();
  const energy = Number(val("expEnergy"));
  if (Number.isFinite(energy) && energy > 0) setOpticalField("wsEnergy", energy);
  setCurrentDatasetLocal(null);
  scheduleInitialPotential();
  await refreshParticipantGeometry();
  await applyWorkspace();
}

export {
  applyWorkspace,
  clearWorkspaceDataset,
  drawExperimentOnly,
  drawWorkspaceMeasurements,
  handleDatasetSelectorChange,
  handleWorkspaceIdentityChange,
  refreshDatasetSelector,
  refreshParticipantGeometry,
  renderCurrentDatasetState,
  renderSelectedDatasetCharts,
  restoreOpticalWorkspace,
  setCurrentDatasetLocal,
  syncWorkspaceFields,
  useExperimentSearchSystem,
  workspace,
  workspacePlotSeries,
};
