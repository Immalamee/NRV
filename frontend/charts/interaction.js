import { chartRenderers, state } from "../core/state.js";
import { $ } from "../core/controls.js";
import { bindChartExpansion, chartTitle, exportActiveChartPng, exportActiveChartSvg } from "./export.js";

function scientificLabel(value) {
  const sup = { 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
  return String(value ?? "")
    .replace(/\b([A-Z][a-z]?)-(\d{1,3})\b/g, (_, s, a) => [...a].map((c) => sup[c]).join("") + s)
    .replace(/\b(\d{1,3})([A-Z][a-z]?)\b/g, (_, a, s) => [...a].map((c) => sup[c]).join("") + s)
    .replace(/β[−-]/g, "β⁻")
    .replace(/β\+/g, "β⁺")
    .replace(/T½/g, "T₁/₂")
    .replace(/\bV0\b/g, "V₀")
    .replace(/\br0\b/g, "r₀")
    .replace(/\bR0\b/g, "R₀")
    .replace(/(\d+(?:\/\d+)?)([+-])(?=$|[\s·,;)])/g, (_, j, p) => j + (p === "+" ? "⁺" : "⁻"));
}

function formatScientificText(root = document.body) {
  if (!root) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const changes = [];
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (
      node.parentElement?.closest(
        "script,style,textarea,input,pre,code,[contenteditable],.toast,.hub-nuclide-panel",
      )
    )
      continue;
    const value = scientificLabel(node.nodeValue);
    if (value !== node.nodeValue) changes.push([node, value]);
  }
  changes.forEach(([node, value]) => (node.nodeValue = value));
}

let scientificRefreshPending = false;

const scientificResize = new ResizeObserver((entries) => {
  for (const { target, contentRect } of entries) {
    const size = `${Math.round(contentRect.width)}:${Math.round(contentRect.height)}`;
    if (contentRect.width < 20 || contentRect.height < 20) {
      delete target.dataset.renderSize;
      continue;
    }
    if (target.dataset.renderSize === size) continue;
    target.dataset.renderSize = size;
    const render = chartRenderers.get(target.id);
    if (render)
      requestAnimationFrame(() => {
        if (!target.isConnected || !target.clientWidth || chartRenderers.get(target.id) !== render) return;
        const svg = target.querySelector("svg");
        if (
          target.closest("#optical") &&
          svg?.dataset.originalViewBox &&
          svg.getAttribute("viewBox") !== svg.dataset.originalViewBox
        )
          return;
        render(target.id);
      });
  }
});

function zoomScientificChart(root, factor) {
  const svg = root?.querySelector("svg");
  if (!svg) return;
  const base = (svg.dataset.originalViewBox || svg.getAttribute("viewBox") || "").split(/[ ,]+/).map(Number);
  if (base.length !== 4 || base.some((v) => !Number.isFinite(v))) return;
  svg.dataset.originalViewBox = base.join(" ");
  const current = svg.viewBox.baseVal,
    scale = Math.min(30, Math.max(0.5, (base[2] / current.width) * factor));
  const width = base[2] / scale,
    height = base[3] / scale;
  svg.setAttribute(
    "viewBox",
    `${current.x + (current.width - width) / 2} ${current.y + (current.height - height) / 2} ${width} ${height}`,
  );
}

function refreshScientificCharts() {
  scientificRefreshPending = false;
  document.querySelectorAll(".chart").forEach((root) => {
    if (!root.dataset.scientificBound) {
      root.dataset.scientificBound = "1";
      root.tabIndex = 0;
      root.setAttribute("aria-label", chartTitle(root.id));
      scientificResize.observe(root);
      root.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && root.id !== "chartModalContent") {
          e.preventDefault();
          root.click();
        }
        if (e.key === "+" || e.key === "=") {
          e.preventDefault();
          zoomScientificChart(root, 1.25);
        }
        if (e.key === "-") {
          e.preventDefault();
          zoomScientificChart(root, 0.8);
        }
        if (e.key === "0") resetScientificChart(root);
      });
      root.addEventListener(
        "wheel",
        (e) => {
          if (!e.ctrlKey && root.id !== "chartModalContent") return;
          e.preventDefault();
          zoomScientificChart(root, e.deltaY < 0 ? 1.15 : 1 / 1.15);
        },
        { passive: false },
      );
      let drag = null;
      root.addEventListener("pointerdown", (e) => {
        if (e.target.closest("button") || e.button !== 0) return;
        const svg = root.querySelector("svg");
        if (!svg) return;
        drag = {
          x: e.clientX,
          y: e.clientY,
          v: [svg.viewBox.baseVal.x, svg.viewBox.baseVal.y],
          moved: false,
        };
      });
      root.addEventListener("pointermove", (e) => {
        if (!drag || !(e.buttons & 1)) return;
        const svg = root.querySelector("svg"),
          box = root.getBoundingClientRect();
        if (!svg || !box.width) return;
        const dx = e.clientX - drag.x,
          dy = e.clientY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 5) drag.moved = true;
        const v = svg.viewBox.baseVal;
        svg.setAttribute(
          "viewBox",
          `${drag.v[0] - (dx * v.width) / box.width} ${drag.v[1] - (dy * v.height) / box.height} ${v.width} ${v.height}`,
        );
      });
      root.addEventListener(
        "click",
        (e) => {
          if (drag?.moved) {
            e.stopImmediatePropagation();
            e.preventDefault();
          }
          drag = null;
        },
        true,
      );
    }
    const svg = root.querySelector("svg");
    if (svg && !svg.dataset.originalViewBox) svg.dataset.originalViewBox = svg.getAttribute("viewBox");
  });
  bindChartExpansion();
  formatScientificText();
  if (document.querySelector("#hub.page.active") && $("hubStage")?.classList.contains("active")) {
    document.querySelector('#tabs [data-page="hub"]')?.classList.remove("active");
  }
}

function resetScientificChart(root) {
  const svg = root?.querySelector("svg");
  if (svg?.dataset.originalViewBox) svg.setAttribute("viewBox", svg.dataset.originalViewBox);
}

function scheduleScientificRefresh() {
  if (scientificRefreshPending) return;
  scientificRefreshPending = true;
  requestAnimationFrame(refreshScientificCharts);
}

function bindChartTools() {
  const chartHead = document.querySelector("#chartModal .panel-head");

  if (chartHead) {
    const bar = document.createElement("div");
    bar.className = "toolbar tight chart-tools";
    for (const [label, handler] of [
      ["+", () => zoomScientificChart($("chartModalContent"), 1.3)],
      ["−", () => zoomScientificChart($("chartModalContent"), 1 / 1.3)],
      ["Reset", () => resetScientificChart($("chartModalContent"))],
      [
        "SVG",
        () => {
          state.activeChartExportId = "chartModalContent";
          exportActiveChartSvg();
        },
      ],
      [
        "PNG",
        () => {
          state.activeChartExportId = "chartModalContent";
          exportActiveChartPng();
        },
      ],
    ]) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.setAttribute("aria-label", label === "+" ? "Zoom in" : label === "−" ? "Zoom out" : label);
      button.onclick = handler;
      bar.append(button);
    }
    chartHead.append(bar);
  }

  const observer = new MutationObserver((records) => {
    if (records.some((record) => !record.target.closest?.(".hub-nuclide-panel"))) scheduleScientificRefresh();
  });

  observer.observe(document.body, { childList: true, subtree: true });

  scheduleScientificRefresh();
}

export { bindChartTools, scheduleScientificRefresh, scientificLabel };
