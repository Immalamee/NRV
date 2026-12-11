import { state } from "../core/state.js";
import { $, esc, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { closeModal } from "../core/navigation.js";
import { tr } from "../core/language.js";
import { refreshParticipantGeometry, syncWorkspaceFields } from "../experiments/workspace.js";
import { scheduleInitialPotential } from "../optical/parameters.js";
import {
  decayClass,
  nuclideBaseColor,
  nuclideDescription,
  nuclideInk,
  nuclideLegend,
  nuclidePaint,
} from "./decay-colors.js";

let isotopeRole = "projectile";

const PERIODIC_ELEMENTS = (() => {
  const rows = [
    [
      ["H", 1],
      ["He", 18],
    ],
    [
      ["Li", 1],
      ["Be", 2],
      ["B", 13],
      ["C", 14],
      ["N", 15],
      ["O", 16],
      ["F", 17],
      ["Ne", 18],
    ],
    [
      ["Na", 1],
      ["Mg", 2],
      ["Al", 13],
      ["Si", 14],
      ["P", 15],
      ["S", 16],
      ["Cl", 17],
      ["Ar", 18],
    ],
    [
      ["K", 1],
      ["Ca", 2],
      ["Sc", 3],
      ["Ti", 4],
      ["V", 5],
      ["Cr", 6],
      ["Mn", 7],
      ["Fe", 8],
      ["Co", 9],
      ["Ni", 10],
      ["Cu", 11],
      ["Zn", 12],
      ["Ga", 13],
      ["Ge", 14],
      ["As", 15],
      ["Se", 16],
      ["Br", 17],
      ["Kr", 18],
    ],
    [
      ["Rb", 1],
      ["Sr", 2],
      ["Y", 3],
      ["Zr", 4],
      ["Nb", 5],
      ["Mo", 6],
      ["Tc", 7],
      ["Ru", 8],
      ["Rh", 9],
      ["Pd", 10],
      ["Ag", 11],
      ["Cd", 12],
      ["In", 13],
      ["Sn", 14],
      ["Sb", 15],
      ["Te", 16],
      ["I", 17],
      ["Xe", 18],
    ],
    [
      ["Cs", 1],
      ["Ba", 2],
      ["La", 3],
      ["Hf", 4],
      ["Ta", 5],
      ["W", 6],
      ["Re", 7],
      ["Os", 8],
      ["Ir", 9],
      ["Pt", 10],
      ["Au", 11],
      ["Hg", 12],
      ["Tl", 13],
      ["Pb", 14],
      ["Bi", 15],
      ["Po", 16],
      ["At", 17],
      ["Rn", 18],
    ],
    [
      ["Fr", 1],
      ["Ra", 2],
      ["Ac", 3],
      ["Rf", 4],
      ["Db", 5],
      ["Sg", 6],
      ["Bh", 7],
      ["Hs", 8],
      ["Mt", 9],
      ["Ds", 10],
      ["Rg", 11],
      ["Cn", 12],
      ["Nh", 13],
      ["Fl", 14],
      ["Mc", 15],
      ["Lv", 16],
      ["Ts", 17],
      ["Og", 18],
    ],
  ];
  const symbols = (
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga " +
    "Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd " +
    "Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra " +
    "Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv " +
    "Ts Og"
  ).split(" ");
  const result = [];
  rows.forEach((row, period) =>
    row.forEach(([symbol, group]) =>
      result.push({ symbol, group, period: period + 1, z: symbols.indexOf(symbol) + 1 }),
    ),
  );
  const lan = "Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu".split(" ");
  lan.forEach((symbol, index) =>
    result.push({
      symbol,
      group: index + 4,
      period: 8,
      z: symbols.indexOf(symbol) + 1,
      series: "lanthanide",
    }),
  );
  const act = "Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr".split(" ");
  act.forEach((symbol, index) =>
    result.push({ symbol, group: index + 4, period: 9, z: symbols.indexOf(symbol) + 1, series: "actinide" }),
  );
  return result.sort((a, b) => a.z - b.z);
})();

function renderPeriodicTable() {
  const root = $("periodicTable");
  if (!root) return;
  root.innerHTML = PERIODIC_ELEMENTS.map(
    (element) =>
      `<button class="element-cell ${element.series || ""}" style="grid-column:${element.group};grid-row:${element.period}"` +
      ` data-click="selectPeriodicElement" data-arg="${element.symbol}" data-number="${element.z}">` +
      `<small>${element.z}</small><b>${element.symbol}</b></button>`,
  ).join("");
}

function selectPeriodicElement(symbol, z) {
  $("elementQuery").value = symbol;
  $("isotopeChoicePane").classList.remove("hidden");
  resolveElement();
}

function openNuclideChooser(role, inputId = null) {
  isotopeRole = role;
  state.nuclideDestination = inputId || (role === "projectile" ? "wsProjectile" : "wsTarget");
  $("nuclideModal").classList.remove("hidden");
  $("elementQuery").value = val(state.nuclideDestination) || "";
  $("isotopeChoicePane").classList.add("hidden");
  switchNuclideMode(state.nuclideMode || "periodic");
  requestAnimationFrame(() => $("elementQuery")?.focus());
}

function switchNuclideMode(mode) {
  state.nuclideMode = mode === "map" ? "map" : "periodic";
  $("periodicTableView").classList.toggle("hidden", state.nuclideMode !== "periodic");
  $("nuclideMapView").classList.toggle("hidden", state.nuclideMode !== "map");
  $("periodicTabBtn").classList.toggle("active", state.nuclideMode === "periodic");
  $("periodicTabBtn").setAttribute("aria-selected", String(state.nuclideMode === "periodic"));
  $("nuclideMapTabBtn").classList.toggle("active", state.nuclideMode === "map");
  $("nuclideMapTabBtn").setAttribute("aria-selected", String(state.nuclideMode === "map"));
  if (state.nuclideMode === "map") loadNuclideMap();
}

function nuclideItemsFromResponse(data) {
  if (Array.isArray(data)) return data;
  for (const key of ["items", "nuclides", "chart", "data", "records"])
    if (Array.isArray(data?.[key])) return data[key];
  return [];
}

function normalizedNuclide(item) {
  const z = Number(item.z ?? item.Z ?? item.proton_number),
    a = Number(item.a ?? item.A ?? item.mass_number),
    n = Number(item.n ?? item.N ?? (Number.isFinite(a) && Number.isFinite(z) ? a - z : NaN));
  const symbol = item.symbol || item.element || item.nuclide?.symbol || "";
  const label =
    item.normalized || item.notation || (symbol && Number.isFinite(a) ? `${symbol}-${a}` : item.name || "");
  const mode = String(item.decay_mode || item.decay || item.stability || "").toLowerCase();
  const stable = item.stable === true ? true : item.stable === false ? false : null;
  return { ...item, z, a, n, label, stable, mode };
}

async function loadNuclideMap() {
  if (state.nuclideChartItems.length) {
    renderNuclideMap();
    return;
  }
  $("nuclideMapSurface").innerHTML = `<div class="map-loading">${esc(tr("checking"))}</div>`;
  try {
    const data = await api("/nuclides/chart?z_min=0&z_max=118&include_estimated=true");
    state.nuclideChartItems = nuclideItemsFromResponse(data)
      .map(normalizedNuclide)
      .filter((x) => Number.isFinite(x.z) && Number.isFinite(x.n) && x.label);
    renderNuclideMap();
  } catch (e) {
    $("nuclideMapSurface").innerHTML = `<div class="notice">${esc(e.message)}</div>`;
  }
}

function renderNuclideMap() {
  const root = $("nuclideMapSurface"),
    items = state.nuclideChartItems;
  if (!root) return;
  const cell = 22,
    maxN = Math.max(1, ...items.map((x) => x.n)),
    maxZ = Math.max(1, ...items.map((x) => x.z));
  root.style.width = `${(maxN + 3) * cell}px`;
  root.style.height = `${(maxZ + 3) * cell}px`;
  const legend = document.getElementById("pickerNuclideLegend");
  if (legend) legend.innerHTML = nuclideLegend();
  root.innerHTML = items
    .map(
      (item) =>
        `<button class="nuclide-cell ${decayClass(item)} ${nuclideInk(item)}" style="left:${item.n * cell}px;bottom:${item.z * cell}px;background:${nuclideBaseColor(item)}"` +
        ` title="${esc(nuclideDescription(item))}" aria-label="${esc(nuclideDescription(item))}"` +
        ` data-click="chooseIsotope" data-arg="${esc(item.label)}">${nuclidePaint(item)}` +
        `<span>${esc(String(item.a || ""))}</span><b>${esc(String(item.symbol || item.label).replace(/[-\d]/g, ""))}</b></button>`,
    )
    .join("");
  applyNuclideMapTransform();
}

function applyNuclideMapTransform() {
  const m = state.nuclideMap;
  $("nuclideMapSurface").style.transform = `translate(${m.x}px,${m.y}px) scale(${m.scale})`;
}

function resetNuclideMapView() {
  state.nuclideMap = { ...state.nuclideMap, scale: 1, x: 18, y: 18, dragging: false };
  applyNuclideMapTransform();
}

function zoomNuclideMap(factor) {
  const m = state.nuclideMap;
  m.scale = Math.min(4, Math.max(0.35, m.scale * Number(factor || 1)));
  applyNuclideMapTransform();
}

function initNuclideBrowser() {
  renderPeriodicTable();
  const viewport = $("nuclideMapViewport");
  if (!viewport || viewport.dataset.bound) return;
  viewport.dataset.bound = "1";
  viewport.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const m = state.nuclideMap,
        rect = viewport.getBoundingClientRect(),
        old = m.scale,
        next = Math.min(4, Math.max(0.35, old * (event.deltaY < 0 ? 1.12 : 0.89))),
        px = event.clientX - rect.left,
        py = event.clientY - rect.top;
      m.x = px - ((px - m.x) * next) / old;
      m.y = py - ((py - m.y) * next) / old;
      m.scale = next;
      applyNuclideMapTransform();
    },
    { passive: false },
  );
  viewport.addEventListener("pointerdown", (event) => {
    const m = state.nuclideMap;
    m.dragging = true;
    m.startX = event.clientX - m.x;
    m.startY = event.clientY - m.y;
    viewport.setPointerCapture(event.pointerId);
  });
  viewport.addEventListener("pointermove", (event) => {
    const m = state.nuclideMap;
    if (!m.dragging) return;
    m.x = event.clientX - m.startX;
    m.y = event.clientY - m.startY;
    applyNuclideMapTransform();
  });
  viewport.addEventListener("pointerup", () => (state.nuclideMap.dragging = false));
  viewport.addEventListener("pointercancel", () => (state.nuclideMap.dragging = false));
  viewport.addEventListener("keydown", (event) => {
    const step = 30;
    if (event.key === "+") {
      zoomNuclideMap(1.2);
      event.preventDefault();
    } else if (event.key === "-") {
      zoomNuclideMap(0.83);
      event.preventDefault();
    } else if (event.key === "ArrowLeft") {
      state.nuclideMap.x += step;
      event.preventDefault();
    } else if (event.key === "ArrowRight") {
      state.nuclideMap.x -= step;
      event.preventDefault();
    } else if (event.key === "ArrowUp") {
      state.nuclideMap.y += step;
      event.preventDefault();
    } else if (event.key === "ArrowDown") {
      state.nuclideMap.y -= step;
      event.preventDefault();
    }
    applyNuclideMapTransform();
  });
  $("elementQuery")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      resolveElement();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("nuclideModal").classList.contains("hidden")) closeModal("nuclideModal");
  });
}

