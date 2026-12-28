import { state } from "./core/state.js";
import { $, esc } from "./core/controls.js";
import { tr } from "./core/language.js";
import {
  NUCLIDE_COLORS,
  decayPolygon,
  nuclideBaseColor,
  nuclideDescription,
  nuclideLegend,
} from "./nuclides/decay-colors.js";
import {
  applyMapViewport,
  hubApplyMapTransform,
  hubLeaveNuclide,
  hubNuclideInk,
  openHubNuclide,
} from "./nuclides/map.js";

const MASS_COLORS = [
  "#00483d",
  "#285a37",
  "#4b6b2f",
  "#6f8127",
  "#929b13",
  "#b9bd00",
  "#dedd00",
  "#edc000",
  "#d49c00",
  "#b67400",
  "#af4800",
  "#a01600",
];

function massInfo(x) {
  const v = x.mass_excess_kev;
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return { value: null, color: "#808080" };
  const value = Number(v) / 1000;
  return {
    value,
    color: MASS_COLORS[Math.max(0, Math.min(11, Math.floor((value + 100) / 25)))],
    outside: value < -100 || value > 200,
  };
}

function chartPoint(x, t = 0) {
  return { x: (x.n + t * x.z + 0.5) * 24, y: (chartMaxZ() + 1 - x.z + 0.5) * 24 };
}

let chartRows = null,
  chartZMax = 1;

function chartMaxZ() {
  if (chartRows !== state.hub.nuclides) {
    chartRows = state.hub.nuclides;
    chartZMax = Math.max(1, ...chartRows.map((x) => x.z));
  }
  return chartZMax;
}

const overview = {
  dataMode: "decay",
  coordinateMode: "zn",
  blend: 0,
  selected: null,
  raf: 0,
  mini: null,
  layer: null,
};

function chartCancel() {
  hubLeaveNuclide();
  cancelAnimationFrame(overview.raf);
  overview.raf = 0;
  const r = $("hubMapSurface");
  if (r) {
    r.classList.remove("chart-morph");
    r.style.visibility = "";
    r.style.display = "";
  }
  const moving = document.getElementById("chartMotion");
  if (moving) {
    moving.remove();
    chartLayout();
    applyMapViewport();
  }
}

function chartAnimate(duration, frame, done = () => {}) {
  chartCancel();
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    frame(1);
    done();
    return;
  }
  const start = performance.now();
  const tick = (now) => {
    if (!$("hubMapViewport") || state.hub.activeSection !== "nuclide_map") {
      chartCancel();
      return;
    }
    const t = Math.min(1, (now - start) / duration);
    frame(t);
    if (t < 1) overview.raf = requestAnimationFrame(tick);
    else {
      overview.raf = 0;
      done();
    }
  };
  overview.raf = requestAnimationFrame(tick);
}

function chartDimensions() {
  return {
    width: (Math.max(1, ...state.hub.nuclides.map((x) => x.n + overview.blend * x.z)) + 3) * 24,
    height: (chartMaxZ() + 3) * 24,
  };
}

function chartLayout() {
  const root = $("hubMapSurface");
  if (!root) return;
  const dim = chartDimensions();
  root.style.width = dim.width + "px";
  root.style.height = dim.height + "px";
  for (let i = 0; i < root.children.length; i++) {
    const el = root.children[i],
      x = state.hub.nuclides[i],
      p = chartPoint(x, overview.blend);
    el.style.left = "0";
    el.style.bottom = "auto";
    el.style.top = "0";
    el.style.transform = `translate(${p.x - 12}px,${p.y - 12}px)`;
  }
  chartDrawMini();
}

