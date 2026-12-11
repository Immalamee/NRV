import { $ } from "./controls.js";
import { closeModal } from "./navigation.js";
import { toggleLanguage } from "./language.js";
import {
  downloadCrossSectionData,
  exportActiveChartPng,
  exportActiveChartSvg,
  exportActiveChartTable,
} from "../charts/export.js";
import { clearWorkspaceDataset, useExperimentSearchSystem } from "../experiments/workspace.js";
import {
  loadPresentationCase,
  loadSample,
  loadWorkspaceFile,
  openWorkspaceFile,
  saveWorkspaceFile,
} from "../experiments/files.js";
import {
  loadLocalExperiments,
  searchExperiments,
  selectCurrentExperiment,
  selectExperiment,
  uploadExperimentCsv,
} from "../experiments/search.js";
import { downloadExperimentData } from "../experiments/detail.js";
import { fitCheckChanged } from "../optical/parameters.js";
import { applyIntegrationDefaults, cancelOpticalJob, runOMPWorkflow, runOptical } from "../optical/jobs.js";
import { openPhysicalFitProtocol } from "../optical/decision.js";
import { openResultDetails } from "../optical/summary.js";
import {
  applySelectedOMP,
  loadGlobalOMPCandidates,
  openGlobalOMP,
  selectOMP,
} from "../optical/potentials.js";
import {
  applyAutofitStartingParameters,
  openAutofitDetails,
  selectAutofitTrial,
  setAutofitSort,
} from "../optical/trials.js";
import { openOmpComparison } from "../optical/comparison.js";
import {
  chooseIsotope,
  openNuclideChooser,
  resetNuclideMapView,
  resolveElement,
  selectPeriodicElement,
  switchNuclideMode,
  zoomNuclideMap,
} from "../nuclides/chooser.js";
import {
  hubHoverNuclide,
  hubLeaveNuclide,
  hubResetMap,
  hubSearchNuclide,
  hubToggleMapFullscreen,
  hubZoomMap,
  openHubNuclide,
} from "../nuclides/map.js";
import { chartCoordinates, chartMode } from "../chart-navigation.js";
import { alphaLoadU238 } from "../decay/alpha.js";
import { closeHubDrawer, hubBackHome } from "../hub/shell.js";
import { openHubSection } from "../hub/sections.js";
import {
  clearIntervention,
  downloadTrace,
  inspectTrace,
  loadSavedWorkflows,
  openSavedWorkflow,
  resumeCurrentWorkflow,
  resumeFromSelectedStage,
  setTraceView,
} from "../history/workflows.js";
import { createExampleModule, loadModules, runSelectedModule, selectModule } from "../modules/catalog.js";
import {
  filterKnowledgeRules,
  loadKnowledge,
  loadKnowledgeRules,
  selectKnowledgeRule,
  syncSavedArticleResults,
} from "../knowledge/library.js";

