import { chartRenderers } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { tr } from "../core/language.js";
import { chartTitle, registerChartExport } from "./export.js";
import {
  axisTicks,
  fmt,
  niceTickStep,
  opticalNumber,
  svgBase,
  tickLabel,
  uncertaintyBarSvg,
  uncertaintyCaption,
} from "./axes.js";
import { scheduleScientificRefresh, scientificLabel } from "./interaction.js";
import { reportedUncertainty } from "../experiments/search.js";

function drawLinearSeries(id, series, xLabel, yLabel, options = {}) {
  const target = $(id);
  if (!target) return;
  if (id !== "chartModalContent")
    chartRenderers.set(id, (next) => drawLinearSeries(next, series, xLabel, yLabel, options));
  let invalid = 0;
  const visible = [];
  for (const s of series) {
    if (!Array.isArray(s.r) || !Array.isArray(s.y) || s.r.length !== s.y.length) {
      invalid++;
      continue;
    }
    const points = s.r.map((x, i) => [x, s.y[i], i]);
    const valid = points.filter(
      ([x, y]) =>
        x !== null &&
        y !== null &&
        Number.isFinite(Number(x)) &&
        Number.isFinite(Number(y)) &&
        (!options.logY || Number(y) > 0),
    );
    invalid += points.length - valid.length;
    if (valid.length) visible.push({ ...s, points, valid });
  }
  const xs = [...new Set(visible.flatMap((s) => s.valid.map((p) => Number(p[0]))))].sort((a, b) => a - b);
  const maps = visible.map((s) => new Map(s.points));
  const errorMaps = visible.map((s) => new Map(s.points.map(([x, y, i]) => [x, s.errors?.[i]])));
  registerChartExport(id, {
    title: scientificLabel(chartTitle(id)),
    columns: [
      xLabel,
      ...visible.flatMap((s) =>
        s.errors
          ? [s.label + " [" + yLabel + "]", "δ " + s.label + " [" + yLabel + "]"]
          : [s.label + " [" + yLabel + "]"],
      ),
    ],
    rows: xs.map((x) => [
      x,
      ...maps.flatMap((m, i) =>
        visible[i].errors ? [m.get(x) ?? "", errorMaps[i].get(x) ?? ""] : [m.get(x) ?? ""],
      ),
    ]),
  });
  if (!visible.length) {
    target.innerHTML = `<div class="empty">${esc(tr("no_data"))}${invalid ? " - coordinate arrays missing or inconsistent" : ""}</div>`;
    return;
  }
  const { root, w, h, m, font } = svgBase(id),
    ys = visible.flatMap((s) =>
      s.valid.flatMap(([x, y, i]) => {
        const error = reportedUncertainty(s.errors?.[i]);
        if (!Number.isFinite(error) || !Number.isFinite(Number(y) + error)) return [Number(y)];
        return [
          Number(y),
          Number(y) + error,
          ...(!options.logY || Number(y) - error > 0 ? [Number(y) - error] : []),
        ];
      }),
    );
  let lo = Math.min(...xs),
    hi = Math.max(...xs);
  if (lo === hi) {
    lo -= 0.5;
    hi += 0.5;
  }
  const xFormat = options.optical ? (v) => opticalNumber(v, options.radiusX ? 3 : 2) : tickLabel;
  const yFormat = options.optical ? opticalNumber : tickLabel;
  const ticks = options.xTicks || axisTicks(lo, hi, { target: 6, angle: Boolean(options.angleX) }),
    xmin = Math.min(lo, ticks[0]),
    xmax = Math.max(hi, ticks.at(-1));
  const ordinate = (y) => (options.logY ? Math.log10(Number(y)) : Number(y));
  const ymin0 = Math.min(...ys.map(ordinate)),
    ymax0 = Math.max(...ys.map(ordinate)),
    step = niceTickStep(ymax0 - ymin0, 5);
  const ymin = Math.floor(ymin0 / step) * step,
    ymax = Math.max(ymin + step, Math.ceil(ymax0 / step) * step);
  const cols = Math.max(1, Math.floor((w - m.l - m.r) / 150)),
    legendRows = Math.ceil(visible.length / cols),
    top = m.t + legendRows * 20,
    bottom = h - m.b;
  const X = (x) => m.l + ((Number(x) - xmin) / (xmax - xmin)) * (w - m.l - m.r),
    Y = (y) => top + ((ymax - ordinate(y)) / (ymax - ymin)) * (bottom - top),
    YT = (y) => top + ((ymax - y) / (ymax - ymin)) * (bottom - top);
  let svg = `<svg viewBox="0 0 ${w} ${h}" role="img"><title>${esc(scientificLabel(chartTitle(id)))}</title><rect width="100%" height="100%" fill="white"/>`;
  ticks.forEach(
    (x) =>
      (svg +=
        `<line x1="${X(x)}" y1="${top}" x2="${X(x)}" y2="${bottom}" stroke="#e3e8e5"/>` +
        `<text x="${X(x)}" y="${h - 20}" text-anchor="middle" font-size="${font.tick}">${xFormat(x)}</text>`),
  );
  for (let y = ymin; y <= ymax + step * 0.001; y += step)
    svg +=
      `<line x1="${m.l}" y1="${YT(y)}" x2="${w - m.r}" y2="${YT(y)}" stroke="#e3e8e5"/>` +
      `<text x="${m.l - 8}" y="${YT(y) + 4}" text-anchor="end" font-size="${font.tick}">${options.logY ? yFormat(10 ** y) : yFormat(y)}</text>`;
  visible.forEach((s, index) => {
    let path = "",
      pen = false;
    for (const [x, y] of s.points) {
      if (
        x === null ||
        y === null ||
        !Number.isFinite(Number(x)) ||
        !Number.isFinite(Number(y)) ||
        (options.logY && Number(y) <= 0)
      ) {
        pen = false;
        continue;
      }
      path += `${pen ? "L" : "M"}${X(x)} ${Y(y)} `;
      pen = true;
    }
    if (!s.pointsOnly)
      svg +=
        `<path d="${path}" fill="none" stroke="${s.color}" stroke-width="${s.width || 2}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""}>` +
        `<title>${esc(s.label)}</title></path>`;
    s.valid.forEach(([x, y, index]) => {
      const error = reportedUncertainty(s.errors?.[index]);
      svg += uncertaintyBarSvg(X(x), Number(y), error, Y, options.logY ? 10 ** ymin : -Infinity, s.color);
      const caption = s.pointsOnly || s.errors ? uncertaintyCaption(error) : "";
      svg +=
        `<circle cx="${X(x)}" cy="${Y(y)}" r="3" fill="${s.pointsOnly ? s.color : "transparent"}">` +
        `<title>${esc(s.label)}: ${esc(xLabel)} = ${options.optical ? xFormat(x) : x}; ${esc(yLabel)} = ${options.optical ? yFormat(y) : fmt(y)}${esc(caption)}</title></circle>`;
    });
    const lx = m.l + (index % cols) * 150,
      ly = m.t + Math.floor(index / cols) * 20;
    const symbol = s.pointsOnly
      ? `<circle cx="${lx + 10}" cy="${ly}" r="3" fill="${s.color}"/>`
      : `<line x1="${lx}" x2="${lx + 20}" y1="${ly}" y2="${ly}" stroke="${s.color}" ${s.width ? `stroke-width="${s.width}"` : ""} ${s.dash ? `stroke-dasharray="${s.dash}"` : ""}/>`;
    svg +=
      symbol +
      `<text x="${lx + 25}" y="${ly + 4}" font-size="${font.legend}">${esc(scientificLabel(s.label))}</text>`;
  });
  svg +=
    `<text x="${(m.l + w - m.r) / 2}" y="${h - 4}" text-anchor="middle" font-size="${font.axis}">${esc(xLabel)}</text>` +
    `<text transform="translate(16 ${(top + bottom) / 2}) rotate(-90)" text-anchor="middle"` +
    ` font-size="${font.axis}">${esc(yLabel)}</text></svg>`;
  root.innerHTML =
    svg +
    (invalid
      ? `<span class="chart-warning">${invalid} invalid/mismatched entries excluded from display; original result retained.</span>`
      : "");
  scheduleScientificRefresh();
}

export { drawLinearSeries };
