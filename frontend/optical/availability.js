import { state } from "../core/state.js";
import { $ } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { fitModes } from "../fit-modes.js";
import { selectedSeriesIds } from "../experiments/series.js";
import { selectedCalculator } from "./calculators.js";
import { selectedFitParams } from "./parameters.js";
import { selectedDatasetForCalculation } from "./request.js";
import { syncOpticalDiagnostics } from "../optical-diagnostics.js";

function updateScientificFitAvailability() {
  const selected = selectedDatasetForCalculation(),
    busy = Boolean(state.opticalSubmitting || state.managedAgentSubmitting || state.activeOpticalJob);
  fitModes.busy(busy);
  const native = $("solverMode").value === "nrv_original";
  const legacy = native || (!selectedCalculator() && $("fitEngine")?.value === "nrv_legacy");
  const incompatible = legacy && $("solverMode")?.value !== "nrv_original";
  const external = Boolean(selectedCalculator()),
    available = state.calculatorReadiness;
  const grouped = selectedSeriesIds().length > 1;
  for (const id of ["fitEngine", "legacyFitSteps", "legacyFitAccuracy"]) {
    const control = $(id);
    if (control) control.disabled = busy;
  }
  $("aiFitControls")?.classList.toggle("hidden", legacy);
  $("legacyFitControls")?.classList.toggle("hidden", !legacy);
  const reason = busy
    ? tr("workflow_running")
    : incompatible
      ? tr("legacy_fit_incompatible")
      : !selected && !grouped
        ? tr("no_fit_data")
        : external && available?.fit_reason === "The profile declares no numerical fitting parameters."
          ? localText("В профиле нет подгоняемых параметров", available.fit_reason)
          : native && !$("fitEngine").value
            ? localText("Выберите метод", "Select a method")
            : !external && !native && !selectedFitParams().length
              ? tr("availability_select_at_least_one_fitting_parameter")
              : "";
  document.querySelectorAll('[data-click="runOptical:true"]').forEach((b) => {
    b.disabled = Boolean(reason);
    b.title = reason;
  });
  document.querySelectorAll('[data-click="runOptical:false"]').forEach((b) => (b.disabled = busy));
  if ($("manualFitStatus")) $("manualFitStatus").textContent = reason;
  document.querySelectorAll('[data-click="runOMPWorkflow:false"]').forEach((b) => {
    b.disabled = busy || (external && !available?.compare);
    b.title = external ? available?.compare_reason || "" : "";
  });
  document.querySelectorAll('[data-click="runOMPWorkflow:true"]').forEach((b) => {
    b.disabled = busy || incompatible || (native && !$("fitEngine").value) || (external && !available?.fit);
    b.title = incompatible ? tr("legacy_fit_incompatible") : external ? available?.fit_reason || "" : "";
  });
  let hint = $("fitAvailability");
  if (!hint) {
    hint = document.createElement("div");
    hint.id = "fitAvailability";
    hint.className = "muted";
    document.querySelector(".fit-panel :is(.es-fit-actions,.toolbar.vertical)")?.before(hint);
  }
  if (hint) hint.textContent = busy || $("manualFitStatus")?.offsetParent ? "" : reason;
}

function bindOpticalUpdates() {
  document.getElementById("optical")?.addEventListener("input", (e) => {
    if (!e.target.matches("input:not([type=file]),select")) return;
    state.opticalInputRevision = (state.opticalInputRevision || 0) + 1;
    if (state.opticalResult && !(state.opticalResult.smart_fit && e.target.closest(".fit-panel"))) {
      state.staleOpticalResult = state.opticalResult;
      let note = $("opticalStale");
      if (!note) {
        note = document.createElement("div");
        note.id = "opticalStale";
        note.className = "result-stale";
        document.querySelector("#opticalCrossChart")?.before(note);
      }
      note.textContent = tr("results_parameters_changed_previous_result_shown_click");
    }
    syncOpticalDiagnostics?.();
    updateScientificFitAvailability();
  });

  for (const id of ["fitEngine", "solverMode"])
    document.getElementById(id)?.addEventListener("change", updateScientificFitAvailability);

  document.getElementById("wsDataset")?.addEventListener("change", () => {
    state.opticalInputRevision = (state.opticalInputRevision || 0) + 1;
    updateScientificFitAvailability();
  });

  document.addEventListener("click", () => requestAnimationFrame(updateScientificFitAvailability));
}

export { bindOpticalUpdates, updateScientificFitAvailability };
