import { presentHubOpticalResult } from "../hub/plan-workspace.js";
import { showPage } from "../core/navigation.js";
import { datasetById } from "../experiments/datasets.js";
import { applyWorkspace, setCurrentDatasetLocal } from "../experiments/workspace.js";
import { serverSession, state } from "../core/state.js";
import { $, esc, localizedText, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";
import { consumeWorkflow, updateWorkflowStatus } from "../optical/workflow.js";
import { cancelOpticalJob, opticalInputSnapshot } from "../optical/jobs.js";
import { updateScientificFitAvailability } from "../optical/availability.js";
import { resumeHubCheckpoint } from "../hub/execution.js";

function renderTrace() {
  const root = $("traceList");
  if (!state.trace.length) {
    root.className = "trace-list empty";
    root.textContent = tr("no_trace");
    $("traceInspector").textContent = tr("select_stage");
    return;
  }
  root.className = "trace-list";
  root.innerHTML = state.trace
    .map(
      (t, i) =>
        `<div class="trace-card" data-click="inspectTrace" data-arg="${i}">` +
        `<header><h3>${i + 1}. ${esc(t.title || t.id || t.step)}</h3>` +
        `<span class="status-${esc(t.status)}">${esc(t.status)}</span></header>` +
        `<p>${esc(localizedText(t.decision || t.detail || ""))}</p>` +
        `<div class="muted">${esc(tr("editable"))}: ${esc((t.editable_fields || []).join(", ") || "-")}</div></div>`,
    )
    .join("");
  if (state.selectedTrace === null || state.selectedTrace >= state.trace.length) inspectTrace(0);
  else inspectTrace(state.selectedTrace);
}

function traceDecisionHtml(t) {
  const artifact = state.workflow?.artifacts?.[t.id];
  return (
    `<h3>${esc(t.title || t.id || "")}</h3><p>${esc(localizedText(t.decision || t.detail || ""))}</p>` +
    `<div class="trace-section"><b>${esc(tr("source_audit"))}</b>` +
    `<pre>${esc(
      JSON.stringify(
        {
          decision_code: t.decision_code,
          evidence: t.evidence,
          inputs: t.inputs,
          output_summary: t.output_summary,
          alternatives: t.alternatives,
          editable_fields: t.editable_fields,
        },
        null,
        2,
      ),
    )}</pre></div>${
      artifact
        ? `<details><summary>${esc(tr("stage_artifact"))}</summary><pre>${esc(JSON.stringify(artifact, null, 2))}</pre></details>`
        : ""
    }`
  );
}

function traceToolsHtml(t) {
  const events = t.tool_events || [];
  if (!events.length) return `<div class="notice">${esc(tr("no_tool_calls"))}</div>`;
  return (
    `<h3>${esc(tr("tool_calls"))}</h3>` +
    events
      .map(
        (e, i) =>
          `<details open><summary>${i + 1}. ${esc(e.service || e.name || "tool")} · ${fmt(e.duration_seconds)} s</summary>` +
          `<pre>${esc(JSON.stringify(e, null, 2))}</pre></details>`,
      )
      .join("")
  );
}

function suggestedIntervention(stage) {
  const inputs = state.workflow?.inputs || {};
  const checkpointFields = [
    "source_mode",
    "candidate_id",
    "solver_mode",
    "candidate_limit",
    "fit_engine",
    "fit_strategy",
    "fit_kernel",
    "fit_budget_calls",
    "fit_policy",
    "uncertainty_policy",
    "legacy_fit_steps",
    "legacy_fit_accuracy",
    "fit_max_steps",
    "fit_stop_relative",
    "max_parameter_change",
    "fit_parameter_sets",
    "limit_parameter_drift",
    "agent_parameter_control",
  ];
  return Object.fromEntries(
    (stage.editable_fields || [])
      .filter(
        (field) =>
          inputs[field] !== undefined &&
          (!state.workflow?.hub_checkpoint || checkpointFields.includes(field)),
      )
      .map((field) => [field, inputs[field]]),
  );
}

function inspectTrace(index) {
  state.selectedTrace = index;
  document
    .querySelectorAll("#traceList .trace-card")
    .forEach((el, i) => el.classList.toggle("active", i === index));
  const t = state.trace[index];
  if (!t) return;
  $("selectedStageId").textContent = t.id || t.step || "-";
  if (state.traceView === "decision") $("traceInspector").innerHTML = traceDecisionHtml(t);
  else if (state.traceView === "tools") $("traceInspector").innerHTML = traceToolsHtml(t);
  else
    $("traceInspector").innerHTML =
      `<pre>${esc(JSON.stringify({ ...t, artifact: state.workflow?.artifacts?.[t.id] }, null, 2))}</pre>`;
  if ($("interventionJson") && !$("interventionJson").dataset.touched)
    $("interventionJson").value = JSON.stringify(suggestedIntervention(t), null, 2);
}

function setTraceView(view) {
  state.traceView = view;
  document
    .querySelectorAll("[data-trace-view]")
    .forEach((x) => x.classList.toggle("active", x.dataset.traceView === view));
  if (state.selectedTrace !== null) inspectTrace(state.selectedTrace);
}

function clearIntervention() {
  $("interventionJson").value = "{}";
  $("interventionJson").dataset.touched = "";
}

function chatCheckpoints() {
  return state.hub.messages.flatMap((message) =>
    (message.checkpoints || [])
      .filter((checkpoint) => !checkpoint.resumedJob)
      .map((checkpoint) => ({ message, checkpoint })),
  );
}

function checkpointLabel(checkpoint) {
  return (
    [checkpoint.projectile, checkpoint.target].join(" + ") +
    ` · ${checkpoint.energy} MeV ${checkpoint.frame?.toUpperCase() || ""} · ${tr("checkpoint_" + checkpoint.stage)}`
  );
}

async function loadSavedWorkflows() {
  const select = $("savedWorkflow");
  const selected = state.workflowId || select.value;
  try {
    const { items } = await api("/optical/workflows?limit=50");
    const checkpoints = chatCheckpoints();
    const ids = new Set(checkpoints.map(({ checkpoint }) => checkpoint.id));
    const entries = checkpoints.map(({ checkpoint }) => [checkpoint.id, checkpointLabel(checkpoint)]);
    for (const workflow of items || []) {
      if (ids.has(workflow.workflow_id) || workflow.hub_checkpoint) continue;
      const { projectile, target, energy_mev } = workflow.inputs || {};
      entries.push([
        workflow.workflow_id,
        `${projectile || "?"} + ${target || "?"} · ${energy_mev ?? "?"} MeV · ${workflow.workflow_id}`,
      ]);
    }
    if (serverSession) {
      const jobs = await api("/jobs?limit=100");
      for (const job of jobs.items) {
        if (job.kind === "optical_calculation" && job.status === "completed")
          entries.push([job.id, job.title + " · " + new Date(job.created_at * 1000).toLocaleString()]);
      }
    }
    select.replaceChildren(
      new Option(tr("select_workflow"), ""),
      ...entries.map(([id, label]) => new Option(label, id)),
    );
    if (entries.some(([id]) => id === selected)) select.value = selected;
  } catch (error) {
    $("traceRunStatus").textContent = error.message;
  }
}

async function openSavedWorkflow(id) {
  state.workflow = null;
  state.workflowId = null;
  state.trace = [];
  state.selectedTrace = null;
  updateWorkflowStatus(null);
  renderTrace();
  clearIntervention();
  if (!id) return;
  $("traceRunStatus").textContent = "";
  try {
    const revision = state.opticalInputRevision;
    if (serverSession && id.startsWith("JOB-")) {
      const { result } = await api("/jobs/" + encodeURIComponent(id));
      if (
        $("savedWorkflow").value !== id ||
        revision !== state.opticalInputRevision ||
        state.activeOpticalJob
      )
        return;
      setCurrentDatasetLocal(datasetById(result.input.dataset_frame_id) || null, {
        syncSystem: false,
        renderCharts: false,
        preview: false,
      });
      showPage("optical");
      presentHubOpticalResult(result);
      await applyWorkspace({ quiet: true });
      return;
    }
    const workflow = await api(`/optical/workflows/${encodeURIComponent(id)}`);
    if ($("savedWorkflow").value !== id) return;
    if (workflow.workflow_id !== id) throw Error(tr("controls_calculation_failed"));
    if (
      workflow.status === "completed" &&
      workflow.final_calculation?.smart_fit &&
      revision === state.opticalInputRevision &&
      !state.activeOpticalJob &&
      !state.opticalSubmitting
    ) {
      consumeWorkflow(workflow);
      return;
    }
    state.workflow = workflow;
    state.workflowId = id;
    state.trace = workflow.execution_trace || [];
    state.selectedTrace = null;
    updateWorkflowStatus(workflow);
    renderTrace();
    clearIntervention();
  } catch (error) {
    $("traceRunStatus").textContent = error.message;
  }
}

async function resumeCurrentWorkflow() {
  const pending = chatCheckpoints().find(({ checkpoint }) => checkpoint.id === state.workflowId);
  if (pending) return resumeHubCheckpoint(pending.message, pending.checkpoint);
  return runSavedWorkflow();
}

async function resumeFromSelectedStage() {
  const stage = state.trace[state.selectedTrace];
  if (!stage || !["experiment", "global_omp", "baseline", "fit"].includes(stage.id))
    return toast(tr("select_stage"));
  let changes;
  try {
    changes = JSON.parse(val("interventionJson") || "{}");
    if (!changes || Array.isArray(changes) || typeof changes !== "object")
      throw new Error(tr("invalid_intervention"));
    if (Object.keys(changes).some((field) => !(stage.editable_fields || []).includes(field)))
      throw new Error(tr("invalid_intervention"));
  } catch (error) {
    return toast(error.message);
  }
  if (state.workflow?.hub_checkpoint) {
    const pending = chatCheckpoints().find(({ checkpoint }) => checkpoint.id === state.workflowId);
    if (!pending) return toast(tr("resume_confirmed_chat"));
    return resumeHubCheckpoint(pending.message, pending.checkpoint, {
      stage: stage.id,
      interventions: changes,
    });
  }
  if (!window.confirm(tr("confirm_resume"))) return;
  return runSavedWorkflow(stage.id, changes);
}

async function runSavedWorkflow(stage, interventions = {}) {
  const workflow = state.workflow;
  if (!workflow?.workflow_id) return toast(tr("no_workflow"));
  if (workflow.hub_checkpoint) return toast(tr("resume_confirmed_chat"));
  if (state.opticalSubmitting || state.managedAgentSubmitting || state.activeOpticalJob)
    return toast(tr("workflow_running"));
  state.managedAgentSubmitting = true;
  updateScientificFitAvailability();
  const status = $("traceRunStatus");
  const external = Boolean(workflow.inputs?.external_calculator);
  const snapshot = external ? opticalInputSnapshot() : null;
  let jobId = null;
  try {
    status.textContent = tr("workflow_running");
    const request = {
      ...workflow.inputs,
      locale: state.lang,
      stop_after_stage: null,
      save_state: true,
      resume_from_stage: stage || null,
      interventions,
    };
    const job = await api("/jobs", {
      method: "POST",
      body: JSON.stringify({
        kind: "workflow_resume",
        payload: { workflow_id: workflow.workflow_id, request },
      }),
    });
    jobId = state.activeOpticalJob = job.id;
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = tr("cancel_run");
    cancel.onclick = () => cancelOpticalJob(jobId);
    const label = document.createElement("span");
    status.replaceChildren(label, cancel);
    const deadline = Date.now() + 15 * 60 * 1000;
    while (Date.now() < deadline) {
      const summary = await api(`/jobs/${encodeURIComponent(jobId)}?summary=true`);
      label.textContent = `${tr("workflow_running")} · ${summary.progress || 0}% `;
      if (summary.status === "completed") {
        const result = (await api(`/jobs/${encodeURIComponent(jobId)}`)).result;
        if (
          state.workflowId === workflow.workflow_id &&
          state.cancelledOpticalJob !== jobId &&
          (!external || snapshot === opticalInputSnapshot())
        ) {
          consumeWorkflow(result);
          clearIntervention();
        }
        status.textContent = tr("workflow_resumed");
        return;
      }
      if (["cancelled", "failed"].includes(summary.status)) {
        if (summary.status === "cancelled") {
          status.textContent = tr("workflow_stopped");
          return;
        }
        throw new Error(summary.error || summary.message);
      }
      await new Promise((resolve) => setTimeout(resolve, 600));
    }
    await cancelOpticalJob(jobId);
    throw new Error(tr("workflow_timeout"));
  } catch (error) {
    status.textContent = error.message;
  } finally {
    if (state.activeOpticalJob === jobId) state.activeOpticalJob = null;
    state.managedAgentSubmitting = false;
    updateScientificFitAvailability();
  }
}

function downloadTrace() {
  const blob = new Blob([JSON.stringify(state.trace, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "nrv-agent-trace.json";
  a.click();
  URL.revokeObjectURL(a.href);
}

export {
  chatCheckpoints,
  checkpointLabel,
  clearIntervention,
  downloadTrace,
  inspectTrace,
  loadSavedWorkflows,
  openSavedWorkflow,
  renderTrace,
  resumeCurrentWorkflow,
  resumeFromSelectedStage,
  setTraceView,
};
