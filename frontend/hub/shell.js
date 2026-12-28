import { state } from "../core/state.js";
import { $, esc, toast } from "../core/controls.js";
import { api } from "../core/api.js";
import { cancelOpticalJob } from "../optical/jobs.js";
import { showPage } from "../core/navigation.js";
import { toggleLanguage, tr } from "../core/language.js";
import { nrvNuclidePanel } from "../nuclide-panel.js";
import {
  changeHubResearchControl,
  chooseHubResearchDataset,
  confirmHubResearch,
  continueHubResearch,
  openHubResearchCalculator,
  paintHubPlanDataset,
  watchHubResearch,
  showHubPlanOmpPreview,
  updateHubResearchChoice,
} from "../hub-research.js";
import { collapseHubMap, closeHubNuclide, openHubNuclide } from "../nuclides/map.js";
import { openAlphaFromNuclide } from "../decay/alpha.js";
import { openBetaFromNuclide } from "../decay/beta.js";
import { renderHubMessages, restoreHubMessages, saveHubMessages } from "./messages.js";
import { editHubReaction, openHubPlanDataset } from "./plan-workspace.js";
import { confirmHubPlan, discardHubPlan, resumeHubCheckpoint } from "./execution.js";
import {
  applyHubReaction,
  resetHubChat,
  sendHubMessage,
  uploadHubAttachment,
  useHubDataset,
  watchHubCalculation,
} from "./chat.js";
import { loadHubSections, openHubSection } from "./sections.js";

function initMainHub() {
  if ($("hub")) return;
  const tabs = $("tabs");
  if (tabs) {
    const navButton = (id, label, activate) => {
      const button = document.createElement("button");
      button.id = id;
      button.type = "button";
      button.dataset.i18n = label;
      button.textContent = tr(label);
      button.addEventListener("click", activate);
      return button;
    };
    const home = navButton("nrvHomeNavButton", "nav_hub", () => {
      showPage("hub");
      hubBackHome();
    });
    home.dataset.page = "hub";
    const map = navButton("nrvMapNavButton", "hub_map", () => openHubSection("nuclide_map"));
    const alpha = navButton("nrvAlphaNavButton", "nav_alpha_decay", () => openHubSection("alpha_decay"));
    const beta = navButton("nrvBetaNavButton", "nav_beta_decay", () => openHubSection("beta_decay"));
    tabs.prepend(home, map, alpha, beta);
    const sections = navButton("nrvSectionsNavButton", "hub_menu", openHubDrawer);
    sections.setAttribute("aria-controls", "hubDrawer");
    sections.setAttribute("aria-expanded", "false");
    tabs.append(sections);
  }
  const firstPage = document.querySelector(".page"),
    host = firstPage?.parentElement;
  if (!host) return;
  const page = document.createElement("section");
  page.id = "hub";
  page.className = "page";
  page.dataset.view = "home";
  page.innerHTML = hubShellHtml();
  host.insertBefore(page, firstPage);
  const backdrop = document.createElement("div");
  backdrop.id = "hubDrawerBackdrop";
  backdrop.className = "hub-drawer-backdrop";
  backdrop.addEventListener("click", closeHubDrawer);
  document.body.appendChild(backdrop);
  const drawer = document.createElement("aside");
  drawer.id = "hubDrawer";
  drawer.className = "hub-drawer";
  drawer.inert = true;
  drawer.setAttribute("aria-labelledby", "hubDrawerTitle");
  drawer.innerHTML =
    `<div class="hub-drawer-head"><b id="hubDrawerTitle" data-i18n="hub_menu">${esc(tr("hub_menu"))}</b>` +
    `<button class="hub-soft-btn" type="button" data-hub-label="hub_close" aria-label="${esc(tr("hub_close"))}"` +
    ` data-click="closeHubDrawer">×</button></div>` +
    `<div id="hubDrawerScroll" class="hub-drawer-scroll">` +
    `<div class="muted">${esc(tr("hub_loading"))}</div></div>`;
  document.body.appendChild(drawer);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && drawer.classList.contains("open")) closeHubDrawer();
  });
  const tip = document.createElement("div");
  tip.id = "hubTooltip";
  tip.className = "hub-tooltip hidden";
  document.body.appendChild(tip);
  state.hub.cardPanel = nrvNuclidePanel({
    request: api,
    language: () => state.lang,
    changeLanguage: toggleLanguage,
    selectAction: (action, label) =>
      action === "alpha" ? openAlphaFromNuclide(label) : openBetaFromNuclide(label),
  });
  bindHubEvents();
  restoreHubMessages();
  renderHubMessages();
  loadHubSections();
  showPage("hub");
  restoreHubResearch();
}

