import { API, state } from "./state.js";
import { localizedText } from "./controls.js";
import { saveHubMessages } from "../hub/messages.js";

const activeRequests = new Set();

window.addEventListener("pagehide", () => {
  for (const c of activeRequests) c.abort();
  if (state.activeOpticalJob)
    navigator.sendBeacon(
      API + "/jobs/" + encodeURIComponent(state.activeOpticalJob) + "/cancel",
      new Blob(["{}"], { type: "application/json" }),
    );
  saveHubMessages();
});

async function api(path, options = {}) {
  const isForm = options.body instanceof FormData;
  const headers = isForm
    ? { ...(options.headers || {}) }
    : { "Content-Type": "application/json", ...(options.headers || {}) };
  const controller = new AbortController();
  activeRequests.add(controller);
  const abort = () => controller.abort();
  options.signal?.addEventListener("abort", abort, { once: true });
  if (options.signal?.aborted) controller.abort();
  const timer = setTimeout(abort, options.timeoutMs ?? 180000);
  const opts = { ...options, headers, signal: controller.signal };
  try {
    const response = await fetch(API + path, opts);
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
