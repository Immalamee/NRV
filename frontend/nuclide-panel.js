import { NUCLIDE_COLORS } from "./nuclides/decay-colors.js";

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
const units = {
  y: ["лет", "y"],
  s: ["с", "s"],
  ms: ["мс", "ms"],
  us: ["мкс", "µs"],
  µs: ["мкс", "µs"],
  μs: ["мкс", "µs"],
  ns: ["нс", "ns"],
  ps: ["пс", "ps"],
  fs: ["фс", "fs"],
  as: ["ас", "as"],
  m: ["мин", "min"],
  min: ["мин", "min"],
  h: ["ч", "h"],
  d: ["сут", "d"],
  keV: ["кэВ", "keV"],
  MeV: ["МэВ", "MeV"],
  eV: ["эВ", "eV"],
  fm: ["фм", "fm"],
  u: ["а.е.м.", "u"],
  "%": ["%", "%"],
  1: ["", ""],
};
const localizedChannels = {
  SF: ["Спонтанное деление", "Spontaneous fission"],
  IT: ["Изомерный переход", "Isomeric transition"],
  EC: ["EC · электронный захват", "EC · electron capture"],
};
const emptyRows = { rows: [], total: null, next_offset: null };
const hour = 3600000;
const numberFormats = new Map();
const sup = "⁰¹²³⁴⁵⁶⁷⁸⁹";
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
        <section data-section="q_values"></section><section data-section="sources"></section>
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
  const unit = (code) => localize(units[code]) ?? code ?? "";
  const button = (action, label, primary = false, disabled = false) =>
    `<button type="button" class="${primary ? "hub-primary-btn" : "hub-soft-btn"}" data-action="${action}"` +
    ` data-focus="${action}"${disabled ? " disabled" : ""}${
      disabled && (action === "alpha" || action === "beta") ? ' aria-describedby="ncp-actions-note"' : ""
    }>${safe(t(label))}</button>`;
  const missing = () => `<span class="ncp-missing" aria-label="${safe(t("noData"))}">-</span>`;
  const source = (name) =>
    name
      ? `<a href="#ncp-sources" class="ncp-source" data-action="sources"
      title="${safe(t(name))}">${safe(name === "NUBASE2020" ? "NUBASE" : t(name))}</a>`
      : "";
  const spin = (value) =>
    safe(value.replace(/(\d)([+-])(?=$|[^\d])/g, (_, n, parity) => n + (parity === "+" ? "⁺" : "⁻")));

  function exponentText(exponent) {
    return " × 10" + String(exponent).replace(/[-0-9]/g, (c) => (c === "-" ? "⁻" : sup[c]));
  }

  function number(value, digits = 6, scientificAllowed = true, precision = 0) {
    const magnitude = Math.abs(value);
    const scientific = scientificAllowed && magnitude !== 0 && (magnitude < 0.001 || magnitude >= 1e6);
    const exponent = scientific ? Math.max(-323, Math.floor(Math.log10(magnitude))) : 0;
    const minimumFractionDigits = scientific ? 0 : Math.min(precision, digits);
    const key = [language(), digits, minimumFractionDigits].join(":");
    if (!numberFormats.has(key)) {
      numberFormats.set(
        key,
        new Intl.NumberFormat(language(), {
          minimumFractionDigits,
          maximumFractionDigits: digits,
          useGrouping: false,
        }),
      );
    }
    const text = numberFormats
      .get(key)
      .format(value / 10 ** exponent)
      .replace(/^-/, "−");
    return scientific ? text + exponentText(exponent) : text;
  }

  function quantityText(data, { showUnit = true, digits = 6 } = {}) {
    const limits = { lt: "<", le: "≤", gt: ">", ge: "≥", ap: "≈", "<=": "≤", ">=": "≥", "~": "≈" };
    const limit = data.limit ? (limits[String(data.limit).toLowerCase()] ?? data.limit) : "";
    const precision = Number.isInteger(data.precision) && data.precision >= 0 ? data.precision : 0;
    let text = limit + number(data.value, digits, true, precision);
    if (Number.isFinite(data.interval?.lower) && Number.isFinite(data.interval?.upper)) {
      const { lower, upper, left_closed, right_closed } = data.interval;
      text =
        (left_closed ? "[" : "(") +
        number(lower, digits) +
        " … " +
        number(upper, digits) +
        (right_closed ? "]" : ")");
    }
    if (Number.isFinite(data.symmetric)) {
      const exponent = Math.floor(Math.log10(Math.abs(data.value)));
      const relative = data.symmetric / 10 ** exponent;
      if (!limit && exponent >= 6 && relative >= 1e-6 && relative < 10) {
        text =
          "(" +
          number(data.value / 10 ** exponent, digits, false) +
          " ± " +
          number(relative, digits, false) +
          ")" +
          exponentText(exponent);
      } else text += " ± " + number(data.symmetric, digits, true, precision);
    }
    if (Number.isFinite(data.plus)) text += " +" + number(data.plus, digits);
    if (Number.isFinite(data.minus)) text += " −" + number(data.minus, digits);
    const suffix = showUnit && unit(data.unit);
    return text + (suffix ? " " + suffix : "");
  }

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
    const open = new Set([...node.querySelectorAll("details[open]")].map((detail) => detail.dataset.detail));
    node.innerHTML = html;
    node.querySelectorAll("details").forEach((detail) => {
      detail.open = open.has(detail.dataset.detail);
    });
    rendered.set(key, html);
  }

  function identityHtml(id, card) {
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
      `<h3>${t("properties")}</h3><div class="ncp-facts">${["z", "n", "a"]
        .map(
          (key) =>
            `<span>${key.toUpperCase()} <b>${Number.isInteger(id[key]) ? id[key] : missing()}</b></span>`,
        )
        .join("")}
        <span><abbr title="${safe(t("spin"))}">Jπ</abbr> ` +
      `<b>${id.spin ? spin(id.spin) + source(id.spin_source) : missing()}</b></span>
        <span><abbr title="${safe(t("half"))}">T½</abbr> ` +
      `<b>${quantity(id.half, { showSource: true })}</b></span>
        ${id.abundance ? `<span>${t("abundance")} <b>${quantity(id.abundance, { showSource: true })}</b></span>` : ""}
        ${status}</div><div class="ncp-actions">${button("alpha", "alpha", true, disabledAlpha)}${button("beta", "beta", false, disabledBeta)}
        ${disabledAlpha || disabledBeta ? `<small id="ncp-actions-note">${t("unsupported")}</small>` : ""}</div>`
    );
  }

  function dataList(kind, fields = {}, pending) {
    const rows = Object.entries(fields).filter(([, value]) => value);
    return (
      `<h3>${t(kind)}</h3>` +
      (rows.length
        ? `<dl>${rows
            .map(([key, value]) => {
              const label = /^beta[2346]$/.test(key) ? "β" + "₀₁₂₃₄₅₆"[Number(key[4])] : t(key);
              const quality = value.quality === "estimated" ? `<small>${t(value.quality)}</small>` : "";
              return `<div><dt>${safe(label)}</dt><dd>${quantity(value, {
                showSource: value.source !== "NRV_MODEL",
                digits: kind === "mass" ? 2 : value.quality === "model" ? 4 : 6,
              })}${quality}</dd></div>`;
            })
            .join("")}</dl>`
        : `<p class="ncp-empty">${t(pending ? "pending" : "noData")}</p>`)
    );
  }

  function table(headers, rows) {
    return (
      `<div class="ncp-table"><table><thead><tr>${headers.map((text) => `<th scope="col">${safe(text)}</th>`).join("")}</tr></thead>` +
      `<tbody>${rows.join("")}</tbody></table></div>`
    );
  }

  function sectionMessage(card, key) {
    if (card.loading || card.externalLoading) return t(card.loading ? "pending" : "updating");
    if (card.externalError || card.data?.external?.unavailable?.includes(key)) return t("sourceMissing");
    return t("noData");
  }

  function decayRows(rows) {
    return rows.map(
      (row) => `<tr><td>${safe(localize(localizedChannels[row.channel]) || row.channel)}
        <small>${t(row.possible ? "possible" : row.estimated ? "estimated" : "recorded")}</small>
        ${row.parent_energy?.value > 0 ? `<small>Eₓ ${quantity(row.parent_energy)}</small>` : ""}</td>
        <td>${row.daughter ? safe(row.daughter) : missing()}</td><td>${quantity(row.branch)}</td>
        <td>${source(row.source)}
          ${row.parent_energy ? `<small>${t("parentEnergy")} ${quantity(row.parent_energy)}</small>` : ""}
          ${row.q ? `<small>Q ${quantity(row.q)}</small>` : ""}</td></tr>`,
    );
  }

  function branchingFractions(card, data) {
    if ((data?.identity?.stable ?? card.immediate.stable) === true)
      return `<p class="ncp-empty">${t("stable")}</p>`;
    const branches = data?.decay_branches?.available
      ? data.decay_branches
      : (card.immediateBranches ?? data?.decay_branches);
    const modes = branches?.modes || [];
    if (!modes.length) {
      if (card.loading && !branches) return `<p class="ncp-empty">${t("pending")}</p>`;
      if (card.localError && !branches) return `<p class="ncp-warning">${t("branchLoadError")}</p>`;
      return `<p class="ncp-empty">${t(branches?.available === false ? "sourceMissing" : "noData")}</p>`;
    }
    const percent = (mode) =>
      mode.status === "confirmed" && Number.isFinite(mode.branch_pct) ? mode.branch_pct : null;
    const parents = modes.filter((mode) => !mode.secondary);
    const total = parents.reduce((sum, mode) => sum + (percent(mode) || 0), 0);
    const overflow = total > 100.1;
    const color = (mode) => NUCLIDE_COLORS[mode.category] || NUCLIDE_COLORS.unknown;
    const channel = (mode) =>
      mode.mode.replace(/^A$/, "α").replace(/B[-+]/g, (text) => (text === "B-" ? "β⁻" : "β⁺"));
    const formatter = new Intl.NumberFormat(language(), { maximumSignificantDigits: 4 });
    const label = (mode) => {
      const pct = percent(mode);
      if (pct !== null) return formatter.format(pct) + "%";
      const status = {
        possible: "possible",
        limit: "branchLimit",
        estimated: "estimated",
        unknown: "branchUnknown",
      };
      const original = mode.raw !== mode.mode && mode.status !== "unknown" ? ` (${mode.raw})` : "";
      return t(status[mode.status] || "branchUnknown") + original;
    };
    const hint = (mode) =>
      [mode.raw || mode.mode, percent(mode) !== null ? mode.branch_pct + "%" : "", branches.source]
        .filter(Boolean)
        .join(" · ");
    const segments = parents
      .filter((mode) => percent(mode) > 0)
      .map(
        (mode) =>
          `<span style="width:${(100 * percent(mode)) / Math.max(100, total)}%;background:${color(mode)}"
          title="${safe(hint(mode))}"></span>`,
      )
      .join("");
    const bar = overflow
      ? `<p class="ncp-warning">${t("branchOverflow")}</p>`
      : `<div class="ncp-branch-bar" aria-hidden="true">${segments}</div>`;
    const missing = !overflow && total < 100 && parents.some((mode) => percent(mode) === null);
    return (
      bar +
      (missing ? `<p class="ncp-muted">${t("missingShares")}</p>` : "") +
      `<ul class="ncp-branch-list">${modes
        .map(
          (mode) => `<li title="${safe(hint(mode))}">
          <span class="ncp-branch-color" style="background:${color(mode)}" aria-hidden="true"></span>
          <b>${safe(channel(mode))}</b>${mode.secondary ? `<small>${t("secondaryBranch")}</small>` : ""}
          <span>${safe(label(mode))}</span></li>`,
        )
        .join("")}</ul>`
    );
  }

  function levelRows(rows) {
    return rows.map((row) => {
      const type = isGround(row) ? "ground" : row.state;
      return (
        `<tr data-anchor="${safe(row.key)}"><td>${quantity(row.energy, { showUnit: false })}${row.offset ? ` + ${safe(row.offset)}` : ""}${type ? `<small>${t(type)}</small>` : ""}</td>
          <td>${row.spin ? spin(row.spin) : missing()}</td>` +
        `<td>${row.stable ? t("stable") : quantity(row.half)}</td>` +
        `<td>${source(row.source)}</td></tr>`
      );
    });
  }

  function diagram(rows) {
    const peak = Math.max(0, ...rows.map((row) => row.energy.value));
    const top = 14,
      bottom = 178,
      spacing = 18;
    const ordered = [...rows].sort((a, b) => b.energy.value - a.energy.value);
    let previous = top - spacing;
    const marks = ordered
      .map((row, i) => {
        const y = peak > 0 ? bottom - (row.energy.value / peak) * (bottom - top) : top;
        const labelY = Math.max(previous + spacing, Math.min(y, bottom - spacing * (ordered.length - 1 - i)));
        previous = labelY;
        const label = quantityText(row.energy, { showUnit: false });
        const spinLabel = row.spin
          ? "  " + spin(row.spin.startsWith("(") ? row.spin : "(" + row.spin + ")")
          : "";
        return `<g><line x1="8" x2="65" y1="${y}" y2="${y}"/>
          <path d="M65 ${y} H72 L88 ${labelY} H93"/>
          <text x="99" y="${labelY}" dominant-baseline="central">${safe(label)}${spinLabel}</text></g>`;
      })
      .join("");
    return `<figure class="ncp-diagram"><figcaption>Eₓ, ${unit("keV")}</figcaption>
        <svg role="img" aria-label="${safe(t("diagram"))}" viewBox="0 0 260 ${peak > 0 ? 190 : 27}">${marks}</svg></figure>`;
  }

  const isGround = (row) => row.energy.value === 0 && !row.offset;

  function levelsHtml(card, collection) {
    const ground = collection.rows.find(isGround);
    const excited = collection.rows.filter((row) => !isGround(row));
    const initial = [...(ground ? [ground] : []), ...excited.filter((row) => !row.offset).slice(0, 8)];
    const visible = [...(ground ? [ground] : []), ...excited.slice(0, card.levelCount)];
    const header = `<h3>${t("levels")}</h3>`;
    if (!visible.length) return header + `<p class="ncp-empty">${sectionMessage(card, "levels")}</p>`;
    const labels = [`Eₓ, ${unit("keV")}`, "Jπ", "T½", t("source")];
    const showDiagram = card.diagram && initial.length;
    const shown = showDiagram ? diagram(initial) : table(labels, levelRows(visible));
    return (
      header +
      `${initial.length ? `<div class="ncp-tools">${button("diagram", showDiagram ? "table" : "diagram")}</div>` : ""}${shown}
        <p class="ncp-count">${countLabel(collection, card.diagram ? initial.length : visible.length)}</p>
        ${
          !card.diagram && (excited.length > card.levelCount || collection.next_offset != null)
            ? button("more", "more", false, card.pageLoading)
            : ""
        }
        ${card.pageError ? `<p class="ncp-warning" role="status">${t("pageError")}</p>` : ""}`
    );
  }

  function countLabel(collection, visible) {
    const loaded = collection.rows.length;
    return language() === "ru"
      ? `Показано ${visible} · загружено ${loaded}${collection.total == null ? "" : " из " + collection.total}`
      : `Showing ${visible} · loaded ${loaded}${collection.total == null ? "" : " of " + collection.total}`;
  }

  function statuses(card) {
    const external = card.data?.external;
    const localError = card.localError
      ? `<p class="ncp-warning">${t("localError")} ${button("retry-local", "retry")}</p>`
      : "";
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
    const local = [...new Set(data.local_sources || [])];
    const hasModel = Object.values(data.geometry || {}).some((value) => value?.source === "NRV_MODEL");
    const localLabel = local.length ? `<li>${safe(local.join(", "))} · ${t("localNote")}</li>` : "";
    const tunlVersion = data.tunl_version
      ? `<li>TUNL · ${safe(t("version"))} ${safe(data.tunl_version)}</li>`
      : "";
    const release = external.version ? ` · ${t("version")} ${safe(external.version)}` : "";
    const cutoff = external.date ? ` · ${t("cutoff")} ${safe(external.date)}` : "";
    return `<details id="ncp-sources" data-detail="sources"><summary data-focus="sources">${t("sources")}</summary>
        <ul>${localLabel}${tunlVersion}${hasModel ? `<li>${t("modelNote")}</li>` : ""}
        ${external.available ? `<li>ENSDF${release}${cutoff}${external.status?.includes("cache") ? " · " + t("stale") : ""}</li>` : ""}
        ${!localLabel && !hasModel && !external.available ? `<li>${t("noData")}</li>` : ""}</ul>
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
    patch(
      "mass",
      dataList(
        "mass",
        { ...data?.mass, excess: data?.mass?.excess || card.immediate.massExcess },
        card.loading,
      ),
    );
    patch("geometry", dataList("geometry", data?.geometry, card.loading));
    const decays = data?.decays?.rows || [];
    patch(
      "decays",
      `<h3>${t("decays")}</h3>` +
        branchingFractions(card, data) +
        (decays.length
          ? table(
              [t("channel"), t("daughter"), t("branch"), t("source")],
              decayRows(decays.slice(0, card.decayCount)),
            ) +
            (decays.length > card.decayCount || (data.decays.total ?? 0) > decays.length
              ? `<p class="ncp-count">${countLabel(data.decays, Math.min(decays.length, card.decayCount))}</p>`
              : "") +
            (decays.length > card.decayCount ? button("more-decays", "more") : "")
          : ""),
    );
    patch("levels", levelsHtml(card, card.levels || data?.levels || emptyRows));
    const q = data?.q_values?.rows || [];
    const qTable = (rows, quantityLabel) =>
      table(
        [t("channel"), quantityLabel, t("quality")],
        rows.map(
          (row) => `<tr><td>${safe(localize(localizedChannels[row.channel]) || row.channel)}</td>
          <td>${quantity(row.energy)}</td><td>${row.energy.quality ? `<span>${safe(t(row.energy.quality))}</span>` : ""}${source(row.energy.source)}
          ${row.date ? `<small>${safe(row.date)}</small>` : ""}</td></tr>`,
        ),
      );
    const release = q.filter((row) => row.kind !== "separation");
    const separation = q.filter((row) => row.kind === "separation");
    patch(
      "q_values",
      `<h3>${t("q_values")}</h3>` +
        (release.length
          ? qTable(release.slice(0, card.qCount), "Q")
          : `<p class="ncp-empty">${sectionMessage(card, "q_values")}</p>`) +
        (separation.length ? `<h4>${t("separation")}</h4>${qTable(separation, "S")}` : "") +
        (release.length > card.qCount || (data?.q_values?.total ?? 0) > q.length
          ? `<p class="ncp-count">${countLabel(data.q_values, Math.min(release.length, card.qCount) + separation.length)}</p>`
          : "") +
        (release.length > card.qCount ? button("more-q", "more") : ""),
    );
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
    render(card);
    try {
      const data = checkCard(
        await load(card, "?view=card&live=true" + (retry ? "&retry=true" : "")),
        card.label,
      );
      if (active !== card) return;
      if (data.external?.version && card.data?.external?.version !== data.external.version) {
        card.entry.pages.clear();
        card.levels = null;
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
      const cached = card.entry.pages.get(offset);
      const page =
        cached?.at > Date.now() - hour ? cached.data : await load(card, "/levels?offset=" + offset);
      if (active !== card) return;
      if (!Array.isArray(page?.rows)) throw new Error("Invalid levels page");
      card.entry.pages.set(offset, { data: page, at: Date.now() });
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
    const immediateBranches = item?.decay_source?.available
      ? { available: true, source: item.decay_source.name, modes: item.decay_modes || [] }
      : null;
    const card = (active = {
      label: key,
      entry,
      immediate,
      immediateBranches,
      preview,
      requests: new Set(),
      levelCount: 8,
      decayCount: 12,
      qCount: 16,
      origin: panel.contains(sourceElement) ? previousOrigin : sourceElement,
      data: entry.live || entry.local,
      externalDone: fresh,
      loading: !entry.local,
    });
    if (preview?.external?.available && !card.data) card.data = preview;
    sections.forEach((node) => node.replaceChildren());
    rendered.clear();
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

  panel.addEventListener("click", async (event) => {
    const action = event.target.closest("[data-action]")?.dataset.action;
    const card = active;
    if (!card || !action) return;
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
    if (action === "diagram") {
      card.diagram = !card.diagram;
      render(card);
    }
    if (action === "more") void more(card);
    if (action === "more-decays" || action === "more-q") {
      if (action === "more-decays") card.decayCount += 20;
      else card.qCount += 20;
      render(card);
    }
    if (action === "sources") {
      event.preventDefault();
      const details = panel.querySelector("#ncp-sources");
      details.open = true;
      details.scrollIntoView({ block: "nearest" });
      details.querySelector("summary").focus({ preventScroll: true });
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
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
    if (event.key === "Tab" && narrow.matches) {
      const controls = [...panel.querySelectorAll("a[href],button:not([disabled]),summary")].filter(
        (node) => node.getClientRects().length,
      );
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
