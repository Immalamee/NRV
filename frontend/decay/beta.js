import { chartRenderers, state } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { scheduleScientificRefresh } from "../charts/interaction.js";
import { alphaSci } from "./alpha.js";
import { openHubSection } from "../hub/sections.js";

function betaTime(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds <= 0) return "-";
  const unit = $("betaUnits")?.value || "min",
    factor = { s: 1, min: 60, y: 31556925.216 }[unit];
  const v = seconds / factor;
  return `${
    v >= 1e5 || v < 0.001
      ? alphaSci(v, 3)
      : v.toLocaleString(state.lang === "ru" ? "ru-RU" : "en-US", { maximumFractionDigits: 4 })
  } ${unit === "min" ? tr("alpha_min") : unit === "y" ? tr("beta_y") : "s"}`;
}

function betaChannel(c) {
  return { beta_minus: "β⁻", beta_plus: "β⁺", ec: "EC" }[c] || c;
}

function betaNumber(v) {
  return v === null || v === undefined
    ? "-"
    : Number(v).toLocaleString(state.lang === "ru" ? "ru-RU" : "en-US", { maximumFractionDigits: 5 });
}

function betaStatus(s) {
  return (
    {
      calculated: tr("beta_calculated"),
      energy_forbidden: "Qf ≤ 0",
      missing_spin: tr("beta_missing_j"),
      alpha_required: tr("beta_set_log_ft"),
      unclassified: tr("beta_set_log_ft"),
      numerical_error: tr("beta_integral_error"),
    }[s] || s
  );
}

function renderBetaDecaySection(initialNotation = "Ti-51") {
  state.betaDecay.controller?.abort();
  state.betaDecay.sequence++;
  state.betaDecay.last = null;
  state.betaDecay.edits = {};

  $("hubStageActions").innerHTML = "";
  $("hubStageBody").innerHTML =
    `<div class="alpha-shell"><div class="alpha-toolbar">` +
    `<div class="alpha-field"><label data-i18n="decay_nuclide">${esc(tr("decay_nuclide"))}</label>` +
    `<input id="betaNotation" value="${esc(initialNotation)}" placeholder="Ti-51"></div>` +
    `<div class="alpha-field"><label data-i18n="decay_half_life_units">${esc(tr("decay_half_life_units"))}</label>` +
    `<select id="betaUnits"><option value="min" data-i18n="decay_minutes">${esc(tr("decay_minutes"))}</option>` +
    `<option value="s" data-i18n="decay_seconds">${esc(tr("decay_seconds"))}</option>` +
    `<option value="y" data-i18n="decay_years">${esc(tr("decay_years"))}</option></select></div>` +
    `<button id="betaRun" class="hub-primary-btn" data-i18n="decay_calculate">${esc(tr("decay_calculate"))}</button>${[
      "Ti-51",
      "Co-60",
      "Cs-137",
      "Na-22",
    ]
      .map((n) => `<button class="hub-soft-btn" data-beta-example="${n}">${n}</button>`)
      .join("")}` +
    `<button id="betaReset" class="hub-soft-btn" data-i18n="decay_reset_log_ft">${esc(tr("decay_reset_log_ft"))}</button></div>` +
    `<div id="betaResult"><div class="alpha-loading" data-i18n="decay_default_prompt">${esc(tr("decay_default_prompt"))}</div></div></div>`;
  $("betaRun").onclick = runBetaDecay;
  $("betaNotation").onkeydown = (e) => {
    if (e.key === "Enter") runBetaDecay();
  };
  $("betaNotation").oninput = () => {
    state.betaDecay.controller?.abort();
    state.betaDecay.sequence++;
    state.betaDecay.last = null;
    state.betaDecay.edits = {};
    $("betaRun").disabled = false;
    $("betaResult").innerHTML =
      '<div class="alpha-note">' + esc(tr("beta_click_calculate_for_the_new_nuclide")) + "</div>";
  };
  $("betaUnits").onchange = () => {
    if (state.betaDecay.last) renderBetaResult(state.betaDecay.last);
  };
  $("betaReset").onclick = () => {
    if (!state.betaDecay.last) return;
    state.betaDecay.edits = {};
    for (const r of state.betaDecay.last.transitions) {
      r.alpha = r.default_alpha;
      r.alpha_source = "classification";
    }
    betaRecalculate();
    renderBetaResult(state.betaDecay.last);
  };
  document.querySelectorAll("[data-beta-example]").forEach(
    (el) =>
      (el.onclick = () => {
        $("betaNotation").value = el.dataset.betaExample;
        $("betaNotation").dispatchEvent(new Event("input"));
      }),
  );
}

