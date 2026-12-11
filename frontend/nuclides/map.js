import { state } from "../core/state.js";
import { $, esc, toast } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { normalizedNuclide, nuclideItemsFromResponse } from "./chooser.js";
import { decayClass, nuclideBaseColor, nuclideInk, nuclideLegend, nuclidePaint } from "./decay-colors.js";
import {
  chartCancel,
  chartCompactToolbar,
  chartDrawMini,
  chartFind,
  chartFocus,
  chartFrame,
  chartLayout,
  chartMiniClick,
  chartPaint,
  chartPoint,
  chartSelectNuclide,
  overview,
} from "../chart-navigation.js";

async function buildMapSection() {
  $("hubStageActions").innerHTML = "";
  $("hubStageBody").innerHTML =
    `<div class="hub-stage-head"><div><h2>${esc(tr("hub_map"))}</h2></div></div>` +
    `<div class="hub-map-card"><div class="hub-map-toolbar">` +
    `<input id="hubNuclideSearch" placeholder="${esc(tr("hub_map_search_ph"))}">` +
    `<button class="hub-soft-btn" type="button" data-click="hubSearchNuclide">${esc(tr("hub_map_search"))}</button>` +
    `<button class="hub-soft-btn" type="button" data-click="hubResetMap">${esc(tr("hub_map_reset"))}</button>` +
    `<button class="hub-soft-btn" type="button" data-click="hubToggleMapFullscreen">⛶ ${esc(tr("map_fullscreen"))}</button>` +
    `<button class="hub-soft-btn" type="button" data-click="hubZoomMap:1.2">＋</button>` +
    `<button class="hub-soft-btn" type="button" data-click="hubZoomMap:.83">−</button>` +
    `<span id="hubMapStatus" class="muted" style="font-size:11px"></span></div>` +
    `<div id="hubMapViewport" class="hub-map-viewport">` +
    `<div id="hubMapSurface" class="hub-map-surface"></div>` +
    `<div id="hubMapPreview" class="hub-map-placeholder"></div></div>` +
    `<div class="hub-map-legend">${nuclideLegend()}</div></div>`;
  $("hubNuclideSearch")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      hubSearchNuclide();
    }
  });
  bindHubMapViewport();
  await loadHubMapData();
}

async function renderHubNuclideMapSection() {
  chartCancel();
  await buildMapSection();
  const card = document.querySelector(".hub-map-card");
  if (!card) return;
  const shell = document.createElement("div");
  shell.className = "chart-workspace";
  const view = $("hubMapViewport");
  view.before(shell);
  shell.append(view);
  overview.mini = null;
  const panel = document.createElement("aside");
  panel.className = "chart-overview";
  panel.innerHTML =
    `<div class="chart-switch" role="group" aria-label="Data">` +
    `<button type="button" data-mode="decay" data-click="chartMode:decay">Decay</button>` +
    `<button type="button" data-mode="mass" data-click="chartMode:mass">Mass</button></div>` +
    `<div class="chart-switch" role="group" aria-label="Coordinates">` +
    `<button type="button" data-coord="zn" data-click="chartCoordinates:zn">Z-N format</button>` +
    `<button type="button" data-coord="az" data-click="chartCoordinates:az">A-Z format</button></div>` +
    `<div class="chart-mini"><canvas id="chartMini" tabindex="0" role="img" aria-label="${tr("map_chart_overview")}"></canvas>` +
    `<div id="chartMiniSelection" hidden></div><div id="chartMiniFrame"></div></div>` +
    `<form id="chartSearch"><label>Z<input id="chartZ" type="number" min="0" max="118" step="1"` +
    ` value="26" required></label><label>A<input id="chartA" type="number" min="1" step="1"` +
    ` value="56" required></label><button class="hub-soft-btn" type="submit">${tr("map_search")}</button></form>` +
    `<div id="chartMessage" role="status"></div><div class="chart-axis">${overview.coordinateMode === "zn" ? "X: N · Y: Z" : "X: A · Y: Z"}</div>`;
  shell.prepend(panel);
  shell.append(document.querySelector(".hub-map-legend"));
  chartCompactToolbar(panel);
  document.querySelector(".chart-axis")?.remove();
  $("chartMini").onclick = chartMiniClick;
  $("chartMini").onkeydown = (e) => {
    const delta = { ArrowLeft: [-240, 0], ArrowRight: [240, 0], ArrowUp: [0, -240], ArrowDown: [0, 240] }[
      e.key
    ];
    if (!delta) return;
    e.preventDefault();
    const m = state.hub.map;
    chartFocus({
      x: (view.clientWidth / 2 - m.x) / m.scale + delta[0],
      y: (view.clientHeight / 2 - m.y) / m.scale + delta[1],
    });
  };
  overview.resize?.disconnect();
  overview.resize = new ResizeObserver(() => {
    overview.mini = null;
    chartDrawMini();
  });
  overview.resize.observe($("chartMini"));
  view.addEventListener("wheel", chartCancel, { capture: true, passive: true });
  view.addEventListener("pointerdown", chartCancel, { capture: true });
  chartLayout();
  chartPaint();
  hubResetMap();
}

