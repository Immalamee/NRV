import { state } from "../core/state.js";
import {
  $,
  esc,
  localizedText,
  num,
  reportOpticalFailure,
  setOpticalField,
  toast,
  val,
} from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";
import { datasetById } from "../experiments/datasets.js";
import { selectedSeriesIds, seriesSelection } from "../experiments/series.js";
import { applyWorkspace, renderSelectedDatasetCharts } from "../experiments/workspace.js";
import { consumeWorkflow, updateAgentProgress } from "./workflow.js";
import { calculatorTask, renderCalculatorFields, selectedCalculator } from "./calculators.js";
import { FIT_PARAMS, schedulePotentialPreview, selectedFitParams } from "./parameters.js";
import { applyAutoAngularWindow, fittingPreferences, opticalPayload } from "./request.js";
import { renderOpticalResult } from "./results.js";
import {
  calculationJournalHtml,
  gridCheckHtml,
  renderAutofitTrialList,
  selectAutofitTrial,
} from "./trials.js";
import { updateScientificFitAvailability } from "./availability.js";
import { renderTrace } from "../history/workflows.js";

async function applyIntegrationDefaults() {
  try {
    const q = new URLSearchParams({
      projectile: val("wsProjectile"),
      target: val("wsTarget"),
      energy_mev: String(num("wsEnergy")),
      energy_frame: val("wsEnergyFrame"),
    });
    const d = await api(`/optical/integration-defaults?${q}`);
    setOpticalField("angleMin", d.initial_angle_deg);
    setOpticalField("angleMax", d.maximum_angle_deg);
    setOpticalField("angleStep", d.angle_step_deg);
    setOpticalField("lcut", d.lcut);
    setOpticalField("lmax", d.lmax);
    setOpticalField("rmax", d.rmax_fm);
    setOpticalField("radialStep", d.radial_step_fm);
    if ($("autoIntegrationGrid")) $("autoIntegrationGrid").checked = true;
    applyAutoAngularWindow();
    setOpticalField("fitSteps", d.fit_max_steps);
    setOpticalField("fitStop", d.fit_stop_relative);
    schedulePotentialPreview();
    toast(`${tr("defaults_applied")}: Ecm=${fmt(d.energy_cm_mev)} MeV, k=${fmt(d.k_fm_minus_1)} fm⁻¹`);
  } catch (e) {
    toast(e.message);
  }
}

async function runManualCalculationJob(payload) {
  if (state.activeOpticalJob) throw new Error(tr("workflow_running"));
  const submitted = await api("/jobs", {
    method: "POST",
    body: JSON.stringify({ kind: "optical_calculation", payload }),
  });
  state.activeOpticalJob = submitted.id;
  $("optical").dispatchEvent(new Event("optical-parameters-updated"));
  const checkJob = (job) => {
    if (submitted.id === state.cancelledOpticalJob || job.status === "cancelled") throw Error("Cancelled");
    if (job.id !== submitted.id || state.activeOpticalJob !== submitted.id)
      throw Error(tr("controls_calculation_failed"));
  };
  const deadline = Date.now() + 15 * 60 * 1000;
  try {
    while (Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 400));
      const job = await api(`/jobs/${encodeURIComponent(submitted.id)}?summary=true`);
      checkJob(job);
      if (job.status === "completed") {
        const saved = await api(`/jobs/${encodeURIComponent(submitted.id)}`);
        checkJob(saved);
        if (
          saved.status !== "completed" ||
          (payload.fit_kernel === "smart_fit_rc" &&
            (saved.result?.smart_fit?.job_id !== submitted.id ||
              saved.result.input.fit_strategy !== payload.fit_strategy))
        )
          throw Error(tr("controls_calculation_failed"));
        return saved.result;
      }
      if (job.status === "failed" || job.status === "cancelled")
        throw new Error(job.error || job.message || job.status);
    }
    await cancelOpticalJob();
    throw new Error("Calculation timed out.");
  } finally {
    if (state.activeOpticalJob === submitted.id) state.activeOpticalJob = null;
    $("optical").dispatchEvent(new Event("optical-parameters-updated"));
  }
}

