import { serverSession, state } from "./core/state.js";
import { $, toast, val } from "./core/controls.js";
import { api } from "./core/api.js";
import { bindModalControls } from "./core/navigation.js";
import { applyTranslations, tr } from "./core/language.js";
import { fitModes } from "./fit-modes.js";
import { bindChartExpansion } from "./charts/export.js";
import { bindChartTools } from "./charts/interaction.js";
import { datasetById } from "./experiments/datasets.js";
import { additionalSeriesIds, positionSeriesPopover, refreshSeriesSelection } from "./experiments/series.js";
import {
  applyWorkspace,
  handleDatasetSelectorChange,
  handleWorkspaceIdentityChange,
  refreshDatasetSelector,
  renderCurrentDatasetState,
  renderSelectedDatasetCharts,
  restoreOpticalWorkspace,
  setCurrentDatasetLocal,
} from "./experiments/workspace.js";
import { applySampleProfile } from "./experiments/files.js";
import { updateWorkflowStatus } from "./optical/workflow.js";
import {
  bindCalculatorImport,
  calculatorProfiles,
  loadCalculatorProfiles,
  manualSolverMode,
  renderCalculatorFields,
  scheduleCalculatorReadiness,
  selectedCalculator,
} from "./optical/calculators.js";
import {
  bindFormState,
  renderFitChecks,
  scheduleInitialPotential,
  schedulePotentialPreview,
  updateGeometryReadout,
} from "./optical/parameters.js";
import { applyAutoAngularWindow } from "./optical/request.js";
import { bindOpticalUpdates } from "./optical/availability.js";
import { initNuclideBrowser } from "./nuclides/chooser.js";
import { initMainHub } from "./hub/shell.js";
import { loadModules } from "./modules/catalog.js";
import { initElasticTemplate, prepareElasticPanels } from "./elastic-template.js";
import { initOpticalDiagnostics } from "./optical-diagnostics.js";
import { bindActions } from "./core/actions.js";

function saveSolverSetting(id, value) {
  try {
    localStorage.setItem(serverSession + "nrv.solver." + id, value);
  } catch (error) {
    console.debug("Сохранение настроек решателя", error);
  }
}

function bindSolverSettings() {
  let savedExternalSolver;
  for (const id of ["solverMode", "fitEngine"]) {
    const control = $(id);
    if (!control) continue;
    try {
      const saved = localStorage.getItem(serverSession + "nrv.solver." + id);
      if (id === "solverMode") {
        control.value = manualSolverMode(saved);
        if (saved?.startsWith("external:")) savedExternalSolver = saved;
        else if (saved && saved !== control.value) saveSolverSetting(id, control.value);
      } else if ([...control.options].some((option) => option.value === saved)) control.value = saved;
      control.addEventListener("change", () => saveSolverSetting(id, control.value));
    } catch (error) {
      console.debug("Настройки решателя", error);
    }
  }
  $("solverMode")?.addEventListener("change", () => {
    const wasExternal = $("optical").classList.contains("external-calculator");
    if ($("addCalculator").dataset.i18n === "calculator_add") {
      $("calculatorImportStatus").replaceChildren();
      $("calculatorImportDetails").hidden = true;
    }
    renderCalculatorFields();
    if (wasExternal || selectedCalculator()) {
      state.opticalResult = null;
      $("opticalSummary").replaceChildren();
      $("legacyResultTable")?.replaceChildren();
      $("opticalStale")?.remove();
      renderSelectedDatasetCharts(datasetById(val("wsDataset")));
    }
    scheduleInitialPotential();
    schedulePotentialPreview();
  });
  return savedExternalSolver;
}

function bindWorkspaceControls() {
  $("sourceMode")?.addEventListener("change", scheduleInitialPotential);
  ["wsProjectile", "wsTarget", "wsEnergy", "wsEnergyFrame"].forEach((id) =>
    $(id)?.addEventListener("change", handleWorkspaceIdentityChange),
  );
  $("wsDataset")?.addEventListener("change", handleDatasetSelectorChange);
  const seriesPopover = $("experimentSeriesPopover");
  seriesPopover?.addEventListener("toggle", positionSeriesPopover);
  window.addEventListener("resize", positionSeriesPopover);
  document.addEventListener("scroll", positionSeriesPopover, true);
  $("experimentSeriesChoices")?.addEventListener("change", (event) => {
    const control = event.target;
    if (!control.matches('input[type="checkbox"]')) return;
    if (control.checked && !val("wsDataset")) {
      setCurrentDatasetLocal(datasetById(control.value), { syncSystem: true });
    } else {
      if (control.checked) {
        additionalSeriesIds.add(control.value);
        state.stitchSeries = true;
      } else additionalSeriesIds.delete(control.value);
      refreshSeriesSelection();
    }
    void applyWorkspace({ quiet: true });
  });
}

