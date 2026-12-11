import { chartRenderers, palette, state } from "../core/state.js";
import { $, esc, toast } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { chartTitle, registerChartExport } from "../charts/export.js";
import { scheduleScientificRefresh, scientificLabel } from "../charts/interaction.js";
import { drawLinearSeries } from "../charts/series.js";
import { openHubSection } from "../hub/sections.js";

function buildAlphaDecayForm(initialNotation = "U-238") {
  state.alphaDecay.controller?.abort();
  state.alphaDecay.sequence = (state.alphaDecay.sequence || 0) + 1;
  state.alphaDecay.running = false;
  state.alphaDecay.last = null;
  $("hubStageActions").innerHTML = "";
  $("hubStageBody").innerHTML =
    `<div class="alpha-shell">
    <div class="alpha-toolbar">
      <div class="alpha-field"><label data-i18n="decay_nuclide">${esc(tr("decay_nuclide"))}</label>` +
    `<input id="alphaNotation" value="${esc(initialNotation)}" placeholder="U-238"></div>
      <div class="alpha-field"><label>Qα, keV</label>` +
    `<input id="alphaQ" title="${esc(tr("alpha_leave_blank_to_use_the_database"))}" type="number"` +
    ` step="0.01" placeholder="auto"></div>
      <div class="alpha-field"><label data-i18n="decay_parameters">${esc(tr("decay_parameters"))}</label>` +
    `<label class="alpha-auto"><input id="alphaAuto" type="checkbox" checked> ` +
    `<span data-i18n="decay_automatic">${esc(tr("decay_automatic"))}</span></label></div>
      <div class="alpha-field"><label>V0, MeV</label>` +
    `<input id="alphaV0" type="number" step="0.01" placeholder="auto"></div>
      <div class="alpha-field"><label>r0, fm</label>` +
    `<input id="alphaR0" type="number" step="0.01" value="1.27"></div>
      <div class="alpha-field"><label>a, fm</label>` +
    `<input id="alphaA" type="number" step="0.01" value="0.65"></div>
      <div class="alpha-field"><label>I · <span data-i18n="decay_spin">${esc(tr("decay_spin"))}</span></label>` +
    `<input id="alphaI" type="number" step="0.5" min="0" placeholder="auto"></div>
      <div class="alpha-field"><label>P · <span data-i18n="decay_parity">${esc(tr("decay_parity"))}</span></label>` +
    `<select id="alphaP"><option value="">${esc(tr("alpha_auto"))}</option>` +
    `<option value="1">+1</option><option value="-1">−1</option></select></div>
      <div class="alpha-field"><label>L</label>` +
    `<input id="alphaL" type="number" step="1" min="0" placeholder="auto"></div>
      <div class="alpha-field"><label data-i18n="decay_half_life_units">${esc(tr("decay_half_life_units"))}</label>` +
    `<select id="alphaUnits"><option value="auto">${esc(tr("alpha_auto"))}</option>` +
    `<option value="s">s</option><option value="min" data-i18n="decay_minutes">${esc(tr("decay_minutes"))}</option>` +
    `<option value="h" data-i18n="decay_hours">${esc(tr("decay_hours"))}</option>` +
    `<option value="d" data-i18n="decay_days">${esc(tr("decay_days"))}</option>` +
    `<option value="y" data-i18n="decay_years">${esc(tr("decay_years"))}</option></select></div>
      <div class="alpha-actions"><button id="alphaRun" class="hub-primary-btn" type="button" data-i18n="decay_calculate">${esc(tr("decay_calculate"))}</button>` +
    `<button class="hub-soft-btn" type="button" data-click="alphaLoadU238">²³⁸U</button></div>
    </div>
    <div id="alphaResult" class="alpha-results">` +
    `<div class="alpha-loading" data-i18n="decay_default_prompt">${esc(tr("decay_default_prompt"))}</div></div>
  </div>`;
  $("alphaRun")?.addEventListener("click", runAlphaDecay);
  ["alphaNotation", "alphaQ", "alphaV0", "alphaR0", "alphaA", "alphaL", "alphaI"].forEach((id) =>
    $(id)?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") runAlphaDecay();
    }),
  );
  $("alphaUnits")?.addEventListener("change", () => {
    if (state.alphaDecay.last && $("alphaResult")) renderAlphaDecayResult(state.alphaDecay.last);
  });
  $("alphaAuto")?.addEventListener("change", alphaSyncAutoMode);
  $("alphaNotation")?.addEventListener("input", () => {
    if ($("alphaQ")) $("alphaQ").value = "";
    if ($("alphaI")) $("alphaI").value = "";
    if ($("alphaP")) $("alphaP").value = "";
    if ($("alphaAuto")?.checked) {
      $("alphaV0").value = "";
      $("alphaL").value = "";
    }
  });
  alphaSyncAutoMode();
}