function hubNuclideItems(data) {
  return nuclideItemsFromResponse(data)
    .map(normalizedNuclide)
    .filter((x) => Number.isFinite(x.z) && Number.isFinite(x.n) && x.label);
}

function hubMapPreviewHtml() {
  const blocks = [];
  for (let z = 4; z < 112; z += 4) {
    const n = z + Math.floor((z * z) / 180);
    for (let i = -4; i <= 4; i++) {
      const x = 50 + (n + i) * 3.0,
        y = 330 - z * 2.5;
      blocks.push(
        `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="2.6" height="2.6" rx=".3" fill="${i === 0 ? "#276152" : "#B1B7AB"}" opacity=".55"/>`,
      );
    }
  }
  return (
    `<div><svg class="hub-map-preview" viewBox="0 0 680 370" role="img" aria-label="${esc(tr("map_schematic_preview"))}">` +
    `<g>${blocks.join("")}</g></svg><div class="hub-map-hint">${esc(tr("map_preview_loading_data"))}</div></div>`
  );
}

function hubToggleMapFullscreen() {
  const card = document.querySelector(".hub-map-card");
  if (!card) return;
  if (document.fullscreenElement) {
    document.exitFullscreen?.();
    return;
  }
  card
    .requestFullscreen?.()
    .then(() => requestAnimationFrame(hubResetMap))
    .catch((e) => toast(e.message));
}

const HUB_CHART_CACHE_KEY = "nrv_hub_chart_decay_schema8_nrv1";

async function loadHubMapData() {
  const preview = $("hubMapPreview");
  if (preview) preview.innerHTML = hubMapPreviewHtml();
  if (state.hub.nuclides.length) {
    renderHubMapCells();
    return;
  }
  try {
    const packed = JSON.parse(localStorage.getItem(HUB_CHART_CACHE_KEY) || "null");
    if (
      packed &&
      Array.isArray(packed.items) &&
      Date.now() - packed.timestamp < 30 * 86400e3 &&
      packed.items.length
    ) {
      state.hub.nuclides = packed.items;
      renderHubMapCells();
    }
  } catch (error) {
    console.debug("Чтение карты", error);
  }
  const started = Date.now();
  while ($("hubMapViewport") && Date.now() - started < 120000) {
    try {
      const data = await api("/hub/nuclides/chart-fast?z_min=0&z_max=118");
      const rows = hubNuclideItems(data);
      if (rows.length) {
        state.hub.nuclides = rows;
        try {
          localStorage.setItem(HUB_CHART_CACHE_KEY, JSON.stringify({ timestamp: Date.now(), items: rows }));
        } catch (error) {
          console.debug("Кэш карты", error);
        }
        renderHubMapCells();
        if ($("hubMapStatus"))
          $("hubMapStatus").textContent =
            data.decay_source?.available === false
              ? tr("map_decay_source_unavailable_neutral_categories_shown")
              : "";
        return;
      }
      if (data.error && $("hubMapStatus")) $("hubMapStatus").textContent = String(data.error).slice(0, 180);
      if (data.building === false) return;
      else if ($("hubMapStatus")) $("hubMapStatus").textContent = tr("map_loading_data");
    } catch (e) {
      if (state.hub.nuclides.length) return;
      if ($("hubMapStatus")) $("hubMapStatus").textContent = e.message;
    }
    await new Promise((resolve) => setTimeout(resolve, Date.now() - started < 2000 ? 150 : 2200));
  }
  if (!state.hub.nuclides.length && $("hubMapStatus"))
    $("hubMapStatus").textContent = tr("map_initial_build_is_still_running_reopen");
}

function hubDecayClass(item) {
  return decayClass(item);
}

function hubNuclideInk(item) {
  if (
    item.decay_segments?.length > 1 &&
    item.decay_segments.every(({ category }) => !["stable", "beta-minus", "sf"].includes(category))
  ) {
    return "ink-dark";
  }
  return nuclideInk(item);
}