function fitError(error) {
  const message = error.message.replace(/^ValueError: /, "");
  const [key, reason] = message.split(": ");
  const field = FIT_PARAMS.find(([name]) => name === key);
  if (field && reason) return tr(field[1]) + ": " + localizedText(reason);
  if (/ValidationError|validation error|Traceback|[\\/]/.test(message))
    return state.lang === "ru"
      ? "Проверьте параметры потенциала и выбор полей Standard"
      : "Check potential parameters and Standard selection";
  return localizedText(message);
}

async function runOptical(fit) {
  if (state.opticalSubmitting || state.managedAgentSubmitting || state.activeOpticalJob) return;
  state.opticalSubmitting = true;
  const summary = $("opticalSummary"),
    stage = fit ? "fit" : "baseline";
  let snapshot, revision;
  try {
    while (state.initialPotentialRequest) await state.initialPotentialRequest.promise;
    const payload = opticalPayload(fit, { interactive: true }),
      external = Boolean(payload.external_calculator);
    updateScientificFitAvailability();
    const selection = seriesSelection();
    if (selection.dataset_series_ids) {
      Object.assign(payload, {
        ...selection,
        series_locale: state.lang,
        dataset_frame_id: null,
        experimental_points: null,
      });
    }
    const previous = state.opticalResult?.input;
    if (
      external &&
      !payload.dataset_series_ids &&
      !payload.dataset_frame_id &&
      previous?.external_calculator?.calculator_id === payload.external_calculator.calculator_id &&
      ["projectile", "target", "energy_mev", "energy_frame"].every((key) => previous[key] === payload[key])
    ) {
      payload.dataset_frame_id = previous.dataset_frame_id;
    }
    revision = state.opticalInputRevision || 0;
    snapshot = opticalInputSnapshot();
    if (fit && !external && !payload.dataset_frame_id && !payload.dataset_series_ids) {
      summary.textContent = tr("no_fit_data");
      toast(tr("no_fit_data"));
      updateAgentProgress({ status: "idle" });
      return;
    }
    updateAgentProgress({ status: "running", current_stage: stage });
    const result = await runManualCalculationJob(payload);
    if (revision !== (state.opticalInputRevision || 0) || snapshot !== opticalInputSnapshot()) {
      updateAgentProgress({ status: "idle" });
      return;
    }
    state.staleOpticalResult = null;
    state.opticalResult = result;
    renderOpticalResult(result);
    state.trace = [
      ...(state.trace || []),
      {
        id: fit ? "manual_fit" : "manual_baseline",
        title: tr(fit ? "manual_fit" : "manual_baseline"),
        status: "done",
        decision: fit
          ? result.fit?.quality_decision?.reason || result.fit?.message
          : tr("calculated_current"),
        inputs: result.input,
        output_summary: {
          quality_before: result.quality_before,
          quality_after: result.quality_after,
          fit: result.fit,
          smart_fit: result.smart_fit,
        },
        alternatives: [],
        editable_fields: external ? [] : [tr("potential_parameters"), tr("fit_parameters_label")],
      },
    ];
    renderTrace();
    updateAgentProgress({ status: "complete" });
  } catch (error) {
    if (snapshot && (revision !== (state.opticalInputRevision || 0) || snapshot !== opticalInputSnapshot())) {
      updateAgentProgress({ status: "idle" });
      return;
    }
    const cancelled = /cancel/i.test(error.message);
    updateAgentProgress({ status: cancelled ? "cancelled" : "failed", current_stage: stage });
    if (fit && val("solverMode") === "nrv_original") {
      toast(cancelled ? tr("workflow_stopped") : fitError(error));
    } else if (cancelled) summary.textContent = tr("workflow_stopped");
    else reportOpticalFailure(error);
  } finally {
    state.opticalSubmitting = false;
    updateScientificFitAvailability();
  }
}

