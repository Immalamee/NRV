import { API, state } from "../core/state.js";
import { $, num, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { I18N, localText, tr } from "../core/language.js";
import { fitModes } from "../fit-modes.js";
import { seriesSelection } from "../experiments/series.js";
import { clearWorkspaceDataset } from "../experiments/workspace.js";
import { fittingPreferences } from "./request.js";
import { runOMPWorkflow } from "./jobs.js";
import { updateScientificFitAvailability } from "./availability.js";

const calculatorProfiles = new Map();

function selectedCalculator() {
  return calculatorProfiles.get(val("solverMode"));
}

async function loadCalculatorProfiles() {
  const solver = $("solverMode"),
    value = solver.value;
  const { items } = await api("/optical/calculators");
  let group = $("externalCalculatorGroup");
  if (!group) {
    group = document.createElement("optgroup");
    group.id = "externalCalculatorGroup";
  }
  group.label = tr("external_calculators");
  group.replaceChildren();
  calculatorProfiles.clear();
  for (const profile of items) {
    const key = "external:" + profile.id;
    calculatorProfiles.set(key, profile);
    group.append(new Option(profile.label, key));
  }
  if (items.length) solver.append(group);
  else group.remove();
  solver.value = manualSolverMode(value);
}

function sendCalculatorZip(file, replace, onChecking) {
  return new Promise((resolve, reject) => {
    const query = new URLSearchParams({ filename: file.name });
    if (replace) query.append("replace", replace);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", API + "/optical/calculators/import?" + query);
    xhr.responseType = "json";
    xhr.timeout = 300000;
    xhr.setRequestHeader("Content-Type", "application/zip");
    xhr.upload.addEventListener("load", onChecking);
    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.response);
      else
        reject(
          new Error(typeof xhr.response?.detail === "string" ? xhr.response.detail : tr("calculator_issue")),
        );
    });
    for (const event of ["error", "timeout", "abort"]) {
      xhr.addEventListener(event, () => reject(new Error(tr("calculator_network"))));
    }
    xhr.send(file);
  });
}

function calculatorImportReason(reason) {
  const database = reason.match(/^(.+?) (\S+) database absent$/i);
  if (database) return localText(`Для ${database[1]} нужна база ${database[2]}`, reason);
  const dependency = reason.match(/^Missing worker Python packages: (.+)/);
  if (dependency) return `${tr("calculator_dependencies")}: ${dependency[1]}`;
  const messages = [
    [/local server operator/i, "local_only"],
    [/Docker Desktop is missing/i, "docker_missing"],
    [/Docker Desktop must be running/i, "docker_stopped"],
    [/Docker Desktop could not prepare/i, "docker_image"],
    [/isolated calculator runner|isolated runner/i, "runner"],
    [/missing output descriptor/i, "output"],
    [/missing input descriptor/i, "input"],
    [/needs a Linux version|requires a Linux/i, "linux"],
    [/missing worker Python packages/i, "dependencies"],
    [/missing package resource|database absent/i, "resource"],
    [/invalid or unsupported ZIP/i, "archive"],
    [/different package with this ID/i, "existing"],
  ];
  const matched = messages.find(([pattern]) => pattern.test(reason));
  return matched ? tr("calculator_" + matched[1]) : reason;
}

function reportCalculatorImport(items, file) {
  const details = $("calculatorImportDetails"),
    list = $("calculatorImportReport");
  list.replaceChildren();
  for (const item of items) {
    const line = document.createElement("li"),
      name = item.label || item.file;
    line.textContent = `${name}: ${tr("calculator_" + item.status)}`;
    if (item.reason) {
      const reason = document.createElement("div");
      reason.textContent = calculatorImportReason(item.reason);
      line.append(reason);
      if (reason.textContent !== item.reason) {
        const diagnostic = document.createElement("details"),
          summary = document.createElement("summary");
        summary.textContent = tr("calculator_diagnostics");
        diagnostic.append(summary, item.reason);
        line.append(diagnostic);
      }
    }
    if (item.readiness?.manual_fields?.length) {
      const manual = document.createElement("div");
      manual.textContent =
        tr("calculators_manual_mode_no_sources_for") +
        item.readiness.manual_fields.join(", ") +
        ". options.<name>.default, agent.sources, agent.fixed, agent.starts";
      line.append(manual);
    }
    if (item.approval) {
      const update = document.createElement("button");
      update.className = "small";
      update.type = "button";
      update.textContent = tr("calculator_update");
      update.setAttribute("aria-label", `${update.textContent} ${name}`);
      update.addEventListener("click", () => importCalculatorZip(file, item.approval));
      line.append(update);
    }
    list.append(line);
  }
  details.hidden = !items.length;
}

