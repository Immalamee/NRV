import { state } from "../core/state.js";
import { $, esc, localizedText, num, setOpticalField, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { closeModal } from "../core/navigation.js";
import { tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";
import { drawPotentialPreview } from "../charts/potential.js";
import { selectedCalculator } from "./calculators.js";
import {
  clearInitialPotential,
  schedulePotentialPreview,
  updateComponentStates,
  updateGeometryReadout,
} from "./parameters.js";
import { renderOmpParameterTable } from "./summary.js";

async function openGlobalOMP() {
  $("applyOmpBtn").disabled = true;
  $("ompModal").classList.remove("hidden");
  await loadGlobalOMPCandidates();
}

async function loadGlobalOMPCandidates() {
  try {
    const q = new URLSearchParams({
      projectile: val("wsProjectile"),
      target: val("wsTarget"),
      energy_mev: String(num("wsEnergy")),
      limit: "60",
    });
    const data = await api(`/global-omp/candidates?${q}`);
    const filter = val("ompFilter");
    state.ompCandidates = (data.items || []).filter((x) => filter === "auto" || x.source === filter);
    $("ompList").innerHTML = state.ompCandidates.length
      ? state.ompCandidates
          .map(
            (x, i) =>
              `<div class="selection-item ${x.automatic_use_disabled ? "manual-only" : ""} ${x.hard_incompatible ? "incompatible" : ""}"` +
              ` data-click="selectOMP" data-arg="${i}"><b>${esc(x.name)}</b>` +
              `<small>${esc(x.source)} · score ${fmt(x.score)} · ${esc(x.calculation_kind || "")}</small>` +
              `<small>${esc(x.reason)}</small><small>E: ${esc((x.energy_range_mev || []).join("-"))} MeV · A: ${esc((x.mass_range || []).join("-"))}</small>${
                x.reference_article_url
                  ? `<small><a class="source-link compact" href="${esc(x.reference_article_url)}" target="_blank"` +
                    ` rel="noopener" data-click="ignoreClick">PDF</a></small>`
                  : ""
              }${
                x.hard_incompatible
                  ? `<small class="warning">Not applicable to the selected projectile</small>`
                  : x.automatic_use_disabled
                    ? `<small class="warning">${esc(tr("automatic_disabled"))}</small>`
                    : ""
              }</div>`,
          )
          .join("")
      : `<div class="empty">${esc(tr("no_data"))}</div>`;
    if (state.ompCandidates.length) selectOMP(0);
    else {
      $("ompDetail").innerHTML = `<div class="empty">${esc(tr("no_data"))}</div>`;
      $("applyOmpBtn").disabled = true;
      drawPotentialPreview("ompPreview", null);
    }
  } catch (e) {
    toast(e.message);
  }
}

async function selectOMP(index) {
  const c = state.ompCandidates[index];
  if (!c) return;
  document
    .querySelectorAll("#ompList .selection-item")
    .forEach((el, i) => el.classList.toggle("active", i === index));
  if (c.hard_incompatible) {
    state.selectedOmp = null;
    $("applyOmpBtn").disabled = true;
    $("ompDetail").innerHTML =
      `<h3>${esc(c.name)}</h3><div class="notice">${esc(c.reason || "This systematic is not defined for the selected projectile.")}</div>` +
      `<p>${esc(c.reference || "")}</p>`;
    drawPotentialPreview("ompPreview", null);
    return;
  }
  if (c.evaluation_error) {
    state.selectedOmp = null;
    $("applyOmpBtn").disabled = true;
    $("ompDetail").innerHTML =
      `<h3>${esc(c.name)}</h3><div class="notice">${esc(localizedText(c.evaluation_error))}</div><p>${esc(localizedText(c.reason || ""))}</p>`;
    drawPotentialPreview("ompPreview", null);
    return;
  }
  try {
    const q = new URLSearchParams({
      projectile: val("wsProjectile"),
      target: val("wsTarget"),
      energy_mev: String(num("wsEnergy")),
    });
    const d = await api(`/global-omp/evaluate/${encodeURIComponent(c.id)}?${q}`);
    state.selectedOmp = d;
    const payload = d.payload || {};
    const articleUrl = d.candidate?.reference_article_url || c.reference_article_url;
    $("ompDetail").innerHTML =
      `<h3>${esc(c.name)}</h3><p>${esc(localizedText(c.reason || ""))}</p>${
        articleUrl
          ? `<p><a class="source-link" href="${esc(articleUrl)}" target="_blank" rel="noopener">Source PDF</a></p>`
          : ""
      }${renderOmpParameterTable(payload)}${(d.warnings || [])
        .map((w) => `<div class="notice">${esc(localizedText(w))}</div>`)
        .join("")}` +
      `<details><summary>${esc(tr("formula_source"))}</summary>` +
      `<pre>${esc(JSON.stringify(d.formula || d.candidate, null, 2))}</pre></details>`;
    drawPotentialPreview("ompPreview", d.preview);
    $("applyOmpBtn").disabled = Boolean(selectedCalculator());
    $("applyOmpBtn").title = c.automatic_use_disabled ? tr("automatic_disabled") : "";
  } catch (e) {
    toast(e.message);
  }
}

function applySelectedOMP() {
  const p = state.selectedOmp?.payload;
  if (!p) return;
  clearInitialPotential();
  const map = {
    real_form: "realForm",
    imaginary_form: "imagForm",
    v0: "v0",
    r0: "r0",
    a: "a0",
    surface_v0: "surfaceV0",
    surface_w0: "surfaceW0",
    surface_real_r0: "surfaceRealR0",
    surface_real_a: "surfaceRealA",
    surface_imag_r0: "surfaceImagR0",
    surface_imag_a: "surfaceImagA",
    w0: "w0",
    imag_r0: "imagR0",
    imag_a: "imagA",
    projectile_radius_r0: "projectileRadiusR0",
    target_radius_r0: "targetRadiusR0",
    coulomb_r0: "coulombR0",
    projectile_spin: "projectileSpin",
    spin_orbit_v0: "soV0",
    spin_orbit_w0: "soW0",
    spin_orbit_real_r0: "soR0",
    spin_orbit_real_a: "soA",
  };
  Object.entries(map).forEach(([key, id]) => {
    if (p[key] !== undefined && $(id)) setOpticalField(id, p[key]);
  });
  closeModal("ompModal");
  updateComponentStates();
  updateGeometryReadout();
  schedulePotentialPreview(0);
  toast(tr("candidate_applied"));
}

export { applySelectedOMP, loadGlobalOMPCandidates, openGlobalOMP, selectOMP };