function autofitTrialKey(trial) {
  return `${trial.trial_kind || "trial"}:${trial.candidate_id || "?"}:${trial.stage?.id || trial.stage?.name || "baseline"}`;
}

function upsertAutofitTrial(trial) {
  if (!trial) return;
  const key = autofitTrialKey(trial),
    index = state.autofitTrials.findIndex((x) => autofitTrialKey(x) === key);
  if (index >= 0) state.autofitTrials[index] = trial;
  else state.autofitTrials.push(trial);
}

function consumeOpticalJobPreview(preview, job, selectedGrid) {
  if (!preview) return;
  const trial = preview.trial ? { ...preview.trial, trial_kind: preview.trial_kind } : null;
  if (trial) {
    upsertAutofitTrial(trial);
    if (!$("autofitModal").classList.contains("hidden")) {
      renderAutofitTrialList();
      selectAutofitTrial(state.autofitTrials.length - 1);
    }
  }
  updateAgentProgress({
    status: job?.status === "failed" ? "failed" : "running",
    current_stage: preview.stage || preview.current_stage || job?.stage,
    progress: Number(job?.progress ?? preview.progress ?? 0),
    execution_trace: preview.execution_trace || job?.result_preview?.execution_trace || [],
  });
  const progress = Number(job?.progress ?? preview.progress ?? 0);
  const summary = $("opticalSummary"),
    journalOpen = summary.querySelector(".es-result-diagnostics")?.open,
    grid = gridCheckHtml(
      selectedGrid?.protocol,
      "grid_before_fit",
      selectedGrid?.name || selectedGrid?.candidate_id,
      "grid_fit_continued",
    );
  summary.innerHTML =
    `<b>${esc(tr("workflow_running"))} · ${fmt(progress)}%</b>` +
    `<p>${esc(preview.selected_grid ? tr("progress_fit") : localizedText(preview.message || job?.message || ""))}</p>` +
    `<div class="toolbar tight"><button class="small" data-click="cancelOpticalJob">${esc(tr("cancel_run"))}</button></div>` +
    (grid ? calculationJournalHtml(tr("results_calculation_and_checks"), grid, journalOpen) : "");
}

