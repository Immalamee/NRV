import { attachHubCalculations } from "../hub-research.js";
import { state } from "../core/state.js";
import { $, setExactField, toast } from "../core/controls.js";
import { api } from "../core/api.js";
import { showPage } from "../core/navigation.js";
import { tr } from "../core/language.js";
import { datasetById } from "../experiments/datasets.js";
import { setCurrentDatasetLocal, syncWorkspaceFields } from "../experiments/workspace.js";
import {
  renderSolverComparison,
  updateAgentProgress,
  updateElasticContext,
  updateWorkflowStatus,
} from "../optical/workflow.js";
import { consumeOpticalJobPreview, opticalInputSnapshot } from "../optical/jobs.js";
import { applyOpticalPayloadToCalculator } from "../optical/trials.js";
import { updateScientificFitAvailability } from "../optical/availability.js";
import { renderAlphaDecayResult } from "../decay/alpha.js";
import { renderBetaResult } from "../decay/beta.js";
import { renderHubMessages, saveHubMessages } from "./messages.js";
import { describeOpticalExperiment, opticalOutcome } from "./fit-summary.js";
import {
  getHubPlanFrame,
  hubPlanDataset,
  hubPotentialSnapshot,
  presentHubOpticalResult,
} from "./plan-workspace.js";
import { openHubSection } from "./sections.js";
import { renderTrace } from "../history/workflows.js";

function hubPlanRequest(plan, action, changes = {}, signal) {
  return api(`/hub/plans/${encodeURIComponent(plan.id)}/${action}`, {
    method: "POST",
    signal,
    body: JSON.stringify({
      ...changes,
      conversation_id: state.hub.conversationId,
      revision: plan.revision,
    }),
  });
}

async function discardHubPlan(message) {
  const generation = state.hub.generation;
  try {
    await hubPlanRequest(message.plan, "discard");
    message.planDismissed = true;
  } catch (error) {
    message.planError = error.message;
  }
  if (generation === state.hub.generation) {
    saveHubMessages();
    renderHubMessages();
  }
}

const confirmingHubPlans = new WeakSet();

const resumingHubCheckpoints = new WeakSet();

async function resumeHubCheckpoint(source, checkpoint, changes = {}) {
  if (checkpoint.resumedJob || resumingHubCheckpoints.has(checkpoint)) return;
  if (state.activeOpticalJob || state.opticalSubmitting || state.managedAgentSubmitting)
    return toast(tr("workflow_running"));
  if (!window.confirm(tr("confirm_resume"))) return;
  const { plan } = source;
  const steps = plan.steps.filter(
    (step) => step.branch === checkpoint.branch && step.energy === checkpoint.requestedEnergy,
  );
  const resumeIndex = steps.findIndex((step) => step.input && step.action === checkpoint.action);
  if (resumeIndex < 0) return toast(tr("no_workflow"));
  const message = {
    role: "assistant",
    content: tr("resume_workflow"),
    plan: {
      ...plan,
      job_id: null,
      ready: true,
      steps: steps.slice(resumeIndex),
      branches: null,
      projectile: checkpoint.projectile,
      target: checkpoint.target,
      energies: [checkpoint.requestedEnergy],
      uses_workspace: false,
      options: { ...plan.options, pause_after: null },
    },
  };
  state.hub.messages.push(message);
  resumingHubCheckpoints.add(checkpoint);
  try {
    await confirmHubPlan(message, { source, checkpoint, changes });
  } finally {
    resumingHubCheckpoints.delete(checkpoint);
  }
}

