import { NUCLIDE_COLORS } from "./nuclides/decay-colors.js";
import { inMeV, nuclideUnits } from "./nuclides/units.js";

const words = {
  close: ["Закрыть карточку", "Close nuclide card"],
  properties: ["Свойства ядра", "Nuclide properties"],
  alpha: ["Рассчитать α-распад", "Calculate α decay"],
  beta: ["Рассчитать β / EC", "Calculate β / EC"],
  unsupported: ["Модуль не поддерживает это ядро", "This nuclide is outside the module's scope"],
  stable: ["Стабильное", "Stable"],
  radioactive: ["Радиоактивное", "Radioactive"],
  spin: ["Спин и чётность", "Spin and parity"],
  half: ["Период полураспада", "Half-life"],
  abundance: ["Природная распространённость", "Natural abundance"],
  mass: ["Масса и энергия связи", "Mass and binding energy"],
  atomic: ["Атомная масса", "Atomic mass"],
  excess: ["Избыток массы", "Mass excess"],
  binding: ["Энергия связи", "Binding energy"],
  per_nucleon: ["На нуклон", "Per nucleon"],
  geometry: ["Радиус и деформация", "Radius and deformation"],
  charge: ["Зарядовый радиус", "Charge radius"],
  radius: ["Оценка радиуса", "Estimated radius"],
  decays: ["Каналы распада", "Decay channels"],
  channel: ["Канал", "Channel"],
  daughter: ["Дочернее ядро", "Daughter"],
  branch: ["Ветвление", "Branching"],
  abundanceBand: [
    "Чёрная часть обозначает наличие данных о природной распространённости",
    "Black indicates that natural abundance data are available",
  ],
  missingShares: ["Доли указаны не для всех каналов", "Branching fractions are missing for some channels"],
  branchOverflow: ["Сумма указанных долей превышает 100%.", "Reported branching fractions exceed 100%."],
  branchUnknown: ["Доля неизвестна", "Fraction unknown"],
  branchLimit: ["Предел", "Limit"],
  secondaryBranch: ["Вложенная ветвь", "Secondary branch"],
  branchLoadError: ["Не удалось загрузить доли распада.", "Could not load branching fractions."],
  possible: ["Возможный", "Possible"],
  recorded: ["В источнике", "Reported"],
  parentEnergy: ["Уровень исходного ядра", "Parent level"],
  details: ["Подробнее", "Details"],
  levels: ["Уровни энергии", "Energy levels"],
  ground: ["Основное состояние", "Ground state"],
  isomer: ["Изомер", "Isomer"],
  resonance: ["Резонанс", "Resonance"],
  allQ: ["Все каналы", "All channels"],
  shortQ: ["Свернуть", "Collapse"],
  q_values: ["Q-значения", "Q-values"],
  source: ["Источник", "Source"],
  quality: ["Тип / источник", "Type / source"],
  sources: ["Источники и качество данных", "Sources and data quality"],
  modelNote: ["Модельная оценка радиуса по формуле 1,2·A⅓", "Model radius estimate from 1.2·A⅓"],
  localNote: ["Локальные данные", "Local data"],
  noData: ["Нет данных", "No data"],
  pending: ["Загрузка локальных данных…", "Loading local data…"],
  updating: ["Уточняем данные ENSDF…", "Retrieving ENSDF data…"],
  localError: ["Локальная сводка недоступна.", "Local summary unavailable."],
  externalError: ["ENSDF временно недоступна.", "ENSDF temporarily unavailable."],
  partial: ["Часть данных ENSDF недоступна.", "Some ENSDF data are unavailable."],
  stale: ["Показана сохранённая копия ENSDF.", "Showing a saved ENSDF snapshot."],
  empty: ["Дополнительных записей ENSDF нет.", "No additional ENSDF records."],
  retry: ["Повторить", "Retry"],
  more: ["Показать ещё", "Show more"],
  table: ["Таблица", "Table"],
  firstLevels: ["К началу", "First levels"],
  diagram: ["Схема уровней", "Level diagram"],
  pageError: ["Не удалось загрузить следующую страницу.", "Could not load the next page."],
  sourceMissing: ["Источник временно недоступен", "Source temporarily unavailable"],
  cutoff: ["Дата оценки", "Evaluation cutoff"],
  version: ["Версия", "Version"],
  diagnostics: ["Диагностика", "Diagnostics"],
  theory: ["Теория", "Theory"],
  measurement: ["На основе измерений", "Measurement-derived"],
  systematics: ["Систематика", "Systematics"],
  separation: ["Энергии отделения", "Separation energies"],
  model: ["Модель", "Model"],
  evaluated: ["Оценённые данные", "Evaluated"],
  estimated: ["Оценочное значение", "Estimated"],
  experiment: ["Эксперимент", "Experiment"],
  NRV_REFERENCE: ["Справочник NRV", "NRV reference"],
  NRV_LOCAL: ["Данные NRV", "NRV data"],
  NRV_MODEL: ["Модель NRV", "NRV model"],
};
const localizedChannels = {
  SF: ["Спонтанное деление", "Spontaneous fission"],
  IT: ["Изомерный переход", "Isomeric transition"],
  EC: ["Электронный захват (EC)", "Electron capture (EC)"],
};
const emptyRows = { rows: [], total: null, next_offset: null };
const hour = 3600000;
const safe = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char],
  );

function canonical(label) {
  const text = String(label ?? "")
    .trim()
    .replace(/[−\u2013\u2014]/g, "-");
  const match = /^([a-z]{1,3})[- ]?(\d{1,3})$|^(\d{1,3})[- ]?([a-z]{1,3})$/i.exec(text);
  if (!match) return /^(?:n|p|d|t|alpha|gamma)$/i.test(text) ? text.toLowerCase() : "";
  const symbol = (match[1] || match[4]).toLowerCase();
  const a = Number(match[2] || match[3]);
  const key = symbol.toUpperCase() + a;
  const particles = { N1: "n", P1: "p", D2: "d", T3: "t", H1: "p", H2: "d", H3: "t", HE4: "alpha" };
  return particles[key] || symbol[0].toUpperCase() + symbol.slice(1) + "-" + a;
}