function chartFocus(p, scale = state.hub.map.scale) {
  const v = $("hubMapViewport"),
    m = state.hub.map,
    start = { ...m },
    target = { x: v.clientWidth / 2 - p.x * scale, y: v.clientHeight / 2 - p.y * scale };
  const far = Math.hypot(target.x - m.x, target.y - m.y) > 120;
  chartAnimate(
    760,
    (t) => {
      const ease = 1 - Math.pow(1 - t, 3),
        spring = 1 - Math.exp(-8 * t) * Math.cos(10 * t);
      m.scale =
        start.scale +
        (scale - start.scale) * spring -
        (far ? 0.15 * Math.min(start.scale, scale) * Math.sin(Math.PI * t) : 0);
      const cx = (v.clientWidth / 2 - start.x) / start.scale,
        cy = (v.clientHeight / 2 - start.y) / start.scale;
      m.x = v.clientWidth / 2 - (cx + (p.x - cx) * ease) * m.scale;
      m.y = v.clientHeight / 2 - (cy + (p.y - cy) * ease) * m.scale;
      if (t === 1) Object.assign(m, { scale, x: target.x, y: target.y });
      chartFrame();
      chartMotionFrame();
    },
    () => {
      document.getElementById("chartMotion")?.remove();
      $("hubMapSurface").style.display = "";
      hubApplyMapTransform();
    },
  );
}

function chartMode(mode) {
  overview.dataMode = mode;
  chartPaint();
}