function renderAlphaDecaySection(notation) {
  state.alphaRadialFull = false;
  buildAlphaDecayForm(notation);
  const toolbar = document.querySelector(".alpha-toolbar");
  if (!toolbar) return;
  const advanced = document.createElement("details");
  advanced.className = "alpha-advanced";
  advanced.innerHTML = `<summary>${tr("alpha_advanced_parameters")}</summary><div class="alpha-toolbar"></div>`;
  const destination = advanced.querySelector("div");
  ["alphaAuto", "alphaV0", "alphaR0", "alphaA", "alphaI", "alphaP", "alphaL"].forEach((id) => {
    const field = $(id)?.closest(".alpha-field");
    if (field) destination.append(field);
  });
  toolbar.append(advanced);
  toolbar.addEventListener("input", (e) => {
    if (e.target.id === "alphaUnits") return;
    state.alphaDecay.controller?.abort();
    state.alphaDecay.sequence++;
    state.alphaDecay.running = false;
    $("alphaRun").disabled = false;
    if (state.alphaDecay.last) {
      let note = $("alphaStale");
      if (!note) {
        note = document.createElement("div");
        note.id = "alphaStale";
        note.className = "result-stale";
        $("alphaResult").prepend(note);
      }
      note.textContent = tr("alpha_parameters_changed_calculate_again");
    }
  });
}

function alphaSyncAutoMode() {
  const auto = $("alphaAuto")?.checked !== false;
  state.alphaDecay.manual = !auto;
  ["alphaV0", "alphaR0", "alphaA", "alphaL"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = auto;
  });
}

function alphaLoadU238() {
  $("alphaNotation").value = "U-238";
  $("alphaQ").value = "";
  $("alphaI").value = "";
  $("alphaP").value = "";
  if ($("alphaAuto")) $("alphaAuto").checked = true;
  $("alphaV0").value = "";
  $("alphaR0").value = "1.27";
  $("alphaA").value = "0.65";
  $("alphaL").value = "";
  alphaSyncAutoMode();
  $("alphaNotation").dispatchEvent(new Event("input"));
}

function openAlphaFromNuclide(label) {
  if (label) openHubSection("alpha_decay", { notation: label });
}