function restoreHubResearch() {
  for (const message of state.hub.messages) {
    if (message.calculationJob && ["queued", "running"].includes(message.planStatus)) {
      if (!message.plan) void watchHubCalculation(message.calculationJob, message);
      else if (message.calculationJob === message.plan.job_id) void confirmHubPlan(message);
      continue;
    }
    if (!message.plan?.standard) continue;
    if (
      message.plan.job_id &&
      !message.standardVariants &&
      !["failed", "cancelled"].includes(message.planStatus)
    ) {
      void watchHubResearch(message);
    }
  }
}

function hubShellHtml() {
  const backButton =
    `<button class="hub-soft-btn" type="button" data-click="hubBackHome">` +
    `<span aria-hidden="true">‹</span> <span data-i18n="hub_back">${esc(tr("hub_back"))}</span></button>`;
  return (
    `
<div class="hub-shell">
  <header class="hub-toolbar">
    <h1 class="hub-toolbar-title" data-view="home" data-i18n="hub_home">${esc(tr("hub_home"))}</h1>
    <h1 class="hub-toolbar-title" data-view="alpha_decay" data-i18n="nav_alpha_decay">${esc(tr("nav_alpha_decay"))}</h1>
    <h1 class="hub-toolbar-title" data-view="beta_decay" data-i18n="hub_beta_heading">${esc(tr("hub_beta_heading"))}</h1>
    <div class="hub-toolbar-actions">
      <div class="hub-toolbar-back">${backButton}</div>
      <button id="hubNewChat" class="hub-soft-btn" type="button">` +
    `<span aria-hidden="true">＋</span> <span data-i18n="hub_new">${esc(tr("hub_new"))}</span></button>
    </div>
  </header>
  <div id="hubHomeView" class="hub-home"><div class="hub-grid">
    <article class="hub-card hub-chat" aria-label="${esc(tr("hub_chat_label"))}" data-hub-label="hub_chat_label">
      <div id="hubMessages" class="hub-messages" tabindex="0" aria-label="${esc(tr("hub_chat_label"))}"` +
    ` data-hub-label="hub_chat_label"></div>
      <div id="hubRouterStatus" class="hub-chat-status" role="status"></div>
      <div class="hub-composer">
        <textarea id="hubInput" data-hub-label="hub_router" aria-label="${esc(tr("hub_router"))}" data-i18n-placeholder="hub_placeholder"` +
    ` placeholder="${esc(tr("hub_placeholder"))}"></textarea>
        <div class="hub-attachment-tools">
          <select id="hubFileUnit" data-hub-label="hub_units" aria-label="${esc(tr("hub_units"))}">` +
    `<option value="" data-i18n="hub_units_file">${esc(tr("hub_units_file"))}</option>` +
    `<option>mb/sr</option><option>b/sr</option><option>ub/sr</option>` +
    `<option value="1">σ/σR</option></select>
          <button id="hubAttach" class="hub-soft-btn" type="button" data-hub-label="hub_attach"` +
    ` aria-label="${esc(tr("hub_attach"))}">
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"` +
    ` stroke="currentColor" stroke-width="1.7" stroke-linecap="round">` +
    `<path d="M9 15.5l7-7a2.1 2.1 0 0 0-3-3l-8 8a4.2 4.2 0 0 0 6 6l8-8a6.2 6.2 0 0 0-8.8-8.8l-7 7"/></svg>` +
    `<span data-i18n="hub_attach">${esc(tr("hub_attach"))}</span>
          </button>
          <input id="hubAttachment" type="file" accept=".csv,.txt,.json,.xlsx" hidden>
        </div>
        <button id="hubSend" class="hub-primary-btn" type="button" data-i18n="hub_send">${esc(tr("hub_send"))}</button>
      </div>
    </article>
  </div></div>
  <div id="hubStage" class="hub-stage"><div class="hub-stage-head hub-stage-navigation">` +
    `<div class="hub-stage-back">${backButton}</div>` +
    `<div id="hubStageActions"></div></div><div id="hubStageBody" class="hub-stage-body"></div></div>
</div>`
  );
}

