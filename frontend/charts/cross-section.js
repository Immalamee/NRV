import { chartRenderers, palette } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { tr } from "../core/language.js";
import { chartTitle, registerChartExport } from "./export.js";
import {
  axisTicks,
  experimentColor,
  experimentSeriesLabel,
  fmt,
  niceTickStep,
  svgBase,
  tickLabel,
  uncertaintyBarSvg,
  uncertaintyCaption,
} from "./axes.js";
import { scheduleScientificRefresh } from "./interaction.js";
import { pointUncertainty, reportedUncertainty } from "../experiments/search.js";

function plotCrossSection(id, angles, exp, errors, before, after, opts = {}) {
  const theoryXs = (angles || []).map(Number),
    experimentalXs = ((opts.experimentalAngles?.length ? opts.experimentalAngles : angles) || []).map(Number);
  if (id !== "chartModalContent") {
    const snapshot = {
      angles: [...theoryXs],
      exp: [...(exp || [])],
      errors: [...(errors || [])],
      before: [...(before || [])],
      after: [...(after || [])],
      opts: { ...opts, experimentalAngles: [...experimentalXs] },
    };
    chartRenderers.set(id, (target) =>
      drawCrossSection(
        target,
        snapshot.angles,
        snapshot.exp,
        snapshot.errors,
        snapshot.before,
        snapshot.after,
        snapshot.opts,
      ),
    );
  }
  const beforeXs = opts.beforeAngles || theoryXs;
  const measurements = opts.measurements
    ? opts.measurements.map((p) => ({
        x: Number(p.angle_deg ?? p.angle),
        y: Number(p.value ?? p.data),
        error: pointUncertainty(p),
        series: p.display_series_id ?? p.series_id,
        contributors: p.contributors,
        pointId: p.id,
      }))
    : experimentalXs.flatMap((x, i) =>
        exp[i] == null ? [] : [{ x, y: Number(exp[i]), error: reportedUncertainty(errors[i]) || null }],
      );
  const uniqueAngles = [
    ...new Set([...theoryXs, ...beforeXs, ...measurements.map((p) => p.x)].filter(Number.isFinite)),
  ].sort((a, b) => a - b);
  const mapSeries = (xs, values) => {
    const out = new Map();
    xs.forEach((x, i) => out.set(x, values?.[i]));
    return out;
  };
  const errorValues = (errors || []).map((value) => reportedUncertainty(value) || null);
  const expMap = mapSeries(experimentalXs, exp),
    errMap = mapSeries(experimentalXs, errorValues),
    beforeMap = mapSeries(beforeXs, before),
    afterMap = mapSeries(theoryXs, after);
  let exported =
    opts.externalCurve && (exp?.length || before?.length)
      ? {
          title: chartTitle(id),
          columns: [opts.xLabel, opts.yLabel, "experiment", "uncertainty", "before_fit", "calculated"],
          rows: uniqueAngles.map((x) => [
            x,
            opts.yLabel,
            expMap.get(x) ?? "",
            errMap.get(x) ?? "",
            beforeMap.get(x) ?? "",
            afterMap.get(x) ?? "",
          ]),
        }
      : opts.externalCurve
        ? {
            title: chartTitle(id),
            columns: [opts.xLabel, opts.yLabel],
            rows: theoryXs.map((x, i) => [x, after[i]]),
          }
        : {
            title: chartTitle(id),
            columns: ["theta_deg", "experimental", "uncertainty", "calculated_before", "calculated_after"],
            rows: uniqueAngles.map((x) => [
              x,
              expMap.get(x) ?? "",
              errMap.get(x) ?? "",
              beforeMap.get(x) ?? "",
              afterMap.get(x) ?? "",
            ]),
          };
  if (opts.measurements || measurements.length > new Set(measurements.map((p) => p.x)).size) {
    exported = {
      columns: [
        "theta_deg",
        "series_id",
        "point_id",
        "experimental",
        "uncertainty",
        "calculated_before",
        "calculated_after",
      ],
      rows: [
        ...measurements.map((p, index) => [
          p.x,
          p.series || "",
          p.pointId || index + 1,
          p.y,
          p.error ?? "",
          "",
          "",
        ]),
        ...uniqueAngles
          .filter((x) => beforeMap.get(x) != null || afterMap.get(x) != null)
          .map((x) => [x, "", "", "", "", beforeMap.get(x) ?? "", afterMap.get(x) ?? ""]),
      ],
    };
  }
  registerChartExport(id, exported);
  const chart = $(id);
  // Пока калькулятор скрыт, выбор другой серии может заменить график
  // При открытии его нужно перерисовать даже при прежних размерах окна
  if (!chart.clientWidth || !chart.clientHeight) {
    chart.dataset.redrawOnShow = "1";
    delete chart.dataset.renderSize;
    return;
  }
  delete chart.dataset.redrawOnShow;
  const { root, w, h, m, font } = svgBase(id);
  const allX = uniqueAngles;
  const linear =
    (opts.externalCurve && [...before, ...after].some((value) => value === 0)) ||
    measurements.some((p) => p.y === 0);
  const plottable = (value) =>
    value !== null &&
    value !== undefined &&
    Number.isFinite(Number(value)) &&
    (linear ? value >= 0 : value > 0);
  const allY = [
    ...before,
    ...after,
    ...measurements.flatMap(({ y, error }) => (error > 0 ? [y, y + error, y - error] : [y])),
  ]
    .filter(plottable)
    .map(Number);
  if (!allX.length || !allY.length) {
    root.innerHTML = `<div class="empty">${esc(tr("no_data"))}</div>`;
    return;
  }
  const angleMin = allX[0],
    angleMax = allX.at(-1),
    padding = angleMin === angleMax ? (opts.angleUnit === "rad" ? 0.01 : 0.5) : 0;
  const angleTicks = axisTicks(Math.max(0, angleMin - padding), angleMax + padding, {
    angle: opts.angleUnit !== "rad",
    target: w > 700 ? 8 : 6,
  });
  const xmin = angleTicks[0],
    xmax = angleTicks.at(-1);
  let min = Infinity,
    max = 0;
  for (const value of allY) {
    min = Math.min(min, value);
    max = Math.max(max, value);
  }
  const logMin = linear ? 0 : Math.floor(Math.log10(min) - Math.log10(1.5));
  const logMax = linear ? 1 : Math.ceil(Math.log10(max) + Math.log10(1.5));
  const logStep = Math.max(1, Math.round(niceTickStep(logMax - logMin, 5, 1)));
  const yTicks = linear ? axisTicks(0, max || 1) : [];
  if (!linear) for (let e = Math.ceil(logMin / logStep) * logStep; e <= logMax; e += logStep) yTicks.push(e);
  const visible = (x) => Number.isFinite(x.x) && plottable(x.y);
  const visibleMeasurements = measurements.filter(visible);
  const visibleIds = new Set();
  for (const point of visibleMeasurements) {
    visibleIds.add(point.series);
    for (const row of point.contributors || []) visibleIds.add(row.series_id);
  }
  const sources = opts.experimentalSeries?.[0]?.display_series || opts.experimentalSeries;
  const experimentStyles = new Map(
    sources?.map((row, index) => {
      const color = index === 0 ? palette.deep : experimentColor(row.series_id);
      const fill = index === 0 ? palette.laurel : color;
      return [row.series_id, { label: experimentSeriesLabel(row, sources), color, fill, points: true }];
    }),
  );
  const defaultExperiment = {
    label: tr("experimental_points"),
    color: palette.deep,
    fill: palette.laurel,
    points: true,
  };
  const legendItems = [...experimentStyles].filter(([id]) => visibleIds.has(id)).map(([, style]) => style);
  if ([...visibleIds].some((id) => !experimentStyles.has(id))) legendItems.push(defaultExperiment);
  const hasBefore = before.some((y, i) => Number.isFinite(beforeXs[i]) && plottable(y));
  const hasAfter = after.some((y, i) => Number.isFinite(theoryXs[i]) && plottable(y));
  const beforeStyle = {
    label: opts.beforeLabel || tr(hasAfter ? "before_fit" : "calculated_curve"),
    color: "#63547f",
    width: hasAfter ? 1.25 : 2,
    dash: hasAfter ? "5 3" : "",
  };
  const afterStyle = { label: opts.afterLabel || tr("after_fit"), color: palette.green, width: 2.5 };
  if (hasBefore) legendItems.push(beforeStyle);
  if (hasAfter) legendItems.push(afterStyle);
  const showLegend = legendItems.length && (!opts.experimentOnly || experimentStyles.size);
  const legendRowHeight = font.legend + 6;
  const legend = [];
  let legendRow = 0;
  if (showLegend) {
    const availableWidth = w - m.l - m.r - 8;
    const context = document.createElement("canvas").getContext("2d");
    context.font = `${font.legend}px ${getComputedStyle(root).fontFamily}`;
    let offset = 0;
    for (const item of legendItems) {
      let label = item.label;
      if (context.measureText(label).width + 31 > availableWidth) {
        let length = label.length;
        while (length > 0 && context.measureText(label.slice(0, length) + "…").width + 31 > availableWidth)
          length--;
        label = label.slice(0, length) + "…";
      }
      const width = context.measureText(label).width + 31;
      if (offset && offset + width > availableWidth) {
        legendRow++;
        offset = 0;
      }
      legend.push({ ...item, displayLabel: label, x: offset, y: legendRow * legendRowHeight });
      offset += width + 16;
    }
  }
  const legendReserve = showLegend ? (legendRow + 1) * legendRowHeight + 12 : 0,
    plotTop = m.t + legendReserve,
    plotBottom = h - m.b;
  const X = (x) => m.l + ((x - xmin) / (xmax - xmin || 1)) * (w - m.l - m.r);
  const yPosition = (fraction) => plotBottom - fraction * (plotBottom - plotTop);
  const Y = (y) => yPosition(linear ? y / yTicks.at(-1) : (Math.log10(y) - logMin) / (logMax - logMin || 1));
  let svg = `<svg viewBox="0 0 ${w} ${h}" role="img"><rect width="100%" height="100%" fill="white"/>`;
  const angleTickFont = Math.min(font.tick, Math.max(8, (w - m.l - m.r) / angleTicks.length / 2));
  angleTicks.forEach((x) => {
    svg +=
      `<line x1="${X(x)}" y1="${plotTop}" x2="${X(x)}" y2="${h - m.b}" stroke="#e3e8e5"/>` +
      `<text x="${X(x)}" y="${h - 17}" text-anchor="middle" font-size="${angleTickFont}" fill="${palette.gray}">${tickLabel(x)}</text>`;
  });
  yTicks.forEach((tick) => {
    const y = linear ? Y(tick) : yPosition((tick - logMin) / (logMax - logMin || 1));
    const label = linear
      ? tickLabel(tick)
      : `10<tspan baseline-shift="super" font-size="${font.exponent}">${tick}</tspan>`;
    svg +=
      `<line x1="${m.l}" y1="${y}" x2="${w - m.r}" y2="${y}" stroke="#e3e8e5"/>` +
      `<text x="${m.l - 8}" y="${y + 4}" text-anchor="end" font-size="${font.tick}" fill="${palette.gray}">${label}</text>`;
  });
  let gapLimit = Infinity;
  if (!opts.externalCurve) {
    const gaps = [];
    for (let i = 1; i < theoryXs.length; i++) {
      const gap = theoryXs[i] - theoryXs[i - 1];
      if (gap > 0 && Number.isFinite(gap)) gaps.push(gap);
    }
    gaps.sort((a, b) => a - b);
    gapLimit = Math.max(15, (gaps[Math.floor(gaps.length / 2)] || 0) * 5);
  }
  function path(xs, values, { color, dash, label, width }) {
    const numeric = (values || []).map(Number);
    const chunks = [],
      tooltips = [];
    let cur = [];
    for (let i = 0; i < xs.length; i++) {
      const y = numeric[i],
        previous = numeric[i - 1];
      const invalid = !Number.isFinite(xs[i]) || !plottable(values[i]);
      const angularGap = i > 0 && xs[i] - xs[i - 1] > gapLimit;
      const jump =
        !opts.externalCurve &&
        i > 0 &&
        Number.isFinite(previous) &&
        previous > 0 &&
        Number.isFinite(y) &&
        y > 0 &&
        Math.max(y / previous, previous / y) > 1e4;
      if (invalid || angularGap || jump) {
        if (cur.length) {
          chunks.push(cur);
          cur = [];
        }
        if (invalid) continue;
      }
      cur.push(`${X(xs[i])},${Y(y)}`);
      tooltips.push(
        `<circle cx="${X(xs[i])}" cy="${Y(y)}" r="3" fill="${opts.externalCurve && xs.length === 1 ? color : "transparent"}">` +
          `<title>${esc(label)}: ${esc(opts.xLabel || "θ_cm, deg")} = ${xs[i]}; ${esc(opts.yLabel || "dσ/dΩ")} = ${y}</title></circle>`,
      );
    }
    if (cur.length) chunks.push(cur);
    chunks.forEach((c) => {
      if (c.length > 1)
        svg += `<polyline fill="none" stroke="${color}" stroke-width="${width}" ${dash ? `stroke-dasharray="${dash}"` : ""} points="${c.join(" ")}"/>`;
    });
    svg += tooltips.join("");
  }
  if (hasBefore) path(beforeXs, before, beforeStyle);
  if (hasAfter) path(theoryXs, after, afterStyle);
  for (const point of visibleMeasurements) {
    const { x, y, error, pointId, series } = point,
      px = X(x),
      style = experimentStyles.get(series) || defaultExperiment;
    svg += uncertaintyBarSvg(
      px,
      y,
      error,
      Y,
      linear ? 0 : Math.max(Number.MIN_VALUE, 10 ** logMin),
      style.color,
      4,
    );
    svg +=
      `<circle class="chart-experimental-point" data-series="${esc(series)}" data-point-id="${esc(pointId)}"
      cx="${px}" cy="${Y(y)}" r="3" fill="${style.fill}" stroke="${style.color}">` +
      `<title>${esc(style.label)}: ${x} ${opts.angleUnit === "rad" ? "rad" : "deg"}; ${esc(opts.yLabel || "dσ/dΩ")} = ${fmt(y)}${esc(uncertaintyCaption(error))}</title></circle>`;
  }
  svg +=
    `<line x1="${m.l}" y1="${plotBottom}" x2="${w - m.r}" y2="${plotBottom}" stroke="${palette.deep}"/>` +
    `<line x1="${m.l}" y1="${plotTop}" x2="${m.l}" y2="${plotBottom}" stroke="${palette.deep}"/>` +
    `<text x="${(m.l + w - m.r) / 2}" y="${h - 5}" text-anchor="middle" font-size="${font.axis}"` +
    ` fill="${palette.deep}">${esc(opts.xLabel || "θ_cm, deg")}</text>` +
    `<g transform="translate(16 ${(plotTop + plotBottom) / 2}) rotate(-90)">` +
    `<text text-anchor="middle" font-size="${font.axis}" fill="${palette.deep}">${esc(opts.yLabel || "dσ/dΩ")}</text></g>`;
  if (showLegend) {
    svg += `<g transform="translate(${m.l + 8} ${m.t + 8})">`;
    legend.forEach((item) => {
      const marker = item.points
        ? `<circle cx="12" cy="0" r="3" fill="${item.fill}" stroke="${item.color}"/>`
        : `<line x1="0" y1="0" x2="25" y2="0" stroke="${item.color}" stroke-width="${item.width}" ${item.dash ? `stroke-dasharray="${item.dash}"` : ""}/>`;
      const title = item.displayLabel === item.label ? "" : `<title>${esc(item.label)}</title>`;
      svg +=
        `<g transform="translate(${item.x} ${item.y})">${title}${marker}` +
        `<text x="31" y="4" font-size="${font.legend}">${esc(item.displayLabel)}</text></g>`;
    });
    svg += "</g>";
  }
  root.innerHTML = svg + "</svg>";
}