function alphaNum(id) {
  const raw = $(id)?.value?.trim();
  if (!raw) return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

async function runAlphaDecay() {
  if (state.alphaDecay.running) return;
  const notation = $("alphaNotation")?.value?.trim() || "U-238",
    qkeV = alphaNum("alphaQ");
  const auto = $("alphaAuto")?.checked !== false;
  const v0 = auto ? null : alphaNum("alphaV0"),
    r0 = auto ? null : (alphaNum("alphaR0") ?? 1.27),
    a = auto ? null : (alphaNum("alphaA") ?? 0.65);
  const rawL = auto ? null : alphaNum("alphaL");
  if (rawL !== null && (!Number.isInteger(rawL) || rawL < 0)) {
    toast(tr("alpha_l_must_be_a_non_negative"));
    return;
  }
  const I = alphaNum("alphaI"),
    P = $("alphaP")?.value ? Number($("alphaP").value) : null;
  if (I !== null && (!Number.isInteger(I * 2) || I < 0)) {
    toast(tr("alpha_i_must_be_an_integer_or"));
    return;
  }
  if (state.alphaDecay.controller) state.alphaDecay.controller.abort();
  const controller = new AbortController();
  state.alphaDecay.controller = controller;
  const token = (state.alphaDecay.sequence = (state.alphaDecay.sequence || 0) + 1);
  const button = $("alphaRun");
  state.alphaDecay.running = true;
  if (button) button.disabled = true;
  $("alphaResult").innerHTML =
    `<div class="alpha-loading">${esc(tr("alpha_calculating_for"))} ${esc(notation)}…</div>`;
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, 60000);
  try {
    const data = await api("/alpha-decay/calculate", {
      method: "POST",
      signal: controller.signal,
      body: JSON.stringify({
        notation,
        q_alpha_mev: qkeV === null ? null : qkeV / 1000,
        V0_mev: v0,
        r0_fm: r0,
        a_fm: a,
        L: rawL,
        I,
        P,
        include_curves: true,
      }),
    });
    if (token !== state.alphaDecay.sequence || !$("alphaResult")) return;
    state.alphaDecay.last = data;
    if (!data.allowed) {
      $("alphaResult").innerHTML = `<div class="notice">${esc(data.message || "Qα ≤ 0")}</div>`;
      return;
    }
    // Значение Q из поля ввода наследует следующий изотоп
    if ($("alphaQ"))
      $("alphaQ").placeholder = `${Number(data.Q_alpha_keV).toFixed(2)} (${tr("alpha_computed")})`;
    if ($("alphaV0")) $("alphaV0").value = Number(data.potential?.V0_MeV).toFixed(2);
    if ($("alphaR0")) $("alphaR0").value = Number(data.potential?.r0_fm).toFixed(2);
    if ($("alphaA")) $("alphaA").value = Number(data.potential?.a_fm).toFixed(2);
    if ($("alphaL") && auto) $("alphaL").value = String(data.potential?.L ?? "");
    if ($("alphaI") && I === null) $("alphaI").placeholder = String(data.potential?.I ?? "auto");
    renderAlphaDecayResult(data);
  } catch (e) {
    if (token === state.alphaDecay.sequence && $("alphaResult") && (timedOut || e.name !== "AbortError"))
      $("alphaResult").innerHTML =
        `<div class="notice">${esc(timedOut ? tr("alpha_request_timed_out_retry") : e.message)}</div>`;
  } finally {
    clearTimeout(timer);
    if (token === state.alphaDecay.sequence) {
      state.alphaDecay.running = false;
      if (button) button.disabled = false;
    }
  }
}

function alphaSci(value, digits = 2) {
  if (value === null || value === undefined || value === "") return "-";
  const n = Number(value);
  if (!Number.isFinite(n) || n === 0) return Number.isFinite(n) ? "0" : "-";
  const e = Math.floor(Math.log10(Math.abs(n))),
    m = n / 10 ** e;
  return `${m.toFixed(digits)}·10${alphaSup(e)}`;
}

function alphaSup(n) {
  const map = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
  return String(n)
    .split("")
    .map((x) => map[x] || x)
    .join("");
}

function alphaHalf(v) {
  if (!v || v.available === false) return "-";
  const log = Number(v.log10T),
    raw = Number(v.T_s),
    s = Number.isFinite(raw) && raw > 0 ? raw : Number.isFinite(log) && log < 305 ? 10 ** log : null;
  const units = $("alphaUnits")?.value || "auto";
  if (s === null || s === 0 || !Number.isFinite(s) || log < -300) {
    const unit = units === "auto" ? "s" : units,
      exponent = log - Math.log10({ s: 1, min: 60, h: 3600, d: 86400, y: 31557000 }[unit]);
    return Number.isFinite(log) ? `10^${exponent.toFixed(2)} ${unit}` : "-";
  }
  const unit = units === "auto" ? (s >= 31557000 ? "y" : s >= 86400 ? "d" : "s") : units;
  const factor = { s: 1, min: 60, h: 3600, d: 86400, y: 31557000 }[unit],
    vNum = s / factor;
  const suffix = {
    s: tr("decision_s"),
    min: tr("alpha_min"),
    h: tr("alpha_h"),
    d: tr("alpha_days"),
    y: tr("alpha_years"),
  }[unit];
  if (vNum >= 1e5 || vNum < 0.001) return `${alphaSci(vNum)} ${suffix}`;
  return `${vNum.toLocaleString(state.lang === "ru" ? "ru-RU" : "en-US", { maximumFractionDigits: 3 })} ${suffix}`;
}

