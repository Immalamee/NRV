import { state } from "../core/state.js";
import { $, esc, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { localText, tr } from "../core/language.js";
import { datasetById, normalizedParticle } from "./datasets.js";
import {
  drawWorkspaceMeasurements,
  renderCurrentDatasetState,
  renderSelectedDatasetCharts,
  workspace,
} from "./workspace.js";
import { scheduleCalculatorReadiness, selectedCalculator } from "../optical/calculators.js";
import { applyAutoAngularWindow } from "../optical/request.js";
import { updateScientificFitAvailability } from "../optical/availability.js";

const additionalSeriesIds = new Set();

function selectedSeriesIds() {
  return [...new Set([val("wsDataset"), ...additionalSeriesIds].filter(Boolean))];
}

function seriesSelection() {
  const ids = selectedSeriesIds();
  return ids.length > 1 ? { dataset_series_ids: ids, stitch_series: Boolean(state.stitchSeries) } : {};
}

function positionSeriesPopover() {
  const popover = $("experimentSeriesPopover"),
    trigger = $("experimentSeriesPicker");
  if (!popover?.matches(":popover-open")) return;
  const anchor = trigger.getBoundingClientRect();
  popover.style.width = `${Math.min(window.innerWidth - 16, Math.max(260, trigger.closest(".es-dataset-panel").clientWidth))}px`;
  popover.style.left = `${Math.max(8, Math.min(anchor.left, window.innerWidth - popover.offsetWidth - 8))}px`;
  const requestedTop = anchor.bottom + 4;
  popover.style.top = `${Math.max(
    8,
    requestedTop + popover.offsetHeight <= window.innerHeight - 8
      ? requestedTop
      : anchor.top - popover.offsetHeight - 4,
  )}px`;
}

function renderSeriesPicker() {
  const choices = $("experimentSeriesChoices");
  if (!choices) return;
  const primary = val("wsDataset"),
    selected = selectedSeriesIds();
  const projectile = normalizedParticle(val("wsProjectile")),
    target = normalizedParticle(val("wsTarget"));
  const candidates = state.datasets.filter(
    (d) =>
      selected.includes(String(d.id)) ||
      (normalizedParticle(d.projectile) === projectile && normalizedParticle(d.target) === target),
  );
  for (const id of selected)
    if (!candidates.some((d) => d.id === id)) candidates.push(datasetById(id) || { id });
  const html = candidates
    .map(
      (d) => `<label><input type="checkbox" value="${esc(d.id)}"
    ${selected.includes(String(d.id)) ? "checked" : ""} ${String(d.id) === primary ? "disabled" : ""}>
    <span>${esc(d.title || d.source_id || d.id)}${d.energy_mev == null ? "" : ` · ${esc(d.energy_mev)} MeV`}</span></label>`,
    )
    .join("");
  const focused = choices.contains(document.activeElement) ? document.activeElement.value : null;
  if (choices.dataset.content !== html) {
    choices.dataset.content = html;
    choices.innerHTML = html || `<span class="muted">${esc(tr("no_data"))}</span>`;
    if (focused) [...choices.querySelectorAll("input")].find((input) => input.value === focused)?.focus();
  }
  $("experimentSeriesCount").textContent = selected.length ? `(${selected.length})` : "";
  $("experimentSeriesPicker").hidden = !primary && !candidates.length;
  if (selected.length < 2) state.stitchSeries = false;
}

let seriesValidationRequest;
let preview;

function selectionKey() {
  return JSON.stringify([workspace(), selectedSeriesIds(), state.stitchSeries]);
}

function validatedPreview() {
  return preview?.key === selectionKey() ? preview.data : null;
}

async function validateSelectedSeries() {
  seriesValidationRequest?.abort();
  if (preview?.key !== selectionKey()) preview = null;
  const ids = selectedSeriesIds(),
    status = $("experimentSeriesStatus");
  if (ids.length < 2) {
    status.textContent = "";
    return;
  }
  const key = selectionKey();
  const controller = (seriesValidationRequest = new AbortController());
  const { projectile, target, energy_mev, energy_frame } = workspace();
  try {
    status.textContent = "";
    const result = await api("/datasets/validate-series", {
      method: "POST",
      signal: controller.signal,
      body: JSON.stringify({
        dataset_ids: ids,
        projectile,
        target,
        energy_mev,
        energy_frame,
        locale: state.lang,
        stitch_series: Boolean(state.stitchSeries),
      }),
    });
    if (controller.signal.aborted || key !== selectionKey()) return;
    if (state.stitchSeries && result.preview) {
      preview = { key, data: result.preview };
      if (!state.opticalResult) {
        drawWorkspaceMeasurements(datasetById(ids[0]));
        applyAutoAngularWindow();
      }
      status.textContent = localText(
        `Объединено для расчёта. Точек осталось ${result.selected_points} из ${result.original_points}.`,
        `Combined for calculation. Kept ${result.selected_points} of ${result.original_points} points.`,
      );
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    preview = null;
    if (!state.opticalResult) drawWorkspaceMeasurements(datasetById(ids[0]));
    status.textContent = error.message;
  }
}

function refreshSeriesSelection() {
  state.opticalResult = null;
  renderCurrentDatasetState();
  renderSelectedDatasetCharts(datasetById(val("wsDataset")));
  applyAutoAngularWindow();
  updateScientificFitAvailability();
  void validateSelectedSeries();
  if (selectedCalculator()) scheduleCalculatorReadiness();
}

export {
  additionalSeriesIds,
  positionSeriesPopover,
  refreshSeriesSelection,
  renderSeriesPicker,
  selectedSeriesIds,
  seriesSelection,
  validatedPreview,
  validateSelectedSeries,
};