function drawCrossSection(id, angles, experiment, errors, before, after, options = {}) {
  if (options.measurements) {
    plotCrossSection(id, angles, experiment, errors, before, after, options);
    scheduleScientificRefresh();
    return;
  }
  let omitted = 0;
  const clean = (xs, ys) => {
    if (!ys?.length) return { xs: [], ys: [], indices: [] };
    if (xs.length !== ys.length) {
      omitted += ys.length;
      return { xs: [], ys: [], indices: [] };
    }
    const pairs = xs
      .map((x, i) => [x, ys[i], i])
      .filter(([x, y]) => {
        const valid =
          x !== null &&
          y !== null &&
          Number.isFinite(Number(x)) &&
          Number.isFinite(Number(y)) &&
          Number(y) > 0;
        if (!valid) omitted++;
        return valid;
      });
    return { xs: pairs.map((p) => p[0]), ys: pairs.map((p) => p[1]), indices: pairs.map((p) => p[2]) };
  };
  const originalAngles = angles || [],
    beforeAngles = options.beforeAngles || originalAngles;
  clean(beforeAngles, before);
  clean(originalAngles, after);
  // Если решатель пропустил угол, оставляем разрыв на кривой
  const finiteAngles = (xs) =>
    xs.map((x, i) => ({ x, i })).filter((p) => p.x !== null && Number.isFinite(Number(p.x)));
  const theoryIndices = finiteAngles(originalAngles),
    beforeIndices = finiteAngles(beforeAngles);
  const safeSeries = (xs, indices, ys) =>
    ys?.length === xs.length
      ? indices.map(({ i }) =>
          Number.isFinite(Number(ys[i])) && ys[i] !== null && Number(ys[i]) > 0 ? ys[i] : null,
        )
      : [];
  const expXs = options.experimentalAngles || originalAngles,
    ex = clean(expXs, experiment);
  const duplicates = (xs) => {
    const finite = xs.filter((x) => x !== null && Number.isFinite(Number(x))).map(Number);
    return finite.length - new Set(finite).size;
  };
  const duplicateCount = duplicates(originalAngles) + (experiment?.length ? duplicates(expXs) : 0);
  const expErrors = ex.indices.map((i) => errors?.[i] ?? null);
  plotCrossSection(
    id,
    theoryIndices.map((p) => p.x),
    ex.ys,
    expErrors,
    safeSeries(beforeAngles, beforeIndices, before),
    safeSeries(originalAngles, theoryIndices, after),
    { ...options, beforeAngles: beforeIndices.map((p) => p.x), experimentalAngles: ex.xs },
  );
  if (omitted) {
    const warning = document.createElement("span");
    warning.className = "chart-warning";
    warning.textContent = `${omitted} invalid, mismatched or nonpositive log-scale samples excluded from display. Original calculation retained.`;
    $(id)?.append(warning);
  }
  if (duplicateCount) {
    const warning = document.createElement("span");
    warning.className = "chart-warning";
    warning.textContent = `${duplicateCount} duplicate coordinates: markers may overlap; CSV uses one row per original sample.`;
    $(id)?.append(warning);
    const rows = [];
    for (const [name, xs, ys, es] of [
      ["experimental", expXs, experiment, errors],
      ["calculated_before", beforeAngles, before, []],
      ["calculated_after", originalAngles, after, []],
    ])
      (ys || []).forEach((y, i) => rows.push([name, xs[i], y, es?.[i] ?? ""]));
    registerChartExport(id, {
      title: chartTitle(id),
      columns: ["series", "theta_deg", options.yLabel || "value", "uncertainty"],
      rows,
    });
  }
  scheduleScientificRefresh();
}

export { drawCrossSection };