function alphaFmt(v, d = 2) {
  if (v === null || v === undefined || v === "") return "-";
  const n = Number(v);
  return Number.isFinite(n)
    ? n.toLocaleString(state.lang === "ru" ? "ru-RU" : "en-US", {
        minimumFractionDigits: d,
        maximumFractionDigits: d,
      })
    : "-";
}

function renderAlphaSummary(d) {
  const h = d.half_lives || {},
    p = d.potential || {},
    w = d.wkb || {},
    num = d.numerov || {};
  const warnings = (d.warnings || []).map((x) => `<div class="alpha-warning">${esc(x)}</div>`).join("");
  const stats = [
    ["Qα", `${alphaFmt(d.Q_alpha_MeV, 5)} MeV`, d.q_source],
    ["T½ exp.", alphaHalf(h.exp), h.exp?.source || "-"],
    ["T½ WKB", alphaHalf(h.wkb), `G=${alphaFmt(w.G, 2)}`],
    ["T½ Numerov", alphaHalf(h.schrodinger_numerov), "Schrödinger / Numerov"],
    ["T½ [1,2]", alphaHalf(h.vs_2), "Viola-Seaborg"],
    ["T½ [1,3]", alphaHalf(h.vs_3), "Viola-Seaborg"],
    ["T½ [4]", alphaHalf(h.sob), "Sobiczewski"],
  ];
  $("alphaResult").innerHTML =
    `<div class="alpha-process">${esc(d.process)} · Qα = ${alphaFmt(d.Q_alpha_MeV, 5)} MeV</div>` +
    `<div class="alpha-stat-grid">${stats
      .map(
        (x) =>
          `<div class="alpha-stat"><small>${esc(x[0])}</small><b>${esc(x[1])}</b><em>${esc(x[2] || "")}</em></div>`,
      )
      .join("")}</div>
    <div class="alpha-two"><section class="alpha-panel">` +
    `<h3>${esc(tr("alpha_decay_chain"))}</h3>${alphaChainHtml(d.chain || [])}</section>` +
    `<section class="alpha-panel"><h3>${esc(tr("alpha_parameters"))}</h3>` +
    `<div class="alpha-kv"><span>V0</span><span>${alphaFmt(p.V0_MeV, 2)} MeV </span>` +
    `<span>V0 formula</span><span>${alphaFmt(p.V0_initial_formula_MeV, 2)} MeV</span>` +
    `<span>r0</span><span>${alphaFmt(p.r0_fm, 2)} fm</span>` +
    `<span>R0</span><span>${alphaFmt(p.R0_fm, 2)} fm</span>` +
    `<span>a</span><span>${alphaFmt(p.a_fm, 2)} fm</span>` +
    `<span>I (${esc(tr("alpha_spin"))})</span><span>${alphaFmt(p.I, 1)}</span>` +
    `<span>P (${esc(tr("alpha_parity"))})</span><span>${p.P === 1 ? "+1" : p.P === -1 ? "−1" : "-"}</span>` +
    `<span>δ=(N−Z)/A</span><span>${alphaFmt(p.isospin_asymmetry, 5)}</span>` +
    `<span>Tz=(N−Z)/2</span><span>${alphaFmt(p.Tz, 1)}</span>` +
    `<span>L</span><span>${esc(String(p.L))} </span>` +
    `<span>r2 / r3</span><span>${alphaFmt(p.r2_fm, 2)} / ${alphaFmt(p.r3_fm, 2)} fm</span>` +
    `<span>P (WKB)</span><span>${alphaSci(w.P, 2)}</span>` +
    `<span>P (Numerov)</span><span>${alphaSci(num.P, 2)}</span>` +
    `<span>WKB/Numerov</span><span>${alphaFmt(num.wkb_ratio, 3)}×</span></div></section></div>
    <section class="alpha-panel"><h3>${esc(
      tr("alpha_decay_scheme_and_alpha_line_intensities"),
    )}</h3>${alphaSchemeHtml(d)}${alphaLinesTable(d)}</section>
    <section class="alpha-panel"><h3>${esc(tr("alpha_effective_potential_and_wave_function"))}</h3>` +
    `<div class="alpha-canvas-wrap"><canvas id="alphaPotentialCanvas"></canvas></div>` +
    `<div class="alpha-legend"><span><i></i>Veff</span>` +
    `<span><i class="alt"></i>log10 |ψ|² (Numerov)</span>` +
    `<span><i class="muted"></i>Qα / r2 / r3</span></div></section>
    <section class="alpha-panel"><h3>${esc(tr("alpha_half_life_vs_q"))}</h3>` +
    `<div class="alpha-canvas-wrap short"><canvas id="alphaHalfCanvas"></canvas></div></section>
    ${warnings ? `<section class="alpha-panel"><h3>${esc(tr("alpha_warnings"))}</h3>${warnings}</section>` : ""}` +
    `<details class="alpha-panel"><summary>${esc(tr("alpha_data_sources"))}</summary>` +
    `<pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(d.source_audit || {}, null, 2))}</pre></details>`;
  requestAnimationFrame(() => {
    drawAlphaPotential(d);
    drawAlphaHalfLife(d);
  });
}

