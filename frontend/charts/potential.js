import { chartRenderers, palette } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { tr } from "../core/language.js";
import { chartTitle, registerChartExport } from "./export.js";
import { drawLinearSeries } from "./series.js";

function drawPotential(id, before, after) {
  if (id !== "chartModalContent") chartRenderers.set(id, (target) => drawPotential(target, before, after));
  if (!before?.r_fm) {
    $(id).innerHTML = `<div class="empty">${esc(tr("no_potential"))}</div>`;
    registerChartExport(id, { title: chartTitle(id) });
    return;
  }
  const series = [
    {
      r: before.r_fm,
      y: before.central_real_total || before.real_total,
      label: "V start",
      color: palette.deep,
      dash: "5 3",
    },
    {
      r: before.r_fm,
      y: before.imag_total,
      label: "W start",
      color: after?.r_fm ? palette.imaginaryStart : palette.imaginary,
      dash: "5 3",
    },
  ];
  if (after?.r_fm) {
    series.push({
      r: after.r_fm,
      y: after.central_real_total || after.real_total,
      label: "V fit",
      color: palette.green,
    });
    series.push({ r: after.r_fm, y: after.imag_total, label: "W fit", color: palette.imaginary });
  }
  drawLinearSeries(id, series, "r, fm", "V, W, MeV", { optical: true, radiusX: true });
}

function drawPotentialPreview(id, p) {
  if (id !== "chartModalContent") chartRenderers.set(id, (target) => drawPotentialPreview(target, p));
  if (!p) {
    $(id).innerHTML = `<div class="empty">${esc(tr("no_preview"))}</div>`;
    registerChartExport(id, { title: chartTitle(id) });
    return;
  }
  const series = [
    { r: p.r_fm, y: p.central_real_total || p.real_total, label: tr("real"), color: palette.deep },
    { r: p.r_fm, y: p.imag_total, label: tr("imaginary"), color: palette.imaginary },
  ];
  drawLinearSeries(id, series, "r, fm", "V, W, MeV", { optical: true, radiusX: true });
}

export { drawPotential, drawPotentialPreview };