function bindHubEvents() {
  $("hubSend").addEventListener("click", sendHubMessage);
  $("hubNewChat").addEventListener("click", resetHubChat);
  $("hubAttach").addEventListener("click", () => $("hubAttachment").click());
  $("hubAttachment").addEventListener("change", uploadHubAttachment);
  const feed = $("hubMessages");
  let follow = true;
  feed.addEventListener(
    "scroll",
    () => {
      follow = feed.scrollHeight - feed.clientHeight - feed.scrollTop < 24;
    },
    { passive: true },
  );
  new ResizeObserver(() => {
    if (follow && feed.clientHeight) feed.scrollTop = feed.scrollHeight;
  }).observe(feed);
  window.visualViewport?.addEventListener("resize", () => {
    const view = window.visualViewport;
    const height =
      view.scale === 1 && view.height < window.innerHeight - 80 ? Math.round(view.height) + "px" : "";
    $("hub").style.setProperty("--hub-visible-height", height);
  });
  feed.addEventListener("change", (event) => {
    const message = state.hub.messages[Number(event.target.closest("[data-hub-index]")?.dataset.hubIndex)];
    if (message?.standardVariants?.length) changeHubResearchControl(message, event.target);
  });
  $("hubMessages")?.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-hub-action]");
    if (!button) return;
    const index = Number(button.closest("[data-hub-index]")?.dataset.hubIndex);
    const message = state.hub.messages[index];
    if (!message) return;
    switch (button.dataset.hubAction) {
      case "section":
        if (/^[a-z0-9_-]+$/i.test(message.route?.id || "")) openHubSection(message.route.id);
        break;
      case "reaction":
        if (message.reaction) applyHubReaction(index);
        break;
      case "nuclide":
        if (typeof message.notation === "string")
          openHubNuclide(message.notation, { preview: message.data?.card_preview, origin: button });
        break;
      case "dataset":
        useHubDataset(index, Number(button.dataset.hubDataset));
        break;
      case "confirm-plan":
        void (message.plan?.standard ? confirmHubResearch(message) : confirmHubPlan(message));
        break;
      case "research-mode":
        void updateHubResearchChoice(message, "mode", { mode: button.dataset.mode });
        break;
      case "research-omp-choice":
        void updateHubResearchChoice(message, "omp-choice", { candidate_id: button.dataset.candidateId });
        break;
      case "research-omp-preview":
        showHubPlanOmpPreview(message, button.closest(".hub-omp-view"), button.dataset.candidateId);
        break;
      case "research-dataset-preview":
        void paintHubPlanDataset(message, button.closest(".hub-dataset-view"), button.dataset.datasetKey);
        break;
      case "research-dataset-choice":
        void chooseHubResearchDataset(message, button);
        break;
      case "research-continue":
        void continueHubResearch(message);
        break;
      case "research-channel":
        void sendHubMessage(button.textContent.trim());
        break;
      case "research-calculator":
        void openHubResearchCalculator(message, button);
        break;
      case "research-cancel": {
        if (message.calculationJob) {
          if (message.calculationJob === state.activeOpticalJob)
            void cancelOpticalJob(message.calculationJob);
          break;
        }
        const plan = message.plan;
        button.disabled = true;
        void api(`/hub/plans/${encodeURIComponent(plan.id)}/jobs/${encodeURIComponent(plan.job_id)}/cancel`, {
          method: "POST",
          body: JSON.stringify({ conversation_id: state.hub.conversationId, revision: plan.revision }),
        })
          .catch((error) => toast(error.message))
          .finally(() => {
            button.disabled = false;
          });
        break;
      }
      case "resume-plan": {
        const checkpoint = (message.checkpoints || []).find((item) => item.id === button.dataset.workflowId);
        if (checkpoint) void resumeHubCheckpoint(message, checkpoint);
        break;
      }
      case "plan-dataset":
        void openHubPlanDataset(message, button);
        break;
      case "plan-step":
        message.planOpenStep = button.getAttribute("aria-expanded") === "true" ? "" : button.dataset.planStep;
        saveHubMessages();
        renderHubMessages();
        break;
      case "edit-plan": {
        const editor = button.closest(".hub-plan").querySelector(".hub-plan-editor");
        if (!editor) {
          $("hubInput").focus();
          break;
        }
        editor.hidden = !editor.hidden;
        button.setAttribute("aria-expanded", String(!editor.hidden));
        if (!editor.hidden) editor.elements.projectile.focus();
        break;
      }
      case "cancel-reaction-edit": {
        const editor = button.form;
        const toggle = editor.closest(".hub-plan").querySelector('[data-hub-action="edit-plan"]');
        editor.reset();
        editor.querySelector("[role=alert]").textContent = "";
        toggle.click();
        toggle.focus();
        break;
      }
      case "cancel-plan":
        void discardHubPlan(message);
        break;
    }
  });
  $("hubMessages")?.addEventListener("change", (event) => {
    const choice = event.target.closest('input[data-hub-action="research-dataset-choice"]');
    if (!choice?.checked) return;
    const message = state.hub.messages[Number(choice.closest("[data-hub-index]")?.dataset.hubIndex)];
    if (message) void chooseHubResearchDataset(message, choice);
  });
  $("hubMessages")?.addEventListener("submit", (event) => {
    const editor = event.target.closest(".hub-plan-editor");
    if (!editor) return;
    event.preventDefault();
    const message = state.hub.messages[Number(editor.closest("[data-hub-index]")?.dataset.hubIndex)];
    if (message) void editHubReaction(message, editor);
  });
  $("hubInput")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendHubMessage();
    }
  });
}