function renderAlphaDecayResult(data) {
  renderAlphaSummary(data);
  document.querySelectorAll("#alphaResult .alpha-stat em").forEach((e) => {
    e.title = e.textContent;
  });
  ["alphaPotentialCanvas", "alphaHalfCanvas"].forEach((id) => {
    const old = $(id);
    if (!old) return;
    const root = document.createElement("div");
    root.id = id;
    root.className = "chart decay-chart";
    old.replaceWith(root);
  });
  const scheme = document.querySelector("#alphaResult .alpha-scheme");
  if (scheme) {
    scheme.classList.add("chart");
    scheme.id = "alphaSchemeChart";
  }
  const parameters = document.querySelector("#alphaResult .alpha-two .alpha-panel:last-child");
  if (parameters) {
    const details = document.createElement("details");
    details.className = "alpha-panel";
    details.innerHTML = "<summary>Potential / channel parameters</summary>";
    parameters.querySelector("h3")?.remove();
    while (parameters.firstChild) details.append(parameters.firstChild);
    parameters.replaceWith(details);
  }
  drawAlphaPotential(data);
  drawAlphaHalfLife(data);
  scheduleScientificRefresh();
}

function alphaChainHtml(chain) {
  if (!chain.length) return `<div class="muted">-</div>`;
  return `<div class="alpha-chain">${chain
    .map((x, i) => {
      const known = x.alpha_branch_pct !== null && x.alpha_branch_pct !== undefined;
      const stop = !!x.stop_reason || (known && Number(x.alpha_branch_pct) === 0);
      const reason =
        x.stop_reason === "stable"
          ? tr("alpha_stable_nuclide")
          : stop
            ? tr("alpha_no_further_confirmed_branch_or_branching")
            : "";
      return (
        `${i ? `<div class="alpha-chain-arrow">-></div>` : ""}` +
        `<div class="alpha-chain-node ${stop ? "stop" : ""}">` +
        `<b>${esc(x.notation)}</b><small>T½: ${esc(alphaHalf({ T_s: x.T_s, available: x.T_s !== null && x.T_s !== undefined }))}</small>` +
        `<small>α: ${known ? `${alphaFmt(x.alpha_branch_pct, 2)} %` : tr("alpha_unknown")}</small>${reason ? `<small>${esc(reason)}</small>` : ""}</div>`
      );
    })
    .join("")}</div>`;
}