function bindCalculationControls() {
  for (const name of ["input", "change"])
    $("optical")?.addEventListener(name, (event) => {
      if (
        event.target.matches(
          "#wsProjectile,#wsTarget,#wsEnergy,#wsEnergyFrame,#wsDataset,#calculatorFields input,#calculatorFields select",
        )
      ) {
        scheduleCalculatorReadiness();
      }
    });
  const autoGrid = $("autoIntegrationGrid");
  if (autoGrid) {
    const disableAutoGrid = () => {
      autoGrid.checked = false;
    };
    for (const id of ["rmax", "radialStep", "lmax", "angleMin", "angleMax", "angleStep"]) {
      $(id)?.addEventListener("input", disableAutoGrid);
    }
    autoGrid.addEventListener("change", () => {
      if (autoGrid.checked) applyAutoAngularWindow({ quiet: false });
    });
  }
  const syncDriftControl = () => {
    if ($("fitDrift")) $("fitDrift").disabled = !Boolean($("fitLimitDrift")?.checked);
  };
  $("fitLimitDrift")?.addEventListener("change", syncDriftControl);
  syncDriftControl();
}

async function updateServerStatus() {
  try {
    const h = await api("/health");
    state.healthVersion = h.release_version || h.version;
    const shortVersion =
      String(state.healthVersion || "").match(/\d+\.\d+\.\d+(?:\.\d+)?/)?.[0] ||
      String(state.healthVersion || "");
    $("health").textContent = `v${shortVersion}`;
    $("health").title = `${state.healthVersion} · ${tr("online")}`;
    $("health").style.background = "rgba(177,183,171,.35)";
  } catch {
    $("health").textContent = tr("offline");
  }
}

async function loadOpticalWorkspace(savedExternalSolver, opticalUntouched) {
  await refreshDatasetSelector();
  try {
    const sample = await api("/sample");
    if (opticalUntouched()) applySampleProfile(sample.profile, false);
  } catch (error) {
    console.debug("Загрузка примера", error);
  }
  try {
    await loadCalculatorProfiles();
    if (opticalUntouched() && calculatorProfiles.has(savedExternalSolver)) {
      $("solverMode").value = savedExternalSolver;
      renderCalculatorFields();
    }
  } catch (error) {
    toast(error.message);
  }
  if (opticalUntouched()) await restoreOpticalWorkspace(opticalUntouched);
}

async function init() {
  if (serverSession) {
    for (const node of document.querySelectorAll(
      '[data-page="modules"],[data-click="syncSavedArticleResults"],#calculatorImport',
    ))
      node.hidden = true;
  }
  initMainHub();
  applyTranslations();
  renderFitChecks();
  bindFormState();
  bindChartExpansion();
  initNuclideBrowser();
  bindCalculatorImport();
  const initialOpticalRevision = state.opticalInputRevision || 0;
  const opticalUntouched = () => (state.opticalInputRevision || 0) === initialOpticalRevision;
  fitModes.init();
  const savedExternalSolver = bindSolverSettings();
  bindWorkspaceControls();
  bindCalculationControls();
  bindOpticalUpdates();
  bindModalControls();
  bindChartTools();
  prepareElasticPanels();
  initElasticTemplate();
  initOpticalDiagnostics();

  await updateServerStatus();
  await loadOpticalWorkspace(savedExternalSolver, opticalUntouched);
  scheduleInitialPotential();
  scheduleCalculatorReadiness();
  renderCurrentDatasetState();
  updateGeometryReadout();
  if (!serverSession) loadModules();
  updateWorkflowStatus(null);
  $("interventionJson")?.addEventListener("input", () => ($("interventionJson").dataset.touched = "1"));
  schedulePotentialPreview(0);
}

bindActions();
export const ready = init();
