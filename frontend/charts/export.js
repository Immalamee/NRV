import { chartExports, chartRenderers, state } from "../core/state.js";
import { $, num, toast, val } from "../core/controls.js";
import { tr } from "../core/language.js";
import { fmt } from "./axes.js";
import { scientificLabel } from "./interaction.js";
import { datasetSystem } from "../experiments/datasets.js";
import { hubDatasets } from "../hub/messages.js";

function safeFilename(value) {
  return (
    String(value || "nrv-chart")
      .trim()
      .replace(/[^a-zA-Z0-9а-яА-ЯёЁ._-]+/g, "-")
      .replace(/^-+|-+$/g, "") || "nrv-chart"
  );
}

function defaultChartTitle(id) {
  if (id === "chartModalContent") return $("chartModalTitle")?.textContent || "NRV chart";
  const chart = $(id),
    panel = chart?.closest("article,.panel,.omp-detail-column,.modal-card");
  return panel?.querySelector("h2,h3")?.textContent || chart?.dataset?.exportTitle || id || "NRV chart";
}

function chartTitle(id) {
  if (id === "chartModalContent") return defaultChartTitle(id);
  let context = "";
  if (id.startsWith("alpha")) context = state.alphaDecay.last?.process || "";
  else if (id.startsWith("beta")) context = state.betaDecay.last?.nucleus?.notation || "";
  else if (
    (id === "ompComparisonChart" ||
      id.startsWith("hubOmpPreviewChart") ||
      id.startsWith("hubDatasetPreview")) &&
    $(id)?.dataset.exportTitle
  )
    return $(id).dataset.exportTitle;
  else if (id === "experimentChart" && state.currentExperiment) {
    const frame = state.currentExperiment;
    context = `${datasetSystem(frame)} · ${frame.energy_mev} MeV · ${frame.angle_frame} · ${frame.source_id || frame.id}`;
  } else if (/^hubDataset\d+_\d+$/.test(id)) {
    const indices = id.match(/\d+/g),
      frame = hubDatasets(state.hub.messages[Number(indices[0])])[Number(indices[1])];
    context = frame
      ? `${datasetSystem(frame)} · ${frame.energy_mev} MeV · ${frame.angle_frame} · ${frame.source_id}`
      : "";
  } else {
    const input = id.startsWith("autofit")
      ? state.autofitTrials[state.selectedAutofitTrial]?.calculation?.input
      : id === "opticalPotentialChart" && state.potentialChartMode === "preview"
        ? null
        : state.opticalResult?.input;
    context = input
      ? `${input.projectile} + ${input.target} · ${input.energy_mev} MeV · ${input.energy_frame}`
      : `${val("wsProjectile")} + ${val("wsTarget")} · ${val("wsEnergy")} MeV · ${val("wsEnergyFrame")}`;
  }
  return scientificLabel(`${defaultChartTitle(id)} · ${context}`);
}

function registerChartExport(id, { columns = [], rows = [], title = null } = {}) {
  if (!id) return;
  chartExports.set(id, { columns, rows, title: title || chartTitle(id) });
}

function hideChartContextMenu() {
  const menu = $("chartContextMenu");
  if (menu) menu.classList.add("hidden");
}

function showChartContextMenu(event, id) {
  const menu = $("chartContextMenu");
  if (!menu) return;
  state.activeChartExportId = id;
  menu.classList.remove("hidden");
  const width = menu.offsetWidth || 230,
    height = menu.offsetHeight || 120;
  menu.style.left = `${Math.max(6, Math.min(event.clientX, window.innerWidth - width - 6))}px`;
  menu.style.top = `${Math.max(6, Math.min(event.clientY, window.innerHeight - height - 6))}px`;
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob),
    link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportActiveChartSvg(id = state.activeChartExportId) {
  const svg = $(id)?.querySelector("svg");
  hideChartContextMenu();
  if (!svg) return;
  const copy = svg.cloneNode(true);
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  downloadBlob(
    new Blob([new XMLSerializer().serializeToString(copy)], { type: "image/svg+xml;charset=utf-8" }),
    safeFilename(chartTitle(id)) + ".svg",
  );
}

function exportActiveChartPng(id = state.activeChartExportId) {
  const root = $(id),
    svg = root?.querySelector("svg");
  hideChartContextMenu();
  if (!svg) return;
  const clone = svg.cloneNode(true);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const box = svg.viewBox?.baseVal;
  const width = Math.max(640, Math.round(box?.width || root.clientWidth || 640)),
    height = Math.max(400, Math.round(box?.height || root.clientHeight || 400));
  const source = new XMLSerializer().serializeToString(clone);
  const image = new Image();
  const filename = safeFilename(chartExports.get(id)?.title || chartTitle(id)) + ".png";
  image.onload = () => {
    const scale = 2,
      canvas = document.createElement("canvas");
    canvas.width = width * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(image, 0, 0, width, height);
    canvas.toBlob((blob) => {
      if (blob) downloadBlob(blob, filename);
    }, "image/png");
    URL.revokeObjectURL(image.src);
  };
  image.onerror = () => {
    URL.revokeObjectURL(image.src);
    toast(tr("no_chart_data"));
  };
  image.src = URL.createObjectURL(new Blob([source], { type: "image/svg+xml;charset=utf-8" }));
}