async function importCalculatorZip(file, replace) {
  const button = $("addCalculator"),
    status = $("calculatorImportStatus"),
    solver = $("solverMode");
  if (button.disabled) return;
  button.disabled = true;
  const setStatus = (text, showName = false) => {
    status.textContent = showName ? `${file.name}: ${text}` : text;
  };
  $("calculatorImportDetails").open = false;
  $("calculatorImportDetails").hidden = true;
  setStatus(tr("calculator_uploading"), true);
  let retry = false;
  try {
    const report = await sendCalculatorZip(file, replace, () => setStatus(tr("calculator_checking"), true));
    const installed = report.items.filter((item) =>
      ["added", "updated", "already_added"].includes(item.status),
    );
    const affected = report.items.length - installed.length;
    const previous = selectedCalculator(),
      selection = previous?.id;
    const saved = previous ? calculatorPayload(previous, false).external_calculator : null;
    if (installed.length) await loadCalculatorProfiles();
    if (installed.length === 1 && report.items.length === 1) {
      const item = installed[0],
        value = "external:" + item.id;
      if (solver.value !== value && calculatorProfiles.has(value)) {
        solver.value = value;
        solver.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    if (
      previous &&
      selectedCalculator()?.id === selection &&
      installed.some((item) => item.id === selection && item.status === "updated")
    ) {
      if (state.opticalSubmitting) state.pendingCalculatorFields = { selection, saved };
      else renderCalculatorFields(saved);
    }
    if (!report.bundle) {
      const item = report.items[0];
      const label = `${tr("calculator_" + item.status)} «${item.label}»`;
      setStatus(
        item.reason
          ? calculatorImportReason(item.reason)
          : item.readiness?.manual_fields?.length
            ? label + ". " + tr("calculators_manual_mode")
            : label,
        Boolean(item.reason),
      );
    } else {
      const changed = installed.filter((item) => item.status !== "already_added").length;
      const counts = [`${tr("calculator_added")}: ${changed}`, `${tr("calculator_attention")}: ${affected}`];
      if (installed.length > changed)
        counts.push(`${tr("calculator_already_added")}: ${installed.length - changed}`);
      setStatus(counts.join(". "));
    }
    reportCalculatorImport(report.items, file);
    retry = affected > 0;
    if (retry && !report.bundle) $("calculatorImportDetails").open = true;
  } catch (error) {
    setStatus(calculatorImportReason(error.message), true);
    reportCalculatorImport([{ file: file.name, status: "rejected", reason: error.message }], file);
    retry = true;
  } finally {
    button.disabled = false;
    button.dataset.i18n = retry ? "calculator_choose" : "calculator_add";
    button.textContent = tr(button.dataset.i18n);
  }
}

function bindCalculatorImport() {
  const input = $("calculatorZip");
  $("addCalculator").addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const file = input.files[0];
    input.value = "";
    if (file) importCalculatorZip(file);
  });
}

const calculatorGroups = {
  real_volume: ["Действительная объёмная часть", "Real volume"],
  real_surface: ["Действительная поверхностная часть", "Real surface"],
  imag_volume: ["Мнимая объёмная часть", "Imaginary volume"],
  imag_surface: ["Мнимая поверхностная часть", "Imaginary surface"],
  spin_orbit: ["Спин-орбитальная часть", "Spin-orbit"],
  coulomb: ["Кулоновская часть", "Coulomb"],
  numerical: ["Настройки расчёта", "Numerical settings"],
  other: ["Параметры модели", "Model parameters"],
};

const calculatorWords = {
  absorption: "поглощение",
  anisotropy: "анизотропия",
  angle: "угол",
  coefficient: "коэффициент",
  coulomb: "кулоновский",
  depth: "глубина",
  diffuseness: "диффузность",
  factor: "множитель",
  fixed: "фиксированный",
  forward: "вперёд",
  gain: "усиление",
  gaussian: "гауссов",
  grid: "сетка",
  imag: "мнимая",
  imaginary: "мнимая",
  initial: "начальный",
  limit: "предел",
  maximum: "максимум",
  minimum: "минимум",
  offset: "смещение",
  potential: "потенциал",
  radius: "радиус",
  real: "действительная",
  scale: "масштаб",
  seed: "старт",
  spin: "спин",
  step: "шаг",
  strength: "интенсивность",
  surface: "поверхностная",
  volume: "объёмная",
};