const actions = {
  alphaLoadU238: () => alphaLoadU238(),
  applyAutofitStartingParameters: (event, element) =>
    applyAutofitStartingParameters(Number(element.dataset.arg)),
  applyIntegrationDefaults: () => applyIntegrationDefaults(),
  applySelectedOMP: () => applySelectedOMP(),
  cancelOpticalJob: () => cancelOpticalJob(),
  "chartCoordinates:az": () => chartCoordinates("az"),
  "chartCoordinates:zn": () => chartCoordinates("zn"),
  "chartMode:decay": () => chartMode("decay"),
  "chartMode:mass": () => chartMode("mass"),
  chooseCsv: () => $("experimentCsvFile").click(),
  chooseIsotope: (event, element) => chooseIsotope(element.dataset.arg),
  clearIntervention: () => clearIntervention(),
  clearWorkspaceDataset: () => clearWorkspaceDataset(),
  closeHubDrawer: () => closeHubDrawer(),
  "closeModal:autofitModal": () => closeModal("autofitModal"),
  "closeModal:chartModal": () => closeModal("chartModal"),
  "closeModal:nuclideModal": () => closeModal("nuclideModal"),
  "closeModal:ompComparisonModal": () => closeModal("ompComparisonModal"),
  "closeModal:ompModal": () => closeModal("ompModal"),
  "closeModal:resultModal": () => closeModal("resultModal"),
  createExampleModule: () => createExampleModule(),
  "downloadCrossSectionData:opticalCrossChart": () => downloadCrossSectionData("opticalCrossChart"),
  downloadExperimentData: () => downloadExperimentData(),
  downloadTrace: () => downloadTrace(),
  exportActiveChartPng: () => exportActiveChartPng(),
  exportActiveChartSvg: () => exportActiveChartSvg(),
  "exportActiveChartTable:csv": () => exportActiveChartTable("csv"),
  "exportActiveChartTable:tsv": () => exportActiveChartTable("tsv"),
  filterKnowledgeRules: () => filterKnowledgeRules(),
  fitCheckChanged: (event, element) => fitCheckChanged(element),
  hubBackHome: () => hubBackHome(),
  hubHoverNuclide: (event, element) => hubHoverNuclide(event, element.dataset.nuclide),
  hubLeaveNuclide: () => hubLeaveNuclide(),
  hubResetMap: () => hubResetMap(),
  hubSearchNuclide: () => hubSearchNuclide(),
  hubToggleMapFullscreen: () => hubToggleMapFullscreen(),
  "hubZoomMap:.83": () => hubZoomMap(0.83),
  "hubZoomMap:1.2": () => hubZoomMap(1.2),
  ignoreClick: (event) => event.stopPropagation(),
  inspectTrace: (event, element) => inspectTrace(Number(element.dataset.arg)),
  loadGlobalOMPCandidates: () => loadGlobalOMPCandidates(),
  loadKnowledge: () => loadKnowledge(),
  loadKnowledgeRules: () => loadKnowledgeRules(),
  loadLocalExperiments: () => loadLocalExperiments(),
  loadModules: () => loadModules(),
  loadPresentationCase: () => loadPresentationCase(),
  loadSample: () => loadSample(),
  loadSavedWorkflows: () => loadSavedWorkflows(),
  loadWorkspaceFile: (event) => loadWorkspaceFile(event),
  openAutofitDetails: () => openAutofitDetails(),
  openGlobalOMP: () => openGlobalOMP(),
  openHubNuclide: (event, element) => {
    event.stopPropagation();
    openHubNuclide(element.dataset.nuclide, { origin: element, fromMap: true });
  },
  openHubSection: (event, element) => openHubSection(element.dataset.arg),
  "openNuclideChooser:projectile": () => openNuclideChooser("projectile"),
  "openNuclideChooser:projectile:expProjectile": () => openNuclideChooser("projectile", "expProjectile"),
  "openNuclideChooser:target": () => openNuclideChooser("target"),
  "openNuclideChooser:target:expTarget": () => openNuclideChooser("target", "expTarget"),
  openOmpComparison: () => openOmpComparison(),
  openPhysicalFitProtocol: () => openPhysicalFitProtocol(),
  openResultDetails: () => openResultDetails(),
  openSavedWorkflow: (event, element) => openSavedWorkflow(element.value),
  openWorkspaceFile: () => openWorkspaceFile(),
  resetNuclideMapView: () => resetNuclideMapView(),
  resolveElement: () => resolveElement(),
  resumeCurrentWorkflow: () => resumeCurrentWorkflow(),
  resumeFromSelectedStage: () => resumeFromSelectedStage(),
  "runOMPWorkflow:false": () => runOMPWorkflow(false),
  "runOMPWorkflow:true": () => runOMPWorkflow(true),
  "runOptical:false": () => runOptical(false),
  "runOptical:true": () => runOptical(true),
  runSelectedModule: () => runSelectedModule(),
  saveWorkspaceFile: () => saveWorkspaceFile(),
  searchExperiments: () => searchExperiments(),
  selectAutofitTrial: (event, element) => selectAutofitTrial(Number(element.dataset.arg)),
  "selectCurrentExperiment:false": () => selectCurrentExperiment(false),
  "selectCurrentExperiment:true": () => selectCurrentExperiment(true),
  selectExperiment: (event, element) => selectExperiment(Number(element.dataset.arg)),
  selectKnowledgeRule: (event, element) => selectKnowledgeRule(Number(element.dataset.arg)),
  selectModule: (event, element) => selectModule(Number(element.dataset.arg)),
  selectOMP: (event, element) => selectOMP(Number(element.dataset.arg)),
  selectPeriodicElement: (event, element) =>
    selectPeriodicElement(element.dataset.arg, Number(element.dataset.number)),
  setAutofitSort: (event, element) => setAutofitSort(element.value),
  "setTraceView:decision": () => setTraceView("decision"),
  "setTraceView:raw": () => setTraceView("raw"),
  "setTraceView:tools": () => setTraceView("tools"),
  "switchNuclideMode:map": () => switchNuclideMode("map"),
  "switchNuclideMode:periodic": () => switchNuclideMode("periodic"),
  syncSavedArticleResults: () => syncSavedArticleResults(),
  toggleLanguage: () => toggleLanguage(),
  uploadExperimentCsv: (event) => uploadExperimentCsv(event),
  useExperimentSearchSystem: () => useExperimentSearchSystem(),
  "zoomNuclideMap:0.8": () => zoomNuclideMap(0.8),
  "zoomNuclideMap:1.25": () => zoomNuclideMap(1.25),
};

function handleAction(event) {
  const type = event.type;
  const target = event.target;
  const element = type.startsWith("mouse") ? target : target.closest?.("[data-" + type + "]");
  const key = element?.dataset?.[type];
  if (Object.hasOwn(actions, key)) actions[key](event, element);
}

function bindActions() {
  for (const type of ["click", "input", "change"]) document.addEventListener(type, handleAction);
  for (const type of ["mouseenter", "mouseleave"]) document.addEventListener(type, handleAction, true);
}

export { bindActions };
