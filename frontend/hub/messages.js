import { state } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { tr } from "../core/language.js";
import { nrvHubRenderingAvailable, nrvRenderHubAnswer } from "../hub-chat-renderer.js";
import {
  bindHubPlanDatasetViews,
  clearHubOmpPreview,
  clearHubPlanDatasetCharts,
  paintHubResearch,
  showHubPlanOmpPreview,
} from "../hub-research.js";
import { bindChartExpansion } from "../charts/export.js";
import { fmt } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import { pointUncertainty } from "../experiments/search.js";
import { hubResultEnergy } from "./plan-data.js";
import { hubResearchHtml, hubResearchSelected } from "./research-view.js";
import { hubPlanHtml } from "./plan-editor.js";

function hubRetainedMessages(messages) {
  const visible = messages.filter((message) => message && !message.pending && message.kind !== "greeting");
  const recent = visible.slice(-20);
  return visible.filter(
    (message) =>
      recent.includes(message) || message.checkpoints?.some((checkpoint) => !checkpoint.resumedJob),
  );
}

function restoreHubMessages() {
  try {
    state.hub.conversationId = sessionStorage.getItem("nrv_hub_conversation") || crypto.randomUUID();
    sessionStorage.setItem("nrv_hub_conversation", state.hub.conversationId);
    const parsed = JSON.parse(sessionStorage.getItem("nrv_hub_messages") || "[]");
    if (Array.isArray(parsed)) state.hub.messages = hubRetainedMessages(parsed);
  } catch (error) {
    console.debug("Чтение истории", error);
  }
}

function saveHubMessages() {
  try {
    if (state.hub.messages.length)
      sessionStorage.setItem("nrv_hub_messages", JSON.stringify(hubRetainedMessages(state.hub.messages)));
    else sessionStorage.removeItem("nrv_hub_messages");
  } catch (error) {
    console.debug("Сохранение истории", error);
  }
  state.hub.conversationId ||= crypto.randomUUID();
}

function hubDatasets(message) {
  if (message.plan?.standard) return [];
  return message.data?.datasets || message.data?.exfor?.dataset_frames || [];
}

const hubMessageNodes = new WeakMap();

window.addEventListener("nrv-hub-renderer-fallback", () => renderHubMessages());

function renderHubMessages({ scrollToEnd = false } = {}) {
  const root = $("hubMessages");
  if (!root) return;
  root.querySelector(".hub-chat-empty")?.remove();
  const top = root.scrollTop;
  const follow = scrollToEnd || root.scrollHeight - root.clientHeight - top < 24;
  const richAvailable = nrvHubRenderingAvailable?.();
  state.hub.messages.forEach((m, i) => {
    let entry = hubMessageNodes.get(m);
    if (!entry) {
      entry = { node: document.createElement("div"), signature: null };
      hubMessageNodes.set(m, entry);
    }
    const node = entry.node;
    node.className = "hub-msg " + (m.role === "user" ? "user" : "assistant");
    node.dataset.hubIndex = i;
    if (root.children[i] !== node) root.insertBefore(node, root.children[i] || null);
    const signature = JSON.stringify([state.lang, i, m, richAvailable]);
    if (entry.signature === signature) return;
    const focused = document.activeElement;
    const focusedStep = node.contains(focused)
      ? focused.closest("[data-plan-step]")?.dataset.planStep
      : undefined;
    const focusInsideDetails = node.contains(focused) && focused.closest(".hub-plan-step-body");
    const planDetails = [...node.querySelectorAll("details:not([data-hub-frame])")].map((card) => card.open);
    const frameDetails = new Map(
      [...node.querySelectorAll("details[data-hub-frame]")].map((card) => [card.dataset.hubFrame, card.open]),
    );
    clearHubOmpPreview(node.querySelector(".hub-omp-inline"));
    clearHubPlanDatasetCharts(node);
    node.innerHTML = hubMessageHtml(m, i);
    if (focusedStep !== undefined || focusInsideDetails) {
      const key = focusedStep ?? m.planOpenStep;
      node.querySelector(`[data-plan-step="${CSS.escape(key || "")}"]`)?.focus({ preventScroll: true });
    }
    entry.signature = signature;
    node.querySelectorAll("details:not([data-hub-frame])").forEach((card, j) => {
      if (planDetails[j] !== undefined) card.open = planDetails[j];
    });
    node.querySelectorAll("details[data-hub-frame]").forEach((card) => {
      if (frameDetails.has(card.dataset.hubFrame)) card.open = frameDetails.get(card.dataset.hubFrame);
    });
    if (m.standardVariants?.length) void paintHubResearch(m, node, i);
    bindHubPlanDatasetViews(m, node);
    const ompView = node.querySelector(".hub-omp-view");
    if (ompView) showHubPlanOmpPreview(m, ompView);
    hubDatasets(m).forEach((frame, j) => {
      const id = "hubDataset" + i + "_" + j;
      const chart = $(id);
      chart.dataset.renderSize = chart.clientWidth + ":" + chart.clientHeight;
      const points = frame.points || [];
      drawCrossSection(
        id,
        points.map((p) => p.angle_deg),
        points.map((p) => p.value),
        points.map(pointUncertainty),
        [],
        [],
        { yLabel: frame.y_unit, xLabel: "θ_" + (frame.angle_frame || "unknown") + ", deg" },
      );
    });
  });
  while (root.children.length > state.hub.messages.length) {
    clearHubOmpPreview(root.lastElementChild.querySelector(".hub-omp-inline"));
    clearHubPlanDatasetCharts(root.lastElementChild);
    root.lastElementChild.remove();
  }
  if (!state.hub.messages.length) root.innerHTML = `<p class="hub-chat-empty">${esc(tr("hub_greeting"))}</p>`;
  root.scrollTop = follow ? root.scrollHeight : top;
  bindChartExpansion();
}