const capitalizeCalculatorLabel = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function calculatorOptionPresentation(name, spec, mapping) {
  const physical = typeof mapping === "string" ? mapping : mapping?.field || "";
  const key = physical || name;
  const group =
    spec.group ||
    (/coulomb|^uniform_charge/.test(key)
      ? "coulomb"
      : /spin|orbit/.test(key)
        ? "spin_orbit"
        : /surface/.test(key)
          ? /real/.test(key)
            ? "real_surface"
            : /imag|absorption/.test(key)
              ? "imag_surface"
              : "other"
          : /imag|absorption.*volume|volume.*absorption/.test(key)
            ? "imag_volume"
            : /volume|^real_/.test(key)
              ? "real_volume"
              : "other");
  const meaning =
    physical.match(/depth|radius|diffuseness/)?.[0] ||
    { v: "depth", r: "radius", a: "diffuseness" }[name.split("_").at(-1)];
  const title = meaning && group !== "other" && group !== "numerical" ? meaning : null;
  const legacy = spec.label || name;
  const russian = /[А-Яа-яЁё]/.test(legacy);
  const humanName = name.replaceAll("_", " ");
  const ru = title
    ? calculatorWords[title]
    : humanName
        .split(" ")
        .map((word) => calculatorWords[word] || word)
        .join(" ");
  return {
    ...spec,
    group,
    label_en: spec.label_en || (!russian ? legacy : capitalizeCalculatorLabel(title || humanName)),
    label_ru: spec.label_ru || (russian ? legacy : capitalizeCalculatorLabel(ru)),
  };
}

function localizeCalculatorFields() {
  const panel = $("calculatorFields");
  panel?.querySelectorAll("[data-calculator-ru]").forEach((node) => {
    node.textContent = localText(node.dataset.calculatorRu, node.dataset.calculatorEn);
    if (node.hasAttribute("title")) node.title = node.textContent;
  });
  panel?.querySelectorAll("option[data-calculator-boolean]").forEach((option) => {
    option.textContent = tr(option.dataset.calculatorBoolean === "true" ? "yes" : "no");
  });
  if (selectedCalculator()) scheduleCalculatorReadiness();
}

function calculatorField(id, spec, current) {
  const label = document.createElement("label");
  label.className = "es-field";
  const caption = document.createElement("span");
  caption.dataset.calculatorEn = [spec.label_en, spec.unit].filter(Boolean).join(", ");
  caption.dataset.calculatorRu = [spec.label_ru, spec.unit].filter(Boolean).join(", ");
  caption.textContent = localText(caption.dataset.calculatorRu, caption.dataset.calculatorEn);
  caption.title = caption.textContent;
  const choices = spec.choices || (spec.type === "boolean" ? [true, false] : null);
  const control = document.createElement(choices ? "select" : "input");
  control.id = id;
  control.required = spec.required;
  if (spec.description) label.title = spec.description;
  if (choices) {
    control.append(new Option("", ""));
    for (const value of choices) {
      const text = typeof value === "boolean" ? tr(value ? "yes" : "no") : String(value);
      const option = new Option(text, JSON.stringify(value));
      if (typeof value === "boolean") option.dataset.calculatorBoolean = String(value);
      control.append(option);
    }
    control.value = current === undefined ? "" : JSON.stringify(current);
  } else {
    control.type = spec.type === "string" ? "text" : "number";
    if (control.type === "number") {
      control.step = spec.type === "integer" ? "1" : "any";
      if (spec.min !== undefined) control.min = spec.min;
      if (spec.max !== undefined) control.max = spec.max;
    }
    control.value = current ?? "";
  }
  label.append(caption, control);
  return label;
}