function alphaSchemeHtml(data) {
  const rows = [...(data.lines || [])].sort((a, b) => b.E_level_keV - a.E_level_keV);
  if (!rows.length) return '<div class="muted">No allowed transitions</div>';
  const h = Math.max(350, rows.length * 30 + 140),
    max = Math.max(...rows.map((r) => r.E_level_keV), 1),
    Y = (e) => h - 65 - (e / max) * (h - 165);
  let last = 75;
  const body = rows
    .map((row) => {
      const y = Y(row.E_level_keV),
        labelY = Math.max(last + 28, y);
      last = labelY;
      return (
        `<path d="M140 55 L440 ${y}" stroke="#276152" opacity=".45" fill="none"/>` +
        `<line x1="430" y1="${y}" x2="510" y2="${y}" stroke="#0D3A35"/>` +
        `<path d="M510 ${y} L550 ${labelY}" stroke="#a3afa7" fill="none"/>` +
        `<text x="560" y="${labelY}" font-size="14">E*=${row.E_level_keV} keV · Jπ=${esc(row.jpi || "unknown")}${row.spin_assumed ? " (assumed)" : ""} · l=${row.L} · ${row.intensity_pct.toPrecision(4)}%</text>`
      );
    })
    .join("");
  return (
    `<div class="alpha-scheme"><svg viewBox="0 0 1100 ${Math.max(h, last + 50)}" role="img">` +
    `<text x="25" y="35" font-size="22">${esc(scientificLabel(data.nucleus.notation))}</text>` +
    `<text x="25" y="58" font-size="15">${esc(data.spin_parity?.parent || "-")}</text>${body}` +
    `<text x="430" y="${Math.max(h, last + 45) - 10}" font-size="22">${esc(scientificLabel(data.daughter.notation))}</text></svg></div>`
  );
}

function alphaLinesTable(data) {
  const rows = data.lines || [];
  return (
    `<div class="alpha-table-wrap"><table class="alpha-table">` +
    `<thead><tr><th>E*, keV</th><th>Jπ</th><th>Allowed l</th>` +
    `<th>l used</th><th>Qᵢ, keV</th><th>Eα lab, keV</th>` +
    `<th>Theory I, %</th></tr></thead><tbody>${rows
      .map(
        (row) =>
          `<tr><td>${row.E_level_keV}</td><td>${esc(row.jpi || "-")}${row.spin_assumed ? " (assumed)" : ""}</td>` +
          `<td>${esc((row.allowed_l || []).join(", "))}</td>` +
          `<td>${row.L}</td><td>${alphaFmt(row.E_cm_keV, 4)}</td>` +
          `<td>${alphaFmt(row.E_lab_keV, 4)}</td><td>${alphaSci(row.intensity_pct, 3)}</td></tr>`,
      )
      .join(
        "",
      )}</tbody></table></div>${data.exp_lines_keV?.length ? `<p class="alpha-note">Experimental Eα, keV: ${data.exp_lines_keV.join(", ")}</p>` : ""}`
  );
}

function alphaCanvas(id) {
  const c = $(id);
  if (!c) return null;
  const rect = c.getBoundingClientRect(),
    dpr = Math.min(2, window.devicePixelRatio || 1);
  c.width = Math.max(600, Math.round(rect.width * dpr));
  c.height = Math.max(260, Math.round(rect.height * dpr));
  const ctx = c.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { c, ctx, w: c.width / dpr, h: c.height / dpr };
}

function alphaAxis(ctx, w, h, m) {
  ctx.strokeStyle = "rgba(13,58,53,.22)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(m.l, m.t);
  ctx.lineTo(m.l, h - m.b);
  ctx.lineTo(w - m.r, h - m.b);
  ctx.stroke();
  ctx.font = "11px system-ui";
  ctx.fillStyle = "#64746f";
}

