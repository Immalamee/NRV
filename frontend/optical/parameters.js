import { smart, updateCount } from "./constraints.js";
import { state } from "../core/state.js";
import { $, esc, nrvNumberValue, num, setOpticalField, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { drawPotentialPreview } from "../charts/potential.js";
import { particleText } from "../experiments/datasets.js";
import { selectedCalculator } from "./calculators.js";
import { opticalPayload } from "./request.js";
import { applyOpticalPayloadToCalculator } from "./trials.js";

let potentialPreviewTimer = null;

const FIT_PARAMS = [
  ["v0", "fit_v0"],
  ["r0", "fit_r0"],
  ["a", "fit_a"],
  ["surface_v0", "fit_surface_v0"],
  ["surface_real_r0", "fit_surface_real_r0"],
  ["surface_real_a", "fit_surface_real_a"],
  ["w0", "fit_w0"],
  ["imag_r0", "fit_imag_r0"],
  ["imag_a", "fit_imag_a"],
  ["surface_w0", "fit_surface_w0"],
  ["surface_imag_r0", "fit_surface_imag_r0"],
  ["surface_imag_a", "fit_surface_imag_a"],
  ["spin_orbit_v0", "fit_so_v0"],
  ["spin_orbit_w0", "fit_so_w0"],
  ["spin_orbit_real_r0", "fit_so_r0"],
  ["spin_orbit_real_a", "fit_so_a"],
  ["coulomb_r0", "fit_coulomb"],
];

function renderFitChecks(selected = ["v0", "r0"]) {
  const keep = new Set(selected);
  $("fitChecks").innerHTML = FIT_PARAMS.map(
    ([k, n]) =>
      `<label><input type="checkbox" value="${k}" data-change="fitCheckChanged" ${keep.has(k) ? "checked" : ""}><span>${esc(tr(n))}</span></label>`,
  ).join("");
  updateFitCount();
  $("fitChecks").dispatchEvent(new Event("nrv:fit-rendered"));
}

function selectedFitParams() {
  return [...document.querySelectorAll("#fitChecks input")]
    .filter((x) => (x.dataset.standard == null ? x.checked : x.dataset.standard === "true"))
    .map((x) => x.value);
}

function fitCheckChanged(el) {
  if (smart()) return;
  const selected = selectedFitParams();
  if (selected.length > 5) {
    el.checked = false;
    toast(tr("max_five"));
  }
  updateFitCount();
}

function updateFitCount() {
  updateCount();
}

const POTENTIAL_FORM_IDS = [
  "realForm",
  "imagForm",
  "v0",
  "r0",
  "a0",
  "surfaceV0",
  "surfaceRealR0",
  "surfaceRealA",
  "w0",
  "imagR0",
  "imagA",
  "surfaceW0",
  "surfaceImagR0",
  "surfaceImagA",
  "projectileRadiusR0",
  "targetRadiusR0",
  "coulombR0",
  "projectileSpin",
  "soV0",
  "soW0",
  "soR0",
  "soA",
  "rmax",
  "radialStep",
];

const STARTING_POTENTIAL_FIELDS = POTENTIAL_FORM_IDS.filter(
  (id) => !["rmax", "radialStep", "projectileRadiusR0", "targetRadiusR0"].includes(id),
);

function renderInitialPotential() {
  const target = $("opticalStartingPotential");
  if (!target) return;
  const current =
    state.initialPotential?.key === initialPotentialQuery().toString() ? state.initialPotential : null;
  target.textContent = current?.unmatched ? tr("parameters_no_global_potential_matches_this_reaction") : "";
}

function clearInitialPotential() {
  state.initialPotentialRequest?.controller.abort();
  state.initialPotentialRequest = null;
  state.initialPotential = null;
  renderInitialPotential();
}

function initialPotentialQuery() {
  return new URLSearchParams({
    projectile: val("wsProjectile").trim(),
    target: val("wsTarget").trim(),
    energy_mev: String(num("wsEnergy")),
    energy_frame: val("wsEnergyFrame"),
    source_mode: val("sourceMode"),
  });
}

function scheduleInitialPotential() {
  const query = initialPotentialQuery(),
    key = query.toString(),
    previous = state.initialPotential;
  if (selectedCalculator() || val("sourceMode") === "manual") {
    clearInitialPotential();
    return;
  }
  if (previous?.key === key || state.initialPotentialRequest?.key === key || state.manualPotentialKey === key)
    return;
  state.manualPotentialKey = null;
  state.initialPotentialRequest?.controller.abort();
  state.initialPotentialRequest = null;
  renderInitialPotential();
  if (!query.get("projectile") || !query.get("target") || !(num("wsEnergy") > 0)) return;
  const controller = new AbortController();
  const readFields = () => STARTING_POTENTIAL_FIELDS.map((id) => [id, val(id)]);
  const snapshot = JSON.stringify(readFields()),
    prior = previous?.fallback || readFields();
  const request = { key, controller };
  state.initialPotentialRequest = request;
  request.promise = api(`/global-omp/initial?${query}`, { signal: controller.signal, timeoutMs: 8000 })
    .then((result) => {
      if (
        controller.signal.aborted ||
        initialPotentialQuery().toString() !== key ||
        selectedCalculator() ||
        snapshot !== JSON.stringify(readFields())
      )
        return;
      if (result.payload) {
        applyOpticalPayloadToCalculator(result.payload, { initial: true });
        state.initialPotential = { key, name: result.candidate.name, fallback: prior };
      } else {
        if (previous?.fallback) {
          for (const [id, value] of prior) setOpticalField(id, value);
          updateComponentStates();
          updateGeometryReadout();
          schedulePotentialPreview(0);
        }
        state.initialPotential = { key, unmatched: true };
      }
      renderInitialPotential();
    })
    .catch((error) => {
      if (!controller.signal.aborted) console.debug("Загрузка начального потенциала", error);
    })
    .finally(() => {
      if (state.initialPotentialRequest === request) state.initialPotentialRequest = null;
    });
}

function bindFormState() {
  POTENTIAL_FORM_IDS.forEach((id) => {
    const element = $(id);
    if (!element) return;
    const handler = () => {
      if (STARTING_POTENTIAL_FIELDS.includes(id)) {
        clearInitialPotential();
        state.manualPotentialKey = initialPotentialQuery().toString();
      }
      state.potentialChartMode = "preview";
      updateComponentStates();
      updateGeometryReadout();
      schedulePotentialPreview();
    };
    element.addEventListener("input", handler);
    element.addEventListener("change", handler);
  });
}

function potentialPreviewPayload() {
  const payload = opticalPayload(false);
  payload.experimental_points = null;
  payload.dataset_frame_id = null;
  payload.experimental_observable = null;
  payload.fit = false;
  payload.fit_parameters = [];
  return payload;
}

function schedulePotentialPreview(delay = 220) {
  $("optical")?.dispatchEvent(new Event("optical-parameters-updated"));
  clearTimeout(potentialPreviewTimer);
  if (selectedCalculator()) {
    state.potentialPreviewSequence++;
    state.potentialPreviewController?.abort();
    return;
  }
  potentialPreviewTimer = setTimeout(() => refreshPotentialPreview(), delay);
}

async function refreshPotentialPreview() {
  const sequence = ++state.potentialPreviewSequence;
  if (state.potentialPreviewController) state.potentialPreviewController.abort();
  const controller = new AbortController();
  state.potentialPreviewController = controller;
  try {
    const data = await api("/optical/potential-preview", {
      method: "POST",
      body: JSON.stringify(potentialPreviewPayload()),
      signal: controller.signal,
    });
    if (sequence !== state.potentialPreviewSequence || state.potentialChartMode !== "preview") return;
    drawPotentialPreview("opticalPotentialChart", data.potential);
    $("fitBadge").classList.add("hidden");
  } catch (error) {
    if (error?.name === "AbortError") return;
    if ($("opticalPotentialChart"))
      $("opticalPotentialChart").title = `${tr("preview_failed")}: ${error.message}`;
  } finally {
    if (state.potentialPreviewController === controller) state.potentialPreviewController = null;
  }
}

function updateComponentStates() {
  const rf = val("realForm"),
    imf = val("imagForm");
  const states = {
    stateRealVolume: rf !== "surface" && Math.abs(num("v0")) > 1e-12,
    stateRealSurface: rf !== "volume" && Math.abs(num("surfaceV0")) > 1e-12,
    stateImagVolume: imf !== "surface" && Math.abs(num("w0")) > 1e-12,
    stateImagSurface: imf !== "volume" && Math.abs(num("surfaceW0")) > 1e-12,
    stateSpinOrbit: Math.max(Math.abs(num("soV0")), Math.abs(num("soW0"))) > 1e-12,
  };
  Object.entries(states).forEach(([id, on]) => {
    if (!$(id)) return;
    $(id).textContent = on ? tr("active") : tr("off");
    $(id).className = on ? "component-on" : "component-off";
  });
}

function massNumber(value) {
  const text = particleText(value);
  const m = text.match(/(?:^|[^0-9])(\d{1,3})(?:[^0-9]|$)/);
  return m ? Number(m[1]) : null;
}

function updateGeometryReadout() {
  const ap = massNumber(val("wsProjectile")),
    at = massNumber(val("wsTarget"));
  const pr = Number.isFinite(ap) ? num("projectileRadiusR0") * Math.cbrt(ap) : NaN;
  const tradius = Number.isFinite(at) ? num("targetRadiusR0") * Math.cbrt(at) : NaN;
  if ($("projectileRadiusR")) $("projectileRadiusR").value = nrvNumberValue(pr).replace(".", ",") || "-";
  if ($("targetRadiusR")) $("targetRadiusR").value = nrvNumberValue(tradius).replace(".", ",") || "-";
}

export {
  FIT_PARAMS,
  bindFormState,
  clearInitialPotential,
  fitCheckChanged,
  massNumber,
  potentialPreviewTimer,
  renderFitChecks,
  renderInitialPotential,
  scheduleInitialPotential,
  schedulePotentialPreview,
  selectedFitParams,
  updateComponentStates,
  updateGeometryReadout,
};
