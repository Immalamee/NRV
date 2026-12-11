import { state } from "../core/state.js";
import { $ } from "../core/controls.js";
import { tr } from "../core/language.js";

const opticalFormats = Object.fromEntries(
  ["ru", "en"].map((locale) => [
    locale,
    [2, 3].map(
      (digits) => new Intl.NumberFormat(locale, { maximumFractionDigits: digits, useGrouping: false }),
    ),
  ]),
);

function opticalNumber(value, digits = 2) {
  if (value === null || value === undefined || value === "") return "-";
  const n = Number(value);
  if (!Number.isFinite(n)) return "-";
  if (n !== 0 && Math.abs(n) < 0.5 * 10 ** -digits) return n.toExponential(digits);
  return (opticalFormats[state.lang] || opticalFormats.en)[digits === 3 ? 1 : 0].format(n);
}

function fmt(v) {
  if (v === null || v === undefined || v === "") return "-";
  const n = Number(v);
  if (!Number.isFinite(n)) return "-";
  if (Math.abs(n) >= 1000 || (Math.abs(n) < 0.001 && n !== 0)) return n.toExponential(3);
  return Number(n.toPrecision(5)).toString();
}

function svgBase(id) {
  const root = $(id),
    compact = root.matches("[data-omp-chart],[data-dataset-chart]") && root.clientWidth < 320;
  const w = Math.max(root.clientWidth, compact ? 160 : 320),
    h = Math.max(root.clientHeight, 220);
  if (compact)
    return {
      root,
      w,
      h,
      m: { l: 42, r: 12, t: 15, b: 40 },
      font: { tick: 10, exponent: 8, axis: 11, legend: 10 },
    };
  const large = root.classList.contains("enlarged") || w >= 900;
  return {
    root,
    w,
    h,
    m: { l: large ? 88 : 70, r: large ? 24 : 18, t: large ? 24 : 18, b: large ? 58 : 48 },
    font: { tick: large ? 16 : 12, exponent: large ? 12 : 9, axis: large ? 17 : 13, legend: large ? 14 : 11 },
  };
}

function niceTickStep(range, target = 6, base = 1) {
  const safe = Math.max(Math.abs(Number(range)) || 0.000001, 0.000001),
    rough = safe / Math.max(2, target),
    power = Math.floor(Math.log10(rough / base)),
    unit = base * Math.pow(10, power),
    ratio = rough / unit;
  const choices = base === 15 ? [1, 2, 3, 5, 10] : [1, 2, 2.5, 5, 10];
  return unit * choices.find((x) => ratio <= x) || unit * 10;
}

function axisTicks(min, max, { angle = false, target = 6 } = {}) {
  if (
    angle &&
    Number.isFinite(Number(min)) &&
    Number.isFinite(Number(max)) &&
    Number(min) <= 15 &&
    Number(max) >= 165 &&
    Number(min) >= 0 &&
    Number(max) <= 180
  )
    return Array.from({ length: 13 }, (_, i) => i * 15);
  let lo = Number(min),
    hi = Number(max);
  if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi <= lo) return [Number.isFinite(lo) ? lo : 0];
  if (angle) {
    // Для углов начинаем с шага 15°, на широком диапазоне подписи могут налезать друг на друга
    lo = Math.max(0, lo);
    const span = hi - lo;
    const angleSteps = [1, 2, 5, 10, 15, 30, 45, 60, 90, 180, 360];
    const step = angleSteps.find((candidate) => span / candidate <= target) || 360;
    const start = Math.floor(lo / step) * step,
      end = Math.ceil(hi / step) * step,
      ticks = [];
    for (let x = start; x <= end + step * 0.001 && ticks.length < 80; x += step)
      ticks.push(Number(x.toPrecision(12)));
    return ticks;
  }
  const step = niceTickStep(hi - lo, target, 1),
    start = Math.floor(lo / step) * step,
    end = Math.ceil(hi / step) * step,
    ticks = [];
  for (let x = start; x <= end + step * 0.001 && ticks.length < 80; x += step)
    ticks.push(Number(x.toPrecision(12)));
  if (!ticks.length || ticks[ticks.length - 1] < hi) ticks.push(Number(end.toPrecision(12)));
  return ticks;
}

function tickLabel(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "";
  if (n === 0) return "0";
  if (Math.abs(n) >= 1000 || Math.abs(n) < 0.01) return n.toExponential(1).replace("e+", "e");
  return Number(n.toFixed(Math.abs(n) >= 100 ? 0 : Math.abs(n) >= 10 ? 1 : 2)).toString();
}

function uncertaintyCaption(error) {
  return Number.isFinite(error) ? ` ± ${fmt(error)}` : tr("axes_uncertainty_not_reported");
}

function uncertaintyBarSvg(x, value, error, Y, lowerLimit, color, cap = 5) {
  if (!Number.isFinite(error) || !Number.isFinite(value + error)) return "";
  const high = Y(value + error),
    low = Y(Math.max(value - error, lowerLimit));
  const base =
    value - error < lowerLimit ? `M ${x - 3} ${low - 4} l 3 4 l 3 -4` : `M ${x - cap} ${low} h ${2 * cap}`;
  return (
    `<path class="chart-error-bar" d="M ${x} ${high} V ${low} M ${x - cap} ${high} h ${2 * cap} ${base}"` +
    ` stroke="${color}" stroke-width="1.4" fill="none" pointer-events="none"/>`
  );
}

const experimentColors = [
  "#a05229",
  "#426eae",
  "#a34574",
  "#007d78",
  "#836726",
  "#7258a6",
  "#be514e",
  "#516229",
];

const experimentColorById = new Map();

function experimentSeriesLabel(row, series) {
  const label = (item) => item.source_id || item.title || item.series_id;
  return series.some((other) => other !== row && label(other) === label(row)) ? row.series_id : label(row);
}

function experimentColor(id) {
  if (!experimentColorById.has(id)) {
    const index = experimentColorById.size;
    experimentColorById.set(id, experimentColors[index] || `hsl(${(index * 137.5) % 360} 60% 37%)`);
  }
  return experimentColorById.get(id);
}

export {
  axisTicks,
  experimentColor,
  experimentSeriesLabel,
  fmt,
  niceTickStep,
  opticalFormats,
  opticalNumber,
  svgBase,
  tickLabel,
  uncertaintyBarSvg,
  uncertaintyCaption,
};