function hubElapsedLabel(ms) {
  const ru = state.lang === "ru",
    number = new Intl.NumberFormat(ru ? "ru-RU" : "en", { maximumFractionDigits: 1 });
  const minutes = Math.floor(ms / 60000);
  return (
    (ru ? "Время ответа модели: " : "Model response time: ") +
    (minutes
      ? minutes +
        (ru ? " мин " : " min ") +
        String(Math.floor(ms / 1000) % 60).padStart(2, "0") +
        (ru ? " с" : " s")
      : number.format(ms / 1000) + (ru ? " с" : " s"))
  );
}

function hubMessageHtml(m, index) {
  const ru = state.lang === "ru";
  if (m.pending) {
    const tasks = {
      experiment: tr("messages_checking_measurements"),
      omp: tr("messages_comparing_potentials"),
      fit: tr("messages_checking_fit_attempts"),
      physical: tr("messages_checking_physical_probes"),
    };
    const progress = m.researchProgress
      ?.map((key) => tasks[key])
      .filter(Boolean)
      .join(". ");
    return (
      '<span class="hub-thinking" role="status">' + esc(progress || (ru ? "Думаю…" : "Thinking…")) + "</span>"
    );
  }
  const text = m.plan?.standard ? "" : m.kind === "greeting" ? tr("hub_greeting") : m.content || "";
  const rich =
    m.role === "assistant" && !m.error && m.kind !== "greeting" && typeof nrvRenderHubAnswer === "function";
  const duration = m.modelElapsedMs;
  const timing =
    m.role === "assistant" && Number.isFinite(duration) && duration >= 0
      ? '<div class="hub-response-time">' +
        esc(hubElapsedLabel(duration)) +
        '</div><hr class="hub-response-divider">'
      : "";
  let actions = "";
  if (m.calculationJob && !m.plan) {
    actions = hubResearchHtml(m, index);
    if (hubResearchSelected(m))
      actions += `<div class="hub-msg-actions"><button type="button" data-hub-action="research-calculator">${esc(tr("plan_editor_open_in_calculator"))}</button></div>`;
  } else if (m.route?.id && !(m.plan?.job_id && m.calculationJob)) {
    actions =
      '<div class="hub-msg-actions"><button type="button" data-hub-action="section">' +
      esc(tr("hub_open_section")) +
      ": " +
      esc(m.route.title || m.route.id) +
      "</button>" +
      (m.reaction
        ? '<button type="button" data-hub-action="reaction">' + esc(tr("hub_use_reaction")) + "</button>"
        : "") +
      "</div>";
  }
  if (m.notation)
    actions +=
      '<div class="hub-msg-actions"><button type="button" data-hub-action="nuclide">' +
      (ru ? "Открыть карточку" : "Open nuclide card") +
      "</button></div>";
  const tables = hubDatasets(m)
    .map(
      (f, j) =>
        `<details open data-hub-frame="${esc(f.id || j)}">
    <summary>${esc([f.source_id || f.id, hubResultEnergy(f.energy_mev, f.energy_frame)].filter(Boolean).join(", "))}</summary>
    <div class="hub-data-view">
      <div class="chart" id="hubDataset${index}_${j}"></div>
      <div class="hub-data-table" tabindex="0" aria-label="${esc(tr("hub_research_points_and_uncertainties"))}">
        <table><thead><tr><th scope="col">θ, °</th>` +
        `<th scope="col">${esc(f.y_unit)}</th><th scope="col">±</th></tr></thead>
          <tbody>${(f.points || [])
            .map(
              (p) =>
                `<tr><td>${esc(fmt(p.angle_deg))}</td><td>${esc(fmt(p.value))}</td><td>${esc(fmt(pointUncertainty(p)))}</td></tr>`,
            )
            .join("")}</tbody></table>
      </div>
    </div>
    ${
      m.plan?.standard
        ? ""
        : `<button type="button" class="hub-soft-btn" data-hub-action="dataset" data-hub-dataset="${j}">${ru ? "Использовать в расчёте" : "Use in calculation"}</button>`
    }
  </details>`,
    )
    .join("");
  const error = m.jobError ? '<div class="notice">' + esc(m.jobError) + "</div>" : "";
  const table = m.researchTable;
  const researchTable = table?.rows?.length
    ? '<div class="hub-research-table"><table><thead><tr>' +
      table.columns.map((cell) => '<th scope="col">' + esc(cell) + "</th>").join("") +
      "</tr></thead><tbody>" +
      table.rows
        .map((row) => "<tr>" + row.map((cell) => "<td>" + esc(cell) + "</td>").join("") + "</tr>")
        .join("") +
      "</tbody></table></div>"
    : "";
  return (
    timing +
    '<div class="hub-answer' +
    (rich ? " hub-answer--rich" : "") +
    '">' +
    (rich ? nrvRenderHubAnswer(text) : esc(text)) +
    "</div>" +
    researchTable +
    error +
    (m.plan?.standard ? actions + hubPlanHtml(m, index) + tables : tables + actions + hubPlanHtml(m, index))
  );
}

export { hubDatasets, hubMessageNodes, renderHubMessages, restoreHubMessages, saveHubMessages };
