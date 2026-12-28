import { state } from "../core/state.js";
import { $, setExactField, setOpticalField, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { localText, tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";
import { datasetById } from "./datasets.js";
import {
  applyWorkspace,
  refreshDatasetSelector,
  renderCurrentDatasetState,
  setCurrentDatasetLocal,
  syncWorkspaceFields,
  workspace,
} from "./workspace.js";
import { renderExperimentList, selectExperiment } from "./search.js";
import { renderExperiment } from "./detail.js";
import { updateWorkflowStatus } from "../optical/workflow.js";
import { calculatorProfiles, manualSolverMode, renderCalculatorFields } from "../optical/calculators.js";
import {
  clearInitialPotential,
  massNumber,
  schedulePotentialPreview,
  updateComponentStates,
  updateGeometryReadout,
} from "../optical/parameters.js";
import { applyAutoAngularWindow, opticalPayload } from "../optical/request.js";
import { updateScientificFitAvailability } from "../optical/availability.js";
import { constraints } from "../optical/constraints.js";
import { fitModes } from "../fit-modes.js";
import { renderOpticalResult } from "../optical/results.js";
import { additionalSeriesIds, seriesSelection, renderSeriesPicker } from "./series.js";
import { renderTrace } from "../history/workflows.js";

function applySampleProfile(profile, select = true) {
  clearInitialPotential();
  const ws = profile.workspace || {},
    p = profile.optical_parameters || {};
  const calculator = p.external_calculator ? "external:" + p.external_calculator.calculator_id : null;
  if (calculator && !calculatorProfiles.has(calculator)) {
    throw new Error(tr("files_calculator_is_not_registered"));
  }
  $("wsProjectile").value = ws.projectile || "He-3";
  $("wsTarget").value = ws.target || "C-14";
  setOpticalField("wsEnergy", ws.energy_mev || 72);
  if ($("wsEnergyFrame")) $("wsEnergyFrame").value = ws.energy_frame || p.energy_frame || "lab";
  const map = {
    realForm: "real_form",
    imagForm: "imaginary_form",
    solverMode: "solver_mode",
    fitEngine: "fit_engine",
    legacyFitSteps: "legacy_fit_steps",
    legacyFitAccuracy: "legacy_fit_accuracy",
    v0: "v0",
    r0: "r0",
    a0: "a",
    surfaceV0: "surface_v0",
    surfaceW0: "surface_w0",
    surfaceRealR0: "surface_real_r0",
    surfaceRealA: "surface_real_a",
    surfaceImagR0: "surface_imag_r0",
    surfaceImagA: "surface_imag_a",
    w0: "w0",
    imagR0: "imag_r0",
    imagA: "imag_a",
    projectileRadiusR0: "projectile_radius_r0",
    targetRadiusR0: "target_radius_r0",
    coulombR0: "coulomb_r0",
    projectileSpin: "projectile_spin",
    soV0: "spin_orbit_v0",
    soW0: "spin_orbit_w0",
    soR0: "spin_orbit_real_r0",
    soA: "spin_orbit_real_a",
    rmax: "rmax",
    radialStep: "radial_step",
    lcut: "lcut",
    lmax: "lmax",
    angleMin: "output_angle_min_deg",
    angleMax: "output_angle_max_deg",
    angleStep: "output_angle_step_deg",
    fitSteps: "fit_max_nfev",
    fitStop: "fit_relative_tolerance",
    fitDrift: "fit_max_relative_change",
  };
  Object.entries(map).forEach(([id, key]) => {
    if (p[key] !== undefined && $(id))
      if (p.solver_mode === "nrv_original" && $(id).type === "number" && p[key] != null)
        setExactField(id, p[key]);
      else setOpticalField(id, id === "solverMode" ? manualSolverMode(p[key]) : p[key]);
  });
  if (
    p.coulomb_r0 === undefined &&
    (p.projectile_coulomb_r0 !== undefined || p.target_coulomb_r0 !== undefined)
  ) {
    const ap = massNumber(ws.projectile || val("wsProjectile")),
      at = massNumber(ws.target || val("wsTarget"));
    const cp = Number(p.projectile_coulomb_r0 ?? p.target_coulomb_r0),
      ct = Number(p.target_coulomb_r0 ?? p.projectile_coulomb_r0);
    if (Number.isFinite(ap) && Number.isFinite(at) && Number.isFinite(cp) && Number.isFinite(ct))
      setOpticalField(
        "coulombR0",
        (cp * Math.cbrt(ap) + ct * Math.cbrt(at)) / (Math.cbrt(ap) + Math.cbrt(at)),
      );
  }
  if (calculator) $("solverMode").value = calculator;
  renderCalculatorFields(p.external_calculator);
  syncWorkspaceFields();
  updateComponentStates();
  updateGeometryReadout();
  if (select && ws.dataset_frame_id) $("wsDataset").value = ws.dataset_frame_id;
  renderCurrentDatasetState();
  applyAutoAngularWindow();
  schedulePotentialPreview();
}

async function loadSample() {
  try {
    const data = await api("/sample/load", { method: "POST", body: "{}" });
    await refreshDatasetSelector();
    applySampleProfile(data.profile, true);
    setCurrentDatasetLocal(data.dataset, { syncSystem: true, initialPotential: false });
    renderExperiment(data.dataset);
    await applyWorkspace({ quiet: true });
    toast(tr("sample_loaded"));
  } catch (e) {
    toast(e.message);
  }
}

function saveWorkspaceFile() {
  const snapshot = {
    format: "nrv-workspace-v2.5.11",
    saved_at: new Date().toISOString(),
    workspace: workspace(),
    optical_parameters: {
      ...opticalPayload(false),
      ...seriesSelection(),
      ...(val("solverMode") === "nrv_original"
        ? {
            ...constraints(),
            legacy_fit_steps: Number(val("legacyFitSteps")),
            legacy_fit_accuracy: Number(val("legacyFitAccuracy")),
          }
        : {}),
    },
    fit_mode: val("fitEngine"),
    optical_result:
      state.opticalResult?.smart_fit && state.staleOpticalResult !== state.opticalResult
        ? state.opticalResult
        : undefined,
    selected_dataset_id: val("wsDataset") || null,
    execution_trace: state.trace || [],
    workflow_id: state.workflowId || null,
    workflow_state: state.workflow || null,
    workflow_summary: state.workflow?.final_choice || null,
  };
  const blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `nrv-workspace-${Date.now()}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
  toast(tr("workspace_saved"));
}

function openWorkspaceFile() {
  $("workspaceFile").value = "";
  $("workspaceFile").click();
}

async function loadWorkspaceFile(event) {
  try {
    const file = event.target.files?.[0];
    if (!file) return;
    const snapshot = JSON.parse(await file.text());
    if (!snapshot || typeof snapshot !== "object" || !snapshot.workspace || !snapshot.optical_parameters)
      throw new Error(tr("invalid_workspace"));
    const saved = snapshot.optical_result;
    const profile = snapshot.optical_parameters;
    if (saved?.smart_fit) {
      const id = saved.smart_fit.job_id;
      if (!/^JOB-\d+-[0-9a-f]{8}$/.test(id)) throw Error(tr("invalid_workspace"));
      const job = await api("/jobs/" + id);
      const result = job.result?.final_calculation || job.result;
      if (
        job.id !== id ||
        job.status !== "completed" ||
        result?.smart_fit?.id !== saved.smart_fit.id ||
        result?.smart_fit?.job_id !== id ||
        (result.input.dataset_series_ids?.[0] || result.input.dataset_frame_id) !==
          snapshot.selected_dataset_id ||
        JSON.stringify(result.input.dataset_series_ids || []) !==
          JSON.stringify(profile.dataset_series_ids || [])
      )
        throw Error(tr("invalid_workspace"));
      snapshot.optical_result = result;
    }
    state.opticalInputRevision = (state.opticalInputRevision || 0) + 1;
    state.opticalResult = null;
    additionalSeriesIds.clear();
    for (const id of profile.dataset_series_ids || [])
      if (id !== snapshot.selected_dataset_id) additionalSeriesIds.add(id);
    state.stitchSeries = Boolean(profile.stitch_series);
    applySampleProfile(
      { workspace: snapshot.workspace, optical_parameters: snapshot.optical_parameters },
      false,
    );
    await refreshDatasetSelector();
    if (snapshot.selected_dataset_id) {
      const selected = datasetById(snapshot.selected_dataset_id);
      if (selected) setCurrentDatasetLocal(selected, { syncSystem: true, initialPotential: false });
      else setCurrentDatasetLocal(null);
    }
    if (profile.solver_mode === "nrv_original" && !profile.external_calculator) {
      fitModes.restoreProfile({ ...profile, fit_engine: snapshot.fit_mode || profile.fit_engine });
      renderSeriesPicker();
    }
    state.trace = Array.isArray(snapshot.execution_trace) ? snapshot.execution_trace : [];
    state.workflow = snapshot.workflow_state || null;
    state.workflowId = snapshot.workflow_id || snapshot.workflow_state?.workflow_id || null;
    updateWorkflowStatus(
      state.workflow || { workflow_id: state.workflowId, status: state.workflowId ? "paused" : "" },
    );
    renderTrace();
    await applyWorkspace();
    if (saved?.smart_fit) {
      state.staleOpticalResult = null;
      state.opticalResult = snapshot.optical_result;
      renderOpticalResult(state.opticalResult);
    }
    updateScientificFitAvailability();
    toast(
      tr("workspace_opened") +
        (snapshot.optical_parameters.solver_mode === "fast"
          ? " · " + tr("workspace_fast_solver_replaced")
          : ""),
    );
  } catch (e) {
    toast(e.message || tr("invalid_workspace"));
  }
}

async function loadPresentationCases() {
  const select = $("presentationCase");
  if (select.options.length > 1) return;
  try {
    const { items } = await api("/presentation/cases");
    select.replaceChildren(
      new Option(tr("choose_case"), ""),
      ...(items || []).map((item) => new Option(item.label || item.id, item.id)),
    );
  } catch (error) {
    $("presentationCaseStatus").textContent = error.message;
  }
}

async function loadPresentationCase() {
  const id = val("presentationCase");
  if (!id) return toast(tr("choose_case"));
  try {
    const data = await api(`/presentation/cases/${encodeURIComponent(id)}?save=true`, {
        method: "POST",
        body: "{}",
      }),
      d = data.frame,
      audit = data.resolution || {};
    if (!d) throw new Error("Presentation case is empty");
    state.datasets = [d, ...state.datasets.filter((x) => String(x.id) !== String(d.id))];
    setCurrentDatasetLocal(d, { syncSystem: true, renderCharts: true });
    await refreshDatasetSelector();
    setCurrentDatasetLocal(d, { syncSystem: true, renderCharts: true });
    await applyWorkspace({ quiet: true });
    renderExperimentList([d]);
    selectExperiment(0);
    const points = Number(audit.points_count ?? (d.points || []).length),
      actual = Number(audit.actual_energy_mev ?? d.energy_mev),
      requested = Number(audit.requested_energy_mev),
      source = audit.source_id || d.source_id || d.source || "reference";
    $("presentationCaseStatus").textContent = audit.used_fallback
      ? localText(
          `Встроенный демонстрационный набор · ${points}`,
          `Built-in demonstration dataset · ${points}`,
        )
      : `${source} · ${fmt(actual)} MeV · ${points} ${tr("points")}`;
    if (audit.used_fallback) {
      toast(
        state.lang === "ru"
          ? `Реальный набор не найден: оставлен встроенный fallback (${points} точек).`
          : `No real dataset was found; the built-in fallback remains (${points} points).`,
      );
    } else {
      const shift =
        Number.isFinite(requested) && Number.isFinite(actual) && Math.abs(requested - actual) > 1e-6
          ? state.lang === "ru"
            ? ` вместо заявленных ${fmt(requested)} МэВ`
            : ` instead of the requested ${fmt(requested)} MeV`
          : "";
      toast(
        state.lang === "ru"
          ? `Загружен реальный набор ${source}: ${points} точек при ${fmt(actual)} МэВ${shift}.`
          : `Loaded real dataset ${source}: ${points} points at ${fmt(actual)} MeV${shift}.`,
      );
    }
  } catch (e) {
    toast(e.message);
  }
}

export {
  applySampleProfile,
  loadPresentationCase,
  loadPresentationCases,
  loadSample,
  loadWorkspaceFile,
  openWorkspaceFile,
  saveWorkspaceFile,
};
