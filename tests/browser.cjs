const modules = {
  "core/navigation.js": ["showPage", "closeModal"],
  "core/state.js": ["state"],
  "core/language.js": ["toggleLanguage"],
  "chart-navigation.js": [
    "chartFind",
    "overview",
    "chartCoordinates",
    "chartPoint",
    "chartMode",
    "massInfo",
    "MASS_COLORS",
    "chartFocus",
    "chartSearch",
    "chartDrawMini",
    "chartMotionFrame",
  ],
  "hub/sections.js": ["openHubSection"],
  "nuclides/map.js": [
    "hubResetMap",
    "closeHubNuclide",
    "hubZoomMap",
    "hubSearchNuclide",
    "hubLeaveNuclide",
    "hubToggleMapFullscreen",
    "hubApplyMapTransform",
    "openHubNuclide",
  ],
  "core/controls.js": ["$", "nrvNumberValue", "num"],
  "nuclides/decay-colors.js": ["decayPolygon", "decayClass"],
  "nuclides/chooser.js": ["openNuclideChooser", "switchNuclideMode", "normalizedNuclide"],
  "hub/messages.js": ["renderHubMessages"],
  "hub-chat-renderer.js": ["nrvRenderHubAnswer"],
  "hub/shell.js": ["hubBackHome"],
  "history/workflows.js": ["chatCheckpoints"],
  "optical/request.js": ["opticalPayload"],
  "optical/trials.js": ["applyOpticalPayloadToCalculator"],
  "experiments/workspace.js": [
    "refreshDatasetSelector",
    "renderSelectedDatasetCharts",
    "setCurrentDatasetLocal",
  ],
  "optical/parameters.js": ["renderFitChecks"],
  "optical/availability.js": ["updateScientificFitAvailability"],
  "optical/workflow.js": ["consumeWorkflow"],
  "optical/results.js": ["renderOpticalResult"],
};
async function loadInterface(page) {
  await page.evaluate(async (modules) => {
    const entry = document.querySelector('script[type="module"]').src;
    await (
      await import(entry)
    ).ready;
    for (const [file, names] of Object.entries(modules)) {
      const api = await import("/static/" + file);
      for (const name of names) window[name] = api[name];
    }
  }, modules);
}
module.exports = { loadInterface };