function chartPaint() {
  const root = $("hubMapSurface");
  if (!root) return;
  if (
    root.dataset.paint !== overview.dataMode ||
    root.dataset.selection !== String(overview.selected) ||
    root.dataset.language !== state.lang
  ) {
    const updateNumbers = root.dataset.language !== state.lang;
    const compactMass = new Intl.NumberFormat(state.lang, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    for (let i = 0; i < root.children.length; i++) {
      const e = root.children[i],
        x = state.hub.nuclides[i],
        mass = massInfo(x);
      e.classList.toggle("chart-selected", x.label === overview.selected);
      let label = e.querySelector(".chart-mass");
      if (!label) {
        label = document.createElement("small");
        label.className = "chart-mass";
        e.append(label);
      }
      if (updateNumbers || !label.textContent)
        label.textContent = mass.value === null ? "?" : compactMass.format(mass.value);
      e.classList.toggle("mass-mode", overview.dataMode === "mass");
      e.querySelectorAll(".nuclide-paint").forEach(
        (s) => (s.style.display = overview.dataMode === "mass" ? "none" : ""),
      );
      e.style.background = overview.dataMode === "mass" ? mass.color : nuclideBaseColor(x);
      if (overview.dataMode === "mass") {
        const rgb = mass.color
          .slice(1)
          .match(/../g)
          .map((v) => parseInt(v, 16));
        e.style.color = rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722 < 125 ? "white" : "black";
      } else e.style.removeProperty("color");
      e.setAttribute("aria-label", overview.dataMode === "mass" ? nuclideDescription(x) : x.label);
    }
    root.dataset.language = state.lang;
    root.dataset.paint = overview.dataMode;
    root.dataset.selection = String(overview.selected);
  }
  document
    .querySelectorAll("[data-mode]")
    .forEach((e) => e.setAttribute("aria-pressed", e.dataset.mode === overview.dataMode));
  document
    .querySelectorAll("[data-coord]")
    .forEach((e) => e.setAttribute("aria-pressed", e.dataset.coord === overview.coordinateMode));
  const legend = document.querySelector(".hub-map-legend");
  if (legend)
    legend.innerHTML =
      overview.dataMode === "mass"
        ? `<b>${esc(tr("decay_colors_mass_excess"))}, ${tr("hub_research_mev")}</b>` +
          MASS_COLORS.map(
            (c, i) =>
              `<div class="hub-leg"><i style="background:${c}"></i>${i === 0 ? "&lt; −75" : i === MASS_COLORS.length - 1 ? "≥ 175" : `${-100 + i * 25} … ${-75 + i * 25}`}</div>`,
          ).join("") +
          `<div class="hub-leg"><i style="background:#808080"></i>${tr("chart_navigation_unknown")}</div>`
        : nuclideLegend();
  chartDrawMini();
}

function chartCoordinates(mode) {
  if (mode === overview.coordinateMode && !overview.raf) return;
  chartCancel();
  const start = overview.blend,
    end = mode === "az" ? 1 : 0,
    m = state.hub.map,
    v = $("hubMapViewport"),
    selected = state.hub.nuclides.find((x) => x.label === overview.selected);
  const wy = (v.clientHeight / 2 - m.y) / m.scale,
    z = chartMaxZ() + 1.5 - wy / 24,
    wx = (v.clientWidth / 2 - m.x) / m.scale,
    n = wx / 24 - 0.5 - start * z;
  overview.coordinateMode = mode;
  chartPaint();
  const root = $("hubMapSurface");
  root.style.display = "none";
  chartAnimate(
    560,
    (t) => {
      overview.blend = start + (end - start) * (t * t * (3 - 2 * t));
      const p = selected
        ? chartPoint(selected, overview.blend)
        : { x: (n + overview.blend * z + 0.5) * 24, y: wy };
      m.x = v.clientWidth / 2 - p.x * m.scale;
      m.y = v.clientHeight / 2 - p.y * m.scale;
      chartFrame();
      chartMotionFrame();
    },
    () => {
      document.getElementById("chartMotion")?.remove();
      root.style.visibility = "";
      root.style.display = "";
      chartLayout();
      hubApplyMapTransform();
    },
  );
  const a = document.querySelector(".chart-axis");
  if (a) a.textContent = mode === "az" ? "X: A · Y: Z" : "X: N · Y: Z";
}

function chartSearch() {
  const zs = $("chartZ").value,
    as = $("chartA").value,
    z = Number(zs),
    a = Number(as),
    msg = $("chartMessage");
  if (!zs || !as || !Number.isInteger(z) || !Number.isInteger(a) || z < 0 || a < 1 || a < z) {
    msg.textContent = tr("chart_navigation_enter_integer_z_and_a_a");
    return;
  }
  const x = state.hub.nuclides.find((x) => x.z === z && x.a === a);
  if (!x) {
    msg.textContent = tr("chart_navigation_nuclide_is_absent_from_this_dataset");
    return;
  }
  chartSelectNuclide(x.label);
  msg.textContent = x.label;
  chartFocus(chartPoint(x, overview.blend), 1.6);
  openHubNuclide(x.label, { origin: document.activeElement });
}

function chartSelectNuclide(label) {
  const root = $("hubMapSurface");
  if (!root || overview.selected === label) return;
  overview.selected = label;
  root.querySelector(".chart-selected")?.classList.remove("chart-selected");
  root.querySelector(`[data-nuclide="${CSS.escape(label)}"]`)?.classList.add("chart-selected");
  root.dataset.selection = String(label);
  chartMiniSelection();
  chartFrame();
}

function chartRelabel() {
  const toolbar = document.querySelector(".hub-map-toolbar");
  if (!toolbar) return;
  document.querySelector(".hub-stage-body h2").textContent = tr("hub_map");
  $("hubNuclideSearch").placeholder = tr("hub_map_search_ph");
  const [find, reset, fullscreen] = toolbar.querySelectorAll("button");
  find.textContent = tr("hub_map_search");
  reset.textContent = tr("hub_map_reset");
  fullscreen.textContent =
    "⛶ " + tr(fullscreen.getAttribute("aria-pressed") === "true" ? "map_collapse" : "map_fullscreen");
  $("chartMini")?.setAttribute("aria-label", tr("map_chart_overview"));
  const root = $("hubMapSurface");
  if (root) delete root.dataset.paint;
  chartPaint();
}

function chartDrawMini() {
  const canvas = $("chartMini");
  if (!canvas) return;
  const w = overview.mini?.w || canvas.clientWidth || 220,
    h = canvas.clientHeight || 180,
    dpr = devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const d = chartDimensions(),
    s = Math.min((w - 16) / d.width, (h - 16) / d.height),
    ox = (w - d.width * s) / 2,
    oy = (h - d.height * s) / 2;
  overview.mini = { s, ox, oy, w, h };
  for (const x of state.hub.nuclides) {
    const p = chartPoint(x, overview.blend),
      size = 24 * s;
    if (overview.dataMode === "mass") {
      ctx.fillStyle = massInfo(x).color;
      ctx.fillRect(ox + (p.x - 12) * s, oy + (p.y - 12) * s, size, size);
    } else {
      const seg = x.decay_segments || [{ category: x.decay_category, weight: 100 }];
      let begin = 0;
      for (let i = 0; i < seg.length; i++) {
        const end = i === seg.length - 1 ? 1 : begin + seg[i].weight / 100,
          points = decayPolygon(begin, end);
        ctx.fillStyle = NUCLIDE_COLORS[seg[i].category] || "#808080";
        ctx.beginPath();
        points.forEach((q, j) =>
          ctx[j ? "lineTo" : "moveTo"](ox + (p.x - 12 + 24 * q[0]) * s, oy + (p.y - 12 + 24 * q[1]) * s),
        );
        ctx.closePath();
        ctx.fill();
        begin = end;
      }
    }
  }
  chartMiniSelection();
  chartFrame();
}

function chartMiniSelection() {
  const marker = $("chartMiniSelection"),
    mini = overview.mini;
  if (!marker || !mini) return;
  const selected = state.hub.nuclides.find((item) => item.label === overview.selected);
  marker.hidden = !selected;
  if (!selected) return;
  const point = chartPoint(selected, overview.blend),
    size = Math.max(3, 24 * mini.s);
  Object.assign(marker.style, {
    left: mini.ox + (point.x - 12) * mini.s + "px",
    top: mini.oy + (point.y - 12) * mini.s + "px",
    width: size + "px",
    height: size + "px",
  });
}

function chartFrame() {
  const f = $("chartMiniFrame"),
    v = $("hubMapViewport"),
    a = overview.mini;
  if (!f || !v || !a) return;
  const m = state.hub.map;
  // Move the outline separately so a selection doesn't repaint thousands of cells.
  const marker = $("hubMapSelection");
  const selected = state.hub.nuclides.find((item) => item.label === overview.selected);
  marker.hidden = !selected;
  if (selected) {
    const point = chartPoint(selected, overview.blend);
    const x = m.x + (point.x - 12) * m.scale,
      y = m.y + (point.y - 12) * m.scale;
    marker.style.transform = `translate(${x}px, ${y}px) scale(${m.scale})`;
  }
  Object.assign(f.style, {
    left: a.ox - (m.x / m.scale) * a.s + "px",
    top: a.oy - (m.y / m.scale) * a.s + "px",
    width: (v.clientWidth / m.scale) * a.s + "px",
    height: (v.clientHeight / m.scale) * a.s + "px",
  });
}

function chartMiniClick(e) {
  const r = e.currentTarget.getBoundingClientRect(),
    a = overview.mini;
  if (!a) return;
  const p = { x: (e.clientX - r.left - a.ox) / a.s, y: (e.clientY - r.top - a.oy) / a.s },
    d = chartDimensions();
  if (p.x < 0 || p.y < 0 || p.x > d.width || p.y > d.height) return;
  const hit = state.hub.nuclides.find((x) => {
    const q = chartPoint(x, overview.blend);
    return Math.abs(q.x - p.x) <= 12 && Math.abs(q.y - p.y) <= 12;
  });
  chartFocus(hit ? chartPoint(hit, overview.blend) : p);
}

function chartMotionFrame() {
  const viewport = $("hubMapViewport"),
    root = $("hubMapSurface");
  const width = viewport.clientWidth,
    height = viewport.clientHeight,
    dpr = window.devicePixelRatio || 1;
  let canvas = $("chartMotion");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.id = "chartMotion";
    viewport.append(canvas);
    root.style.display = "none";
  }
  const pixelWidth = Math.round(width * dpr),
    pixelHeight = Math.round(height * dpr);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }
  const ctx = canvas.getContext("2d"),
    m = state.hub.map;
  const fontSize = 8 * m.scale;
  ctx.resetTransform();
  ctx.clearRect(0, 0, pixelWidth, pixelHeight);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const x of state.hub.nuclides) {
    const p = chartPoint(x, overview.blend),
      px = p.x * m.scale + m.x,
      py = p.y * m.scale + m.y,
      size = 23 * m.scale;
    if (px < -size || py < -size || px > width + size || py > height + size) continue;
    ctx.fillStyle = overview.dataMode === "mass" ? massInfo(x).color : nuclideBaseColor(x);
    ctx.fillRect(px - size / 2, py - size / 2, size, size);
    if (overview.dataMode === "decay" && x.decay_segments?.length > 1) {
      let begin = 0;
      for (let i = 0; i < x.decay_segments.length; i++) {
        const seg = x.decay_segments[i],
          end = i === x.decay_segments.length - 1 ? 1 : begin + seg.weight / 100;
        ctx.fillStyle = NUCLIDE_COLORS[seg.category] || "#808080";
        ctx.beginPath();
        decayPolygon(begin, end).forEach((q, j) =>
          ctx[j ? "lineTo" : "moveTo"](px - size / 2 + q[0] * size, py - size / 2 + q[1] * size),
        );
        ctx.closePath();
        ctx.fill();
        begin = end;
      }
    }
    if (fontSize >= 6) {
      const light = hubNuclideInk(x).includes("ink-light");
      ctx.fillStyle = light ? "white" : "#132d26";
      if (overview.dataMode === "mass") {
        const [r, g, b] = massInfo(x)
          .color.slice(1)
          .match(/../g)
          .map((v) => parseInt(v, 16));
        ctx.fillStyle = r * 0.2126 + g * 0.7152 + b * 0.0722 < 125 ? "white" : "#132d26";
      }
      ctx.font = `${fontSize}px system-ui`;
      ctx.fillText(x.a, px, py - fontSize / 2);
      ctx.font = `bold ${fontSize}px system-ui`;
      ctx.fillText(String(x.symbol || x.label).replace(/[-\d]/g, ""), px, py + fontSize / 2);
    }
    if (x.label === overview.selected) {
      ctx.strokeStyle = "#174d42";
      ctx.lineWidth = 2;
      ctx.strokeRect(px - size / 2 - 1, py - size / 2 - 1, size + 2, size + 2);
    }
  }
  chartDrawMini();
}