async function runBetaDecay() {
  if ($("betaRun")?.disabled) return;
  const notation = $("betaNotation")?.value.trim();
  if (!notation) return;
  const b = state.betaDecay;
  b.controller?.abort();
  const controller = new AbortController();
  b.controller = controller;
  const token = ++b.sequence;
  const button = $("betaRun");
  button.disabled = true;
  b.last = null;
  b.edits = {};
  $("betaResult").innerHTML =
    '<div class="alpha-loading">' + esc(tr("beta_calculating")) + " " + esc(notation) + "…</div>";
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, 60000);
  try {
    const result = await api("/beta-decay/calculate", {
      method: "POST",
      signal: controller.signal,
      body: JSON.stringify({ notation }),
    });
    if (token !== b.sequence || state.hub.activeSection !== "beta_decay" || !$("betaResult")) return;
    b.last = result;
    renderBetaResult(result);
  } catch (e) {
    if (token === b.sequence && $("betaResult") && (timedOut || e.name !== "AbortError"))
      $("betaResult").innerHTML =
        '<div class="notice">' +
        esc(timedOut ? tr("beta_request_timed_out_retry_calculation") : e.message) +
        "</div>";
  } finally {
    clearTimeout(timer);
    if (token === b.sequence && button.isConnected) button.disabled = false;
  }
}

function betaRecalculate() {
  const d = state.betaDecay.last;
  if (!d) return;
  for (const r of d.transitions) {
    r.T_s = null;
    r.rate = null;
    r.intensity_pct = null;
    if (["calculated", "alpha_required", "unclassified"].includes(r.status)) {
      if (r.alpha === null) r.status = "alpha_required";
      else if (r.f > 0) {
        r.T_s = 10 ** r.alpha / r.f;
        r.rate = 1 / r.T_s;
        r.status = "calculated";
      }
    }
  }
  const total = d.transitions.reduce((v, r) => v + (r.rate || 0), 0);
  d.T_s = total > 0 ? 1 / total : null;
  d.calculated = total > 0;
  for (const r of d.transitions) if (r.rate !== null) r.intensity_pct = (100 * r.rate) / total;
  for (const [name, c] of Object.entries(d.channels)) {
    const rate = d.transitions.filter((r) => r.channel === name).reduce((v, r) => v + (r.rate || 0), 0);
    c.T_s = rate > 0 ? 1 / rate : null;
    c.branch_pct = total > 0 ? (100 * rate) / total : null;
  }
  d.theory_exp_ratio = d.T_s !== null && d.exp_T_s > 0 ? d.T_s / d.exp_T_s : null;
}

function betaEdit(index, el) {
  const d = state.betaDecay.last,
    r = d?.transitions[index];
  if (!r) return;
  const raw = el.value.trim(),
    v = raw === "" ? null : Number(raw);
  if (v !== null && (!Number.isFinite(v) || v < -20 || v > 100)) {
    el.setCustomValidity(tr("beta_enter_log_ft_from_20_to"));
    el.reportValidity();
    return;
  }
  el.setCustomValidity("");
  r.alpha = v;
  r.alpha_source = "user";
  state.betaDecay.edits[r.id] = v;
  betaRecalculate();

  betaUpdateNumbers(d);
  $("betaSchemes").innerHTML = betaSchemesHtml(d);
}

function betaSummaryHtml(d) {
  return (
    `<div class="beta-summary">${Object.entries(d.channels)
      .map(
        ([name, c]) =>
          `<div class="alpha-stat"><small>${betaChannel(name)} -> ${esc(c.daughter)}</small>` +
          `<b>Q = ${betaNumber(c.Q_keV)} keV</b><em>T½ = ${betaTime(c.T_s)} · ${betaNumber(c.branch_pct)}%</em>${
            name === "ec"
              ? `<em>${Object.entries(c.Q_shells_keV || {})
                  .map(([k, v]) => k + ": " + betaNumber(v) + " keV")
                  .join(" · ")}</em><em>${esc(tr("beta_q_is_the_atomic_mass_difference"))}</em>`
              : ""
          }</div>`,
      )
      .join("")}` +
    `<div class="alpha-stat"><small>${esc(tr("beta_total_t"))}</small>` +
    `<b>${betaTime(d.T_s)}</b><em>${esc(tr("beta_experiment"))}: ${betaTime(d.exp_T_s)}</em>` +
    `<em>T / Texp = ${betaNumber(d.theory_exp_ratio)}</em></div></div>`
  );
}