async function cancelOpticalJob(id = state.activeOpticalJob) {
  if (!id) return;
  state.cancelledOpticalJob = id;
  try {
    await api(`/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" });
    toast(tr("workflow_stopped"));
  } catch (e) {
    toast(e.message);
  }
}

function opticalInputSnapshot() {
  const controls = [...document.querySelectorAll('#optical input:not([type="file"]),#optical select')]
    .filter((el) => !el.closest("#experimentSeriesChoices"))
    .filter((el) => !el.id.startsWith("calculator-option-") || el.dataset.explicit === "true")
    .map((el) => [el.id, el.type === "checkbox" ? el.checked : el.value]);
  return JSON.stringify([controls, selectedSeriesIds(), Boolean(state.stitchSeries)]);
}

async function runOMPWorkflow(autoFit = true) {
  if (state.opticalSubmitting || state.managedAgentSubmitting || state.activeOpticalJob)
    return toast(tr("workflow_running"));
  state.opticalSubmitting = true;
  const revision = state.opticalInputRevision || 0;
  let snapshot = opticalInputSnapshot();
  const stale = () => revision !== (state.opticalInputRevision || 0) || snapshot !== opticalInputSnapshot();
  let jobId = null,
    selectedGrid;
  const previousJournal = $("opticalSummary").querySelector(".es-result-diagnostics");
  if (previousJournal) previousJournal.open = false;
  const discardStale = async () => {
    const changed = stale(),
      cancelled = jobId && state.cancelledOpticalJob === jobId;
    if (!changed && !cancelled) return false;
    if (changed && state.activeOpticalJob === jobId) await cancelOpticalJob();
    updateAgentProgress({ status: "cancelled" });
    $("opticalSummary").textContent = changed
      ? state.lang === "ru"
        ? "Входные данные изменены. Результат подбора не применён."
        : "Inputs changed. OMP selection result was not applied."
      : tr("workflow_stopped");
    return true;
  };
  try {
    updateAgentProgress({ status: "running", current_stage: "experiment", progress: 1 });
    while (state.initialPotentialRequest) await state.initialPotentialRequest.promise;
    const rc = autoFit && val("solverMode") === "nrv_original";
    const p = opticalPayload(rc, { interactive: true }),
      selected = selectedFitParams();
    updateScientificFitAvailability();
    snapshot = opticalInputSnapshot();
    const payload = {
      projectile: p.projectile,
      target: p.target,
      energy_mev: p.energy_mev,
      energy_frame: p.energy_frame,
      dataset_id: val("wsDataset") || null,
      source_mode: p.external_calculator ? "auto" : val("sourceMode"),
      solver_mode: p.solver_mode,
      ...(rc
        ? {
            fit_strategy: p.fit_strategy,
            fit_kernel: p.fit_kernel,
            fit_engine: p.fit_engine,
            legacy_fit_steps: p.legacy_fit_steps,
            legacy_fit_accuracy: p.legacy_fit_accuracy,
          }
        : fittingPreferences(autoFit)),
      external_calculator: p.external_calculator,
      candidate_limit: 8,
      auto_fit: Boolean(autoFit),
      fit_parameter_sets: selected.length ? [selected] : null,
      fit_max_steps: Math.min(50, num("fitSteps")),
      fit_stop_relative: num("fitStop"),
      max_parameter_change: Math.max(0, num("fitDrift")),
      limit_parameter_drift: Boolean($("fitLimitDrift")?.checked),
      enforce_physical_bounds: Boolean($("fitPhysicalBounds")?.checked),
      agent_parameter_control: Boolean($("agentParameterControl")?.checked),
      manual_parameters: p,
      locale: state.lang,
      save_state: true,
      trace_level: "full",
    };
    if (rc) {
      payload.agent_parameter_control = false;
      payload.limit_parameter_drift = false;
      payload.enforce_physical_bounds = true;
      for (const key of ["fit_strategy", "fit_kernel", "fit", "series_locale"]) delete p[key];
    }
    Object.assign(payload, seriesSelection());
    state.autofitTrials = [];
    state.selectedAutofitTrial = null;
    if (p.external_calculator) {
      const ready =
        state.calculatorReadiness ||
        (await api("/optical/calculators/readiness", {
          method: "POST",
          body: JSON.stringify(calculatorTask(selectedCalculator())),
        }));
      if (await discardStale()) return;
      if (!ready.compare || (autoFit && !ready.fit))
        throw new Error((autoFit ? ready.fit_reason : ready.compare_reason) || ready.compare_reason);
      payload.external_calculator.profile_revision = ready.revision;
      state.opticalResult = null;
      renderSelectedDatasetCharts(datasetById(val("wsDataset")));
    }
    const submitted = await api("/jobs", {
      method: "POST",
      body: JSON.stringify({ kind: "optical_workflow", title: `OMP ${p.projectile} + ${p.target}`, payload }),
    });
    jobId = submitted.id;
    state.activeOpticalJob = jobId;
    $("optical").dispatchEvent(new Event("optical-parameters-updated"));
    let lastPreview = "";
    const deadline = Date.now() + 15 * 60 * 1000;
    while (state.activeOpticalJob === jobId) {
      if (await discardStale()) return;
      if (Date.now() >= deadline) {
        await cancelOpticalJob();
        throw new Error(state.lang === "ru" ? "Время расчёта истекло." : "Calculation timed out.");
      }
      await new Promise((resolve) => setTimeout(resolve, 650));
      const job = await api(`/jobs/${encodeURIComponent(submitted.id)}?summary=true`);
      if (job.id !== jobId) throw Error(tr("controls_calculation_failed"));
      const encoded = JSON.stringify(job.result_preview || {});
      if (await discardStale()) return;
      if (encoded !== lastPreview) {
        lastPreview = encoded;
        selectedGrid = job.result_preview?.selected_grid || selectedGrid;
        consumeOpticalJobPreview(job.result_preview, job, selectedGrid);
      }
      if (job.status === "completed") {
        const completed = await api(`/jobs/${encodeURIComponent(jobId)}`);
        if (completed.id !== jobId || completed.status !== "completed")
          throw Error(tr("controls_calculation_failed"));
        const workflow = completed.result;
        if (await discardStale()) return;
        if (rc && workflow?.final_calculation?.smart_fit?.job_id !== jobId)
          throw Error(tr("controls_calculation_failed"));
        if (
          !["complete", "completed"].includes(workflow?.status) ||
          !workflow.final_calculation ||
          !workflow.final_parameters
        )
          throw new Error(
            workflow?.error ||
              workflow?.message ||
              (state.lang === "ru"
                ? "Подбор не вернул итоговый расчёт."
                : "OMP selection did not return a final calculation."),
          );
        consumeWorkflow(workflow);
        const dataset = workflow.dataset || workflow.artifacts?.experiment?.dataset;
        const fitStage = workflow.execution_trace?.find((stage) => stage.id === "fit");
        if (!p.external_calculator && !dataset)
          $("opticalSummary").insertAdjacentHTML(
            "beforeend",
            `<p class="notice">${esc(
              state.lang === "ru"
                ? "Совместимые экспериментальные данные не найдены. Выбор OMP выполнен без оценки по χ²; фитирование не выполнялось."
                : "No compatible experimental data found. OMP selection has no χ² assessment; no fitting was performed.",
            )}</p>`,
          );
        else if (!p.external_calculator && autoFit && !workflow.accepted_fit)
          $("opticalSummary").insertAdjacentHTML(
            "beforeend",
            `<p class="notice">${esc(
              localizedText(
                fitStage?.decision ||
                  (state.lang === "ru"
                    ? "Принятая подгонка отсутствует; сохранён исходный OMP."
                    : "No fit was accepted; the baseline OMP was retained."),
              ),
            )}</p>`,
          );
        await applyWorkspace({ quiet: true });
        break;
      }
      if (job.status === "failed") throw new Error(job.error || job.message);
      if (job.status === "cancelled") {
        updateAgentProgress({ status: "cancelled" });
        $("opticalSummary").innerHTML = `<div class="notice">${esc(tr("workflow_stopped"))}</div>`;
        break;
      }
    }
  } catch (e) {
    updateAgentProgress({ status: "failed" });
    if (autoFit && val("solverMode") === "nrv_original") {
      const message = fitError(e);
      if (selectedGrid) {
        const summary = $("opticalSummary"),
          open = summary.querySelector(".es-result-diagnostics")?.open,
          grid = gridCheckHtml(
            selectedGrid.protocol,
            "grid_before_fit",
            selectedGrid.name || selectedGrid.candidate_id,
          );
        summary.innerHTML =
          `<b>${esc(tr("progress_failed"))}</b><p>${esc(message)}</p>` +
          (grid ? calculationJournalHtml(tr("results_calculation_and_checks"), grid, open) : "");
      }
      toast(message);
    } else reportOpticalFailure(e);
  } finally {
    if (state.activeOpticalJob === jobId) state.activeOpticalJob = null;
    $("optical").dispatchEvent(new Event("optical-parameters-updated"));
    state.opticalSubmitting = false;
    const pending = state.pendingCalculatorFields;
    state.pendingCalculatorFields = null;
    if (pending && selectedCalculator()?.id === pending.selection) renderCalculatorFields(pending.saved);
    updateScientificFitAvailability();
  }
}

export {
  applyIntegrationDefaults,
  cancelOpticalJob,
  consumeOpticalJobPreview,
  opticalInputSnapshot,
  runOMPWorkflow,
  runOptical,
};
