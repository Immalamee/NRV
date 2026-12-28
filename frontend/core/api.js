import { API, state, serverSession } from "./state.js";
import { localizedText } from "./controls.js";
import { saveHubMessages } from "../hub/messages.js";

const activeRequests = new Set();
let expired = false;

function endSession() {
  expired = true;
  for (const controller of activeRequests) controller.abort();
  document.body.hidden = true;
  sessionStorage.removeItem("nrv_hub_messages");
  sessionStorage.removeItem("nrv_hub_conversation");
  location.replace("/static/session-ended.html#" + state.lang);
}
if (serverSession)
  setInterval(() => {
    if (!expired) api("/workspace").catch(() => {});
  }, 30000);

window.addEventListener("pagehide", () => {
  const chatJob =
    state.activeOpticalJob &&
    state.hub.messages.some((message) => message.calculationJob === state.activeOpticalJob);
  if (chatJob) state.hub.generation++;
  for (const c of activeRequests) c.abort();
  if (!expired && state.activeOpticalJob && !chatJob)
    navigator.sendBeacon(
      API + "/jobs/" + encodeURIComponent(state.activeOpticalJob) + "/cancel",
      new Blob(["{}"], { type: "application/json" }),
    );
  if (!expired) saveHubMessages();
});

async function api(path, options = {}) {
  if (expired) throw new Error("Session expired");
  const isForm = options.body instanceof FormData;
  const headers = isForm
    ? { ...(options.headers || {}) }
    : { "Content-Type": "application/json", ...(options.headers || {}) };
  if (serverSession) {
    headers["X-NRV-Session"] = serverSession;
    if (state.hub.conversationId && path.startsWith("/jobs"))
      headers["X-NRV-Conversation"] = state.hub.conversationId;
  }
  const controller = new AbortController();
  activeRequests.add(controller);
  const abort = () => controller.abort();
  options.signal?.addEventListener("abort", abort, { once: true });
  if (options.signal?.aborted) controller.abort();
  const timer = setTimeout(abort, options.timeoutMs ?? 180000);
  const opts = { ...options, headers, signal: controller.signal };
  try {
    const response = await fetch(API + path, opts);
    if (serverSession && response.status === 401 && !expired) endSession();
    const text = await response.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      data = { raw: text };
    }
    if (!response.ok)
      throw new Error(localizedText(data?.detail || data?.error || text || `HTTP ${response.status}`));
    return data;
  } finally {
    clearTimeout(timer);
    activeRequests.delete(controller);
    options.signal?.removeEventListener("abort", abort);
  }
}

export { api };