function betaUpdateNumbers(d) {
  $("betaSummary").innerHTML = betaSummaryHtml(d);
  d.transitions.forEach((r, i) => {
    document.getElementById(`betaT${i}`).textContent = betaTime(r.T_s);
    document.getElementById(`betaI${i}`).textContent = betaNumber(r.intensity_pct);
    document.getElementById(`betaS${i}`).textContent = betaStatus(r.status);
  });
  $("betaMessage").textContent = d.calculated ? "" : tr("beta_no_calculated_transitions_check_masses_j");
}

function renderBetaSummary(d) {
  $("betaResult").innerHTML =
    `<div class="alpha-process">${esc(d.nucleus.notation)} · Jπ = ${esc(d.parent_jpi || "-")}</div>` +
    `<div id="betaSummary">${betaSummaryHtml(d)}</div>` +
    `<div id="betaMessage" class="alpha-note">${d.calculated ? "" : esc(d.message || "")}</div>` +
    `<section class="alpha-panel"><h3>${esc(tr("beta_levels_and_transitions"))}</h3>` +
    `<details><summary>${esc(tr("beta_setting_log_ft"))}</summary>` +
    `<div class="alpha-note">${esc(tr("beta_set_log_ft_per_branch_a"))}</div></details>` +
    `<div class="beta-table-wrap"><table class="beta-table">` +
    `<thead><tr><th>${esc(tr("beta_channel_nucleus"))}</th>` +
    `<th>Ef, keV</th><th>Jπ</th><th>Qf, keV</th><th>ΔI / ΔP</th>` +
    `<th>${esc(tr("beta_type"))}</th><th>log(ft)</th>` +
    `<th>f</th><th>Ti</th><th>I, %</th><th>Iexp, %</th>` +
    `<th>${esc(tr("beta_status"))}</th></tr></thead>` +
    `<tbody>${d.transitions
      .map(
        (r, i) =>
          `<tr data-status="${r.status}"><td>${betaChannel(r.channel)} · ${esc(r.daughter)}</td>` +
          `<td>${betaNumber(r.energy_keV)}</td><td>${esc(r.jpi || "-")}</td>` +
          `<td>${
            r.channel === "ec"
              ? Object.entries(r.shells || {})
                  .map(([k, s]) => `${k}: ${betaNumber(s.Q_keV)}`)
                  .join("<br>")
              : betaNumber(r.Qf_keV)
          }</td>` +
          `<td>${betaNumber(r.delta_I)} / ${r.parity_change === null ? "-" : r.parity_change ? tr("beta_yes") : tr("beta_no")}</td>` +
          `<td>${esc(r.type)}${r.n ? " · n=" + r.n : ""}</td>` +
          `<td><input aria-label="log(ft) ${esc(r.daughter)} ${r.energy_keV} ${r.channel}" type="number"` +
          ` step="0.01" min="-20" max="100" data-beta-row="${i}" value="${r.alpha ?? ""}" ${r.status === "missing_spin" ? "disabled" : ""}></td>` +
          `<td>${r.f === null ? "-" : alphaSci(r.f, 3)}</td>` +
          `<td id="betaT${i}">${betaTime(r.T_s)}</td><td id="betaI${i}">${betaNumber(r.intensity_pct)}</td>` +
          `<td>${betaNumber(r.exp_intensity_pct)}</td><td id="betaS${i}">${esc(betaStatus(r.status))}</td></tr>`,
      )
      .join("")}</tbody></table></div></section>` +
    `<section class="alpha-panel"><h3>${esc(tr("beta_level_schemes"))}</h3>` +
    `<div id="betaSchemes" class="beta-schemes">${betaSchemesHtml(d)}</div></section>` +
    `<section class="alpha-panel"><h3>${esc(tr("beta_model_limitations"))}</h3>${(d.warnings || [])
      .map((w) => `<div class="alpha-note">${esc(w)}</div>`)
      .join("")}` +
    `<details><summary>${esc(tr("alpha_data_sources"))}</summary>${(d.sources || [])
      .map(
        (s) =>
          `<div class="beta-links"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a> · ${esc(s.version)}</div>`,
      )
      .join("")}</details></section>`;
  document
    .querySelectorAll("[data-beta-row]")
    .forEach((el) => el.addEventListener("input", () => betaEdit(Number(el.dataset.betaRow), el)));
}