function buildMapCells() {
  const root = $("hubMapSurface"),
    items = state.hub.nuclides;
  if (!root) return;
  const cell = 24,
    maxN = Math.max(1, ...items.map((x) => x.n)),
    maxZ = Math.max(1, ...items.map((x) => x.z));
  root.style.width = `${(maxN + 4) * cell}px`;
  root.style.height = `${(maxZ + 4) * cell}px`;
  root.innerHTML = items
    .map(
      (x) =>
        `<button class="hub-nuclide ${hubDecayClass(x)} ${hubNuclideInk(x)}" style="left:${x.n * cell}px;bottom:${x.z * cell}px;background:${nuclideBaseColor(x)}"` +
        ` aria-label="${esc(x.label)}" data-nuclide="${esc(x.label)}" data-mouseenter="hubHoverNuclide"` +
        ` data-mouseleave="hubLeaveNuclide" data-click="openHubNuclide"` +
        `>${nuclidePaint(x)}` +
        `<span>${esc(x.a || "")}</span><b>${esc(String(x.symbol || x.label).replace(/[-\d]/g, ""))}</b></button>`,
    )
    .join("");
  if ($("hubMapPreview")) $("hubMapPreview").style.display = "none";
  hubResetMap();
}

function renderHubMapCells() {
  buildMapCells();
  delete $("hubMapSurface").dataset.paint;
  chartLayout();
  chartPaint();
  hubResetMap();
}

function applyMapViewport() {
  const surface = $("hubMapSurface"),
    { scale, x, y } = state.hub.map;
  if (!surface) return;
  // При увеличении готового слоя подписи размываются
  const zoom = Math.max(1, scale);
  if (Number(surface.style.zoom) !== zoom) surface.style.zoom = zoom;
  surface.style.transform = `translate(${x / zoom}px,${y / zoom}px) scale(${scale / zoom})`;
}

function hubApplyMapTransform() {
  applyMapViewport();
  chartFrame();
  const root = $("hubMapSurface");
  if (root) root.classList.toggle("mass-readable", state.hub.map.scale >= 0.8);
}

function hubResetMap() {
  chartCancel();
  const v = $("hubMapViewport");
  if (!v || !state.hub.nuclides.length) return;
  const points = state.hub.nuclides.map((x) => chartPoint(x, overview.blend)),
    xs = points.map((p) => p.x),
    ys = points.map((p) => p.y);
  const left = Math.min(...xs) - 12,
    right = Math.max(...xs) + 12,
    top = Math.min(...ys) - 12,
    bottom = Math.max(...ys) + 12;
  const topPad = (document.querySelector(".chart-workspace>.hub-map-legend")?.offsetHeight || 60) + 24;
  const scale = Math.min(
    (v.clientWidth - 48) / (right - left),
    (v.clientHeight - topPad - 24) / (bottom - top),
  );
  Object.assign(state.hub.map, {
    scale,
    x: v.clientWidth / 2 - ((left + right) / 2) * scale,
    y: (v.clientHeight + topPad - 24) / 2 - ((top + bottom) / 2) * scale,
  });
  hubApplyMapTransform();
  chartDrawMini();
}

function hubZoomMap(f) {
  const m = state.hub.map;
  const old = m.scale,
    next = Math.max(0.08, Math.min(4, old * Number(f || 1)));
  const v = $("hubMapViewport");
  if (!v) return;
  const px = v.clientWidth / 2,
    py = v.clientHeight / 2;
  m.x = px - ((px - m.x) * next) / old;
  m.y = py - ((py - m.y) * next) / old;
  m.scale = next;
  hubApplyMapTransform();
}

function bindHubMapViewport() {
  const v = $("hubMapViewport");
  if (!v) return;
  state.hub.mapResizeObserver?.disconnect();
  state.hub.mapResizeObserver = new ResizeObserver(() => hubResetMap());
  state.hub.mapResizeObserver.observe(v);
  v.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      hubLeaveNuclide();
      const m = state.hub.map,
        rect = v.getBoundingClientRect(),
        old = m.scale,
        next = Math.max(0.08, Math.min(4, old * (e.deltaY < 0 ? 1.12 : 0.89))),
        px = e.clientX - rect.left,
        py = e.clientY - rect.top;
      m.x = px - ((px - m.x) * next) / old;
      m.y = py - ((py - m.y) * next) / old;
      m.scale = next;
      hubApplyMapTransform();
    },
    { passive: false },
  );
  let pointer,
    suppressClick = false;
  v.addEventListener("pointerdown", (e) => {
    if (!e.isPrimary || e.button !== 0) return;
    suppressClick = false;
    pointer = { id: e.pointerId, x: e.clientX, y: e.clientY, mapX: state.hub.map.x, mapY: state.hub.map.y };
    hubLeaveNuclide();
  });
  v.addEventListener("pointermove", (e) => {
    if (pointer?.id !== e.pointerId) return;
    const dx = e.clientX - pointer.x,
      dy = e.clientY - pointer.y,
      m = state.hub.map;
    if (!m.dragging) {
      if (Math.hypot(dx, dy) < 5) return;
      m.dragging = true;
      suppressClick = true;
      hubLeaveNuclide();
      v.classList.add("dragging");
      v.setPointerCapture(e.pointerId);
    }
    m.x = pointer.mapX + dx;
    m.y = pointer.mapY + dy;
    hubApplyMapTransform();
  });
  const stop = (e) => {
    if (pointer?.id !== e.pointerId) return;
    pointer = null;
    state.hub.map.dragging = false;
    v.classList.remove("dragging");
  };
  for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) v.addEventListener(name, stop);
  v.addEventListener("pointerleave", (e) => {
    if (!state.hub.map.dragging) stop(e);
    hubLeaveNuclide();
  });
  v.addEventListener(
    "click",
    (e) => {
      if (suppressClick && e.detail) {
        e.preventDefault();
        e.stopPropagation();
        suppressClick = false;
      }
    },
    true,
  );
  v.addEventListener("dragstart", (e) => e.preventDefault());
}