async function resolveElement() {
  const query = val("elementQuery").trim();
  if (!query) return;
  $("isotopeChoicePane").classList.remove("hidden");
  $("isotopeChoices").innerHTML = `<div class="map-loading">${esc(tr("checking"))}</div>`;
  try {
    const d = await api("/input/resolve", {
      method: "POST",
      body: JSON.stringify({ value: query, role: isotopeRole, use_llm: true, locale: state.lang }),
    });
    const choices = d.candidates || (d.nucleus ? [d.nucleus] : []);
    $("isotopeChoiceTitle").textContent = `${tr("available_isotopes")}: ${query}`;
    $("isotopeChoices").innerHTML =
      choices
        .map(
          (x) =>
            `<button type="button" data-click="chooseIsotope" data-arg="${esc(x.normalized)}">` +
            `<b>${esc(x.compact || x.normalized)}</b><small>${esc(x.stability || x.half_life || "")}</small></button>`,
        )
        .join("") || `<div class="notice">${esc(d.message || tr("no_choices"))}</div>`;
    requestAnimationFrame(() => $("isotopeChoices")?.querySelector("button")?.focus());
  } catch (e) {
    $("isotopeChoices").innerHTML = `<div class="notice">${esc(e.message)}</div>`;
    toast(e.message);
  }
}

async function chooseIsotope(value) {
  const destination =
    state.nuclideDestination || (isotopeRole === "projectile" ? "wsProjectile" : "wsTarget");
  if ($(destination)) $(destination).value = value;
  closeModal("nuclideModal");
  if (destination.startsWith("exp")) {
    if (isotopeRole === "projectile") $("expProjectile").value = value;
    else $("expTarget").value = value;
    return;
  }
  syncWorkspaceFields();
  scheduleInitialPotential();
  await refreshParticipantGeometry();
}

export {
  chooseIsotope,
  initNuclideBrowser,
  normalizedNuclide,
  nuclideItemsFromResponse,
  openNuclideChooser,
  renderNuclideMap,
  resetNuclideMapView,
  resolveElement,
  selectPeriodicElement,
  switchNuclideMode,
  zoomNuclideMap,
};
