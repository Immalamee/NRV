import { state } from "./core/state.js";
import { $, nrvNumberValue, setOpticalField } from "./core/controls.js";
import { tr } from "./core/language.js";
import { mountRules, syncRules } from "./optical/constraints.js";
import { fitModes } from "./fit-modes.js";
import { opticalNumber } from "./charts/axes.js";
import { scheduleScientificRefresh } from "./charts/interaction.js";
import { FIT_PARAMS } from "./optical/parameters.js";
import { updateScientificFitAvailability } from "./optical/availability.js";

function setElasticMode(value) {
  const mode = value === "professional" ? value : "advanced";
  const root = $("optical");
  root.dataset.elasticMode = mode;
  for (const button of root.querySelectorAll("[data-es-mode]"))
    button.setAttribute("aria-pressed", String(button.dataset.esMode === mode));
  try {
    sessionStorage.setItem("nrv.elastic.mode", mode);
  } catch {
    // The active page still owns its mode when storage is unavailable.
  }
}

function focusOpticalField(control) {
  if (!control) return;
  if (!control.getClientRects().length) setElasticMode("professional");
  for (let parent = control.parentElement; parent && parent.id !== "optical"; parent = parent.parentElement)
    if (parent.tagName === "DETAILS") parent.open = true;
  control.focus();
}