function encodeTableCell(value, delimiter) {
  const text = value === null || value === undefined ? "" : String(value);
  return delimiter === "," ? `"${text.replace(/"/g, '""')}"` : text.replace(/[\t\r\n]+/g, " ");
}

function exportChartTable(id, format = "csv", filename = null) {
  const data = chartExports.get(id);
  if (!data?.columns?.length) return false;
  const delimiter = format === "tsv" ? "\t" : ",";
  const lines = [
    data.columns.map((x) => encodeTableCell(x, delimiter)).join(delimiter),
    ...(data.rows || []).map((row) => row.map((x) => encodeTableCell(x, delimiter)).join(delimiter)),
  ];
  const mime = format === "tsv" ? "text/tab-separated-values;charset=utf-8" : "text/csv;charset=utf-8";
  downloadBlob(
    new Blob(["\ufeff" + lines.join("\r\n")], { type: mime }),
    `${safeFilename(filename || data.title || chartTitle(id))}.${format}`,
  );
  return true;
}

function exportActiveChartTable(format = "csv") {
  const id = state.activeChartExportId;
  hideChartContextMenu();
  exportChartTable(id, format);
}

function downloadCrossSectionData(id) {
  const reaction = [
    val("wsProjectile"),
    val("wsTarget"),
    Number.isFinite(num("wsEnergy")) ? `${fmt(num("wsEnergy"))}MeV` : "",
  ]
    .filter(Boolean)
    .join("_");
  if (!exportChartTable(id, "csv", `NRV_${reaction || "reaction"}_experimental_and_calculated`))
    toast(tr("no_chart_data"));
}

function bindChartExpansion() {
  document.querySelectorAll(".chart").forEach((chart) => {
    if (chart.id === "chartModalContent" || chart.id === "opticalDiagnosticChart" || chart.dataset.zoomBound)
      return;
    chart.dataset.zoomBound = "1";
    chart.title = `${tr("chart_click_hint")}. ${tr("chart_right_click_hint")}`;
    chart.addEventListener("click", () => {
      if (!chart.innerHTML.trim()) return;
      const panel = chart.closest("article,.panel,.omp-detail-column");
      const heading = chartTitle(chart.id);
      const modalChart = $("chartModalContent");
      $("chartModalTitle").textContent = heading;
      modalChart.dataset.exportTitle = heading;
      modalChart.className = `chart enlarged${chart.classList.contains("potential-chart") ? " potential-chart" : ""}`;
      modalChart.innerHTML = "";
      $("chartModal").classList.remove("hidden");
      requestAnimationFrame(() => {
        const renderer = chartRenderers.get(chart.id);
        if (renderer) renderer("chartModalContent");
        else {
          modalChart.innerHTML = chart.innerHTML;
          const original = chartExports.get(chart.id);
          if (original) registerChartExport("chartModalContent", { ...original, title: heading });
        }
      });
    });
    chart.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      event.stopPropagation();
      showChartContextMenu(event, chart.id);
    });
  });
  const modalChart = $("chartModalContent");
  if (modalChart && !modalChart.dataset.contextBound) {
    modalChart.dataset.contextBound = "1";
    modalChart.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      event.stopPropagation();
      showChartContextMenu(event, "chartModalContent");
    });
  }
  if (!document.body.dataset.chartMenuBound) {
    document.body.dataset.chartMenuBound = "1";
    document.addEventListener("click", (event) => {
      if (!event.target.closest("#chartContextMenu")) hideChartContextMenu();
    });
    window.addEventListener("resize", hideChartContextMenu);
    window.addEventListener("wheel", hideChartContextMenu, { passive: true });
    window.addEventListener("touchmove", hideChartContextMenu, { passive: true });
  }
  if (!document.body.dataset.escapeBound) {
    document.body.dataset.escapeBound = "1";
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        hideChartContextMenu();
        document.querySelectorAll(".modal:not(.hidden)").forEach((modal) => modal.classList.add("hidden"));
      }
    });
  }
}

export {
  bindChartExpansion,
  chartTitle,
  downloadBlob,
  downloadCrossSectionData,
  exportActiveChartPng,
  exportActiveChartSvg,
  exportActiveChartTable,
  exportChartTable,
  registerChartExport,
  safeFilename,
};