function chartCompactToolbar(panel) {
  const toolbar = document.querySelector(".hub-map-toolbar"),
    form = $("chartSearch"),
    name = $("hubNuclideSearch");
  form.querySelector("button").remove();
  form.onsubmit = null;
  const fields = document.createElement("div");
  fields.className = "chart-search-fields";
  fields.append(...form.querySelectorAll("label"));
  form.remove();
  name.after(fields);
  const find = toolbar.querySelector("button");
  find.onclick = chartFind;
  for (const id of ["chartZ", "chartA"]) {
    const e = $(id);
    e.value = "";
    e.placeholder = id === "chartZ" ? "Z" : "A";
    e.oninput = () => {
      overview.searchMode = "za";
    };
    e.onkeydown = (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        chartFind();
      }
    };
  }
  name.oninput = () => {
    overview.searchMode = "name";
  };
  const message = $("chartMessage");
  toolbar.append(message);
  overview.searchMode = "name";
}

function chartFind() {
  if (overview.searchMode === "za") {
    chartSearch();
    return;
  }
  const q = $("hubNuclideSearch").value.trim().toLowerCase().replace(/[-\s]/g, "");
  const x = state.hub.nuclides.find(
    (x) =>
      x.label.toLowerCase().replace(/[-\s]/g, "") === q ||
      `${x.a}${x.symbol}`.toLowerCase() === q ||
      `${x.symbol}${x.a}`.toLowerCase() === q,
  );
  if (!x) {
    $("chartMessage").textContent = tr("chart_navigation_nuclide_not_found");
    return;
  }
  $("chartZ").value = x.z;
  $("chartA").value = x.a;
  chartSearch();
}

export {
  MASS_COLORS,
  chartCancel,
  chartCompactToolbar,
  chartCoordinates,
  chartDrawMini,
  chartFind,
  chartFocus,
  chartFrame,
  chartLayout,
  chartMiniClick,
  chartMode,
  chartMotionFrame,
  chartPaint,
  chartPoint,
  chartRelabel,
  chartSearch,
  chartSelectNuclide,
  massInfo,
  overview,
};
