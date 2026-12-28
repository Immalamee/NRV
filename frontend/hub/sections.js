import { state } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { api } from "../core/api.js";
import { showPage } from "../core/navigation.js";
import { tr } from "../core/language.js";
import { collapseHubMap, closeHubNuclide, renderHubNuclideMapSection } from "../nuclides/map.js";
import { renderAlphaDecaySection } from "../decay/alpha.js";
import { renderBetaDecaySection } from "../decay/beta.js";
import { closeHubDrawer } from "./shell.js";

async function loadHubSections() {
  try {
    state.hub.sections = await api("/hub/sections");
    renderHubDrawer();
  } catch (e) {
    $("hubDrawerScroll").innerHTML = `<div class="notice">${esc(e.message)}</div>`;
  }
}

function renderHubDrawer() {
  const root = $("hubDrawerScroll");
  if (!root) return;
  const groups = state.hub.sections?.groups || [];
  const allowedPlaceholders = ["inelastic", "transfer"];
  const reactionOrder = ["elastic", ...allowedPlaceholders, "experimental_data"];
  root.innerHTML = groups
    .map((group) => {
      const sections = group.sections.filter(
        (section) =>
          section.id !== "optical_model" &&
          (section.kind !== "placeholder" || allowedPlaceholders.includes(section.id)),
      );
      if (!sections.length) return "";
      if (group.id === "nuclear_reactions")
        sections.sort((a, b) => reactionOrder.indexOf(a.id) - reactionOrder.indexOf(b.id));
      return `<details class="hub-group" open><summary>${esc(state.lang === "ru" ? group.title_ru : group.title_en)}</summary>
      <div class="hub-group-items">${sections
        .map((section) => {
          const title =
            section.id === "agent_trace"
              ? tr("nav_trace")
              : state.lang === "ru"
                ? section.title_ru
                : section.title_en;
          return `<button type="button" data-click="openHubSection" data-arg="${esc(section.id)}"><b>${esc(title)}</b></button>`;
        })
        .join("")}</div></details>`;
    })
    .join("");
}

function hubSection(id) {
  for (const g of state.hub.sections?.groups || [])
    for (const s of g.sections || []) if (s.id === id) return s;
  return null;
}

function openHubSection(id, options = {}) {
  collapseHubMap(false);
  closeHubNuclide(false);
  if (id !== "alpha_decay") {
    state.alphaDecay.controller?.abort();
    state.alphaDecay.sequence = (state.alphaDecay.sequence || 0) + 1;
  }
  if (id !== "beta_decay") {
    state.betaDecay.controller?.abort();
    state.betaDecay.sequence++;
  }
  closeHubDrawer();
  state.hub.activeSection = id;
  const directTargets = {
    elastic: "optical",
    experimental_data: "experiments",
    optical_model: "optical",
    agent_trace: "trace",
    modules: "modules",
    knowledge: "knowledge",
  };
  const section = hubSection(id) || {
    id,
    title_ru: id,
    title_en: id,
    description_ru: "",
    description_en: "",
    kind: directTargets[id] ? "existing" : "placeholder",
    target_page: directTargets[id] || null,
  };
  state.hub.lastRoute = { id, title: state.lang === "ru" ? section.title_ru : section.title_en };
  if (section.kind === "existing" && section.target_page) {
    showPage(section.target_page);
    return;
  }
  const mapNavigation = $("hubStage").querySelector(".hub-map-controls .hub-stage-navigation");
  if (mapNavigation) $("hubStage").prepend(mapNavigation);
  showPage("hub");
  $("hub").dataset.view = id;
  $("hubHomeView")?.classList.add("hidden");
  $("hubStage")?.classList.add("active");
  if (id === "nuclide_map") renderHubNuclideMapSection();
  else if (id === "alpha_decay") renderAlphaDecaySection(options.notation || "U-238");
  else if (id === "beta_decay") renderBetaDecaySection(options.notation || "Ti-51");
  else renderHubPlaceholder(section);
  const sectionNav = {
    nuclide_map: "nrvMapNavButton",
    alpha_decay: "nrvAlphaNavButton",
    beta_decay: "nrvBetaNavButton",
  }[id];
  if (sectionNav) {
    document.querySelector('#tabs button[data-page="hub"]')?.classList.remove("active");
    $(sectionNav).classList.add("active");
  }
}

function renderHubPlaceholder(section) {
  const title = state.lang === "ru" ? section.title_ru : section.title_en;
  $("hubStageActions").innerHTML = "";
  $("hubStageBody").innerHTML =
    `<div class="hub-card" style="padding:24px"><h2>${esc(title)}</h2><p>${esc(tr("sections_this_section_is_not_yet_available"))}</p></div>`;
}

export { loadHubSections, openHubSection, renderHubDrawer };
