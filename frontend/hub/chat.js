import { state } from "../core/state.js";
import { $, setOpticalField, toast } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { selectHubResearchVariant } from "../hub-research.js";
import { particleText } from "../experiments/datasets.js";
import {
  refreshDatasetSelector,
  renderCurrentDatasetState,
  setCurrentDatasetLocal,
  syncWorkspaceFields,
} from "../experiments/workspace.js";
import { scheduleInitialPotential } from "../optical/parameters.js";
import { fittingPreferences } from "../optical/request.js";
import { cancelOpticalJob } from "../optical/jobs.js";
import { renderOpticalResult } from "../optical/results.js";
import { hubDatasets, hubMessageNodes, renderHubMessages, saveHubMessages } from "./messages.js";
import {
  describeHubPlanRevision,
  optionalPlanFrame,
  hubPlanDataset,
  hubPotentialSnapshot,
} from "./plan-workspace.js";
import { openHubSection } from "./sections.js";

function hubWorkspaceContext() {
  return {
    projectile: $("wsProjectile")?.value || null,
    target: $("wsTarget")?.value || null,
    energy_mev: Number($("wsEnergy")?.value) || null,
    energy_frame: $("wsEnergyFrame")?.value || null,
    dataset_id: $("wsDataset")?.value || null,
  };
}

function renderHubStatus() {
  const status = $("hubRouterStatus");
  if (status) status.textContent = state.hub.upload ? tr("hub_loading") : state.hub.jobStatus || "";
}

function resetHubChat() {
  const hub = state.hub,
    input = $("hubInput");
  if ((hub.messages.length || input.value || hub.upload) && !window.confirm(tr("hub_reset_confirm"))) return;
  hub.generation++;
  const previousId = hub.conversationId;
  hub.conversationId = crypto.randomUUID();
  try {
    sessionStorage.setItem("nrv_hub_conversation", hub.conversationId);
  } catch (error) {
    console.debug("Сохранение диалога", error);
  }
  void api("/hub/plans/close", {
    method: "POST",
    body: JSON.stringify({ conversation_id: previousId }),
  }).catch((error) => {
    if (error.name !== "AbortError") console.debug("Закрытие предыдущего диалога", error);
  });
  hub.activeRequest?.controller.abort();
  hub.upload?.abort();
  hub.activeRequest = null;
  hub.upload = null;
  hub.jobStatus = "";
  hub.lastRoute = null;
  hub.explicitContext = null;
  hub.messages = [];
  input.value = "";
  $("hubAttachment").value = "";
  $("hubFileUnit").value = "";
  $("hubSend").disabled = false;
  $("hubAttach").disabled = false;
  saveHubMessages();
  renderHubStatus();
  renderHubMessages({ scrollToEnd: true });
  input.focus({ preventScroll: true });
}