async function hubSearchNuclide() {
  chartFind();
}

function hubHoverNuclide(event, label) {
  hubLeaveNuclide();
  if (state.hub.map.dragging || event.buttons) return;
  const { clientX: x, clientY: y } = event,
    cell = event.target;
  state.hub.hoverTimer = setTimeout(() => {
    const item = state.hub.nuclides.find((row) => row.label === label),
      tip = $("hubTooltip");
    if (!item || !tip || !cell.matches(":hover")) return;
    const { a, z, n, symbol, half_life: half, primary_decay: decay, abundance, mass_excess_kev: mass } = item;
    const number = new Intl.NumberFormat(state.lang, { maximumFractionDigits: 2 });
    const halfLife = String(half || "").replace(/^(\S+)\s+(\S+)\s+(\d+(?:\.\d+)?)$/, "$1 ± $3 $2");
    const mode =
      {
        A: "α",
        "B-": "β⁻",
        "B+": "β⁺/EC",
        B: "β",
        SF: tr("map_spontaneous_fission"),
      }[decay] || decay;
    const branch = item.decay_modes?.find((row) => row.mode === decay && !row.possible)?.branch_pct;
    const decayLabel = mode && Number.isFinite(branch) ? mode + " " + number.format(branch) + " %" : mode;
    const rows = [
      [tr("map_half_life"), item.stable ? tr("map_stable") : halfLife],
      [tr("map_decay_mode"), decayLabel],
      [tr("map_abundance"), abundance && number.format(abundance.value) + " %"],
      [
        tr("decay_colors_mass_excess"),
        Number.isFinite(mass) && number.format(mass / 1000) + " " + tr("hub_research_mev"),
      ],
    ];
    (document.fullscreenElement || document.body).append(tip);
    tip.innerHTML = `<header><strong><sup>${esc(a)}</sup>${esc(symbol)}</strong><span>Z ${esc(z)} &nbsp; N ${esc(n)} &nbsp; A ${esc(a)}</span></header>
      <dl>${rows
        .filter(([, value]) => value)
        .map(([name, value]) => `<div><dt>${esc(name)}</dt><dd>${esc(value)}</dd></div>`)
        .join("")}</dl>`;
    tip.classList.remove("hidden");
    const { width, height } = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(8, Math.min(innerWidth - width - 8, x + 16))}px`;
    tip.style.top = `${Math.max(8, y + 16 + height > innerHeight ? y - height - 12 : y + 16)}px`;
  }, 240);
}

function hubLeaveNuclide() {
  clearTimeout(state.hub.hoverTimer);
  state.hub.hoverTimer = null;
  const tip = $("hubTooltip");
  if (tip) {
    tip.classList.add("hidden");
    if (tip.parentElement !== document.body) document.body.append(tip);
  }
}

function openHubNuclide(label, options = {}) {
  hubLeaveNuclide();
  const panel = state.hub.cardPanel;
  const key = panel?.canonical(label);
  if (!key) return;
  const item =
    state.hub.nuclides.find((row) => row.label === label || row.label === key) ||
    state.hub.nuclides.find((row) => panel.canonical(row.label) === key);
  if (item && options.fromMap && typeof chartSelectNuclide === "function") chartSelectNuclide(item.label);
  const preview = panel.canonical(options.preview?.identity?.label) === key ? options.preview : undefined;
  panel.open(key, { ...options, item, preview });
}

function closeHubNuclide(restore = true) {
  state.hub?.cardPanel?.close(restore);
}

export {
  applyMapViewport,
  closeHubNuclide,
  hubApplyMapTransform,
  hubHoverNuclide,
  hubLeaveNuclide,
  hubNuclideInk,
  hubResetMap,
  hubSearchNuclide,
  hubToggleMapFullscreen,
  hubZoomMap,
  openHubNuclide,
  renderHubNuclideMapSection,
};
