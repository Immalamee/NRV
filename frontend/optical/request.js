import { focusOpticalField } from "../elastic-template.js";
import { AUTO_ANGLE_PADDING_DEG } from "../core/state.js";
import { $, num, setOpticalField, toast, val } from "../core/controls.js";
import { tr } from "../core/language.js";
import { fitModes } from "../fit-modes.js";
import { fmt } from "../charts/axes.js";
import { datasetById, datasetCompatibleWithWorkspace } from "../experiments/datasets.js";
import { workspacePlotSeries } from "../experiments/workspace.js";
import { calculatorPayload, manualSolverMode, selectedCalculator } from "./calculators.js";
import { selectedFitParams } from "./parameters.js";

function selectedDatasetForCalculation() {
  const id = val("wsDataset");
  if (!id) return null;
  const d = datasetById(id);
  if (!d || !datasetCompatibleWithWorkspace(d)) return null;
  return d;
}

function datasetAngleExtent(dataset) {
  const values = (dataset?.points || [])
    .map((point) => Number(point.angle_deg ?? point.angle))
    .filter(Number.isFinite);
  return values.length ? [Math.min(...values), Math.max(...values)] : null;
}

function applyAutoAngularWindow({ quiet = true } = {}) {
  if (!$("autoIntegrationGrid")?.checked) return null;
  const datasets = workspacePlotSeries() || [selectedDatasetForCalculation()];
  const extents = datasets.map(datasetAngleExtent).filter(Boolean);
  if (!extents.length) return null;
  const extent = [Math.min(...extents.map((x) => x[0])), Math.max(...extents.map((x) => x[1]))];
  const [minAngle, maxAngle] = val("solverMode") === "nrv_original" ? [1, 179] : [0, 180];
  const lo = Math.max(minAngle, extent[0] - AUTO_ANGLE_PADDING_DEG),
    hi = Math.min(maxAngle, extent[1] + AUTO_ANGLE_PADDING_DEG);
  setOpticalField("angleMin", lo);
  setOpticalField("angleMax", hi);
  if (!quiet) toast(`${tr("auto_angle_padding")}: ${fmt(lo)}-${fmt(hi)}°`);
  return { lo, hi };
}

function selectedAngleWindow() {
  let lo = num("angleMin"),
    hi = num("angleMax"),
    step = num("angleStep");
  if (!Number.isFinite(lo)) lo = 1;
  if (!Number.isFinite(hi)) hi = 179;
  if (!Number.isFinite(step) || step <= 0) step = 1;
  lo = Math.max(0, Math.min(180, lo));
  hi = Math.max(0, Math.min(180, hi));
  if (lo > hi) [lo, hi] = [hi, lo];
  if (num("angleMin") !== lo) setOpticalField("angleMin", lo);
  if (num("angleMax") !== hi) setOpticalField("angleMax", hi);
  if (num("angleStep") !== step) setOpticalField("angleStep", step);
  return { lo, hi, step };
}

function comparisonPointErrors(points, angles) {
  if (points?.length !== angles.length || !points.every((p, i) => Math.abs(p.angle_deg - angles[i]) <= 1e-8))
    return [];
  return points.map((point) => point.reported_uncertainty);
}

function opticalSeriesForDisplay(result) {
  const series = result?.series || {},
    xs = (series.angles_deg || []).map(Number),
    experimentalXs = (series.experimental_angles_deg || series.angles_deg || []).map(Number),
    card = result?.data_card || {},
    input = result?.input || {};
  let range = card.output_angle_range_deg || [input.output_angle_min_deg, input.output_angle_max_deg];
  let lo = Number(range?.[0] ?? -Infinity),
    hi = Number(range?.[1] ?? Infinity);
  if (!Number.isFinite(lo)) lo = -Infinity;
  if (!Number.isFinite(hi)) hi = Infinity;
  if (lo > hi) [lo, hi] = [hi, lo];
  const theoryKeep = xs
    .map((x, index) => ({ x, index }))
    .filter((item) => Number.isFinite(item.x) && item.x >= lo - 1e-9 && item.x <= hi + 1e-9);
  const experimentKeep = experimentalXs
    .map((x, index) => ({ x, index }))
    .filter((item) => Number.isFinite(item.x) && item.x >= lo - 1e-9 && item.x <= hi + 1e-9);
  const pickTheory = (values) => {
    if (!Array.isArray(values)) return values;
    return theoryKeep.map((item) => values[item.index]);
  };
  const pickExperiment = (values) => {
    if (!Array.isArray(values)) return values;
    return experimentKeep.map((item) => values[item.index]);
  };
  const exactErrors = comparisonPointErrors(card.comparison_points, experimentalXs);
  const errors = exactErrors.length ? exactErrors : series.experimental_uncertainty;
  return {
    ...series,
    angles_deg: theoryKeep.map((item) => item.x),
    experimental_angles_deg: experimentKeep.map((item) => item.x),
    experimental: pickExperiment(series.experimental),
    experimental_uncertainty: pickExperiment(errors),
    calculated_before: pickTheory(series.calculated_before),
    calculated_after: pickTheory(series.calculated_after),
  };
}