function renderCalculatorFields(saved) {
  const panel = $("calculatorFields");
  if (!panel) return;
  const profile = selectedCalculator();
  $("optical").classList.toggle("external-calculator", Boolean(profile));
  const settings = $("fitEngine")?.closest(".es-fit-settings");
  if (settings) {
    if (profile) $("optical").querySelector(".es-workspace").append(settings);
    else $("optical").querySelector(".es-middle .fit-panel")?.append(settings);
    const standard = $("fitEngine").querySelector('[value="nrv_legacy"]');
    if (standard) standard.textContent = profile ? "Standard Fit (InternetOM)" : "Standard Fit (NRV1)";
    fitModes.sync();
  }
  panel.replaceChildren();
  if (profile) {
    const heading = document.createElement("h2");
    heading.dataset.calculatorRu = "Параметры решателя";
    heading.dataset.calculatorEn = "Solver parameters";
    heading.textContent = localText(heading.dataset.calculatorRu, heading.dataset.calculatorEn);
    const fields = document.createElement("div");
    fields.className = "calculator-option-groups";
    const groups = new Map();
    const addField = (group, field) => {
      if (!groups.has(group)) {
        const section = document.createElement("fieldset");
        const legend = document.createElement("legend");
        [legend.dataset.calculatorRu, legend.dataset.calculatorEn] = calculatorGroups[group];
        legend.textContent = localText(legend.dataset.calculatorRu, legend.dataset.calculatorEn);
        const grid = document.createElement("div");
        grid.className = "calculator-option-grid";
        section.append(legend, grid);
        groups.set(group, { section, grid });
      }
      groups.get(group).grid.append(field);
    };
    const status = document.createElement("div");
    status.className = "calculator-readiness";
    status.id = "calculatorReadiness";
    status.setAttribute("role", "status");
    panel.append(status);
    const locked = new Set(profile.readiness?.locked_options || []);
    const mapped = profile.agent?.physical || {};
    for (const [name, spec] of Object.entries(profile.options)) {
      if (locked.has(name) && !Object.hasOwn(mapped, name)) continue;
      const presentation = calculatorOptionPresentation(name, spec, mapped[name]);
      const field = calculatorField(
        "calculator-option-" + name,
        presentation,
        saved?.options?.[name] ?? spec.default,
      );
      const control = field.querySelector("input,select");
      control.disabled = locked.has(name);
      if (!control.disabled && Object.hasOwn(saved?.options || {}, name)) control.dataset.explicit = "true";
      const markExplicit = () => {
        if (control.value === "" && (control.tagName === "SELECT" || spec.type !== "string"))
          delete control.dataset.explicit;
        else control.dataset.explicit = "true";
      };
      control.addEventListener("input", markExplicit);
      control.addEventListener("change", markExplicit);
      addField(presentation.group, field);
    }
    if (profile.grid?.editable) {
      for (const [name, key] of [
        ["start", "initial_angle"],
        ["stop", "maximum_angle"],
        ["step", "angle_step"],
      ]) {
        addField(
          "numerical",
          calculatorField(
            "calculator-angle-" + name,
            {
              label_en: I18N.en[key],
              label_ru: I18N.ru[key],
              unit: "° (CM)",
              type: "number",
              required: true,
              min: 0,
              max: 180,
            },
            saved?.angles_cm_deg?.[name] ?? profile.grid.default[name],
          ),
        );
      }
    }
    for (const group of Object.keys(calculatorGroups))
      if (groups.has(group)) fields.append(groups.get(group).section);
    if (fields.childElementCount) panel.append(heading, fields);
  }
  panel.hidden = !panel.childElementCount;
  scheduleCalculatorReadiness();
}

function calculatorPayload(profile, fit) {
  const options = {};
  for (const [name, spec] of Object.entries(profile.options)) {
    const field = $("calculator-option-" + name);
    if (
      !field ||
      field.disabled ||
      !field.dataset.explicit ||
      (field.value === "" && (field.tagName === "SELECT" || spec.type !== "string"))
    )
      continue;
    options[name] =
      field.tagName === "SELECT"
        ? JSON.parse(field.value)
        : spec.type === "string"
          ? field.value
          : field.valueAsNumber;
  }
  const external_calculator = { calculator_id: profile.id, options };
  if (profile.grid?.editable) {
    const grid = ["start", "stop", "step"].map((name) => [name, $("calculator-angle-" + name).valueAsNumber]);
    external_calculator.angles_cm_deg = Object.fromEntries(grid);
  }
  return {
    projectile: val("wsProjectile"),
    target: val("wsTarget"),
    energy_mev: num("wsEnergy"),
    energy_frame: val("wsEnergyFrame"),
    dataset_frame_id: val("wsDataset") || null,
    external_calculator,
    fit,
    ...fittingPreferences(fit),
    fit_max_nfev: Math.min(50, num("fitSteps")),
    fit_relative_tolerance: num("fitStop"),
    fit_limit_parameter_drift: Boolean($("fitLimitDrift")?.checked),
    fit_max_relative_change: Math.max(0, num("fitDrift")),
  };
}