function drawAlphaPotential(data, target = "alphaPotentialCanvas") {
  const p = data.potential_profile || {},
    allX = p.r_fm || [],
    allY = p.Veff_WKB_MeV || p.Veff_MeV || [],
    inner = data.wkb?.r1_fm || 0;
  const indices = allX.map((x, i) => i).filter((i) => state.alphaRadialFull || allX[i] >= inner),
    xs = indices.map((i) => allX[i]),
    ys = indices.map((i) => allY[i]);
  const low = Math.min(...ys),
    high = Math.max(...ys);
  const series = [
    { r: xs, y: ys, label: "V_eff WKB", color: palette.deep },
    { r: xs, y: xs.map(() => p.Q_MeV), label: "Qα", color: palette.green, dash: "5 3" },
  ];
  for (const [label, r] of [
    ["r₁", data.wkb?.r1_fm],
    ["r₂", p.r2_fm],
    ["r₃", p.r3_fm],
  ])
    if (Number.isFinite(r) && r > 0)
      series.push({
        r: [r, r],
        y: [low, high],
        label: `${label} = ${r.toPrecision(4)} fm`,
        color: "#9ca68f",
        dash: "3 3",
      });
  drawLinearSeries(target, series, "r, fm", "V_eff, MeV");
  registerChartExport(target, {
    title: chartTitle(target),
    columns: ["r, fm", "V_eff WKB, MeV", "V_eff Numerov matching, MeV", "log10 |ψ|²", "Qα, MeV"],
    rows: allX.map((x, i) => [x, allY[i], p.Veff_MeV?.[i], p.wave_log10?.[i], p.Q_MeV]),
  });
  if (target !== "chartModalContent") chartRenderers.set(target, (next) => drawAlphaPotential(data, next));
  if (target !== "alphaPotentialCanvas") return;
  if (inner > 0 && !$("alphaRadialFull")) {
    const label = document.createElement("label");
    label.className = "check alpha-note";
    label.innerHTML =
      '<input id="alphaRadialFull" type="checkbox"> Full radial profile (including inner centrifugal singularity)';
    const note = document.createElement("p");
    note.className = "alpha-note";
    note.textContent = `Default view r ≥ r₁ = ${inner.toPrecision(5)} fm: the physical well and barrier. CSV retains the full original profile.`;
    $("alphaPotentialCanvas")?.before(label, note);
    $("alphaRadialFull").checked = Boolean(state.alphaRadialFull);
    $("alphaRadialFull").onchange = () => {
      state.alphaRadialFull = $("alphaRadialFull").checked;
      drawAlphaPotential(data);
    };
  }
  document
    .querySelector("#alphaPotentialCanvas")
    ?.closest(".alpha-panel")
    ?.querySelector(".alpha-legend")
    ?.remove();
  if (Array.isArray(p.wave_log10) && p.wave_log10.length === allX.length) {
    let root = $("alphaWaveChart");
    if (!root) {
      root = document.createElement("div");
      root.id = "alphaWaveChart";
      root.className = "chart decay-chart";
      $("alphaPotentialCanvas")?.parentElement.after(root);
    }
    drawLinearSeries(
      "alphaWaveChart",
      [{ r: allX, y: p.wave_log10, label: "Numerov log₁₀ |ψ|²", color: palette.green }],
      "r, fm",
      "log₁₀ |ψ|²",
    );
  }
}

function drawAlphaHalfLife(data) {
  const c = data.half_life_curve || {},
    ys = c.log10_years || {},
    unit = $("alphaUnits")?.value || "auto",
    display = unit === "auto" ? "y" : unit;
  const shift = Math.log10(31557000 / { s: 1, min: 60, h: 3600, d: 86400, y: 31557000 }[display]);
  const series = [
    ["wkb", "WKB", palette.deep],
    ["vs_2", "Viola-Seaborg [1,2]", palette.green],
    ["vs_3", "Viola-Seaborg [1,3]", "#8b6756"],
    ["sob", "Sobiczewski", "#6371a0"],
  ]
    .filter(([key]) => ys[key]?.length)
    .map(([key, label, color]) => ({
      r: c.q_mev,
      y: ys[key].map((v) => (v === null ? null : Number(v) + shift)),
      label,
      color,
    }));
  drawLinearSeries("alphaHalfCanvas", series, "Qα, MeV", `log₁₀(T₁/₂ / ${display})`);
}

export { alphaLoadU238, alphaSci, openAlphaFromNuclide, renderAlphaDecayResult, renderAlphaDecaySection };