async function confirmHubPlan(message, continuation = null) {
  const hub = state.hub,
    plan = message.plan;
  const restoring = Boolean(
    plan?.job_id &&
      message.calculationJob === plan.job_id &&
      ["queued", "running"].includes(message.planStatus),
  );
  if (
    !plan ||
    (!restoring && (!plan.ready || plan.job_id || message.planDismissed || message.planSuperseded)) ||
    confirmingHubPlans.has(message) ||
    hub.activeRequest
  )
    return;
  const opticalPlan = Boolean(plan.steps.find((step) => step.input)?.input?.solver_mode);
  if (opticalPlan && (state.activeOpticalJob || state.opticalSubmitting || state.managedAgentSubmitting))
    return toast(tr("workflow_running"));
  const generation = hub.generation;
  if (!restoring && plan.uses_workspace && message.planSnapshot !== JSON.stringify(hubPotentialSnapshot())) {
    message.planError = tr("execution_calculator_inputs_changed_revise_the_plan");
    renderHubMessages();
    return;
  }
  confirmingHubPlans.add(message);
  let ownedJob = null;
  let lastStatus = "";
  try {
    let confirmed, frame;
    if (restoring) {
      confirmed = plan;
    } else if (continuation) {
      const { source, checkpoint, changes } = continuation;
      const started = await api(
        `/hub/jobs/${encodeURIComponent(source.plan.job_id)}/resume/${encodeURIComponent(checkpoint.id)}`,
        {
          method: "POST",
          body: JSON.stringify({ conversation_id: hub.conversationId, ...changes }),
        },
      );
      if (generation !== hub.generation) return;
      confirmed = { ...plan, job_id: started.job_id };
      frame = started.dataset;
    } else {
      const candidate = hubPlanDataset(plan);
      [confirmed, frame] = await Promise.all([
        hubPlanRequest(plan, "confirm"),
        candidate
          ? getHubPlanFrame(message, candidate.dataset_key).catch((error) => {
              message.planError = error.message;
              return null;
            })
          : null,
      ]);
    }
    if (generation !== hub.generation) return;
    if (message.plan !== plan || confirmed.id !== plan.id || confirmed.revision !== plan.revision) return;
    message.plan = confirmed;
    if (!message.planSuperseded) hub.presentedPlanJob = confirmed.job_id;
    if (!state.activeOpticalJob) {
      state.activeOpticalJob = ownedJob = confirmed.job_id;
      updateScientificFitAvailability();
    }
    const first = confirmed.steps.find((step) => step.input);
    const optical = first?.input?.solver_mode;
    const decay = ["alpha", "beta", "ec"].includes(first?.action);
    if (optical) {
      message.calculationJob = confirmed.job_id;
      message.planStatus = "queued";
      saveHubMessages();
      renderHubMessages();
    }
    if (optical && !message.planSuperseded && !restoring) {
      $("wsProjectile").value = first.input.projectile;
      $("wsTarget").value = first.input.target;
      setExactField("wsEnergy", first.input.energy_mev);
      $("wsEnergyFrame").value = first.input.energy_frame;
      const dataset = frame || datasetById(first.input.dataset_frame_id);
      state.hub.opticalRun = null;
      renderSolverComparison(null);
      state.autofitTrials = [];
      state.selectedAutofitTrial = null;
      state.trace = [];
      state.selectedTrace = null;
      state.workflow = null;
      state.workflowId = null;
      updateWorkflowStatus(null);
      setCurrentDatasetLocal(dataset, { preview: false });
      applyOpticalPayloadToCalculator(first.input, { preview: false });
      syncWorkspaceFields();
      updateElasticContext();
      consumeOpticalJobPreview({ stage: "experiment" }, { status: "running", progress: 1 });
    } else if (decay) {
      openHubSection(first.action === "alpha" ? "alpha_decay" : "beta_decay", {
        notation: first.input.notation,
      });
      $(first.action === "alpha" ? "alphaResult" : "betaResult").textContent = confirmed.job_id;
    }
    const snapshot = optical && !restoring ? opticalInputSnapshot() : null;
    const id = encodeURIComponent(confirmed.job_id);
    const deadline = Date.now() + 15 * 60 * 1000;
    while (generation === hub.generation && Date.now() < deadline) {
      const job = await api(`/jobs/${id}?summary=true`);
      if (generation !== hub.generation) return;
      if (
        message.plan !== confirmed ||
        (message.calculationJob && message.calculationJob !== confirmed.job_id)
      )
        return;
      if (job.status !== "completed") message.planStatus = job.status;
      if (optical) message.standardProgress = { progress: job.progress, stage: job.stage };
      lastStatus = job.status;
      if (
        hub.presentedPlanJob === confirmed.job_id &&
        optical &&
        !message.planSuperseded &&
        snapshot === opticalInputSnapshot() &&
        ["queued", "running"].includes(job.status)
      ) {
        consumeOpticalJobPreview(job.result_preview || { stage: job.stage }, job);
      }
      saveHubMessages();
      renderHubMessages();
      if (job.status === "completed") {
        const result = (await api(`/jobs/${id}`)).result;
        if (generation !== hub.generation) return;
        if (continuation) continuation.checkpoint.resumedJob = confirmed.job_id;
        if (message.plan !== confirmed) return;
        message.planStatus = job.status;
        const steps = result.steps || [];
        if (optical) attachHubCalculations(message, confirmed.job_id, steps, frame);
        message.planStepResults = steps.map(({ action, branch, energy, status }) => ({
          action,
          branch,
          energy,
          status,
        }));
        message.checkpoints = steps
          .filter((step) => step.status === "paused")
          .map((step) => {
            const input = confirmed.steps.find(
              (row) => row.action === step.action && row.branch === step.branch && row.energy === step.energy,
            )?.input;
            return {
              id: step.workflow_id,
              stage: step.paused_after,
              action: step.action,
              branch: step.branch,
              requestedEnergy: step.energy,
              projectile: input?.projectile,
              target: input?.target,
              energy: input?.energy_mev,
              frame: input?.energy_frame,
            };
          });
        message.planOutcomes = steps
          .filter((step) => ["calculate", "fit", "omp_screen"].includes(step.action))
          .map(({ action, branch, result, status, energy }) => ({
            action,
            branch,
            status,
            energy: result?.input?.energy_mev ?? energy,
            frame: result?.input?.energy_frame || "",
            potential: result?.omp_selection?.name,
            outcome:
              action === "fit" && ["completed", "failed", "skipped"].includes(status)
                ? opticalOutcome(result, status)
                : undefined,
            experiment: describeOpticalExperiment(result, frame),
            candidates: result?.omp_screen?.map(({ status }) => ({ status })),
          }));
        if (result.partial) message.planStatus = "partial";
        else if (message.checkpoints.length) message.planStatus = "paused";
        const completed = steps.find((step) => step.action === first.action)?.result;
        if (hub.presentedPlanJob !== confirmed.job_id) return;
        if (message.planSuperseded) {
          if (optical) updateAgentProgress({ status: "idle" });
          return;
        }
        if (optical)
          updateAgentProgress({
            status: result.partial ? "failed" : message.checkpoints.length ? "paused" : "completed",
            progress: 100,
          });
        if (optical && snapshot === opticalInputSnapshot()) {
          const matching = steps.filter(
            (step) => step.branch === first.branch && step.energy === first.energy,
          );
          const opticalResults = matching.flatMap((step) =>
            step.result?.series?.calculated_before?.length ? [step.result] : [],
          );
          state.trace = steps.flatMap((step) =>
            (step.trace || step.result?.adaptive_trace || []).map((node) => ({
              ...node,
              title: `${node.title || node.id} · ${step.result?.input?.energy_mev ?? step.energy} MeV`,
            })),
          );
          renderTrace();
          if (opticalResults.length) {
            const trials = matching.flatMap(({ result: calc, action }) => [
              ...(calc?.omp_trials || []).map((trial) => ({
                ...trial,
                trial_kind: "baseline",
                stage: { name: `${calc.input.energy_mev} MeV ${calc.input.energy_frame.toUpperCase()}` },
              })),
              ...(calc?.adaptive_fit_trials || []).map((trial) => ({ ...trial, trial_kind: "fit" })),
              ...(action === "fit" && calc?.fit && !calc.adaptive_fit_trials
                ? [
                    {
                      calculation: calc,
                      trial_kind: "fit",
                      omp_selection: calc.omp_selection,
                      before_quality: calc.quality_before,
                      after_quality: calc.quality_after,
                      comparison: calc.fit.quality_decision,
                    },
                  ]
                : []),
            ]);
            const fitIssue =
              matching.find((step) => step.action === "fit" && step.status !== "completed")?.error ||
              confirmed.warnings.find((line) => line.startsWith("No compatible fit dataset"));
            hub.opticalRun = { dataset: state.currentDataset, results: opticalResults, trials, fitIssue };
            const selected = message.standardVariants.find((row) => row.id === message.standardSelection);
            const calculation = selected && steps[selected.step].result;
            presentHubOpticalResult(opticalResults.includes(calculation) ? calculation : opticalResults[0]);
          }
          if (message.checkpoints.length) {
            const link = document.createElement("button");
            link.type = "button";
            link.textContent = tr("open_trace");
            link.onclick = () => showPage("trace");
            $("opticalSummary").prepend(link);
            if (!opticalResults.length)
              $("opticalSummary").replaceChildren(tr("workflow_paused") + " ", link);
          }
        } else if (
          first?.action === "alpha" &&
          $("alphaNotation")?.value === first.input.notation &&
          completed
        ) {
          state.alphaDecay.last = completed;
          renderAlphaDecayResult(completed);
        } else if (decay && $("betaNotation")?.value === first.input.notation && completed) {
          state.betaDecay.last = completed;
          renderBetaResult(completed);
        }
        return;
      }
      if (["failed", "cancelled"].includes(job.status))
        throw new Error(job.error || job.message || job.status);
      await new Promise((resolve) => setTimeout(resolve, 600));
    }
    if (generation === hub.generation)
      throw new Error(tr("execution_wait_expired_the_job_remains_available"));
  } catch (error) {
    if (generation === hub.generation) {
      message.planError = error.message;
      if (ownedJob && lastStatus !== "cancelled") message.planStatus = "failed";
      if (continuation && !message.plan.job_id) message.planDismissed = true;
      if (opticalPlan && ownedJob && !message.planSuperseded && hub.presentedPlanJob === ownedJob) {
        updateAgentProgress({ status: lastStatus === "cancelled" ? "cancelled" : "failed" });
        $("opticalSummary").textContent = lastStatus === "cancelled" ? tr("workflow_stopped") : error.message;
      }
    }
  } finally {
    if (ownedJob && state.activeOpticalJob === ownedJob) {
      state.activeOpticalJob = null;
      updateScientificFitAvailability();
    }
    confirmingHubPlans.delete(message);
    if (generation === hub.generation) {
      saveHubMessages();
      renderHubMessages();
    }
  }
}

export { confirmHubPlan, confirmingHubPlans, discardHubPlan, hubPlanRequest, resumeHubCheckpoint };