function calculatorTask(profile) {
  const { projectile, target, energy_mev, energy_frame, dataset_frame_id, external_calculator } =
    calculatorPayload(profile, false);
  return {
    projectile,
    target,
    energy_mev,
    energy_frame,
    dataset_id: dataset_frame_id,
    external_calculator,
    candidate_limit: 8,
    locale: state.lang,
    ...seriesSelection(),
  };
}

function scheduleCalculatorReadiness() {
  clearTimeout(state.calculatorReadinessTimer);
  const ticket = (state.calculatorReadinessTicket || 0) + 1;
  state.calculatorReadinessTicket = ticket;
  state.calculatorReadiness = null;
  const profile = selectedCalculator(),
    status = $("calculatorReadiness");
  if (!profile || !status) return;
  status.textContent = tr("checking");
  state.calculatorReadinessTimer = setTimeout(async () => {
    const task = calculatorTask(profile);
    let readiness;
    try {
      readiness = await api("/optical/calculators/readiness", { method: "POST", body: JSON.stringify(task) });
    } catch (error) {
      readiness = { compare: false, fit: false, compare_reason: error.message };
    }
    if (ticket !== state.calculatorReadinessTicket) return;
    state.calculatorReadiness = readiness;
    for (const [name, spec] of Object.entries(profile.options)) {
      const field = $("calculator-option-" + name);
      if (!field || field.dataset.explicit) continue;
      const value = readiness.option_values?.[name] ?? spec.default;
      field.value = value === undefined ? "" : field.tagName === "SELECT" ? JSON.stringify(value) : value;
      field.title = readiness.option_sources?.[name] || "";
      if (field.labels?.[0]) field.labels[0].title = field.title || spec.description || "";
    }
    status.replaceChildren();
    const row = (name, detail) => {
      const line = document.createElement("p");
      line.textContent = [name, detail].filter(Boolean).join(". ");
      status.append(line);
    };
    if (!readiness.compare) {
      row(tr("calculators_cannot_prepare_a_calculation"), readiness.compare_reason);
    } else {
      row(
        readiness.candidate_count === 1
          ? tr("calculators_one_curve_available")
          : localText(
              `Кандидатов для сравнения: ${readiness.candidate_count}`,
              `${readiness.candidate_count} candidates for comparison`,
            ),
      );
      if (!readiness.single) row(tr("calculators_single_calculation_from_the_form"), readiness.single_reason);
      if (readiness.fit_reason === "The profile declares no numerical fitting parameters.") {
        row(localText("В профиле нет подгоняемых параметров", readiness.fit_reason));
      } else {
        row(
          readiness.fit && readiness.experiment_status === "search_pending"
            ? tr("calculators_exfor_search_at_launch")
            : readiness.fit
              ? tr("calculators_numerical_fit_available")
              : tr("calculators_numerical_fit_unavailable"),
          readiness.fit_reason,
        );
      }
      if (!readiness.fit && readiness.experiment_status === "search_pending") {
        row(tr("calculators_exfor_search_when_comparing"));
      }
      if (readiness.experiment_reason && readiness.experiment_reason !== readiness.fit_reason)
        row("", readiness.experiment_reason);
      if (readiness.experiment_status === "incompatible") {
        const search = document.createElement("button");
        search.type = "button";
        search.className = "small";
        search.textContent = tr("calculators_find_in_exfor");
        search.onclick = () => {
          clearWorkspaceDataset();
          runOMPWorkflow(false);
        };
        status.append(search);
      }
    }
    updateScientificFitAvailability();
  }, 150);
}

function manualSolverMode(value) {
  const options = $("solverMode")?.options;
  return options && [...options].some((option) => option.value === value) ? value : "nrv_original";
}

function opticalSolverLabel(result) {
  const mode = result.input?.solver_mode;
  if (result.external_result) return result.external_result.label;
  if (result.solver_meta?.backend_id === "nrv_original" || mode === "nrv_original") return "NRV1 (OpticMod)";
  if (result.solver_meta?.solver === "fast_surrogate" || mode === "fast") return tr("fast_screening");
  if (mode === "numerov") return tr("numerov");
  return "";
}

export {
  bindCalculatorImport,
  calculatorPayload,
  calculatorProfiles,
  calculatorTask,
  loadCalculatorProfiles,
  localizeCalculatorFields,
  manualSolverMode,
  opticalSolverLabel,
  renderCalculatorFields,
  scheduleCalculatorReadiness,
  selectedCalculator,
};