/* Переносим сами элементы формы, чтобы сохранить введённые значения и обработчики */
function initElasticTemplate() {
  "use strict";
  const root = document.getElementById("optical");
  if (!root || root.dataset.esTemplate) return;
  root.dataset.esTemplate = "1";
  const nodes = new Map([...root.querySelectorAll("[id]")].map((node) => [node.id, node]));
  const find = (selector) => root.querySelector(selector);
  const keep = {
    files: find(".workspace-file-actions"),
    file: nodes.get("workspaceFile"),
    omp: find(".elastic-omp-actions"),
    calculate: find(".elastic-manual-actions"),
    defaults: find('[data-click="applyIntegrationDefaults"]'),
    fitActions: find(".fit-panel .toolbar.vertical"),
    fitOptions: find(".fit-options"),
    detail: find(".result-details-button"),
    charts: find(".optical-top"),
    fitPanel: find(".fit-panel"),
    parameterPanel: find(".parameter-panel"),
    context: find(".elastic-context"),
    hint: nodes.get("workspaceHint"),
  };
  const el = (tag, cls, html = "") => {
    const n = document.createElement(tag);
    n.className = cls;
    n.innerHTML = html;
    return n;
  };
  const russian = {
    Projectile: "Частица",
    Target: "Мишень",
    "Energy, MeV": "Энергия, МэВ",
    Frame: "Система",
    Auto: "Авто",
    Dataset: "Набор данных",
    Form: "Форма",
    "Real form": "Действительная часть",
    "Absorptive form": "Поглощающая часть",
    "Integration parameters": "Параметры интегрирования",
    "Initial angle, °": "Нач. угол, °",
    "Max. angle, °": "Макс. угол, °",
    "Angle step, °": "Шаг по углу, °",
    "Partial waves": "Парциальные волны",
    "R<sub>max</sub>, fm": "R<sub>max</sub>, фм",
    "Radial step, fm": "Шаг по r, фм",
    "Max steps": "Макс. шагов",
    "Stop Δχ²/χ²": "Порог Δχ²/χ²",
    "Fit settings": "Настройки подгонки",
    "Standard settings": "Настройки Standard",
    "Fitted parameters": "Варьируемые параметры",
    "Real part of Optical Potential": "Действительная часть потенциала",
    "Imaginary part of Optical Potential": "Мнимая часть потенциала",
    "Spin-Orbital Interaction": "Спин-орбитальное взаимодействие",
    "Coulomb Interaction": "Кулоновское взаимодействие",
    "Folding potential": "Фолдинг-потенциал",
    "More controls": "Дополнительные команды",
    Solver: "Решатель",
    Advanced: "Расширенный",
    Professional: "Профессиональный",
    "Limit (fraction)": "Предел (доля)",
    "Folding - unavailable": "Folding - недоступен",
    "Auto Fit details": "Детали подбора",
  };
  const mark = (node, text) => {
    node.dataset.esEn = text;
    node.innerHTML = state.lang === "ru" ? russian[text] || text : text;
    return node;
  };
  const translateLabels = () =>
    root.querySelectorAll("[data-es-en]").forEach((node) => {
      const text = node.dataset.esEn,
        value = state.lang === "ru" ? russian[text] || text : text;
      if (node.innerHTML !== value) node.innerHTML = value;
    });
  const append = (parent, ...children) => {
    for (const child of children) if (child) parent.append(child);
    return parent;
  };
  const heading = (title, key) => {
    const n = el("h2", "", `<span${key ? ` data-i18n="${key}"` : ""}></span>`);
    mark(n.firstElementChild, title);
    return n;
  };
  const panel = (cls, title, key) => {
    const n = el("section", "panel " + cls);
    if (title) n.append(heading(title, key));
    return n;
  };
  const field = (id, title, tip = "") => {
    const n = el("label", "es-field", `<span>${title}</span>`),
      control = nodes.get(id);
    if (!control) throw new Error("Missing existing optical control: " + id);
    mark(n.firstElementChild, title);
    n.htmlFor = id;
    if (tip) n.title = tip;
    n.append(control);
    return n;
  };
  const output = (id, title, tip) => {
    const label = el("label", "es-field", `<span>${title}</span><output id="${id}">-</output>`);
    mark(label.firstElementChild, title);
    label.htmlFor = id;
    label.title = tip;
    return label;
  };
  const unavailable = (title, tip, checkbox = false) => {
    const n = el("div", checkbox ? "es-fit-option es-unavailable" : "es-field es-unavailable");
    n.title = tip;
    n.innerHTML = checkbox
      ? `<span>${title}</span><span role="img" aria-label="Unavailable" class="es-disabled-check"></span>`
      : `<span>${title}</span><output aria-disabled="true">-</output>`;
    return n;
  };

  const layout = el("div", "es-layout elastic-layout");
  const workspace = el("div", "es-workspace");
  const parameters = el("div", "es-parameters");
  const left = el("div", "es-left"),
    middle = el("div", "es-middle");
  const top = el("div", "es-top-info"),
    reaction = panel("es-reaction-panel"),
    dataset = panel("es-dataset-panel");
  const reactionGrid = el("div", "es-reaction");
  append(
    reactionGrid,
    field("wsProjectile", "Projectile"),
    field("wsTarget", "Target"),
    field("wsEnergy", "Energy, MeV"),
    field("wsEnergyFrame", "Frame"),
    field("projectileRadiusR0", "r₀, fm", "Projectile reduced radius"),
    field("targetRadiusR0", "r₀, fm", "Target reduced radius"),
    field("projectileRadiusR", "R, fm", "Projectile radius; existing NRV geometry readout"),
    field("targetRadiusR", "R, fm", "Target radius; existing NRV geometry readout"),
  );
  for (const [id, party] of [
    ["wsProjectile", "projectile"],
    ["wsTarget", "target"],
  ]) {
    const button = find(`[data-click="openNuclideChooser:${party}"]`);
    if (button) {
      nodes.get(id).parentElement.classList.add("es-isotope-field");
      nodes.get(id).parentElement.append(button);
    }
  }
  reaction.append(reactionGrid);
  const datasetRow = el("div", "es-dataset-row");
  append(datasetRow, field("wsDataset", "Dataset"), find('[data-click="clearWorkspaceDataset"]'));
  append(
    dataset,
    datasetRow,
    nodes.get("experimentSeriesPicker"),
    nodes.get("experimentSeriesPopover"),
    nodes.get("experimentSeriesStatus"),
  );
  const modePanel = panel("es-mode-panel");
  const modeSwitch = el("div", "es-mode-switch");
  modeSwitch.setAttribute("role", "group");
  modeSwitch.setAttribute("data-hub-label", "elastic_mode");
  modeSwitch.setAttribute("aria-label", tr("elastic_mode"));
  for (const title of ["Advanced", "Professional"]) {
    const button = mark(el("button", ""), title);
    button.type = "button";
    button.dataset.esMode = title.toLowerCase();
    button.onclick = () => setElasticMode(button.dataset.esMode);
    modeSwitch.append(button);
  }
  modePanel.append(modeSwitch);
  append(top, reaction, modePanel, dataset);
  const preset = el("p", "es-starting-potential");
  preset.id = "opticalStartingPotential";
  preset.setAttribute("role", "status");
  append(workspace, top, preset, parameters);

  const forms = el("div", "es-form-pair");
  for (const real of [true, false]) {
    const p = panel(
      "es-form-panel",
      real ? "Real form" : "Absorptive form",
      real ? "real_form" : "imag_form",
    );
    const head = el("div", "es-form-head");
    const formField = field(real ? "realForm" : "imagForm", "Form");
    const unsupported = document.createElement("option");
    unsupported.disabled = true;
    unsupported.value = "es-unavailable-folding";
    mark(unsupported, "Folding - unavailable");
    unsupported.title = "The existing optical engine does not support folding";
    nodes.get(real ? "realForm" : "imagForm").append(unsupported);
    head.append(formField);
    const grid = el("div", "es-potential-fields");
    const defs = real
      ? [
          ["v0", "V₀<sup>vol</sup>, MeV"],
          ["surfaceV0", "V₀<sup>sur</sup>, MeV"],
          ["r0", "r₀<sup>vol</sup>, fm"],
          ["surfaceRealR0", "r₀<sup>sur</sup>, fm"],
          ["a0", "a<sup>vol</sup>, fm"],
          ["surfaceRealA", "a<sup>sur</sup>, fm"],
        ]
      : [
          ["w0", "W₀<sup>vol</sup>, MeV"],
          ["surfaceW0", "W₀<sup>sur</sup>, MeV"],
          ["imagR0", "r₀<sup>vol</sup>, fm"],
          ["surfaceImagR0", "r₀<sup>sur</sup>, fm"],
          ["imagA", "a<sup>vol</sup>, fm"],
          ["surfaceImagA", "a<sup>sur</sup>, fm"],
        ];
    append(grid, ...defs.map(([id, title]) => field(id, title)));
    if (real) grid.append(field("coulombR0", "r₀<sup>coul</sup>, fm"));
    grid.append(unavailable("N", "Folding normalization is not supported by the existing engine"));
    const states = el("div", "es-component-states");
    for (const suffix of ["Volume", "Surface"]) {
      const original = nodes.get("state" + (real ? "Real" : "Imag") + suffix);
      const status = el("span", original.className, original.innerHTML);
      status.id = original.id;
      states.append(status);
    }
    append(p, head, grid, states);
    forms.append(p);
  }
  keep.parameterPanel.replaceChildren(forms);
  left.append(keep.parameterPanel);

  const spinOrbit = panel("es-spin-orbit");
  const spinHeader = el("div", "es-spin-header");
  const spinFields = el("div", "es-compact-params");
  append(
    spinFields,
    field("soV0", "V₀, MeV"),
    field("soW0", "W₀, MeV"),
    field("soR0", "r₀, fm"),
    field("soA", "a, fm"),
  );
  const spin = el("div", "es-spin");
  const spinSelect = nodes.get("projectileSpin");
  spinSelect.hidden = true;
  const spinChoices = el("div", "es-spin-choices");
  spinChoices.setAttribute("role", "group");
  for (const [value, label] of [
    ["", "Auto"],
    ["0", "0"],
    ["0.5", "1/2"],
  ]) {
    const button = el("button", "small", label);
    button.type = "button";
    button.dataset.spinValue = value;
    if (!value) mark(button, "Auto");
    button.addEventListener("click", () => {
      if (spinSelect.value === value) return;
      spinSelect.value = value;
      for (const type of ["input", "change"]) spinSelect.dispatchEvent(new Event(type, { bubbles: true }));
    });
    spinChoices.append(button);
  }
  append(spin, spinSelect, spinChoices);
  append(spinHeader, heading("Spin-Orbital Interaction"), spin);
  append(spinOrbit, spinHeader, spinFields);
  const integration = panel("es-integration", "Integration parameters", "integration"),
    integrationGrid = el("div", "es-integration-grid");
  keep.defaults?.classList.add("small");
  append(
    integrationGrid,
    field("angleMin", "Initial angle, °"),
    field("angleMax", "Max. angle, °"),
    field("angleStep", "Angle step, °"),
    field("lcut", "L<sub>cut</sub>"),
    field("lmax", "L<sub>max</sub>"),
    output("esPartialWaves", "Partial waves", "Actual count from the matching solver result"),
    field("rmax", "R<sub>max</sub>, fm"),
    field("radialStep", "Radial step, fm"),
    keep.defaults,
  );
  integration.append(integrationGrid);
  append(left, spinOrbit, integration);

  const extra = el("details", "es-extras panel", "<summary>More controls</summary>");
  mark(extra.firstElementChild, "More controls");
  const extraBody = el("div", "es-extra-body");
  const potentialSource = nodes.get("sourceMode").closest("label");
  potentialSource.classList.add("es-field", "es-potential-source");
  const autoGrid = nodes.get("autoIntegrationGrid").closest("label");
  const solverPanel = el("div", "es-solver-panel");
  append(
    solverPanel,
    field("solverMode", "Solver"),
    nodes.get("calculatorImport"),
    nodes.get("calculatorFields"),
  );
  append(extraBody, solverPanel, potentialSource, autoGrid, keep.files, keep.file, keep.context, keep.hint);
  extra.append(extraBody);

  const actions = panel("es-actions"),
    controls = el("div", "es-top-controls");
  append(controls, keep.omp, keep.calculate);
  actions.append(controls);
  actions.append(nodes.get("agentProgress"));
  top.append(actions);
  const cancel = el("button", "small es-cancel");
  cancel.type = "button";
  cancel.hidden = true;
  cancel.dataset.click = "cancelOpticalJob";
  controls.append(cancel);
  const fit = keep.fitPanel,
    fitHeader = el("div", "es-fit-heading");
  append(fitHeader, heading("Fitted parameters", "fitted_parameters"), nodes.get("fitCount"));
  const fittingControls = el("div", "es-fit-numbers");
  append(fittingControls, field("fitSteps", "Max steps"), field("fitStop", "Stop Δχ²/χ²"));
  const legacyControls = el("div", "es-fit-numbers");
  legacyControls.id = "legacyFitControls";
  for (const id of ["legacyFitSteps", "legacyFitAccuracy"]) {
    const label = nodes.get(id).closest("label");
    label.classList.add("es-field");
    legacyControls.append(label);
  }
  fittingControls.id = "aiFitControls";
  const fitFooter = el("div", "es-fit-footer");
  const fitActions = el("div", "es-fit-actions");
  const fitModule = nodes.get("fitEngine").closest("label");
  fitModule.classList.add("es-field");
  const fitDetails = mark(
    keep.fitActions.querySelector('[data-click="openAutofitDetails"]'),
    "Auto Fit details",
  );
  append(fitActions, fitModule, fitDetails);
  append(fitFooter, nodes.get("fitAvailability"), fitActions);
  fitModes.mount(fitFooter);
  const fitSettings = el("section", "es-fit-settings");
  const fitSettingsHeading = el("div", "es-fit-settings-heading");
  const settingsTitle = heading("Fit settings");
  append(fitSettingsHeading, settingsTitle, nodes.get("fitLimitDrift").closest("label"));
  const fitControls = el("div", "es-fit-controls");
  append(fitControls, fittingControls, legacyControls, field("fitDrift", "Limit (fraction)"));
  append(fitSettings, fitSettingsHeading, fitControls, keep.fitOptions, fitFooter);
  fit.replaceChildren();
  append(fit, fitHeader, nodes.get("fitChecks"), fitSettings);
  mountRules(fitHeader, fitSettings);
  middle.append(fit);
  const charts = keep.charts;
  charts.classList.add("es-chart-col");
  for (const card of charts.children) card.classList.add("es-chart-card");
  const results = panel("es-results");
  results.id = "opticalResults";
  append(results, nodes.get("opticalSummary"), nodes.get("opticalResultParameters"));
  if (keep.detail) nodes.get("opticalResultParameters").append(keep.detail);
  append(parameters, left, middle);
  append(layout, workspace, charts, extra, results);
  root.replaceChildren(layout, nodes.get("solverComparisonPanel"));
  let savedMode;
  try {
    savedMode = sessionStorage.getItem("nrv.elastic.mode");
  } catch {
    savedMode = "advanced";
  }
  setElasticMode(savedMode);

  const nativeNumberInputs = new Set(layout.querySelectorAll('input[type="number"]'));
  const lastRoundedValues = new WeakMap();
  root.addEventListener(
    "input",
    (event) => {
      const input = event.target;
      if (!nativeNumberInputs.has(input) || input.closest("#fitBounds")) return;
      const lastRounded = lastRoundedValues.get(input);
      // Округляем только по 4-й цифре
      if (
        lastRounded &&
        event.inputType === "insertText" &&
        /^\d$/.test(event.data) &&
        input.value === lastRounded + event.data
      ) {
        input.value = lastRounded;
        return;
      }
      lastRoundedValues.delete(input);
      if (/[eE]|\.\d{4}/.test(input.value)) {
        setOpticalField(input.id, input.value);
        lastRoundedValues.set(input, input.value);
      }
    },
    true,
  );
  root.addEventListener(
    "change",
    (event) => {
      const input = event.target;
      if (
        !nativeNumberInputs.has(input) ||
        input.closest("#fitBounds") ||
        !Number.isFinite(input.valueAsNumber)
      )
        return;
      lastRoundedValues.delete(input);
      setOpticalField(input.id, input.value);
    },
    true,
  );
  root.addEventListener("focusout", (event) => lastRoundedValues.delete(event.target));

  const shortFitLabels = {
    v0: "Depth of Real Vol.",
    surface_v0: "Depth of Real Surf.",
    r0: "Radius of Real Vol.",
    surface_real_r0: "Radius of Real Surf.",
    a: "Diffus. of Real Vol.",
    surface_real_a: "Diffus. of Real Surf.",
    w0: "Depth of Imag. Vol.",
    surface_w0: "Depth of Imag. Surf.",
    imag_r0: "Radius of Imag. Vol.",
    surface_imag_r0: "Radius of Imag. Surf.",
    imag_a: "Diffus. of Imag. Vol.",
    surface_imag_a: "Diffus. of Imag. Surf.",
    spin_orbit_v0: "Real part",
    spin_orbit_w0: "Imaginary part",
    spin_orbit_real_r0: "Radius",
    spin_orbit_real_a: "Diffuseness",
    coulomb_r0: "Radius of the Coulomb Potential",
  };
  const shortFitRussian = {
    v0: "Глубина объёмной",
    surface_v0: "Глубина поверхностной",
    r0: "Радиус объёмной",
    surface_real_r0: "Радиус поверхностной",
    a: "Диффузность объёмной",
    surface_real_a: "Диффузность поверхностной",
    w0: "Глубина объёмной",
    surface_w0: "Глубина поверхностной",
    imag_r0: "Радиус объёмной",
    surface_imag_r0: "Радиус поверхностной",
    imag_a: "Диффузность объёмной",
    surface_imag_a: "Диффузность поверхностной",
    spin_orbit_v0: "Действительная часть",
    spin_orbit_w0: "Мнимая часть",
    spin_orbit_real_r0: "Радиус",
    spin_orbit_real_a: "Диффузность",
    coulomb_r0: "Кулоновский радиус",
  };
  function arrangeFitChecks() {
    const target = nodes.get("fitChecks");
    const labels = new Map(
      [...target.querySelectorAll("input")].map((input) => [input.value, input.closest("label")]),
    );
    const groups = [
      [
        "Real part of Optical Potential",
        ["v0", "surface_v0", "r0", "surface_real_r0", "a", "surface_real_a"],
      ],
      [
        "Imaginary part of Optical Potential",
        ["w0", "surface_w0", "imag_r0", "surface_imag_r0", "imag_a", "surface_imag_a"],
      ],
      [
        "Spin-Orbital Interaction",
        ["spin_orbit_v0", "spin_orbit_w0", "spin_orbit_real_r0", "spin_orbit_real_a"],
      ],
      ["Coulomb Interaction", ["coulomb_r0"]],
    ];
    const fragment = document.createDocumentFragment();
    for (const [title, keys] of groups) {
      const section = el("section", "es-fit-section" + (keys.length === 1 ? " es-fit-inline" : ""));
      if (keys.includes("spin_orbit_v0") || keys.includes("coulomb_r0"))
        section.classList.add("es-professional");
      section.append(mark(el("h3", ""), title));
      const grid = el("div", "es-fit-grid");
      // Решатель берёт параметры в порядке DOM
      for (const [key] of FIT_PARAMS.filter(([key]) => keys.includes(key))) {
        const label = labels.get(key);
        if (!label) continue;
        label.className = "es-fit-option";
        const span = label.querySelector("span");
        const position = keys.indexOf(key);
        label.style.gridRow = String(Math.floor(position / 2) + 1);
        label.style.gridColumn = String((position % 2) + 1);
        label.title = span.textContent;
        span.textContent =
          (state.lang === "ru" ? shortFitRussian[key] : shortFitLabels[key]) || span.textContent;
        grid.append(label);
      }
      section.append(grid);
      fragment.append(section);
    }
    const folding = el("section", "es-fit-section es-fit-inline");
    folding.append(mark(el("h3", ""), "Folding potential"));
    const grid = el("div", "es-fit-grid");
    append(
      grid,
      unavailable("N<sub>Re</sub>", "Folding fit is not supported by the current engine", true),
      unavailable("N<sub>Im</sub>", "Folding fit is not supported by the current engine", true),
    );
    folding.append(grid);
    fragment.append(folding);
    target.replaceChildren(fragment);
  }
  nodes.get("fitChecks").addEventListener("nrv:fit-rendered", arrangeFitChecks);
  arrangeFitChecks();
  syncRules();

  function refreshReadouts() {
    const standardBranch =
      nodes.get("solverMode").value === "nrv_original" && nodes.get("fitEngine").value === "smart";
    const title = standardBranch ? "Standard settings" : "Fit settings";
    if (settingsTitle.firstElementChild.dataset.esEn !== title) mark(settingsTitle.firstElementChild, title);
    const spinLabel = state.lang === "ru" ? "Спин" : "Spin";
    spinChoices.setAttribute("aria-label", spinLabel);
    for (const button of spinChoices.children)
      button.setAttribute("aria-pressed", String(button.dataset.spinValue === spinSelect.value));
    const set = (id, value, digits = 2) => {
      const n = document.getElementById(id),
        display = opticalNumber(nrvNumberValue(value), digits);
      if (n && n.textContent !== display) n.textContent = display;
    };
    const result = state.opticalResult,
      input = result?.input;
    const matching =
      input &&
      String(input.projectile) === nodes.get("wsProjectile").value &&
      String(input.target) === nodes.get("wsTarget").value &&
      nrvNumberValue(input.energy_mev) === nodes.get("wsEnergy").value &&
      input.energy_frame === nodes.get("wsEnergyFrame").value &&
      nrvNumberValue(input.r0) === nodes.get("r0").value;
    set("esPartialWaves", matching ? result.solver_meta?.s_matrix_diagnostics?.partial_waves : undefined);
    cancel.hidden = !state.activeOpticalJob;
    controls.classList.toggle("running", !cancel.hidden);
    const cancelLabel = tr("cancel_run");
    if (cancel.textContent !== cancelLabel) cancel.textContent = cancelLabel;
    const selector = nodes.get("wsDataset");
    if (selector.options[0]?.value === "" && selector.options[0].text !== tr("none"))
      selector.options[0].text = tr("none");
    selector.title = selector.selectedOptions[0]?.textContent || "";
  }
  for (const event of ["input", "change", "focusout", "optical-parameters-updated"]) {
    root.addEventListener(event, refreshReadouts);
  }
  let refreshPending = false;
  new MutationObserver(() => {
    if (!refreshPending) {
      refreshPending = true;
      requestAnimationFrame(() => {
        refreshPending = false;
        refreshReadouts();
      });
    }
  }).observe(root, { childList: true, subtree: true });
  refreshReadouts();
  new MutationObserver(() => {
    translateLabels();
    refreshReadouts();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
  translateLabels();

  updateScientificFitAvailability();
  scheduleScientificRefresh();
}

function prepareElasticPanels() {
  const fitAdvanced = document.createElement("details");

  fitAdvanced.id = "fitAdvanced";

  fitAdvanced.innerHTML = '<summary>Advanced fitting parameters</summary><div class="form-row"></div>';

  for (const id of ["fitSteps", "fitStop", "fitDrift"]) {
    const label = $(id)?.closest("label");
    if (label) fitAdvanced.querySelector("div").append(label);
  }

  document.querySelector(".fit-panel .toolbar.vertical")?.before(fitAdvanced);

  const integrationDefaults = document.querySelector(
    '.parameter-panel [data-click="applyIntegrationDefaults"]',
  );

  document.querySelector(".parameter-panel details")?.querySelector("summary")?.after(integrationDefaults);

  const resultParameters = document.createElement("section");

  resultParameters.id = "opticalResultParameters";

  for (const id of ["legacyResultTable", "parameterComparison"]) {
    const element = $(id);
    if (element) resultParameters.append(element);
  }

  document.querySelector(".elastic-layout")?.append(resultParameters);
}

export { focusOpticalField, initElasticTemplate, prepareElasticPanels };
