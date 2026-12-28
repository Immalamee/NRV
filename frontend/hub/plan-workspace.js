import { state } from "../core/state.js";
import { $, localizedText, num, setExactField, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { hubResearchState } from "../hub-research.js";
import { scientificLabel } from "../charts/interaction.js";
import { renderCurrentDatasetState, syncWorkspaceFields } from "../experiments/workspace.js";
import { updateElasticContext } from "../optical/workflow.js";
import { renderCalculatorFields } from "../optical/calculators.js";
import { renderOpticalResult } from "../optical/results.js";
import { applyOpticalPayloadToCalculator, opticalInputMap } from "../optical/trials.js";
import { hubMessageNodes, renderHubMessages, saveHubMessages } from "./messages.js";
import { hubPlanEnergy, hubResultEnergy } from "./plan-data.js";
import { confirmingHubPlans, hubPlanRequest } from "./execution.js";

const hubPlanFrames = new WeakMap();

function getHubPlanFrame(message, key) {
  let frames = hubPlanFrames.get(message);
  if (!frames) {
    frames = new Map();
    hubPlanFrames.set(message, frames);
  }
  const cacheKey = JSON.stringify([message.plan.id, message.plan.revision, message.plan.job_id, key]);
  if (!frames.has(cacheKey)) {
    const query = new URLSearchParams({ conversation_id: state.hub.conversationId, key });
    if (message.plan.job_id) {
      query.set("job_id", message.plan.job_id);
      query.set("revision", message.plan.revision);
    }
    frames.set(
      cacheKey,
      api(`/hub/plans/${encodeURIComponent(message.plan.id)}/dataset?${query}`).catch((error) => {
        frames.delete(cacheKey);
        throw error;
      }),
    );
  }
  return frames.get(cacheKey);
}

async function optionalPlanFrame(message, key) {
  try {
    return await getHubPlanFrame(message, key);
  } catch (error) {
    if (error.name !== "AbortError") console.debug("Загрузка данных плана", error);
    return null;
  }
}

function hubPlanDataset(plan, first = plan.steps.find((step) => step.input)) {
  const steps = first
    ? plan.steps.filter((step) => step.branch === first.branch && step.energy === first.energy)
    : plan.steps;
  const data = steps.find((step) => step.action === "data")?.output;
  const candidates = data?.candidates || [];
  const fit = steps.find((step) => step.action === "fit");
  if (fit?.dataset_key) return { dataset_key: fit.dataset_key };
  const id = fit?.input.dataset_frame_id || first?.input.dataset_frame_id;
  return candidates.find((item) => item.id === id) || (id ? null : data?.selected || null);
}

function renderHubOpticalTabs(result) {
  $("opticalResultView")?.remove();
  const run = state.hub.opticalRun;
  if (!run?.results.includes(result)) return;
  const controls = document.createElement("div");
  controls.className = "es-result-switch";
  controls.id = "opticalResultView";
  if (run.results.length > 1) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", tr("results_curve"));
    run.results.forEach((calculation, index) => {
      const label = calculation.fit
        ? tr("plan_workspace_fitted_calculation")
        : tr("plan_workspace_initial_calculation");
      const energy = hubResultEnergy(calculation.input.energy_mev, calculation.input.energy_frame);
      select.add(
        new Option(label + (energy ? ", " + energy : ""), String(index), false, calculation === result),
      );
    });
    select.addEventListener("change", () => presentHubOpticalResult(run.results[Number(select.value)]));
    controls.append(select);
  }
  if (result.solver_comparison?.compared) {
    const solvers = document.createElement("button");
    solvers.type = "button";
    solvers.textContent = tr("solver_agent_compare");
    solvers.addEventListener("click", () => {
      const panel = $("solverComparisonPanel");
      panel.open = true;
      panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    controls.append(solvers);
  }
  if (controls.childElementCount) $("opticalCrossChart").before(controls);
  if (run.fitIssue) {
    const notice = document.createElement("p");
    notice.className = "notice";
    notice.textContent = localizedText(run.fitIssue);
    $("opticalSummary").append(notice);
  }
}

function presentHubOpticalResult(result) {
  const values = result.input;
  $("wsProjectile").value = values.projectile;
  $("wsTarget").value = values.target;
  setExactField("wsEnergy", values.energy_mev);
  $("wsEnergyFrame").value = values.energy_frame;
  const parameters = result.adaptive_final_parameters || (result.fit?.accepted ? result.fit.parameters : {});
  const previous = $("solverMode").value;
  applyOpticalPayloadToCalculator({ ...values, ...parameters }, { preview: false, exact: true });
  if (!values.external_calculator && previous !== $("solverMode").value) renderCalculatorFields();
  syncWorkspaceFields();
  updateElasticContext();
  renderCurrentDatasetState();
  state.opticalResult = result;
  renderOpticalResult(result);
}

async function openHubPlanDataset(message, button) {
  const hub = state.hub,
    generation = hub.generation;
  const cache = hubResearchState(message),
    planId = message.plan.id,
    preview = Symbol();
  cache.preview = preview;
  const label = button.textContent;
  button.disabled = true;
  button.textContent = tr("plan_workspace_opening");
  try {
    const frame = await getHubPlanFrame(message, button.dataset.datasetKey);
    if (generation !== hub.generation || message.plan.id !== planId || cache.preview !== preview) return;
    const previous = hubMessageNodes.get(message)?.node.querySelector("details[data-hub-frame]");
    if (previous) previous.open = true;
    message.data = { ...message.data, datasets: [frame] };
    renderHubMessages();
    hubMessageNodes
      .get(message)
      ?.node.querySelector("details[data-hub-frame]")
      ?.querySelector("summary")
      ?.scrollIntoView({ block: "nearest", behavior: "instant" });
    saveHubMessages();
  } catch (error) {
    if (generation === hub.generation) toast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

function hubPotentialSnapshot() {
  const excluded = /^(solver_mode|lcut|lmax|rmax|radial_step|output_angle)/;
  return Object.fromEntries(
    Object.entries(opticalInputMap())
      .filter(([key, id]) => !excluded.test(key) && val(id) !== "")
      .map(([key, id]) => [key, key.endsWith("_form") ? val(id) : num(id)]),
  );
}

function describeHubPlanRevision(message, previous, next) {
  if (!previous || next.revises !== previous.id || previous.branches || next.branches) return;
  const reaction = (plan) => {
    const notation = [plan.projectile, plan.target].filter(Boolean).join(" + ");
    return typeof scientificLabel === "function" ? scientificLabel(notation) : notation;
  };
  const before = reaction(previous),
    after = reaction(next);
  if (before && after && before !== after) message.planReactionChange = before + " / " + after;
  if (
    previous.frame === next.frame &&
    previous.energies?.length === 1 &&
    next.energies?.length === 1 &&
    previous.energies[0] !== next.energies[0]
  ) {
    message.planEnergyChange = previous.energies[0] + " / " + hubPlanEnergy(next.energies, next.frame);
  }
}

async function editHubReaction(message, editor) {
  const hub = state.hub;
  const alert = editor.querySelector("[role=alert]");
  if (hub.activeRequest || confirmingHubPlans.has(message)) {
    alert.textContent = tr("plan_workspace_wait_for_the_current_action_to");
    return;
  }
  const values = Object.fromEntries(new FormData(editor));
  const energies = values.energies.trim()
    ? values.energies
        .trim()
        .split(/[;\s]+/)
        .map((value) => Number(value.replace(",", ".")))
    : [];
  if (
    (!message.plan.standard && !energies.length) ||
    energies.length > 5 ||
    energies.some((value) => !Number.isFinite(value) || value <= 0)
  ) {
    alert.textContent = tr("plan_workspace_enter_one_to_five_positive_energies");
    return;
  }
  const plan = message.plan;
  const request = { controller: new AbortController(), generation: hub.generation };
  hub.activeRequest = request;
  $("hubSend").disabled = true;
  editor.querySelector("fieldset").disabled = true;
  alert.textContent = tr("plan_workspace_updating_the_plan");
  try {
    const { plan: next } = await hubPlanRequest(
      plan,
      "reaction",
      {
        projectile: values.projectile.trim(),
        target: values.target.trim(),
        channel: values.channel || plan.channel || null,
        energies,
        frame: values.frame,
      },
      request.controller.signal,
    );
    if (hub.activeRequest !== request) return;
    let updated = message;
    if (plan.standard && plan.job_id) {
      message.planSuperseded = true;
      updated = { role: "assistant", content: message.content };
      hub.messages.push(updated);
    }
    delete updated.planReactionChange;
    delete updated.planEnergyChange;
    describeHubPlanRevision(updated, plan, next);
    Object.assign(updated, {
      plan: next,
      planOpenStep: next.standard ? undefined : "",
      planError: null,
      planSnapshot: next.uses_workspace ? message.planSnapshot : undefined,
    });
    delete updated.standardDatasetKey;
    saveHubMessages();
    renderHubMessages({ scrollToEnd: updated !== message });
    const card = $("hubMessages").querySelector(`[data-hub-index="${hub.messages.indexOf(updated)}"]`);
    card
      ?.querySelector('[data-hub-action="confirm-plan"],[data-hub-action="edit-plan"]')
      ?.focus({ preventScroll: true });
  } catch (error) {
    if (hub.activeRequest === request) {
      alert.textContent = error.message.startsWith("Enter a valid")
        ? tr("plan_workspace_check_the_nuclide_notation_for_example")
        : tr("plan_workspace_could_not_update_the_plan_check");
    }
  } finally {
    if (hub.activeRequest === request) {
      hub.activeRequest = null;
      $("hubSend").disabled = false;
      editor.querySelector("fieldset").disabled = false;
    }
  }
}

export {
  describeHubPlanRevision,
  editHubReaction,
  getHubPlanFrame,
  hubPlanDataset,
  hubPotentialSnapshot,
  openHubPlanDataset,
  optionalPlanFrame,
  presentHubOpticalResult,
  renderHubOpticalTabs,
};