function renderBetaResult(data) {
  renderBetaSummary(data);
  document.querySelectorAll("#betaSchemes .beta-scheme").forEach((root, index) => {
    const channel = Object.keys(data.channels)[index],
      rows = data.transitions.filter((r) => r.channel === channel);
    if (!rows.length) {
      root.className = "beta-channel-note";
      root.querySelector("svg")?.remove();
      const message = document.createElement("p");
      message.className = "muted";
      message.textContent = data.channels[channel]?.available
        ? "No evaluated daughter levels available."
        : "This channel is energetically closed or lacks evaluated masses.";
      root.append(message);
      return;
    }
    root.classList.add("chart");
    root.id = "betaSchemeChart" + index;
    const svg = root.querySelector("svg");
    if (svg) {
      const content = root.innerHTML;
      chartRenderers.set(root.id, (next) => {
        const dest = $(next);
        if (dest) dest.innerHTML = content;
      });
    }
  });
  const limits = document.querySelector("#betaResult > .alpha-panel:last-child");
  if (limits) {
    const details = document.createElement("details");
    details.className = "alpha-panel";
    const title = limits.querySelector("h3");
    details.innerHTML = `<summary>${esc(title?.textContent || "Model limitations")}</summary>`;
    title?.remove();
    while (limits.firstChild) details.append(limits.firstChild);
    limits.replaceWith(details);
  }
  scheduleScientificRefresh();
}

function betaSchemesHtml(d) {
  return Object.entries(d.channels)
    .map(([channel, c]) => {
      const rows = d.transitions.filter((r) => r.channel === channel),
        h = Math.max(340, rows.length * 48 + 140),
        w = 540,
        pad = 75;
      const max = Math.max(1, c.Q_keV || 0, ...rows.map((r) => r.energy_keV));
      const y = (e) => h - 45 - ((h - pad - 60) * e) / max;
      let lastY = 85;
      const labels = new Map();
      [...rows]
        .sort((a, b) => b.energy_keV - a.energy_keV)
        .forEach((r) => {
          const ly = Math.max(y(r.energy_keV), lastY);
          labels.set(r.id, ly);
          lastY = ly + 40;
        });
      // Под длинные подписи расширяем схему, сохраняя масштаб по энергии
      const yq = y(Math.max(0, c.Q_keV || 0));
      const content = rows
        .map((r) => {
          const yy = y(r.energy_keV),
            ly = labels.get(r.id),
            color = r.n ? "#9b559e" : r.type.includes("forbidden") ? "#b17826" : "#276152",
            calc = r.status === "calculated";
          return (
            `<line x1="205" y1="${yy}" x2="285" y2="${yy}" stroke="${color}" ${calc ? "" : 'stroke-dasharray="4 4"'}/>` +
            `<path d="M285 ${yy} L300 ${ly}" fill="none" stroke="#a2ada6"/>` +
            `<text x="306" y="${ly}" font-size="12">${betaNumber(r.energy_keV)} keV · ${esc(r.jpi || "-")}</text>` +
            `<text x="306" y="${ly + 15}" font-size="11" fill="${color}">${
              calc ? `log(ft)=${r.alpha} · I=${betaNumber(r.intensity_pct)}%` : esc(betaStatus(r.status))
            }</text>${
              calc
                ? `<path d="M100 ${yq} L${205 + (r.energy_keV / max) * 35} ${yy}" stroke="${color}" fill="none" marker-end="url(#betaArrow${channel})"/>`
                : ""
            }`
          );
        })
        .join("");
      return (
        `<div class="beta-scheme"><b>${betaChannel(channel)} · ${esc(d.nucleus.notation)} -> ${esc(c.daughter)}</b>` +
        `<svg viewBox="0 0 ${w} ${Math.max(h, lastY + 30)}" role="img" aria-label="${betaChannel(channel)} level scheme">` +
        `<defs><marker id="betaArrow${channel}" markerWidth="7" markerHeight="7" refX="6" refY="3.5"` +
        ` orient="auto"><path d="M0,0 L7,3.5 L0,7" fill="#276152"/></marker></defs>` +
        `<text x="15" y="25" font-size="12">Q = ${betaNumber(c.Q_keV)} keV</text>` +
        `<text x="15" y="43" font-size="12">${esc(d.parent_jpi || "-")}</text>` +
        `<line x1="55" y1="${yq}" x2="125" y2="${yq}" stroke="#0d3a35"/>` +
        `<line x1="155" y1="${yq}" x2="155" y2="${y(0)}" stroke="#9ba9a1"/>` +
        `<text x="155" y="${y(0) + 20}" font-size="11">0 keV</text>${content}</svg></div>`
      );
    })
    .join("");
}

function openBetaFromNuclide(label) {
  if (label) openHubSection("beta_decay", { notation: label });
}

export { openBetaFromNuclide, renderBetaDecaySection, renderBetaResult };
