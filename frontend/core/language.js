import { state } from "./state.js";
import { messagesEN } from "../locales/en.js";
import { messagesRU } from "../locales/ru.js";
import { $, val } from "./controls.js";
import { datasetById } from "../experiments/datasets.js";
import { validateSelectedSeries } from "../experiments/series.js";
import { drawWorkspaceMeasurements, renderCurrentDatasetState } from "../experiments/workspace.js";
import { renderExperiment } from "../experiments/detail.js";
import { updateAgentProgress, updateElasticContext } from "../optical/workflow.js";
import { localizeCalculatorFields } from "../optical/calculators.js";
import {
  renderFitChecks,
  updateComponentStates,
  renderInitialPotential,
  selectedFitParams,
  updateGeometryReadout,
} from "../optical/parameters.js";
import { renderOpticalResult } from "../optical/results.js";
import { renderNuclideMap } from "../nuclides/chooser.js";
import { nuclideLegend } from "../nuclides/decay-colors.js";
import { chartRelabel } from "../chart-navigation.js";
import { renderHubMessages } from "../hub/messages.js";
import { renderHubStatus } from "../hub/chat.js";
import { renderHubDrawer } from "../hub/sections.js";
import { renderTrace } from "../history/workflows.js";
import { loadModules } from "../modules/catalog.js";
import { renderKnowledgeView } from "../knowledge/library.js";

const I18N = { en: messagesEN, ru: messagesRU };

const tr = (key) => I18N[state.lang]?.[key] || I18N.en?.[key] || key;

function applyTranslations() {
  document.documentElement.lang = state.lang;
  if ($("externalCalculatorGroup")) $("externalCalculatorGroup").label = tr("external_calculators");
  $("langBtn").textContent = state.lang === "en" ? "RU" : "EN";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const text = tr(el.dataset.i18n);
    if (text !== undefined) el.textContent = text;
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = tr(el.dataset.i18nPlaceholder);
  });
  document.querySelectorAll("[data-i18n-value]").forEach((el) => {
    const key = el.dataset.i18nValue,
      current = el.value;
    const defaults = [I18N.en[key], I18N.ru[key]];
    if (!current || defaults.includes(current)) el.value = tr(key);
  });
  document
    .querySelector('[data-trace-view="decision"]')
    ?.replaceChildren(document.createTextNode(tr("decision_view")));
  document
    .querySelector('[data-trace-view="tools"]')
    ?.replaceChildren(document.createTextNode(tr("tools_view")));
  document.querySelector('[data-trace-view="raw"]')?.replaceChildren(document.createTextNode(tr("raw_view")));
  renderCurrentDatasetState();
  renderInitialPotential();
  updateGeometryReadout();
  updateElasticContext();
  updateAgentProgress(state.workflow);
}

function toggleLanguage() {
  state.lang = state.lang === "en" ? "ru" : "en";
  applyTranslations();
  void validateSelectedSeries();
  localizeCalculatorFields();
  if (state.healthVersion) {
    const shortVersion =
      String(state.healthVersion).match(/\d+\.\d+\.\d+(?:\.\d+)?/)?.[0] || String(state.healthVersion);
    $("health").textContent = `v${shortVersion}`;
    $("health").title = `${state.healthVersion} · ${tr("online")}`;
  }
  if (state.currentExperiment) renderExperiment(state.currentExperiment);
  renderTrace();
  if (state.opticalResult) renderOpticalResult(state.opticalResult);
  else if (state.stitchSeries) drawWorkspaceMeasurements(datasetById(val("wsDataset")));
  renderFitChecks(selectedFitParams());
  updateComponentStates();
  if (state.modules.length) loadModules();
  if (state.knowledgeRules.length || state.articleExtractions.length) renderKnowledgeView();
  if (state.hub?.sections) renderHubDrawer();
  renderHubMessages();
  document
    .querySelectorAll("[data-hub-label]")
    .forEach((node) => node.setAttribute("aria-label", tr(node.dataset.hubLabel)));
  renderHubStatus();
  state.hub?.cardPanel?.updateLanguage();
  if (state.hub?.activeSection === "nuclide_map" && typeof chartRelabel === "function") chartRelabel();
  if ($("pickerNuclideLegend")) {
    $("pickerNuclideLegend").innerHTML = nuclideLegend();
    if (state.nuclideChartItems.length) renderNuclideMap();
  }
}

function localText(ru, en) {
  return state.lang === "ru" ? ru : en;
}

export { I18N, applyTranslations, localText, toggleLanguage, tr };
