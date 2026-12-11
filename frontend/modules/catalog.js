import { state } from "../core/state.js";
import { $, esc, num, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";
import { renderObjectSummary } from "../experiments/search.js";

async function loadModules() {
  try {
    const d = await api("/modules");
    state.modules = d.items || [];
    $("moduleList").innerHTML =
      state.modules
        .map(
          (m, i) =>
            `<div class="selection-item" data-click="selectModule" data-arg="${i}">` +
            `<b>${esc(m.name)}</b><small>${esc(m.description || "")}</small>` +
            `<small>${m.available ? tr("available") : tr("unavailable")} · ${esc(m.executable || "")}</small></div>`,
        )
        .join("") || `<div class="empty">${esc(tr("no_modules"))}</div>`;
  } catch (e) {
    $("moduleList").textContent = e.message;
  }
}

async function createExampleModule() {
  try {
    await api("/modules/example", { method: "POST", body: "{}" });
    await loadModules();
    const i = state.modules.findIndex((m) => m.id === "echo-json-example");
    if (i >= 0) selectModule(i);
  } catch (e) {
    toast(e.message);
  }
}

function selectModule(i) {
  state.selectedModule = state.modules[i];
  $("selectedModule").textContent = state.selectedModule?.id || tr("none_lower");
  document
    .querySelectorAll("#moduleList .selection-item")
    .forEach((el, j) => el.classList.toggle("active", i === j));
}

function renderModuleResult(d) {
  const output = d.output || {},
    summary = output.input_summary || {},
    artifacts = (d.artifacts || []).filter((item) => item.role !== "input"),
    mode = output.mode || "-";
  const cards = [
    ["Status", d.ok ? "OK" : "ERROR"],
    ["Module", d.module?.name || d.module?.id || "-"],
    ["Mode", mode],
    ["Time", `${fmt(d.duration_seconds)} s`],
    [
      "System",
      summary.projectile && summary.target
        ? `${summary.projectile.name || "?"} + ${summary.target.name || "?"}`
        : "-",
    ],
    ["Energy", summary.energy_mev !== undefined ? `${fmt(summary.energy_mev)} MeV` : "-"],
  ];
  const links = artifacts
    .map(
      (item) =>
        `<li><a href="${esc(item.download_url || "#")}" target="_blank" rel="noopener" download>${esc(item.path)}</a>` +
        `<small>${fmt(item.bytes)} B</small></li>`,
    )
    .join("");
  const distribution = output.angular_distribution || {};
  const message =
    output.message ||
    output.warning ||
    (mode === "input_only"
      ? "FRESCO input was generated. Download fresco.in or configure a trusted FRESCO executable on the server."
      : distribution.rows
        ? `Angular distribution parsed: ${distribution.rows} points.`
        : "Inspect the generated output artifacts.");
  return (
    `<div class="module-result-summary">${cards
      .map(
        ([label, value]) =>
          `<div class="module-result-card"><b>${esc(value)}</b><span>${esc(label)}</span></div>`,
      )
      .join("")}</div>` +
    `<div class="notice module-output-notice">${esc(message)}</div>${
      links ? `<h3>${esc(tr("module_outputs"))}</h3><ul class="module-artifacts">${links}</ul>` : ""
    }` +
    `<details><summary>Technical JSON</summary>${renderObjectSummary(d)}</details>`
  );
}

async function runSelectedModule() {
  if (!state.selectedModule) return toast(tr("select_module"));
  try {
    const payload = JSON.parse(val("modulePayload"));
    const files = [...($("moduleInputFiles")?.files || [])];
    let d;
    if (files.length) {
      const form = new FormData();
      form.append("payload_json", JSON.stringify(payload));
      form.append("timeout_seconds", String(num("moduleTimeout")));
      form.append("keep_workdir", "true");
      files.forEach((file) => form.append("files", file));
      d = await api(`/modules/${encodeURIComponent(state.selectedModule.id)}/run-upload`, {
        method: "POST",
        body: form,
      });
    } else {
      d = await api(`/modules/${encodeURIComponent(state.selectedModule.id)}/run`, {
        method: "POST",
        body: JSON.stringify({ payload, timeout_seconds: num("moduleTimeout"), keep_workdir: true }),
      });
    }
    $("moduleResult").innerHTML = renderModuleResult(d);
  } catch (e) {
    toast(e.message);
    $("moduleResult").textContent = e.message;
  }
}

export { createExampleModule, loadModules, runSelectedModule, selectModule };