async function sendHubMessage(override) {
  if (state.hub.activeRequest) return;
  const input = $("hubInput"),
    query = typeof override === "string" ? override : input?.value.trim();
  if (!query) return;
  const message = { role: "assistant", pending: true };
  const request = {
    id: crypto.randomUUID(),
    controller: new AbortController(),
    generation: state.hub.generation,
  };
  const history = state.hub.messages
    .filter((m) => !m.pending && !m.error && !m.plan && m.kind !== "greeting")
    .slice(-8)
    .map(({ role, content }) => ({ role, content }));
  state.hub.activeRequest = request;
  input.value = "";
  state.hub.messages.push({ role: "user", content: query }, message);
  $("hubSend").disabled = true;
  renderHubMessages({ scrollToEnd: true });
  saveHubMessages();
  let progressTimer;
  try {
    const context = { ...state.hub.explicitContext };
    const current = [...state.hub.messages]
      .reverse()
      .find((item) => item.plan && !item.planDismissed && !item.planSuperseded);
    if (current?.plan.standard && !current.plan.job_id) context.standard_draft = true;
    if (current?.plan.standard && current.plan.job_id)
      context.standard_run = {
        plan_id: current.plan.id,
        revision: current.plan.revision,
        job_id: current.plan.job_id,
        variant_id: current.standardSelection,
      };
    const memory = state.hub.messages.findLast((item) => item.researchMemory)?.researchMemory;
    if (memory) context.research_memory = memory;
    if (context.standard_run || context.standard_draft || memory) {
      const progressUrl =
        "/hub/research/progress/" +
        request.id +
        "?" +
        new URLSearchParams({ conversation_id: state.hub.conversationId });
      const poll = async () => {
        if (state.hub.activeRequest !== request || !message.pending) return;
        try {
          const progress = await api(progressUrl, { signal: request.controller.signal });
          if (state.hub.activeRequest !== request || !message.pending) return;
          if (progress.skills?.length && String(progress.skills) !== String(message.researchProgress)) {
            message.researchProgress = progress.skills;
            renderHubMessages();
          }
        } catch (error) {
          console.debug("Обновление диалога", error);
        }
        if (state.hub.activeRequest === request && message.pending) progressTimer = setTimeout(poll, 700);
      };
      progressTimer = setTimeout(poll, 450);
    }
    const usePotential =
      /(?:текущ[\p{L}]*|выбранн[\p{L}]*)\s+(?:потенциал|омп)|(?:current|selected) (?:potential|omp)/iu.test(
        query,
      );
    if (usePotential) {
      const workspace = hubWorkspaceContext();
      Object.assign(context, workspace, { dataset_id: context.dataset_id || workspace.dataset_id });
    }
    if (state.hub.lastRoute?.id) context.last_section = state.hub.lastRoute.id;
    const data = await api("/hub/ask", {
      method: "POST",
      signal: request.controller.signal,
      body: JSON.stringify({
        query,
        history,
        context,
        use_llm: true,
        locale: state.lang,
        conversation_id: state.hub.conversationId,
        request_id: request.id,
        optical_fit_preferences: fittingPreferences(),
        ...(usePotential ? { workspace_potential: hubPotentialSnapshot() } : {}),
      }),
    });
    if (state.hub.activeRequest !== request) return;
    if (data.variant_reference?.variant_id && current?.plan.job_id === data.variant_reference.job_id) {
      selectHubResearchVariant(current, data.variant_reference.variant_id, true);
      requestAnimationFrame(() =>
        hubMessageNodes
          .get(current)
          ?.node.querySelector(".hub-research")
          ?.scrollIntoView({ block: "nearest" }),
      );
    }
    if (data.plan) {
      const previous = [...state.hub.messages].reverse().find((item) => item.plan)?.plan;
      const next = data.plan;
      describeHubPlanRevision(message, previous, next);
      for (const earlier of state.hub.messages) {
        if (earlier.plan && (!earlier.plan.job_id || earlier.plan.standard)) earlier.planSuperseded = true;
      }
    }
    const route = data.section || {};
    state.hub.lastRoute = route;
    delete message.researchProgress;
    Object.assign(message, {
      pending: false,
      content: data.answer || data.message || route.description || tr("hub_open_section"),
      route,
      reaction: data.reaction || null,
      confidence: data.confidence,
      reason: data.reason,
      notation: data.notation,
      data: data.data,
      plan: data.plan,
      planSnapshot: data.plan?.uses_workspace ? JSON.stringify(hubPotentialSnapshot()) : undefined,
      researchMemory: data.research_memory,
      researchTable: data.research_table,
      modelElapsedMs: data.model_answer === true ? data.response_meta?.model_elapsed_ms : undefined,
    });
    const candidate = data.plan && hubPlanDataset(data.plan);
    if (candidate && !data.plan.standard) void optionalPlanFrame(message, candidate.dataset_key);
    saveHubMessages();
    renderHubMessages();
    if (data.job_id) await watchHubCalculation(data.job_id, message, request);
  } catch (e) {
    if (state.hub.activeRequest !== request) return;
    delete message.researchProgress;
    const ru = state.lang === "ru";
    const detail =
      e.name === "AbortError"
        ? ru
          ? "Запрос прерван или истекло время ожидания."
          : "Request cancelled or timed out."
        : e.message;
    if (message.pending) Object.assign(message, { pending: false, error: true, content: detail });
    else message.jobError = detail;
    saveHubMessages();
    renderHubMessages();
  } finally {
    clearTimeout(progressTimer);
    if (state.hub.activeRequest === request) {
      state.hub.activeRequest = null;
      if ($("hubSend")) $("hubSend").disabled = false;
      state.hub.jobStatus = "";
      renderHubStatus();
    }
  }
}

async function watchHubCalculation(id, message, request) {
  state.activeOpticalJob = id;
  const deadline = Date.now() + 15 * 60 * 1000;
  try {
    while (Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      const job = await api(`/jobs/${encodeURIComponent(id)}?summary=true`);
      if (state.hub.generation === request.generation) {
        state.hub.jobStatus = job.message || job.stage || "";
        renderHubStatus();
      }
      if (job.status === "completed") {
        const result = (await api(`/jobs/${encodeURIComponent(id)}`)).result;
        if (state.activeOpticalJob === id) {
          state.opticalResult = result;
          renderOpticalResult(result);
        }
        if (state.hub.generation !== request.generation) return;
        const integral = result.integral_cross_sections || {};
        const m = message;
        m.content +=
          "\n" +
          Object.entries(integral)
            .filter(([k, v]) => typeof v === "number")
            .map(([k, v]) => `${k}: ${v} mb`)
            .join("\n");
        const series = result.series || {};
        m.content +=
          "\n" +
          (series.angles_deg || [])
            .slice(0, 5)
            .map(
              (angle, i) =>
                `θ=${angle}°: ${series.calculated_before?.[i]} ${String(series.observable || "").includes("ratio") ? "1" : "mb/sr"}`,
            )
            .join("\n");
        m.content +=
          "\n" +
          (state.lang === "ru"
            ? "Расчёт готов. Графики доступны в окне упругого рассеяния."
            : "Calculation complete. Plots are available in the optical model.");
        m.route = { id: "elastic", title: state.lang === "ru" ? "Упругое рассеяние" : "Elastic scattering" };
        saveHubMessages();
        renderHubMessages();
        return;
      }
      if (job.status === "failed" || job.status === "cancelled")
        throw new Error(job.error || job.message || job.status);
    }
    if (state.activeOpticalJob === id && state.hub.generation === request.generation)
      await cancelOpticalJob();
    throw new Error("Calculation timed out.");
  } finally {
    if (state.activeOpticalJob === id) state.activeOpticalJob = null;
  }
}