function nrvNuclidePanel({ request, language, changeLanguage, selectAction }) {
  const panel = document.createElement("aside");
  panel.id = "hubNuclidePanel";
  panel.className = "hub-nuclide-panel";
  panel.hidden = true;
  panel.setAttribute("aria-labelledby", "hubNuclideTitle");
  panel.innerHTML = `<header class="ncp-title"><h2 id="hubNuclideTitle" tabindex="-1"></h2>
      <div class="ncp-header-actions"><button type="button" class="hub-soft-btn" data-action="language" data-focus="language"></button>
      <button type="button" class="hub-soft-btn ncp-close" data-action="close" data-focus="close">×</button></div></header>
      <div id="hubNuclideContent">
        <div data-section="status" role="status"></div>
        <div class="ncp-columns ncp-overview">
          <section data-section="identity"></section><section data-section="levels"></section>
        </div>
        <div class="ncp-columns"><section data-section="mass"></section><section data-section="geometry"></section></div>
        <section data-section="decays"></section>
        <section data-section="q_values"></section><section data-section="extras"></section><section data-section="sources"></section>
      </div>`;
  document.body.append(panel);
  const closeButton = panel.querySelector(".ncp-close");
  const languageButton = panel.querySelector('[data-action="language"]');
  const title = panel.querySelector("h2");
  const sections = new Map(
    [...panel.querySelectorAll("[data-section]")].map((node) => [node.dataset.section, node]),
  );
  const rendered = new Map();
  const cache = new Map();
  const inflight = new Map();
  const narrow = matchMedia("(max-width: 480px)");
  let active;

  const localize = (pair) => pair?.[language() === "ru" ? 0 : 1];
  const t = (key) => localize(words[key]) || key;
  const { unit, quantityText } = nuclideUnits(language);
  const button = (action, label, primary = false, disabled = false) =>
    `<button type="button" class="${primary ? "hub-primary-btn" : "hub-soft-btn"}" data-action="${action}"` +
    ` data-focus="${action}"${disabled ? " disabled" : ""}${
      disabled && (action === "alpha" || action === "beta") ? ' aria-describedby="ncp-actions-note"' : ""
    }>${safe(t(label))}</button>`;
  const missing = () => `<span class="ncp-missing" aria-label="${safe(t("noData"))}">—</span>`;
  const source = (name) =>
    name
      ? `<a href="#ncp-sources" class="ncp-source" data-action="sources" data-ref="${safe(name)}"
      title="${safe(t(name))}">${safe(name === "NUBASE2020" ? "NUBASE" : t(name))}</a>`
      : "";
  const spin = (value) =>
    safe(value.replace(/(\d)([+-])(?=$|[^\d])/g, (_, n, parity) => n + (parity === "+" ? "⁺" : "⁻")));

  function quantity(data, options = {}) {
    if (!Number.isFinite(data?.value)) return missing();
    return (
      `<span class="ncp-number">${safe(quantityText(data, options))}</span>` +
      (options.showSource ? source(data.source) : "")
    );
  }

  function cardCache(key) {
    const entry = cache.get(key) || { pages: new Map() };
    cache.delete(key);
    cache.set(key, entry);
    if (cache.size > 64) cache.delete(cache.keys().next().value);
    return entry;
  }

  function release(card) {
    for (const entry of card.requests) {
      entry.users.delete(card);
      if (!entry.users.size)
        entry.abandon = setTimeout(() => {
          if (!entry.users.size) entry.controller.abort();
        }, 100);
    }
    card.requests.clear();
  }

  function load(card, suffix, timeoutMs = 15000) {
    const url = "/hub/nuclides/" + encodeURIComponent(card.label) + suffix;
    let entry = inflight.get(url);
    if (!entry || entry.controller.signal.aborted) {
      const controller = new AbortController();
      entry = { controller, users: new Set() };
      const own = entry;
      inflight.set(url, entry);
      entry.promise = request(url, { signal: controller.signal, timeoutMs }).finally(() => {
        clearTimeout(own.abandon);
        own.users.forEach((user) => user.requests.delete(own));
        own.users.clear();
        if (inflight.get(url) === own) inflight.delete(url);
      });
    }
    clearTimeout(entry.abandon);
    entry.users.add(card);
    card.requests.add(entry);
    return entry.promise;
  }

  function patch(key, html) {
    if (rendered.get(key) === html) return;
    const node = sections.get(key);
    if (key !== "sources") {
      node.innerHTML = html;
      rendered.set(key, html);
      return;
    }
    const open = new Set([...node.querySelectorAll("details[open]")].map((detail) => detail.dataset.detail));
    node.innerHTML = html;
    node.querySelectorAll("details").forEach((detail) => {
      detail.open = open.has(detail.dataset.detail);
    });
    rendered.set(key, html);
  }

  function identityHtml(id, card) {
    const shared =
      id.spin_source && id.half?.source === id.spin_source && !id.stable && !id.abundance
        ? id.spin_source
        : null;
    const flags = card.data?.actions || card.preview?.actions;
    const disabledAlpha = flags
      ? !flags.alpha
      : !Number.isInteger(id.z) || id.z <= 2 || id.a <= 4 || id.a <= id.z;
    const disabledBeta = flags ? !flags.beta : !Number.isInteger(id.z) || id.z < 1;
    const status =
      typeof id.stable === "boolean"
        ? `<span class="ncp-chip ${id.stable ? "ncp-stable" : ""}">${t(id.stable ? "stable" : "radioactive")}</span>`
        : "";
    return (
      `<h3>${t("properties")}${shared ? source(shared) : ""}</h3><div class="ncp-facts">${["z", "n", "a"]
        .map(
          (key) =>
            `<span>${key.toUpperCase()} <b>${Number.isInteger(id[key]) ? id[key] : missing()}</b></span>`,
        )
        .join("")}
        <span><abbr title="${safe(t("spin"))}">Jπ</abbr> ` +
      `<b>${id.spin ? spin(id.spin) + (shared ? "" : source(id.spin_source)) : missing()}</b></span>
        ${id.stable ? "" : `<span><abbr title="${safe(t("half"))}">T½</abbr> <b>${quantity(id.half, { showSource: !shared })}</b></span>`}
        ${id.abundance ? `<span>${t("abundance")} <b>${quantity(id.abundance, { showSource: true })}</b></span>` : ""}
        ${status}</div><div class="ncp-actions">${button("alpha", "alpha", true, disabledAlpha)}${button("beta", "beta", false, disabledBeta)}
        ${disabledAlpha || disabledBeta ? `<small id="ncp-actions-note">${t("unsupported")}</small>` : ""}</div>`
    );
  }

  function dataList(kind, fields = {}, pending) {
    const rows = Object.entries(fields).filter(([, value]) => value);
    const common =
      rows.length && rows.every(([, v]) => v.source === rows[0][1].source) ? rows[0][1].source : null;
    return (
      `<h3>${t(kind)} ${common && common !== "NRV_MODEL" ? source(common) : ""}</h3>` +
      (rows.length
        ? `<dl>${rows
            .map(([key, value]) => {
              const label = /^beta[2346]$/.test(key) ? "β" + "₀₁₂₃₄₅₆"[Number(key[4])] : t(key);
              const quality = value.quality === "estimated" ? `<small>${t(value.quality)}</small>` : "";
              return `<div><dt>${safe(label)}</dt><dd>${quantity(value, {
                showSource: !common && value.source !== "NRV_MODEL",
                digits: value.quality === "model" ? 4 : 6,
              })}${quality}</dd></div>`;
            })
            .join("")}</dl>`
        : `<p class="ncp-empty">${t(pending ? "pending" : "noData")}</p>`)
    );
  }

  async function fetchGroup(card, part) {
    if (card.entry[part] || card.pendingGroup?.has(part)) return;
    (card.pendingGroup ??= new Set()).add(part);
    try {
      const data = await load(card, "/reference?part=" + part);
      if (active !== card) return;
      card.entry[part] = data;
      if (part === "summary" && data.has_details) void fetchGroup(card, "extras");
      card.failedGroups?.delete(part);
    } catch {
      (card.failedGroups ??= new Set()).add(part);
    } finally {
      card.pendingGroup.delete(part);
      if (active === card) render(card);
    }
  }

  function geometryHtml(card, data) {
    const summary = card.entry.summary;
    const geo = { ...summary?.geometry };
    for (const [name, value] of Object.entries(data?.geometry || {})) if (value) geo[name] = value;
    const { charge, radius, ...betas } = geo;
    let html = dataList("geometry", { charge, radius }, card.loading);
    const entries = Object.entries(betas).filter(([key, v]) => v && /^beta[2346]$/.test(key));
    if (entries.length)
      html +=
        table(
          entries.map(([k]) => "β" + "₀₁₂₃₄₅₆"[k[4]]),
          [`<tr>${entries.map(([, v]) => `<td>${quantity(v)}</td>`).join("")}</tr>`],
        ) + source([...new Set(entries.map(([, v]) => v.source))].join(", "));
    if (!summary?.has_density) return html;
    const caption = localize(["Плотность заряда", "Charge density"]);
    html += `<button class="ncp-link ncp-density" data-focus="density" data-action="density" aria-expanded="${!!card.density}">${caption}</button>`;
    if (!card.density || !card.entry.density?.length) return html;
    const options = card.entry.density;
    const d = options[card.curve || 0];
    const max = Math.max(...d.values) * 1.05,
      min = Math.min(0, ...d.values);
    const y = (v) => 134 - (101 * (v - min)) / (max - min);
    const num = (v) => quantityText({ value: v }, { digits: 4 });
    const label = (row) => safe(row.model + " (" + row.ref + ", " + num(row.rms) + " " + unit("fm") + ")");
    html +=
      options.length > 1
        ? `<select aria-label="${caption}" data-curve data-focus="curve">${options.map((r, j) => `<option value="${j}" ${r === d ? "selected" : ""}>${label(r)}</option>`).join("")}</select>`
        : `<p>${label(d)}</p>`;
    const points = d.values.map((v, i) => [48 + (i * 180) / (d.values.length - 1), y(v)].join(",")).join(" ");
    return (
      html +
      `<svg role="img" aria-label="${caption}" viewBox="0 0 250 162" class="ncp-density-plot">
      <text x="4" y="17">ρch, e/${unit("fm")}³</text>
      <path d="M48 30V134 M48 ${y(0)}H230" stroke="#79918b" fill="none"/>
      <polyline points="${points}" stroke="#136650" stroke-width="2" fill="none"/>
      <text x="44" y="39" text-anchor="end">${num(max / 1.05)}</text>
      <text x="42" y="136">0</text><text x="228" y="151" text-anchor="end">${d.xmax} ${unit("fm")}</text>
      <text x="135" y="151">r</text></svg>
      ${Math.abs(d.calculated_rms - d.rms) > 0.1 ? `<small>${localize(["Радиус по кривой", "Curve RMS"])} ${num(d.calculated_rms)} ${unit("fm")}</small>` : ""}`
    );
  }

  function qHtml(card, data) {
    const direct = data?.q_values?.rows || [];
    const rows = (card.entry.summary?.q || []).map((r) => {
      const other = direct.find((x) => x.channel === r.channel || x.channel === r.separation);
      if (other && r.source !== "AME2020")
        return { ...r, source: "ENSDF", other, value: other.energy.value * (r.separation ? -1 : 1) };
      return { ...r, other };
    });
    for (const d of direct)
      if (!rows.some((r) => r.other === d))
        rows.push({
          channel: d.channel,
          source: d.energy.source,
          value: d.energy.value,
          other: d,
          kind: d.kind,
        });
    if (!rows.some((r) => r.value != null)) return "";
    const visible = card.allQ ? rows : rows.filter((r) => r.value != null).slice(0, 4);
    const hasS = visible.some((r) => r.separation || r.kind === "separation");
    const common = visible.find((r) => r.source)?.source;
    const fmt = (v) => quantity({ value: v, unit: "keV" }, { showUnit: false });
    const body = visible.map((r) => {
      const other = r.other;
      const note = other
        ? `${other.energy.source} ${other.channel} ${quantityText(other.energy)} ${other.date || ""}`
        : "";
      const channel = r.channel === "EC" ? "EC" : safe(r.channel);
      const value = r.value == null ? missing() : r.kind === "separation" ? fmt(-r.value) : fmt(r.value);
      return `<tr><td>${channel}${r.estimated ? `<small>${t("estimated")}</small>` : ""}${r.source !== common ? source(r.source) : ""}</td>
        <td title="${safe(note)}">${value}</td>${hasS ? `<td>${r.value != null && (r.separation || r.kind === "separation") ? fmt(r.kind === "separation" ? r.value : -r.value) : ""}</td>` : ""}</tr>`;
    });
    return (
      `<h3>${t("q_values")} ${source(common)}</h3>` +
      table([t("channel"), "Q, " + unit("MeV"), "S, " + unit("MeV")].slice(0, hasS ? 3 : 2), body) +
      (hasS ? `<small>S = −Q (${t("separation")})</small>` : "") +
      (rows.length > 4
        ? `<div class="ncp-tools">${button("all-q", card.allQ ? "shortQ" : "allQ")}</div>`
        : "")
    );
  }

  function extrasHtml(card) {
    if (!card.entry.summary?.has_details) return "";
    const d = card.entry.extras;
    if (!d) return "";
    let html = "";
    const channels = {
      A: ["Поглощение", "Absorption"],
      C: ["Захват", "Capture"],
      F: ["Деление", "Fission"],
      S: ["Рассеяние", "Scattering"],
      T: ["Полное", "Total"],
    };
    const energy = (v) => quantity({ value: v, unit: "keV" }, { showUnit: false });
    if (d.thermal.length) {
      html += `<h3>${localize(["Тепловые нейтроны", "Thermal neutrons"])}</h3>`;
      const sections = d.thermal.filter((r) => r.reaction !== "N");
      if (sections.length)
        html += table(
          [localize(["Реакция", "Reaction"]), localize(["σ, б", "σ, b"])],
          sections.map(
            (r) =>
              `<tr><td>${localize(channels[r.reaction])}</td><td>${quantity({ value: Number(r.sigma) }, { digits: 10 })}</td></tr>`,
          ),
        );
      for (const row of d.thermal.filter((r) => r.reaction === "N"))
        html += `<p>νₙ = ${quantity({ value: Number(row.sigma) })}</p>`;
    }
    if (d.spectra.length) {
      const size = card.lines || 8;
      html += `<h3>${localize(["Энергии излучения", "Radiation energies"])}, ${unit("MeV")}</h3>`;
      html += table(
        d.spectra.map((r) => r.kind + (r.kind.startsWith("β") ? " Eₘₐₓ" : "")),
        Array.from(
          { length: Math.min(size, Math.max(...d.spectra.map((r) => r.values.length))) },
          (_, i) =>
            `<tr>${d.spectra.map((r) => `<td>${r.values[i] != null ? energy(r.values[i]) : ""}</td>`).join("")}</tr>`,
        ),
      );
      if (d.spectra.some((r) => r.values.length > size)) html += button("lines", "more");
    }
    const displayEnergy = (e) => {
      if (e == null || ["-", "_", "(-)"].includes(e)) return missing();
      if (["gsb", "gsband"].includes(e)) return localize(["Основная полоса", "Ground-state band"]);
      const error = /^(\d+(?:\.\d+)?)\+\/-(\d+(?:\.\d+)?)$/.exec(e);
      if (error)
        return quantity(
          { value: Number(error[1]), symmetric: Number(error[2]), unit: "keV" },
          { showUnit: false },
        );
      if (e.includes("???")) return safe(e);
      return safe(
        String(e)
          .replace(/-?\d+(?:\.\d+)?/g, (n) =>
            quantityText({ value: Number(n), unit: "keV" }, { showUnit: false }),
          )
          .replace("or", localize([" или ", " or "]))
          .replace("and", localize(["и ", "and "])),
      );
    };
    if (d.moments.length) {
      const moment = (x) => (!x ? missing() : safe(language() === "ru" ? x.replaceAll(".", ",") : x));
      const rows = d.moments.map((r) => (/^g[(/=]/.test(r.m) ? { ...r, m: null, g: r.m } : r));
      const columns = ["m", "g", "q"].filter((k) => rows.some((r) => r[k]));
      const labels = { m: "μ, μN", g: "g", q: localize(["Q, б", "Q, b"]) };
      const hasE = rows.some((r) => /\d/.test(r.e));
      html += `<h3>${columns.length === 1 && columns[0] === "g" ? localize(["g-факторы", "g-factors"]) : localize(["Электромагнитные моменты", "Electromagnetic moments"])}</h3>`;
      html += table(
        [hasE ? "E*, " + unit("MeV") : localize(["Состояние", "State"]), ...columns.map((k) => labels[k])],
        rows.map(
          (r) =>
            `<tr><td>${displayEnergy(r.e)}</td>${columns.map((k) => `<td>${moment(r[k])}</td>`).join("")}</tr>`,
        ),
      );
    }
    for (const order of [2, 3]) {
      const group = d.transitions.filter((r) => r.order === order);
      if (!group.length) continue;
      const b = localize(["б", "b"]) + (order === 2 ? "²" : "³");
      const display = (x) =>
        x?.raw_error && x.symmetric == null
          ? safe(x.raw + " (" + x.raw_error + ")")
          : quantity(x, { digits: 10 });
      html +=
        `<h3>${localize(["Переходы", "Transitions"])} E${order}</h3>` +
        table(
          ["E*, " + unit("MeV"), "B(E" + order + ")↑, e²" + b, order === 2 ? "β₂⁰" : "β₃⁰"],
          group.map(
            (r) =>
              `<tr><td>${displayEnergy(r.energy)}</td><td>${display(r.strength)}</td><td>${display(r.beta)}</td></tr>`,
          ),
        );
    }
    return html;
  }

  function massHtml(card, data) {
    const mass = { ...data?.mass, excess: data?.mass?.excess || card.immediate.massExcess };
    const model = card.entry.summary?.theory;
    if (model?.excess == null || !data?.mass) return dataList("mass", mass, card.loading);
    const allEstimated =
      mass.excess &&
      Object.values(mass)
        .filter(Boolean)
        .every((v) => v.quality === "estimated");
    const rows = ["excess", "binding", "per_nucleon"].map(
      (key) => `<tr><td>${t(key)}</td>
      <td>${quantity(mass[key], { showUnit: false })}${!allEstimated && mass[key]?.quality === "estimated" ? `<small>${t("estimated")}</small>` : ""}</td>
      <td>${model[key] == null ? missing() : quantity({ value: model[key], precision: 3, unit: "MeV" }, { showUnit: false })}</td></tr>`,
    );
    return (
      `<h3>${t("mass")}${allEstimated ? source(mass.excess?.source) : ""}</h3>` +
      (mass.atomic ? `<p>${t("atomic")} ${quantity(mass.atomic)}</p>` : "") +
      table(
        [
          unit("MeV"),
          allEstimated ? localize(["Экстраполяция", "Extrapolated"]) : mass.excess?.source || t("evaluated"),
          "Möller",
        ],
        rows,
      ) +
      (model.emic == null
        ? ""
        : `<p>${localize(["Микроскопическая поправка", "Microscopic correction"])} E<sub>mic</sub> ${quantity({ value: model.emic, precision: 3, unit: "MeV" })}</p>`)
    );
  }

  function table(headers, rows) {
    return (
      `<div class="ncp-table"><table><thead><tr>${headers.map((text) => `<th scope="col">${safe(text)}</th>`).join("")}</tr></thead>` +
      `<tbody>${rows.join("")}</tbody></table></div>`
    );
  }

  function decayTable(rows, extras = [], group = null) {
    const common = group
      ? group.shared
      : rows.length && rows.every((r) => r.source === rows[0].source)
        ? rows[0].source
        : null;
    const heads = [t("channel"), t("daughter"), t("branch")];
    if (!common) heads.push(t("source"));
    const body = rows.map((r) => {
      const daughter =
        r.channel === "IT"
          ? safe(r.daughter)
          : r.daughter
            ? `<button class="ncp-link" data-action="daughter" data-focus="${safe(r.key)}" data-name="${safe(r.daughter)}">${safe(r.daughter)}</button>`
            : missing();
      const parts = r.channel === "β⁺/EC" ? extras.filter((x) => ["e+", "EC"].includes(x.mode)) : [];
      return `<tr><td>${safe(r.channel)}${r.possible || r.estimated ? `<small>${t(r.possible ? "possible" : "estimated")}</small>` : ""}</td><td>${daughter}</td><td>${quantity(r.branch)}
       ${parts.map((x) => `<small>${x.mode === "e+" ? "β⁺" : "EC"} ${quantity({ value: x.branch_pct, unit: "%" })}</small>`).join("")}</td>${common ? "" : `<td>${source(r.source)}</td>`}</tr>`;
    });
    return group ? body : table(heads, body) + (common ? source(common) : "");
  }

  function decayBand(rows) {
    const categories = {
      α: "alpha",
      "β⁻": "beta-minus",
      "β⁺": "beta-plus",
      "β⁺/EC": "beta-plus",
      EC: "beta-plus",
      SF: "sf",
      IT: "it",
      "1p": "proton",
      p: "proton",
      "2p": "two-proton",
      n: "neutron",
      "1n": "neutron",
      "2n": "two-neutron",
    };
    const bands = rows.filter((r) => r.branch.value > 0);
    if (!bands.length) return "";
    const segments = bands.map((r) => {
      const category = categories[r.channel] || "unknown";
      const label = safe(r.channel + " " + quantityText(r.branch));
      return `<span title="${label}" style="width:${r.branch.value}%;background:${NUCLIDE_COLORS[category]}"></span>`;
    });
    return `<div class="ncp-branch-bar" aria-hidden="true">${segments.join("")}</div>`;
  }

  function decayHtml(card, data) {
    const all = data?.decays?.rows || [];
    const rows = [...new Map([...all, ...(card.extraDecays || [])].map((r) => [r.key, r])).values()];
    const by = (key) => rows.filter((r) => (r.group || "ground") === key);
    // A later ENSDF page can contain the detailed decay for a branch
    // previously known only from NUBASE or the adopted ground level.
    const measured = new Set(
      by("ground")
        .filter((r) => r.key.startsWith("ENSDF:"))
        .map((r) => r.channel),
    );
    const ground = by("ground").filter((r) => !measured.has(r.channel) || r.key.startsWith("ENSDF:")),
      unknown = by("unknown"),
      products = by("products");
    const secondary = (data?.decay_branches?.modes || []).filter((m) => m.secondary);
    card.stateLinks = null;
    if (!rows.length && (data?.identity?.stable || card.loading || card.externalLoading)) return "";
    let html = `<h3>${t("decays")}</h3>`;
    if (!rows.length) return "";
    const confirmed = ground.filter(
      (r) => !r.possible && !r.estimated && !r.branch?.limit && Number.isFinite(r.branch?.value),
    );
    const sum = confirmed.reduce((v, r) => v + r.branch.value, 0);
    const tolerance = confirmed.reduce((v, r) => v + (r.branch.symmetric || 0), 0);
    if (sum > 100 + Math.max(0.001, tolerance)) html += `<p class="ncp-warning">${t("branchOverflow")}</p>`;
    else html += decayBand(confirmed);
    if (ground.length) html += decayTable(ground, secondary);
    for (const x of secondary.filter((x) => !["e+", "EC"].includes(x.mode)))
      html += `<small>${t("secondaryBranch")} ${safe(x.raw)}</small>`;
    const groups = new Map();
    for (const r of by("excited")) {
      const key = [
        r.parent_energy.value,
        r.offset,
        r.parent_spin,
        r.parent_half?.value,
        r.parent_half?.unit,
      ].join(":");
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(r);
    }
    card.stateLinks = new Map();
    for (const [index, group] of [...groups.values()].entries()) {
      const r = group[0],
        e = r.parent_energy.value;
      if (r.offset) continue;
      card.stateLinks.set(e, card.stateLinks.has(e) ? null : index);
    }
    if (groups.size) html += `<h4>${localize(["Изомеры и резонансы", "Isomers and resonances"])}</h4>`;
    const excited = [...groups.values()].slice(0, card.stateCount || 2);
    const shared =
      excited.length && excited.every((g) => g.every((r) => r.source === excited[0][0].source))
        ? excited[0][0].source
        : null;
    const stateRows = [];
    for (const group of excited) {
      const r = group[0];
      stateRows.push(
        `<tr><td colspan="${shared ? 3 : 4}"><div class="ncp-state" tabindex="-1"><b>${r.offset ? "0+x" : quantity(r.parent_energy)}</b>${r.parent_spin ? spin(r.parent_spin) : ""}${r.width ? `<span>Γ ${r.width.quality === "model" ? "≈" : r.width.limit ? "" : "="} ${quantity(r.width)}</span>` : r.parent_half ? `<span>T½ ${quantity(r.parent_half)}</span>` : ""}</div></td></tr>`,
      );
      stateRows.push(...decayTable(group, [], { shared }));
    }
    if (stateRows.length) {
      const heads = [t("channel"), t("daughter"), t("branch")];
      if (!shared) heads.push(t("source"));
      html += table(heads, stateRows) + source(shared);
    }
    if (groups.size > (card.stateCount || 2)) html += button("more-states", "more");
    if (unknown.length)
      html += `<h4>${localize(["Состояние не установлено", "Unassigned parent"])}</h4>` + decayTable(unknown);
    const next = card.decayPage ? card.decayPage.next_offset : data.decays.next_offset;
    if (products.length)
      html +=
        `<h4>${localize(["Продукты деления", "Fission products"])}</h4>` +
        table(
          [t("daughter"), localize(["Нормировка ENSDF", "ENSDF normalization"])],
          products
            .slice(0, card.decayCount)
            .map(
              (r) =>
                `<tr><td><button class="ncp-link" data-action="daughter" data-focus="${safe(r.key)}" data-name="${safe(r.daughter)}">${safe(r.daughter)}</button></td><td>${quantity(r.normalization)}</td></tr>`,
            ),
        );
    if (card.decayError) html += `<p class="ncp-warning">${t("pageError")}</p>`;
    if (products.length > card.decayCount || next != null)
      html += button("more-decays", card.decayError ? "retry" : "more", false, card.decayLoading);
    return html;
  }

  async function moreDecays(card) {
    if (card.decayLoading) return;
    const data = card.data.decays;
    const next = card.decayPage ? card.decayPage.next_offset : data.next_offset;
    const count = [...data.rows, ...(card.extraDecays || [])].filter((r) => r.group === "products").length;
    if (count <= card.decayCount && next != null) {
      card.decayLoading = true;
      card.decayError = false;
      render(card);
      try {
        const page = await load(card, "/decays?offset=" + next);
        if (active !== card) return;
        if (!Array.isArray(page.rows) || (page.next_offset != null && page.next_offset <= next))
          throw Error();
        card.extraDecays = [...(card.extraDecays || []), ...page.rows];
        card.decayPage = page;
      } catch {
        card.decayError = true;
      } finally {
        card.decayLoading = false;
      }
    }
    if (!card.decayError) card.decayCount += 20;
    render(card);
  }

  function timeText(row) {
    if (row.stable) return t("stable");
    if (row.width) return (row.width.limit ? "Γ " : "Γ = ") + quantity(row.width);
    if (row.half?.unit === "s" && row.half.value > 0 && row.half.value < 1e-18)
      return (
        "Γ ≈ " + quantity({ value: Number((4.56237762e-22 / row.half.value).toPrecision(5)), unit: "MeV" })
      );
    return quantity(row.half);
  }

  function levelRows(rows, common, card) {
    return rows.map((row) => {
      const type = isGround(row) ? "ground" : row.state;
      const link = row.offset ? null : card.stateLinks?.get(row.energy.value);
      const energy = quantity(row.energy, { showUnit: false });
      const label =
        link == null
          ? energy
          : `<button class="ncp-link" data-action="state" data-focus="level-${link}" data-index="${link}">${energy}</button>`;
      return (
        `<tr data-anchor="${safe(row.key)}"><td>${label}${row.offset ? ` + ${safe(row.offset)}` : ""}${type ? `<small>${t(type)}</small>` : ""}</td>
          <td>${row.spin ? spin(row.spin) : missing()}</td>` +
        `<td>${timeText(row)}</td>` +
        `${common ? "" : `<td>${source(row.source)}</td>`}</tr>`
      );
    });
  }

  function diagram(rows, zoomed) {
    rows = rows.map((row) => ({ ...row, energy: inMeV(row.energy) }));
    const floor = Math.min(...rows.map((r) => r.energy.value));
    const peak = Math.max(...rows.map((row) => row.energy.value)) - floor;
    const top = 14,
      bottom = 14 + (zoomed ? (rows.length === 1 ? 84 : 315) : Math.max(1, rows.length - 1) * 35),
      spacing = 35;
    const ordered = [...rows].sort((a, b) => b.energy.value - a.energy.value);
    let previous = top - spacing;
    let width = 260;
    const marks = ordered
      .map((row, i) => {
        const y =
          peak > 0 ? bottom - ((row.energy.value - floor) / peak) * (bottom - top) : (bottom + top) / 2;
        const labelY = Math.max(previous + spacing, Math.min(y, bottom - spacing * (ordered.length - 1 - i)));
        previous = labelY;
        const label = quantityText(row.energy, { showUnit: false });
        const spinLabel = row.spin
          ? "  " + spin(row.spin.startsWith("(") ? row.spin : "(" + row.spin + ")")
          : "";
        const half = row.stable
          ? t("stable")
          : row.width
            ? "Γ " + quantityText(row.width)
            : row.half
              ? quantityText(row.half)
              : "";
        width = Math.max(width, 108 + Math.max(label.length + spinLabel.length, half.length) * 7.4);
        return `<g data-y="${y}" data-label-y="${labelY}"><line x1="8" x2="65" y1="${y}" y2="${y}"/>
          <path d="M65 ${y} H72 L88 ${labelY} H93"/>
          <text x="99" y="${labelY}" dominant-baseline="central">${safe(label)}${spinLabel}</text><text x="99" y="${labelY + 16}">${safe(half)}</text></g>`;
      })
      .join("");
    const hint = localize(["Выделите диапазон для увеличения", "Drag to zoom"]);
    const span =
      zoomed && rows.length > 1
        ? `<span>ΔE = ${safe(quantityText({ value: peak, unit: "MeV" }))}</span>`
        : "";

    return `<figure class="ncp-diagram${zoomed ? " ncp-zoom" : ""}"><figcaption>Eₓ, ${unit("MeV")}${span}</figcaption>
        <svg tabindex="0" data-focus="plot" role="img" aria-label="${safe(t("diagram") + " " + hint)}" viewBox="0 0 ${width} ${bottom + 24}"><title>${hint}</title>${marks}<rect class="ncp-selection" width="100%" height="0"/></svg></figure>`;
  }

  function diagramNav(card, offset, count, hasNext) {
    const start = card.diagramStart || 0;
    const arrow = (action, label, icon, disabled = false) =>
      `<button class="hub-soft-btn" data-focus="${action}" data-action="${action}" title="${label}" aria-label="${label}" ${disabled ? "disabled" : ""}>${icon}</button>`;
    if (!start && !hasNext && !card.zoom) return "";
    return `<div class="ncp-tools ncp-pager">
      ${start || hasNext ? arrow("diagram-prev", localize(["Предыдущие уровни", "Previous levels"]), "←", !start || card.pageLoading) : ""}
      <span aria-live="polite">${offset + 1}–${offset + count}</span>
      ${start || hasNext ? arrow("diagram-next", localize(["Следующие уровни", "Next levels"]), "→", !hasNext || card.pageLoading) : ""}
      ${card.zoom || start ? arrow("diagram-first", card.zoom ? localize(["Сбросить масштаб", "Reset zoom"]) : t("firstLevels"), "↺") : ""}
      </div>`;
  }

  const isGround = (row) => row.energy.value === 0 && !row.offset;

  function levelsHtml(card, collection) {
    const ground = collection.rows.find(isGround);
    const excited = collection.rows.filter((row) => !isGround(row));
    const absolute = collection.rows.filter((r) => !r.offset);
    const start = card.diagramStart || 0;
    const page = absolute.slice(start, start + 10);
    const initial = card.zoom ? page.slice(card.zoom.from, card.zoom.to) : page;
    const visible = [...(ground ? [ground] : []), ...excited.slice(0, card.levelCount)];
    const common =
      visible.length && visible.every((r) => r.source === visible[0].source) ? visible[0].source : null;
    const header = `<h3>${t("levels")} ${source(common)}</h3>`;
    if (!visible.length && (card.loading || card.externalLoading)) return header;
    if (!visible.length) return "";
    const hasWidth = visible.some(
      (r) => r.width || (r.half?.unit === "s" && r.half.value > 0 && r.half.value < 1e-18),
    );
    const labels = [
      `Eₓ, ${unit("MeV")}`,
      "Jπ",
      hasWidth ? localize(["T½ или Γ", "T½ or Γ"]) : "T½",
      t("source"),
    ];
    const showDiagram = card.diagram && initial.length;
    const shown = showDiagram
      ? diagram(initial, !!card.zoom)
      : table(common ? labels.slice(0, 3) : labels, levelRows(visible, common, card));
    return (
      header +
      `${initial.length ? `<div class="ncp-tools">${button("diagram", showDiagram ? "table" : "diagram")}</div>` : ""}${shown}
        ${
          showDiagram
            ? diagramNav(
                card,
                start + (card.zoom?.from || 0),
                initial.length,
                start + 10 < absolute.length || collection.next_offset != null,
              )
            : collection.total > visible.length || card.levelCount > 8
              ? `<p class="ncp-count">${countLabel(collection, visible.length)}</p>`
              : ""
        }
        ${
          !card.diagram && (excited.length > card.levelCount || collection.next_offset != null)
            ? button("more", "more", false, card.pageLoading)
            : ""
        }
        ${card.pageError ? `<p class="ncp-warning" role="status">${t("pageError")}</p>` : ""}`
    );
  }

  function countLabel(collection, visible) {
    const total = collection.total;
    if (total == null) return String(visible);
    return language() === "ru" ? visible + " из " + total : visible + " of " + total;
  }

  function statuses(card) {
    if (card.failedGroups?.size)
      return `<p class="ncp-warning">${localize(["Не удалось загрузить справочные данные.", "Reference data unavailable."])} ${button("retry-groups", "retry")}</p>`;
    const external = card.data?.external;
    const localError = card.localError
      ? `<p class="ncp-warning">${t("localError")} ${button("retry-local", "retry")}</p>`
      : "";
    if (localError) return localError;
    if (card.externalLoading) {
      const saved = external?.available && !card.entry.fresh ? t("stale") + " " : "";
      return localError + `<p class="ncp-muted">${saved}${t("updating")}</p>`;
    }
    const status =
      external?.status === "stale-cache" || (card.externalError && external?.available)
        ? "stale"
        : card.externalError || (external?.errors && !external.available)
          ? "externalError"
          : external?.errors
            ? "partial"
            : card.externalDone && !external?.available
              ? "empty"
              : null;
    return (
      localError +
      (status
        ? `<p class="ncp-${status === "empty" ? "muted" : "warning"}">${t(status)} ${status === "empty" ? "" : button("retry", "retry")}</p>`
        : card.loading
          ? `<p class="ncp-muted">${t("pending")}</p>`
          : "")
    );
  }

  function sourcesHtml(card) {
    const data = card.data || card.preview || {};
    const external = data.external || {};
    const refs = new Map();
    const add = (name, text) => refs.set(name, text);
    if (data.local_sources?.includes("AME2020") || data.mass?.excess?.source === "AME2020")
      add("AME2020", "M. Wang et al., Chinese Physics C 45, 030003 (2021)");
    if (data.local_sources?.includes("NUBASE2020"))
      add("NUBASE2020", "F. G. Kondev et al., Chinese Physics C 45, 030001 (2021)");
    if (data.tunl_version) add("TUNL", String(data.tunl_version));
    if (external.available)
      add(
        "ENSDF",
        [
          "NNDC",
          external.version ? localize(["Выпуск ", "Release "]) + external.version : "",
          external.date ? t("cutoff") + " " + external.date : "",
          Number.isFinite(external.fetched_at_unix)
            ? localize(["Загружено ", "Retrieved "]) +
              new Date(external.fetched_at_unix * 1000).toLocaleDateString(
                language() === "ru" ? "ru-RU" : "en-GB",
              )
            : "",
        ]
          .filter(Boolean)
          .join(", "),
      );
    if (card.entry.summary?.theory?.excess != null)
      add(
        "Möller",
        "P. Möller et al., Atomic Data and Nuclear Data Tables 109–110 (2016), 1–204. NRV moller95",
      );
    if (card.entry.summary) {
      const parts = ["NRV ОИЯИ 16.10.2026"];
      if (card.entry.summary.geometry?.charge)
        parts.push("I. Angeli, K. P. Marinova, ADNDT 99 (2013), 69–95");
      if (card.entry.summary.has_density) parts.push("H. de Vries et al., ADNDT 36 (1987), 495–536");
      if (card.entry.extras?.moments.length) parts.push("N. J. Stone, ADNDT 111–112 (2016), 1–28");
      if (card.entry.extras?.transitions.length)
        parts.push(
          "B. Pritychenko et al., ADNDT 107 (2016), 1–139",
          "T. Kibédi, R. H. Spear, ADNDT 80 (2002), 35–82",
        );
      add("NRV", parts.join(". "));
    }
    const citation = card.density && card.entry.density?.[card.curve || 0];
    if (citation?.citation) add(citation.ref, citation.citation);
    const localRecord = "/api/hub/nuclides/" + encodeURIComponent(card.label) + "/reference?part=records";
    const links = new Map([
      ["NRV", localRecord],
      ["Möller", localRecord + "&table=moller95"],
      ["AME2020", "https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt"],
      ["NUBASE2020", "https://doi.org/10.1088/1674-1137/abddae"],
      ["TUNL", "https://nucldata.tunl.duke.edu/nucldata/HTML/A=12/12_13_2017.pdf"],
      ["ENSDF", "https://www.nndc.bnl.gov/ensdf/"],
    ]);
    const citationName = (key) =>
      links.has(key) ? `<a href="${links.get(key)}" rel="noreferrer">${safe(key)}</a>` : safe(key);
    const entries = [...refs]
      .map(
        ([key, text]) =>
          `<div data-cite="${safe(key)}" tabindex="-1"><dt>${citationName(key)}</dt><dd>${safe(text)}</dd></div>`,
      )
      .join("");
    return `<details id="ncp-sources" data-detail="sources"><summary data-focus="sources">${t("sources")}</summary>
        <dl>${entries}</dl>${data.geometry?.radius?.source === "NRV_MODEL" ? `<p>${t("modelNote")}</p>` : ""}
        ${button("diagnostics", "diagnostics")}<div data-diagnostics></div></details>`;
  }

  function render(card, initial = false) {
    if (active !== card) return;
    const scroll = initial ? 0 : panel.scrollTop;
    const edge = scroll && title.parentElement.getBoundingClientRect().bottom;
    const focused = document.activeElement;
    const focus = panel.contains(focused) ? focused.dataset.focus : "";
    const anchor = edge
      ? focus && focused.getBoundingClientRect().top >= edge
        ? focused
        : [...panel.querySelectorAll("section[data-section], [data-anchor]")].find(
            (node) => node.getBoundingClientRect().top >= edge,
          )
      : null;
    const anchorTop = anchor?.getBoundingClientRect().top;
    const id = {
      ...card.immediate,
      ...Object.fromEntries(
        Object.entries((card.data || card.preview)?.identity || {}).filter(([, value]) => value != null),
      ),
    };
    const displayName = localize([id.names?.ru, id.names?.en]);
    const notation =
      id.symbol && Number.isInteger(id.a)
        ? `<sup>${id.a}</sup>${safe(id.symbol === "alpha" ? "α" : id.symbol === "gamma" ? "γ" : id.symbol)}`
        : safe(card.label);
    const heading = `<span>${notation}</span>${displayName && Number.isInteger(id.a) ? `<small>${safe(displayName)}‑${id.a}</small>` : ""}`;
    if (title.innerHTML !== heading) title.innerHTML = heading;
    closeButton.setAttribute("aria-label", t("close"));
    closeButton.title = t("close");
    languageButton.textContent = language() === "ru" ? "EN" : "RU";
    languageButton.setAttribute(
      "aria-label",
      language() === "ru" ? "Switch to English" : "Переключить на русский",
    );
    const data = card.data || card.preview;
    patch("identity", identityHtml(id, card));
    patch("status", statuses(card));
    if (!data && card.loading) {
      for (const field of ["levels", "decays", "geometry", "q_values", "extras", "sources"]) patch(field, "");
      patch("mass", card.immediate.massExcess ? massHtml(card, data) : "");
      return;
    }
    patch("mass", massHtml(card, data));
    patch("geometry", geometryHtml(card, data));
    patch("decays", decayHtml(card, data));
    patch("levels", levelsHtml(card, card.levels || data?.levels || emptyRows));
    patch("q_values", qHtml(card, data));
    patch("extras", extrasHtml(card));
    patch("sources", sourcesHtml(card));
    showDiagnostics(card);
    const focusedReplacement = focus
      ? [...panel.querySelectorAll("[data-focus]")].find((node) => node.dataset.focus === focus)
      : null;
    if (scroll > 0) {
      const replacement = anchor?.isConnected
        ? anchor
        : anchor?.dataset.anchor
          ? [...panel.querySelectorAll("[data-anchor]")].find(
              (node) => node.dataset.anchor === anchor.dataset.anchor,
            )
          : anchor === focused
            ? focusedReplacement
            : null;
      panel.scrollTop = replacement
        ? panel.scrollTop + replacement.getBoundingClientRect().top - anchorTop
        : scroll;
    }
    if (focus && !panel.contains(document.activeElement)) {
      if (focusedReplacement && !focusedReplacement.disabled)
        focusedReplacement.focus({ preventScroll: true });
    }
  }

  function showDiagnostics(card) {
    const host = panel.querySelector("[data-diagnostics]");
    if (!host || !card.diagnosticOpen) return;
    if (card.diagnostic) {
      if (host.firstElementChild) return;
      const pre = document.createElement("pre");
      pre.textContent = JSON.stringify(card.diagnostic, null, 2);
      host.replaceChildren(pre);
    } else {
      host.textContent = t(card.diagnosticError ? "sourceMissing" : "pending");
    }
  }

  function mergeCard(old, current) {
    if (!old) return current;
    const identity = { ...old.identity };
    Object.entries(current.identity || {}).forEach(([key, value]) => {
      if (value != null) identity[key] = value;
    });
    const merged = { ...old, ...current, identity };
    if (old.external?.available)
      for (const field of current.external?.unavailable || []) {
        if (old[field]?.rows?.length) merged[field] = old[field];
      }
    for (const key of ["levels", "decays", "q_values"]) {
      if (
        !current[key]?.rows.length &&
        old[key]?.rows.length &&
        (current.external?.errors || !current.external?.available)
      ) {
        merged[key] = old[key];
      }
    }
    if (!current.external?.available && old.external?.available) {
      merged.external = { ...old.external, status: "stale-cache", errors: true };
    }
    return merged;
  }

  function checkCard(data, label) {
    if (
      canonical(data?.identity?.label) !== label ||
      !["levels", "decays", "q_values"].every((key) => Array.isArray(data[key]?.rows))
    ) {
      throw new Error("Invalid nuclide card");
    }
    return data;
  }

  async function refresh(card, retry = false) {
    card.externalLoading = true;
    card.externalError = false;
    patch("status", statuses(card));
    try {
      const data = checkCard(
        await load(card, "?view=card&live=true" + (retry ? "&retry=true" : "")),
        card.label,
      );
      if (active !== card) return;
      if (data.external?.version && card.data?.external?.version !== data.external.version) {
        card.entry.pages.clear();
        card.levels = null;
        card.zoom = null;
        card.diagramStart = 0;
        card.extraDecays = [];
        card.decayPage = null;
      }
      card.data = mergeCard(card.data || card.preview, data);
      card.entry.live = card.data;
      card.entry.fresh = !data.external?.errors && data.external?.status !== "stale-cache";
      card.entry.at = Date.now();
    } catch {
      if (active === card) card.externalError = true;
    } finally {
      if (active === card) {
        card.externalLoading = false;
        card.externalDone = true;
        render(card);
      }
    }
  }

  async function local(card) {
    const wasLoading = card.loading;
    card.loading = true;
    card.localError = false;
    if (!wasLoading) render(card);
    try {
      const data = checkCard(await load(card, "?view=card", 3000), card.label);
      if (active !== card) return;
      card.entry.local = data;
      card.data = card.data ? mergeCard(data, card.data) : data;
    } catch {
      if (active === card) card.localError = true;
    } finally {
      if (active === card) {
        card.loading = false;
        render(card);
        scheduleRefresh(card);
      }
    }
  }

  function scheduleRefresh(card) {
    if (card.entry.summary?.has_details && !card.entry.extras) void fetchGroup(card, "extras");
    if (!card.entry.summary)
      requestAnimationFrame(() => {
        if (active === card)
          requestAnimationFrame(() => {
            if (active === card) void fetchGroup(card, "summary");
          });
      });
    if (card.externalLoading || card.externalDone || card.externalScheduled) return;
    card.externalScheduled = true;
    requestAnimationFrame(() =>
      setTimeout(() => {
        card.externalScheduled = false;
        if (active === card && !card.externalLoading && !card.externalDone) void refresh(card);
      }, 0),
    );
  }

  async function more(card) {
    const current = card.levels || card.data?.levels || card.preview?.levels || emptyRows;
    if (card.pageLoading) return;
    card.pageError = false;
    if (current.rows.filter((row) => !isGround(row)).length > card.levelCount) {
      card.levelCount += 20;
      render(card);
      return;
    }
    const offset = current.next_offset;
    if (offset == null) return;
    card.pageLoading = true;
    render(card);
    try {
      const historical = current.rows[0]?.source === "NRV";
      const pageKey = (historical ? "NRV:" : "ENSDF:") + offset;
      const cached = card.entry.pages.get(pageKey);
      const page =
        cached?.at > Date.now() - hour
          ? cached.data
          : await load(card, "/levels?offset=" + offset + (historical ? "&local=true" : ""));
      if (active !== card) return;
      if (!Array.isArray(page?.rows)) throw new Error("Invalid levels page");
      if (current !== (card.levels || card.data?.levels || card.preview?.levels)) return;
      card.entry.pages.set(pageKey, { data: page, at: Date.now() });
      if (card.entry.pages.size > 8) card.entry.pages.delete(card.entry.pages.keys().next().value);
      const unique = new Map([...current.rows, ...page.rows].map((row) => [row.key, row]));
      card.levels = {
        rows: [...unique.values()].sort((a, b) => a.energy.value - b.energy.value),
        total: page.total ?? current.total,
        next_offset: page.next_offset > offset ? page.next_offset : null,
      };
      card.levelCount += 20;
    } catch {
      if (active === card) card.pageError = true;
    } finally {
      if (active === card) {
        card.pageLoading = false;
        render(card);
      }
    }
  }

  function open(label, { item, preview, origin } = {}) {
    const key = canonical(label);
    if (!key) return;
    if (active) release(active);
    const entry = cardCache(key);
    const fresh = entry.fresh && entry.at > Date.now() - hour;
    if (!fresh) entry.fresh = false;
    const immediate = {
      a: item?.a,
      z: item?.z,
      n: item?.n,
      symbol: item?.symbol,
      stable: item?.stable,
      action_notation: item?.label,
    };
    if (Number.isFinite(item?.mass_excess_kev)) {
      immediate.massExcess = {
        value: item.mass_excess_kev,
        unit: "keV",
        source: "AME2020",
        quality: item.estimated ? "estimated" : "evaluated",
      };
    }
    const sourceElement = origin || document.activeElement;
    const previousOrigin = active?.origin;

    const card = (active = {
      label: key,
      entry,
      immediate,

      preview,
      requests: new Set(),
      levelCount: 8,
      decayCount: 12,

      origin: panel.contains(sourceElement) ? previousOrigin : sourceElement,
      data: entry.live || entry.local,
      externalDone: fresh,
      loading: !entry.local,
    });
    if (preview?.external?.available && !card.data) card.data = preview;
    sections.get("sources").replaceChildren();
    rendered.delete("sources");
    panel.dataset.nuclide = item?.label || key;
    panel.hidden = false;
    panel.classList.add("open");
    position();
    render(card, true);
    panel.scrollTop = 0;
    title.focus({ preventScroll: true });

    if (!entry.local) void local(card);
    else scheduleRefresh(card);
  }

  function close(restore = true) {
    if (!active) return;
    const card = active;
    active = null;
    release(card);
    panel.hidden = true;
    panel.classList.remove("open");
    if (restore) {
      const fallback = document.getElementById("hubNuclideSearch");
      (card.origin?.isConnected && card.origin !== document.body ? card.origin : fallback)?.focus({
        preventScroll: true,
      });
    }
  }

  function position() {
    const container = document.fullscreenElement || document.body;
    if (panel.parentElement !== container) container.append(panel);
  }

  function updateDialogMode() {
    if (narrow.matches) {
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-modal", "true");
      if (active && !panel.contains(document.activeElement)) title.focus({ preventScroll: true });
    } else {
      panel.removeAttribute("role");
      panel.removeAttribute("aria-modal");
    }
  }
  narrow.addEventListener("change", updateDialogMode);
  updateDialogMode();

  // Measure on the energy axis at the left, or on the displaced labels at the right.
  function zoomDiagram(card, svg, first, last) {
    const n = svg.querySelectorAll("g").length;
    if (n < 2 || first < 0 || last >= n || (first === 0 && last === n - 1)) return;
    const base = card.zoom?.from || 0;
    card.zoom = { from: base + n - 1 - last, to: base + n - first };
    render(card);
    panel.querySelector(".ncp-diagram svg")?.focus({ preventScroll: true });
  }
  panel.addEventListener("pointerdown", (e) => {
    const svg = e.target.closest(".ncp-diagram svg"),
      card = active;
    if (!svg || !card || e.button !== 0 || !e.isPrimary) return;
    const point = (ev) => new DOMPoint(ev.clientX, ev.clientY).matrixTransform(svg.getScreenCTM().inverse());
    const start = point(e);
    const field = start.x > 90 ? "labelY" : "y";
    const positions = [...svg.querySelectorAll("g")].map((g) => Number(g.dataset[field]));
    if (positions.length < 2) return;
    e.preventDefault();
    svg.setPointerCapture(e.pointerId);
    const selection = svg.querySelector("rect");
    const groups = [...svg.querySelectorAll("g")];
    const inside = (y, end) => y >= Math.min(start.y, end) - 2 && y <= Math.max(start.y, end) + 2;
    const move = (ev) => {
      if (ev.pointerId !== e.pointerId) return;
      const end = point(ev).y;
      groups.forEach((g, i) => g.classList.toggle("ncp-selected", inside(positions[i], end)));
      selection.setAttribute("y", Math.min(start.y, end));
      selection.setAttribute("height", Math.abs(start.y - end));
    };
    const finish = (ev) => {
      if (ev.pointerId !== e.pointerId) return;
      svg.removeEventListener("pointermove", move);
      svg.removeEventListener("pointerup", finish);
      svg.removeEventListener("lostpointercapture", finish);
      selection.setAttribute("height", 0);
      groups.forEach((g) => g.classList.remove("ncp-selected"));
      if (ev.type !== "pointerup" || active !== card || !svg.isConnected) return;
      const end = point(ev).y;
      const lo = Math.min(start.y, end),
        hi = Math.max(start.y, end);
      const indices = positions.map((y, i) => (inside(y, end) ? i : -1)).filter((i) => i >= 0);
      if (hi - lo < 5) {
        const index = e.target.closest("g")
          ? groups.indexOf(e.target.closest("g"))
          : positions.reduce(
              (best, y, i) => (Math.abs(y - end) < Math.abs(positions[best] - end) ? i : best),
              0,
            );
        if (Math.abs(positions[index] - end) < 18) zoomDiagram(card, svg, index, index);
      } else if (indices.length) zoomDiagram(card, svg, indices[0], indices.at(-1));
    };
    svg.addEventListener("pointermove", move);
    svg.addEventListener("pointerup", finish);
    svg.addEventListener("lostpointercapture", finish);
  });
  panel.addEventListener("keydown", (e) => {
    if (!active || !e.target.matches(".ncp-diagram svg")) return;
    const control = {
      ArrowLeft: "diagram-prev",
      ArrowRight: "diagram-next",
      Home: "diagram-first",
      "-": "diagram-first",
      Escape: "diagram-first",
    }[e.key];
    if (e.key === "Escape" && !active.zoom) return;
    if (control) {
      e.preventDefault();
      panel.querySelector(`[data-action="${control}"]`)?.click();
    } else if (e.key === "+" || e.key === "=") {
      e.preventDefault();
      const n = e.target.querySelectorAll("g").length;
      zoomDiagram(active, e.target, Math.floor(n / 4), Math.floor(n / 4) + Math.ceil(n / 2) - 1);
    }
  });

  panel.addEventListener("change", (e) => {
    if (active && e.target.matches("[data-curve]")) {
      active.curve = Number(e.target.value);
      render(active);
    }
  });
  panel.addEventListener("click", async (event) => {
    const action = event.target.closest("[data-action]")?.dataset.action;
    const card = active;
    if (!card || !action) return;
    if (action === "all-q") {
      card.allQ = !card.allQ;
      render(card);
    }
    if (action === "state") {
      const index = Number(event.target.closest("[data-index]").dataset.index);
      card.stateCount = Math.max(card.stateCount || 2, index + 1);
      render(card);
      const state = panel.querySelectorAll(".ncp-state")[index];
      state?.focus({ preventScroll: true });
      state?.scrollIntoView({ block: "center" });
    }
    if (action === "more-states") {
      card.stateCount = (card.stateCount || 2) + 10;
      render(card);
    }
    if (action === "lines") {
      card.lines = (card.lines || 8) + 20;
      render(card);
    }
    if (action === "density") {
      card.density = !card.density;
      if (card.density) void fetchGroup(card, "density");
      render(card);
    }
    if (action === "daughter")
      return open(event.target.closest("[data-name]").dataset.name, { origin: card.origin });
    if (action === "retry-groups") for (const part of card.failedGroups) void fetchGroup(card, part);
    if (action === "close") close();
    if (action === "language") changeLanguage();
    if (action === "alpha" || action === "beta") {
      selectAction(
        action,
        card.data?.identity?.action_notation ||
          card.preview?.identity?.action_notation ||
          card.immediate.action_notation ||
          card.label,
      );
    }
    if (action === "retry-local" && !card.loading) void local(card);
    if (action === "retry" && !card.externalLoading) void refresh(card, true);
    if (action === "diagram-prev" && !card.pageLoading) {
      card.zoom = null;
      card.pageError = false;
      card.diagramStart = Math.max(0, (card.diagramStart || 0) - 10);
      render(card);
    }
    if (action === "diagram-first") {
      if (card.zoom) card.zoom = null;
      else card.diagramStart = 0;
      render(card);
    }
    if (action === "diagram-next" && !card.pageLoading) {
      const start = (card.diagramStart || 0) + 10;
      let c = card.levels || card.data?.levels || card.preview?.levels || emptyRows;
      if (c.rows.filter((r) => !r.offset).length < start + 10 && c.next_offset != null) {
        card.levelCount = Math.max(card.levelCount, c.rows.length);
        await more(card);
        if (active !== card || !card.diagram) return;
        c = card.levels || c;
      }
      if (c.rows.filter((r) => !r.offset).length > start) {
        card.zoom = null;
        card.diagramStart = start;
      }
      render(card);
    }
    if (action === "diagram") {
      if (card.diagram && (card.zoom || card.diagramStart))
        card.levelCount = Math.max(card.levelCount, (card.diagramStart || 0) + 10);
      card.diagram = !card.diagram;
      render(card);
    }
    if (action === "more") void more(card);
    if (action === "more-decays") return moreDecays(card);
    if (action === "sources") {
      event.preventDefault();
      const details = panel.querySelector("#ncp-sources");
      details.open = true;
      card.sourceOrigin = event.target.closest("[data-ref]");
      const target =
        [...details.querySelectorAll("[data-cite]")].find(
          (node) => node.dataset.cite === card.sourceOrigin?.dataset.ref,
        ) || details.querySelector("summary");
      target.scrollIntoView({ block: "center" });
      target.focus({ preventScroll: true });
    }
    if (action === "diagnostics") {
      card.diagnosticOpen = !card.diagnosticOpen;
      if (!card.diagnosticOpen) panel.querySelector("[data-diagnostics]").replaceChildren();
      else if (!card.diagnostic) {
        card.diagnosticError = false;
        showDiagnostics(card);
        try {
          card.diagnostic = await load(card, "?view=diagnostic");
        } catch {
          card.diagnosticError = true;
        }
      }
      if (active === card) showDiagnostics(card);
    }
  });
  document.addEventListener("keydown", (event) => {
    if (!active || event.defaultPrevented) return;
    if (event.key === "Escape" && event.target.closest("[data-cite]") && active.sourceOrigin?.isConnected) {
      active.sourceOrigin.focus();
      event.preventDefault();
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
    if (event.key === "Tab" && narrow.matches) {
      const controls = [
        ...panel.querySelectorAll("a[href],button:not([disabled]),summary,.ncp-diagram svg[tabindex],select"),
      ].filter((node) => node.getClientRects().length);
      const at = controls.indexOf(document.activeElement);
      if (at === -1 || (event.shiftKey ? at === 0 : at === controls.length - 1)) {
        event.preventDefault();
        (event.shiftKey ? controls.at(-1) : controls[0])?.focus();
      }
    }
  });
  document.addEventListener("fullscreenchange", position);
  return { open, close, updateLanguage: () => active && render(active), canonical };
}

export { nrvNuclidePanel };
