const API = "/api";
const serverSession = document.querySelector('meta[name="nrv-session"]')?.content || "";
if ((sessionStorage.getItem("nrv.server") || "") !== serverSession) {
  for (const key of ["nrv_hub_messages", "nrv_hub_conversation", "nrv.elastic.mode"])
    sessionStorage.removeItem(key);
  sessionStorage.setItem("nrv.server", serverSession);
}

const palette = {
  deep: "#0D3A35",
  green: "#276152",
  laurel: "#B1B7AB",
  cream: "#FBF6F0",
  gray: "#71817b",
  imaginary: "#2563b6",
  imaginaryStart: "#5687bf",
};

const state = {
  lang: "en",
  datasets: [],
  currentDataset: null,
  currentExperiment: null,
  opticalResult: null,
  workflow: null,
  workflowId: null,
  trace: [],
  selectedTrace: null,
  traceView: "decision",
  ompCandidates: [],
  selectedOmp: null,
  modules: [],
  selectedModule: null,
  knowledgeRules: [],
  visibleKnowledgeRules: [],
  selectedKnowledgeRule: null,
  articleExtractions: [],
  resultDetailHtml: "",
  autofitTrials: [],
  selectedAutofitTrial: null,
  activeOpticalJob: null,
  potentialPreviewSequence: 0,
  potentialPreviewController: null,
  potentialChartMode: "preview",
  activeChartExportId: null,
  autofitSort: "chi2_asc",
  nuclideMode: "periodic",
  nuclideDestination: "wsProjectile",
  nuclideChartItems: [],
  nuclideMap: { scale: 1, x: 18, y: 18, dragging: false, startX: 0, startY: 0 },
};

const chartRenderers = new Map();

const chartExports = new Map();

const AUTO_ANGLE_PADDING_DEG = 7.5;

state.hub = state.hub || {
  sections: null,
  messages: [],
  lastRoute: null,
  generation: 0,
  nuclides: [],
  cardPanel: null,
  map: { scale: 1, x: 24, y: 24, dragging: false, startX: 0, startY: 0 },
  hoverTimer: null,
};

state.alphaDecay = state.alphaDecay || { last: null, running: false, manual: false };

state.betaDecay = { last: null, edits: {}, sequence: 0, controller: null };

export { serverSession, API, AUTO_ANGLE_PADDING_DEG, chartExports, chartRenderers, palette, state };