function fittingPreferences(fit = false) {
  return fitModes.options(fit);
}

function fittingEngineName(engine) {
  return engine === "nrv_legacy" ? "NRV Legacy" : "NRV-AI";
}

function buildOpticalRequest(fit = false) {
  const calculator = selectedCalculator();
  if (calculator) return calculatorPayload(calculator, fit);
  if ($("autoIntegrationGrid")?.checked) applyAutoAngularWindow();
  const ds = selectedDatasetForCalculation(),
    angleWindow = selectedAngleWindow();
  return {
    projectile: val("wsProjectile"),
    target: val("wsTarget"),
    energy_mev: num("wsEnergy"),
    energy_frame: val("wsEnergyFrame"),
    potential_mode: "woods_saxon",
    real_form: val("realForm"),
    imaginary_form: val("imagForm"),
    v0: num("v0"),
    r0: num("r0"),
    a: num("a0"),
    surface_v0: num("surfaceV0"),
    surface_real_r0: num("surfaceRealR0"),
    surface_real_a: num("surfaceRealA"),
    w0: num("w0"),
    imag_r0: num("imagR0"),
    imag_a: num("imagA"),
    surface_w0: num("surfaceW0"),
    surface_imag_r0: num("surfaceImagR0"),
    surface_imag_a: num("surfaceImagA"),
    projectile_radius_r0: num("projectileRadiusR0"),
    target_radius_r0: num("targetRadiusR0"),
    coulomb_r0: num("coulombR0"),
    projectile_spin: val("projectileSpin") === "" ? null : Number(val("projectileSpin")),
    spin_orbit_v0: num("soV0"),
    spin_orbit_w0: num("soW0"),
    spin_orbit_real_r0: num("soR0"),
    spin_orbit_real_a: num("soA"),
    spin_orbit_mode: "j_split",
    solver_mode: manualSolverMode(val("solverMode")),
    lcut: num("lcut"),
    lmax: num("lmax"),
    rmax: num("rmax"),
    radial_step: num("radialStep"),
    auto_integration_grid: Boolean($("autoIntegrationGrid")?.checked),
    auto_angle_padding_deg: AUTO_ANGLE_PADDING_DEG,
    output_angle_min_deg: angleWindow.lo,
    output_angle_max_deg: angleWindow.hi,
    output_angle_step_deg: angleWindow.step,
    fit_angle_min_deg: angleWindow.lo,
    fit_angle_max_deg: angleWindow.hi,
    experimental_points: ds?.points || null,
    experimental_angle_frame: ds?.angle_frame || "cm",
    experimental_value_frame: ds?.value_frame || null,
    dataset_frame_id: ds?.id || null,
    experimental_observable: ds?.observable || null,
    fit,
    ...fitModes.options(fit, true),
    experimental_energy_mev: ds?.energy_mev ?? null,
    experimental_energy_frame: ds?.energy_frame || null,
    fit_parameters: selectedFitParams(),
    fit_max_nfev: Math.min(50, num("fitSteps")),
    fit_relative_tolerance: num("fitStop"),
    fit_max_relative_change: Math.max(0, num("fitDrift")),
    fit_parameter_limit: 5,
    fit_limit_parameter_drift: val("solverMode") !== "nrv_original" && Boolean($("fitLimitDrift")?.checked),
    fit_enforce_physical_bounds: Boolean($("fitPhysicalBounds")?.checked),
    fit_protocol: "auto",
  };
}

function opticalPayload(fit, { interactive = false } = {}) {
  const invalid =
    interactive &&
    selectedCalculator() &&
    document.querySelector("#calculatorFields :is(input, select):invalid");
  if (invalid) {
    focusOpticalField(invalid);
    throw new Error(invalid.validationMessage);
  }
  const required = [
    "wsEnergy",
    "v0",
    "r0",
    "a0",
    "w0",
    "imagR0",
    "imagA",
    "surfaceV0",
    "surfaceW0",
    "surfaceRealR0",
    "surfaceRealA",
    "surfaceImagR0",
    "surfaceImagA",
    "rmax",
    "radialStep",
    "lcut",
    "lmax",
    "angleMin",
    "angleMax",
    "angleStep",
    "fitSteps",
    "fitStop",
  ];
  if (!selectedCalculator()) required.push("projectileRadiusR0", "targetRadiusR0", "soV0", "soW0");
  if (fit && val("solverMode") === "nrv_original") required.push("legacyFitSteps", "legacyFitAccuracy");
  for (const id of required) {
    if (!Number.isFinite(num(id))) {
      if (interactive) focusOpticalField($(id));
      throw new Error(`${$(id)?.closest("label")?.textContent.trim() || id}: enter a finite number`);
    }
  }
  for (const id of ["wsEnergy", "rmax", "radialStep", "angleStep"])
    if (num(id) <= 0) {
      if (interactive) focusOpticalField($(id));
      throw new Error(`${id}: value must be greater than zero`);
    }
  return buildOpticalRequest(fit);
}

export {
  applyAutoAngularWindow,
  comparisonPointErrors,
  fittingEngineName,
  fittingPreferences,
  opticalPayload,
  opticalSeriesForDisplay,
  selectedDatasetForCalculation,
};