function openHubDrawer() {
  const drawer = $("hubDrawer");
  if (!drawer) return;
  drawer.inert = false;
  drawer.classList.add("open");
  $("hubDrawerBackdrop").classList.add("open");
  $("nrvSectionsNavButton").setAttribute("aria-expanded", "true");
  drawer.querySelector("button").focus();
}

function closeHubDrawer() {
  const drawer = $("hubDrawer");
  if (!drawer?.classList.contains("open")) return;
  drawer.classList.remove("open");
  $("hubDrawerBackdrop").classList.remove("open");
  drawer.inert = true;
  const opener = $("nrvSectionsNavButton");
  opener.setAttribute("aria-expanded", "false");
  opener.focus();
}

function hubBackHome() {
  state.alphaDecay.controller?.abort();
  state.alphaDecay.sequence = (state.alphaDecay.sequence || 0) + 1;
  state.betaDecay.controller?.abort();
  state.betaDecay.sequence++;
  closeHubDrawer();
  collapseHubMap(false);
  closeHubNuclide();
  $("hub").dataset.view = "home";
  $("hubStage")?.classList.remove("active");
  $("hubHomeView")?.classList.remove("hidden");
  state.hub.activeSection = null;
  state.hub.lastRoute = null;
  document
    .querySelectorAll("#tabs button")
    .forEach((button) => button.classList.toggle("active", button.dataset.page === "hub"));
}

export { closeHubDrawer, hubBackHome, initMainHub };