async function uploadHubAttachment(event) {
  const input = event.target,
    file = input.files?.[0];
  input.value = "";
  if (!file || state.hub.upload) return;
  if (file.size > 10 * 1024 * 1024) {
    toast(tr("hub_file_limit"));
    return;
  }
  const controller = new AbortController();
  const generation = state.hub.generation;
  state.hub.upload = controller;
  $("hubAttach").disabled = true;
  renderHubStatus();
  try {
    const form = new FormData(),
      context = state.hub.explicitContext || {};
    form.append("file", file);
    form.append("projectile", context.projectile || "");
    form.append("target", context.target || "");
    if (context.energy_mev) form.append("energy_mev", String(context.energy_mev));
    form.append("unit", $("hubFileUnit").value);
    const data = await api("/hub/upload", { method: "POST", body: form, signal: controller.signal });
    if (state.hub.generation !== generation) return;
    state.hub.messages.push({ role: "user", content: file.name });
    state.hub.messages.push({
      role: "assistant",
      content:
        (state.lang === "ru" ? "Загружено точек: " : "Imported points: ") +
        (data.frame.points || []).length +
        " · " +
        data.frame.y_unit,
      data: { datasets: [data.frame] },
    });
    saveHubMessages();
    renderHubMessages();
  } catch (error) {
    if (state.hub.generation === generation) toast(error.message);
  } finally {
    if (state.hub.upload === controller) {
      state.hub.upload = null;
      $("hubAttach").disabled = false;
      renderHubStatus();
    }
  }
}

async function useHubDataset(index, datasetIndex) {
  const frame = hubDatasets(state.hub.messages[index] || {})[datasetIndex];
  if (!frame) return;
  const generation = state.hub.generation;
  try {
    const saved = await api("/kb/datasets", {
      method: "POST",
      body: JSON.stringify({ frame, source: frame.source || "user_file" }),
    });
    const dataset = saved.record || frame;
    state.datasets = [dataset, ...state.datasets.filter((item) => item.id !== dataset.id)];
    await refreshDatasetSelector();
    if (state.hub.generation !== generation) return;
    setCurrentDatasetLocal(dataset, { syncSystem: true, renderCharts: true });
    state.hub.explicitContext = hubWorkspaceContext();
    openHubSection("elastic");
  } catch (error) {
    toast(error.message);
  }
}

function hubFirst(obj, paths) {
  for (const path of paths) {
    let cur = obj,
      ok = true;
    for (const key of path.split(".")) {
      if (cur && typeof cur === "object" && key in cur) cur = cur[key];
      else {
        ok = false;
        break;
      }
    }
    if (ok && cur !== null && cur !== undefined && cur !== "") return cur;
  }
  return null;
}

function applyHubReaction(index) {
  const r = state.hub.messages[index]?.reaction;
  if (!r) return;
  const p = hubFirst(r, [
      "projectile.normalized",
      "projectile",
      "reaction.projectile",
      "entities.projectile.normalized",
    ]),
    t = hubFirst(r, ["target.normalized", "target", "reaction.target", "entities.target.normalized"]),
    e = Number(hubFirst(r, ["energy_mev", "beam_energy_mev", "reaction.energy_mev", "energy.value"]));
  if (p && $("wsProjectile")) $("wsProjectile").value = particleText(p);
  if (t && $("wsTarget")) $("wsTarget").value = particleText(t);
  if (Number.isFinite(e) && $("wsEnergy")) setOpticalField("wsEnergy", e);
  syncWorkspaceFields();
  scheduleInitialPotential();
  renderCurrentDatasetState();
  state.hub.explicitContext = hubWorkspaceContext();
  toast(tr("workspace_updated"));
}

export {
  applyHubReaction,
  renderHubStatus,
  resetHubChat,
  sendHubMessage,
  uploadHubAttachment,
  useHubDataset,
};
