import { state } from "../core/state.js";
import { $, esc, setOpticalField, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { showPage } from "../core/navigation.js";
import { tr } from "../core/language.js";
import {
  datasetAuthors,
  datasetQuality,
  datasetSystem,
  observableDisplay,
  particleText,
} from "./datasets.js";
import {
  applyWorkspace,
  refreshDatasetSelector,
  renderSelectedDatasetCharts,
  setCurrentDatasetLocal,
} from "./workspace.js";
import { renderExperiment } from "./detail.js";

function renderObjectSummary(o) {
  return `<pre>${esc(JSON.stringify(o, null, 2))}</pre>`;
}

async function searchExperiments() {
  $("experimentList").textContent = tr("searching_exfor");
  const energyText = val("expEnergy").trim();
  const q = new URLSearchParams({
    projectile: val("expProjectile"),
    target: val("expTarget"),
    channel: "elastic",
    max_datasets: energyText ? "18" : "30",
  });
  if (energyText && Number(energyText) > 0) q.set("energy_mev", energyText);
  try {
    const data = await api(`/exfor/search?${q}`);
    const items = (data.dataset_frames || []).sort(compareDatasetQuality);
    renderExperimentList(items);
    if (items.length) selectExperiment(0);
    else $("experimentList").innerHTML = `<div class="empty">${esc(tr("no_angular_distributions"))}</div>`;
  } catch (e) {
    $("experimentList").innerHTML = `<div class="notice">${esc(e.message)}</div>`;
    toast(e.message);
  }
}

async function loadLocalExperiments() {
  try {
    const q = new URLSearchParams({
      projectile: val("expProjectile"),
      target: val("expTarget"),
      reaction_type: "elastic",
      status: "active",
      limit: "500",
    });
    const data = await api(`/datasets/catalog?${q}`);
    renderExperimentList(data.items || []);
    if ((data.items || []).length) selectExperiment(0);
  } catch (e) {
    toast(e.message);
  }
}

async function uploadExperimentCsv(event) {
  const input = event?.target || $("experimentCsvFile"),
    file = input?.files?.[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  form.append("projectile", val("expProjectile") || val("wsProjectile") || "");
  form.append("target", val("expTarget") || val("wsTarget") || "");
  const energy = Number(val("expEnergy") || val("wsEnergy"));
  if (Number.isFinite(energy) && energy > 0) form.append("energy_mev", String(energy));
  form.append("energy_frame", val("wsEnergyFrame") || "lab");
  form.append("angle_frame", val("expAngleFrame") || "cm");
  form.append("value_frame", val("expValueFrame") || val("expAngleFrame") || "cm");
  form.append("use_llm", "true");
  form.append("save", "true");
  toast(tr("importing_csv"));
  try {
    const data = await api("/datasets/import-table", { method: "POST", body: form }),
      d = data.record || data.dataset_frame;
    if (!d) throw new Error(tr("csv_import_failed"));
    const projectile = particleText(d.projectile),
      target = particleText(d.target),
      beam = Number(d.energy_mev);
    if (projectile) {
      $("expProjectile").value = projectile;
      $("wsProjectile").value = projectile;
    }
    if (target) {
      $("expTarget").value = target;
      $("wsTarget").value = target;
    }
    if (Number.isFinite(beam) && beam > 0) {
      $("expEnergy").value = beam;
      setOpticalField("wsEnergy", beam);
    }
    if (d.energy_frame) $("wsEnergyFrame").value = d.energy_frame;
    const existing = (state.experimentMatches || []).filter((item) => String(item.id) !== String(d.id));
    renderExperimentList([d, ...existing]);
    selectExperiment(0);
    await refreshDatasetSelector();
    setCurrentDatasetLocal(d, { syncSystem: true });
    await applyWorkspace({ quiet: true });
    toast(tr("csv_imported"));
  } catch (e) {
    toast(e.message || tr("csv_import_failed"));
  } finally {
    if (input) input.value = "";
  }
}

function reportedUncertainty(raw) {
  if (typeof raw !== "number" && (typeof raw !== "string" || !raw.trim())) return NaN;
  const value = Math.abs(Number(raw));
  return Number.isFinite(value) && value > 0 ? value : NaN;
}

function pointUncertainty(point) {
  const value = Math.abs(Number(point?.value ?? point?.data));
  const canonicalKind = String(point?.uncertainty_kind || "").toLowerCase(),
    sourceMode = String(
      point?.uncertainty_source_mode || point?.uncertainty_unit || point?.error_unit || "",
    ).toLowerCase();
  const directKeys = [
    "uncertainty",
    "error",
    "sigma",
    "data_error",
    "data_err",
    "err_total",
    "err_tot",
    "err_t",
    "total_error",
    "total_uncertainty",
    "ddata",
    "dy",
    "stddev",
  ];
  for (const key of directKeys) {
    const direct = reportedUncertainty(point?.[key]);
    if (!Number.isFinite(direct)) continue;
    if (canonicalKind === "absolute") return Math.abs(direct);
    if (
      sourceMode.includes("percent") ||
      sourceMode.includes("per-cent") ||
      sourceMode.includes("pct") ||
      sourceMode.includes("%")
    )
      return Number.isFinite(value) ? (value * Math.abs(direct)) / 100 : NaN;
    if (sourceMode.includes("relative") || sourceMode.includes("fraction") || sourceMode.includes("no-dim"))
      return Number.isFinite(value) ? value * Math.abs(direct) : NaN;
    return Math.abs(direct);
  }
  const components = ["uncertainty_stat", "uncertainty_sys", "error_stat", "error_sys", "err_stat", "err_sys"]
    .map((key) => reportedUncertainty(point?.[key]))
    .filter(Number.isFinite);
  const plusMinus = [reportedUncertainty(point?.err_plus), reportedUncertainty(point?.err_minus)].filter(
    Number.isFinite,
  );
  if (plusMinus.length) components.push(Math.max(...plusMinus));
  for (const key of ["uncertainty_percent", "error_percent", "err_percent", "err_pct", "data_err_percent"]) {
    const percent = reportedUncertainty(point?.[key]);
    if (Number.isFinite(percent) && Number.isFinite(value))
      components.push((value * Math.abs(percent)) / 100);
  }
  for (const key of ["uncertainty_relative", "error_relative", "relative_error"]) {
    const relative = reportedUncertainty(point?.[key]);
    if (Number.isFinite(relative) && Number.isFinite(value)) components.push(value * Math.abs(relative));
  }
  if (!components.length) return NaN;
  if (components.length === 1) return components[0];
  return Math.sqrt(components.reduce((sum, x) => sum + x * x, 0));
}

function pointUncertaintyPercent(point) {
  const direct = reportedUncertainty(point?.uncertainty_percent ?? point?.error_percent);
  if (Number.isFinite(direct)) return direct;
  const value = Math.abs(Number(point?.value ?? point?.data)),
    absolute = pointUncertainty(point);
  return Number.isFinite(value) && value > 0 && Number.isFinite(absolute)
    ? (100 * Math.abs(absolute)) / value
    : NaN;
}

function datasetSourceUrl(d) {
  const meta = d?.metadata || {},
    prov = d?.provenance || {};
  const url = d?.source_url || meta.source_url || prov.source_url || "";
  return /^https:\/\/nds\.iaea\.org\/exfor(?:\/|$)/i.test(String(url)) ? String(url) : "";
}

function compareDatasetQuality(a, b) {
  const qa = datasetQuality(a),
    qb = datasetQuality(b);
  if (qb.score !== qa.score) return qb.score - qa.score;
  const ua =
    (a.points || []).filter((p) => Number.isFinite(pointUncertainty(p))).length /
    Math.max(1, (a.points || []).length);
  const ub =
    (b.points || []).filter((p) => Number.isFinite(pointUncertainty(p))).length /
    Math.max(1, (b.points || []).length);
  if (ub !== ua) return ub - ua;
  return (b.points || []).length - (a.points || []).length;
}

function formatExforSubentry(value) {
  const compact = String(value ?? "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "");
  const match = compact.match(/^([A-Z0-9]*?)(\d{3})([A-Z]+)?$/);
  return match && match[1] ? [match[1], match[2], match[3]].filter(Boolean).join(".") : String(value ?? "");
}

function experimentDisplayId(d) {
  const meta = d?.metadata || {};
  return (
    meta.dataset_id_display ||
    meta.exfor_entry_display ||
    formatExforSubentry(meta.exfor_entry || meta.entry || d?.source_id || d?.id)
  );
}

function renderExperimentList(items) {
  state.experimentMatches = [...(items || [])].sort(compareDatasetQuality);
  items = state.experimentMatches;
  $("experimentCount").textContent = items.length;
  $("experimentList").innerHTML =
    items
      .map((d, i) => {
        const q = datasetQuality(d),
          authors = datasetAuthors(d),
          displayId = experimentDisplayId(d),
          sourceUrl = datasetSourceUrl(d),
          points = d.points || [],
          reported = points.filter((p) => Number.isFinite(pointUncertainty(p))).length,
          coverage = reported ? `${Math.round((reported / Math.max(1, points.length)) * 100)}%` : "-";
        return (
          `<div class="selection-item" data-index="${i}" data-click="selectExperiment" data-arg="${i}">` +
          `<div class="selection-title-row"><b>${esc(d.title || displayId || d.id)}</b>${
            sourceUrl
              ? `<a class="source-link compact" href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer" data-click="ignoreClick">EXFOR</a>`
              : ""
          }</div>` +
          `<small>${displayId ? `${esc(displayId)} · ` : ""}${esc(datasetSystem(d))} · ${esc(d.energy_mev ?? "?")} MeV · ${points.length} ${esc(tr("points"))}</small>` +
          `<small>${esc(observableDisplay(d))} · ${esc(authors.join(", ") || d.source || d.provenance?.source || "")}</small>` +
          `<small><span class="pill">Q ${q.score}/100</span> · σ ${coverage}</small></div>`
        );
      })
      .join("") || `<div class="empty">${esc(tr("no_datasets"))}</div>`;
}

function selectExperiment(index) {
  const d = state.experimentMatches[index];
  if (!d) return;
  state.currentExperiment = d;
  document
    .querySelectorAll("#experimentList .selection-item")
    .forEach((el, i) => el.classList.toggle("active", i === index));
  renderExperiment(d);
}

async function selectCurrentExperiment(openCalculator = false) {
  const d = state.currentExperiment;
  if (!d) return toast(tr("select_dataset"));
  const buttons = [$("useExperimentBtn"), $("useExperimentOpenBtn")].filter(Boolean);
  buttons.forEach((button) => (button.disabled = true));
  try {
    setCurrentDatasetLocal(d, { syncSystem: true, renderCharts: true });
    let saved = d;
    const alreadySaved = state.datasets.some((item) => String(item.id) === String(d.id));
    if (!alreadySaved) {
      try {
        const response = await api("/kb/datasets", {
          method: "POST",
          body: JSON.stringify({
            frame: d,
            source: d.provenance?.source || d.source || "selected_experiment",
          }),
        });
        saved = response.record || d;
      } catch (error) {
        console.warn("Dataset persistence failed after local activation", error);
      }
    }
    state.datasets = [saved, ...state.datasets.filter((item) => String(item.id) !== String(saved.id))];
    setCurrentDatasetLocal(saved, { syncSystem: true, renderCharts: true });
    try {
      await applyWorkspace({ quiet: true });
    } catch (error) {
      console.warn("Workspace synchronization failed", error);
    }
    try {
      await refreshDatasetSelector();
      setCurrentDatasetLocal(saved, { syncSystem: true, renderCharts: true });
    } catch (error) {
      console.warn("Dataset catalog refresh failed", error);
    }
    toast(tr("dataset_selected"));
    if (openCalculator) {
      showPage("optical");
      requestAnimationFrame(() => renderSelectedDatasetCharts(saved));
    }
  } catch (e) {
    toast(e.message || String(e));
  } finally {
    buttons.forEach((button) => (button.disabled = false));
  }
}

export {
  datasetSourceUrl,
  formatExforSubentry,
  loadLocalExperiments,
  pointUncertainty,
  pointUncertaintyPercent,
  renderExperimentList,
  renderObjectSummary,
  reportedUncertainty,
  searchExperiments,
  selectCurrentExperiment,
  selectExperiment,
  uploadExperimentCsv,
};
