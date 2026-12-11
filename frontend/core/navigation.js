import { chartRenderers, state } from "./state.js";
import { $ } from "./controls.js";
import { loadPresentationCases } from "../experiments/files.js";
import { cancelOpticalJob } from "../optical/jobs.js";
import { closeHubNuclide } from "../nuclides/map.js";
import { loadSavedWorkflows } from "../history/workflows.js";
import { loadModules } from "../modules/catalog.js";
import { loadKnowledge } from "../knowledge/library.js";

function activatePage(id) {
  if (!$(id)?.classList.contains("page")) id = "hub";
  if (id !== "hub") {
    closeHubNuclide(false);
    state.alphaDecay.controller?.abort();
    state.alphaDecay.sequence = (state.alphaDecay.sequence || 0) + 1;
    state.betaDecay.controller?.abort();
    state.betaDecay.sequence++;
  }
  document.querySelectorAll(".page").forEach((x) => x.classList.toggle("active", x.id === id));
  document
    .querySelectorAll("#tabs button")
    .forEach((x) => x.classList.toggle("active", x.dataset.page === id));
  if (id === "modules") loadModules();
  if (id === "knowledge") loadKnowledge();
  if (id === "experiments") void loadPresentationCases();
  if (id === "trace") void loadSavedWorkflows();
}

function showPage(id) {
  if (document.querySelector("#optical.page.active") && id !== "optical") {
    state.opticalInputRevision = (state.opticalInputRevision || 0) + 1;
    if (state.activeOpticalJob) cancelOpticalJob();
  }
  activatePage(id);
  if (id === "optical" && $("opticalCrossChart").dataset.redrawOnShow) {
    requestAnimationFrame(() => {
      if ($("opticalCrossChart").dataset.redrawOnShow)
        chartRenderers.get("opticalCrossChart")?.("opticalCrossChart");
    });
  }
  if (id !== "hub") {
    document.getElementById("nrvAlphaNavButton")?.classList.remove("active");
    document.getElementById("nrvBetaNavButton")?.classList.remove("active");
  }
}

document
  .querySelectorAll("#tabs button")
  .forEach((btn) => btn.addEventListener("click", () => showPage(btn.dataset.page)));

function closeModal(id) {
  $(id).classList.add("hidden");
  if (id === "chartModal") state.chartFocusOrigin?.focus();
}

function bindModalControls() {
  document.addEventListener(
    "click",
    (e) => {
      const chart = e.target.closest(".chart");
      if (chart && chart.id !== "chartModalContent") state.chartFocusOrigin = chart;
    },
    true,
  );

  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Escape") return;
      const visible = [...document.querySelectorAll(".modal:not(.hidden)")];
      if (visible.length) closeModal(visible.at(-1).id);
    },
    true,
  );

  document.querySelectorAll(".modal").forEach((modal) => {
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal(modal.id);
    });
  });
}

export { bindModalControls, closeModal, showPage };
