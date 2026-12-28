import { esc, localizedText } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { opticalNumber } from "../charts/axes.js";
import { hubPlanNames, hubPlanStatusLabel, hubResultEnergy } from "./plan-data.js";
import { ompSelectionReason } from "./fit-summary.js";
import { hubPotentialDisplayName } from "./results.js";

const label = (ru, en) => esc(localText(ru, en));

const researchOmpColors = [
  "#005fcc",
  "#b52983",
  "#137738",
  "#d04e00",
  "#6033c0",
  "#008585",
  "#ad253b",
  "#665800",
];
const researchFitColors = { before: "#556376", after: "#df152e" };

function hubResearchRecommended(rows) {
  return (
    rows.find((row) => row.kind === "fit" && row.recommended) ||
    rows.find((row) => row.action === "fit" && row.kind === "omp" && row.recommended) ||
    rows.find((row) => row.recommended) ||
    rows[0]
  );
}

function hubResearchSelected(
  message,
  rows = (message.standardVariants || []).filter((row) => row.has_curve),
) {
  return rows.find((row) => row.id === message.standardSelection) || hubResearchRecommended(rows);
}

function hubResearchGroup(message, selected) {
  if (!selected) return [];
  const rows = message.standardVariants || [];
  const available = rows.filter((row) => row.has_curve && row.step === selected.step);
  const recommended = hubResearchRecommended(available);
  return [
    recommended,
    ...available.filter((row) => row !== recommended && (row.kind === "omp" || row === selected)),
  ];
}

function hubResearchColor(row, index) {
  return row.kind === "fit" && index === 0
    ? researchFitColors.after
    : researchOmpColors[index % researchOmpColors.length];
}

function hubResearchVisible(message, selected, group = hubResearchGroup(message, selected)) {
  return message.standardCurves?.[selected?.step] ?? (group.length ? [group[0].id] : []);
}

function hubResearchProgressText(message) {
  const stage = { baseline: "calculate", fit: "fit", global_omp: "potential", experiment: "data" }[
    message.standardProgress?.stage
  ];
  const stageName = stage ? localText(...hubPlanNames[stage]) : hubPlanStatusLabel(message.planStatus);
  return stageName + " " + Math.round(message.standardProgress?.progress || 0) + "%";
}

function hubOmpScopeText(scope, measured = false) {
  if (!scope?.screening_level) return "";
  const level = scope.screening_level;
  const title = [
    null,
    tr("hub_research_within_declared_scope"),
    tr("hub_research_extrapolation"),
    tr("hub_research_collision_class_model"),
    tr("hub_research_trial_analogue"),
  ][level];
  const axes = {
    energy_mev: tr("hub_research_energy"),
    target_a: tr("hub_research_target_mass"),
    target_z: tr("hub_research_target_charge"),
  };
  const values = (scope.outside || []).map((axis) => axes[axis]).filter(Boolean);
  const ranges = [
    [scope.energy_range_mev, tr("hub_research_mev_lab")],
    [scope.mass_range, "A"],
    [scope.charge_range, "Z"],
  ]
    .filter(([range]) => Array.isArray(range) && range.length === 2 && range.every(Number.isFinite))
    .map(([range, unit]) => range.map(opticalNumber).join("-") + " " + unit);
  return [
    title,
    level === 4 && scope.source_projectile ? scope.source_projectile : "",
    values.length ? tr("hub_research_outside") + values.join(", ") : "",
    ...ranges,
    level !== 1
      ? measured
        ? tr("hub_research_compared_with_measurements")
        : tr("hub_research_requires_experimental_validation")
      : "",
  ]
    .filter(Boolean)
    .join(". ");
}

function hubOmpReason(code) {
  const reasons = {
    no_eligible_omp: ["Для этих условий нет доступного ОМП.", "No OMP is available for these conditions."],
    all_omp_failed: ["Кривые получить не удалось.", "No curves were obtained."],
    omp_evaluation_failed: [
      "Адаптеры не вернули пригодные параметры.",
      "The adapters returned no usable parameters.",
    ],
    omp_catalog_changed: [
      "Запись стала недоступна к моменту расчёта.",
      "The entry became unavailable before calculation.",
    ],
    screening_limit: ["Вне лимита перебора", "Outside the screening limit"],
    source_filter: ["Другой источник", "Different source"],
    omp_incompatible: ["Несовместимые условия", "Incompatible conditions"],
    omp_automatic_disabled: ["Автоподбор отключён", "Disabled for automatic use"],
    omp_adapter_unavailable: ["Адаптер недоступен", "Adapter unavailable"],
    solver_failed: ["Ошибка расчёта", "Solver error"],
  };
  return reasons[code] ? localText(...reasons[code]) : "";
}

function progressHtml(message) {
  const status = message.standardDisconnected
    ? '<span role="status">' + label("Восстанавливаем соединение", "Reconnecting") + "</span>"
    : "";
  return (
    '<div class="hub-research-progress">' +
    `<progress max="100" value="${esc(message.standardProgress?.progress || 0)}"></progress>` +
    `<span data-research-progress-text>${esc(hubResearchProgressText(message))}</span>${status}` +
    `<button type="button" data-hub-action="research-cancel">${label("Остановить расчёт", "Stop calculation")}</button></div>`
  );
}

function comparisonReason(item) {
  if (!item.curves) return hubOmpReason(item.records ? "all_omp_failed" : "no_eligible_omp");
  if (item.curves !== 1) return "";
  if (item.reason === "single_omp_selected")
    return tr("hub_research_one_explicitly_selected_omp_was_calculated");
  if (item.reason === "only_eligible_omp") return tr("hub_research_only_one_eligible_omp_is_available");
  return "";
}

function comparisonHtml(item, baseline) {
  const energy = hubResultEnergy(item.energy, item.frame);
  const stage =
    item.action === "fit" ? tr("hub_research_omps_at_measurement_energy") : tr("hub_research_baseline_omps");
  const count = localText(
    `Проверено ОМП - ${item.checked}. Кривых - ${item.curves}.`,
    `OMPs checked - ${item.checked}. Curves - ${item.curves}.`,
  );
  const reused =
    item.records > item.checked &&
    baseline.some((row) => row.step === item.step && row.reused_calculation_from)
      ? localText(`Записей каталога - ${item.records}.`, `Catalog entries - ${item.records}.`)
      : "";
  return (
    '<p class="hub-omp-count">' +
    esc(
      [stage + (energy ? " - " + energy : "") + ".", count, comparisonReason(item), reused]
        .filter(Boolean)
        .join(" "),
    ) +
    "</p>"
  );
}

function failedRows(title, rows, describe) {
  if (!rows.length) return "";
  const items = rows.map((row) => `<li>${esc(describe(row))}</li>`).join("");
  return `<details><summary>${title}</summary><ul>${items}</ul></details>`;
}

function failureDescription(row) {
  const reason =
    row.failure_code === "omp_catalog_changed"
      ? hubOmpReason(row.failure_code)
      : localizedText(row.reason || "") || hubOmpReason(row.failure_code);
  return [row.name, reason].filter(Boolean).join(". ");
}

const stateName = (status) =>
  ({
    accepted: label("Прошла проверки", "Verified"),
    available: label("Рассчитан", "Calculated"),
    failed: label("Ошибка", "Failed"),
    rejected: label("Отклонена", "Rejected"),
    baseline_retained: label("Исходная кривая лучше", "Baseline retained"),
    review: label("Требует проверки", "Review required"),
    not_verified: label("Не прошла финальную проверку", "Not finalized"),
  })[status] || esc(status);
const stats = (row) =>
  [
    Number.isFinite(row.chi2) ? "χ²/N " + opticalNumber(row.chi2) : "",
    row.recommended
      ? row.starting_only
        ? label("Стартовый ОМП NRV", "NRV starting OMP")
        : label("Рекомендация NRV", "NRV recommendation")
      : stateName(row.status),
  ]
    .filter(Boolean)
    .join(" / ");
const compactEnergy = (row) =>
  Number.isFinite(row.energy)
    ? [
        opticalNumber(row.energy),
        tr("hub_research_mev"),
        row.frame === "per_nucleon" ? tr("hub_research_per_nucleon") : row.frame?.toUpperCase(),
      ]
        .filter(Boolean)
        .join(" ")
    : "";

function variantOption(row, selected, recommended) {
  const name = hubPotentialDisplayName(row.name) || row.name;
  const text = [
    row.kind === "fit" && row.attempt_id != null && row !== recommended
      ? tr("hub_research_attempt") + " " + row.attempt_id + " - " + name
      : name,
    compactEnergy(row),
    row.recommended ? tr("hub_research_recommended") : "",
  ]
    .filter(Boolean)
    .join(", ");

  return `<option value="${esc(row.id)}"${row.id === selected?.id ? " selected" : ""}>${esc(text)}</option>`;
}

function selectionHtml(available, selected) {
  if (!selected) return "";
  const recommended = hubResearchRecommended(available);
  const options = [recommended, ...available.filter((row) => row !== recommended)]
    .map((row) => variantOption(row, selected, recommended))
    .join("");
  return `<label>${label("Рабочий вариант", "Working variant")} <select data-research-selection>${options}</select></label>`;
}

function selectedSummary(selected, baseline) {
  if (!selected) return "";
  const starting = baseline.find((row) => row.step === selected?.step && row.recommended);
  const justification =
    starting &&
    ompSelectionReason(starting.selection_reason, starting.selection_usable, Number.isFinite(starting.chi2));
  const conditions = [
    selected.action === "fit" ? tr("hub_research_measurement_energy") : tr("hub_research_requested_energy"),
    hubResultEnergy(selected.energy, selected.frame),
  ]
    .filter(Boolean)
    .join(" - ");

  const prefix =
    starting && selected !== starting ? tr("hub_research_baseline_omp") + starting.name + ". " : "";
  const note = justification ? " " + esc(prefix + justification) : "";
  return `<p>${esc(conditions)}</p><p><strong>${stats(selected)}</strong>${note}</p>`;
}

function curveHtml(row, i, visible) {
  const checked = visible.includes(row.id) ? " checked" : "";
  const name = (i > 0 ? i + 1 + ". " : "") + (hubPotentialDisplayName(row.name) || row.name);
  const kind = row.kind === "fit" ? label("Подгонка", "Fit") + " / " : "";
  const source = [row.source, hubOmpScopeText(row.scope, Number.isFinite(row.chi2))]
    .filter(Boolean)
    .join(". ");
  const details = source ? `<small>${esc(source)}</small>` : "";
  return (
    `<label><input type="checkbox" data-research-curve="${esc(row.id)}"${checked}> ` +
    `<i class="hub-research-swatch" aria-hidden="true" style="--curve-color:${hubResearchColor(row, i)}"></i>` +
    `<span>${esc(name)}<small>${kind}${stats(row)}</small>${details}</span></label>`
  );
}

function comparisonChart(message, index, selected) {
  const group = hubResearchGroup(message, selected);
  const visible = hubResearchVisible(message, selected, group);
  const curves = group.map((row, i) => curveHtml(row, i, visible)).join("");
  return (
    `<div class="hub-research-comparison"><div class="chart" id="hubResearchChart${index}"></div>` +
    `<fieldset><legend>${label("Кривые", "Curves")}</legend>${curves}</fieldset></div>`
  );
}

function hubResearchHtml(message, index) {
  if (!message.plan?.standard && !message.calculationJob) return "";
  if (["queued", "running"].includes(message.planStatus)) return progressHtml(message);
  const rows = message.standardVariants || [];
  const comparisons = message.ompComparisons || [];
  if (!rows.length && !comparisons.length) return "";
  const baseline = rows.filter((row) => row.kind === "omp");
  const counts = comparisons.map((item) => comparisonHtml(item, baseline)).join("");
  const failures = failedRows(
    label("ОМП без кривых", "OMPs without curves"),
    baseline.filter((row) => !row.has_curve),
    failureDescription,
  );
  const available = rows.filter((row) => row.has_curve);
  if (!available.length) return `<section class="hub-research">${counts}${failures}</section>`;
  const selected = hubResearchSelected(message, available);
  if (message.calculationJob && available.length === 1)
    return `<section class="hub-research"><div class="chart" id="hubResearchChart${index}"></div></section>`;
  const attempts = failedRows(
    label("Неудачные попытки", "Failed attempts"),
    rows.filter((row) => row.kind === "fit" && !row.has_curve),
    (row) => row.attempt_id + " / " + row.name + " / " + (row.reason || row.status),
  );
  return (
    '<section class="hub-research"><div class="hub-research-head">' +
    `<h4>${label("Сохранённые варианты", "Saved variants")}</h4>${selectionHtml(available, selected)}</div>` +
    counts +
    (message.calculationJob ? "" : selectedSummary(selected, baseline)) +
    comparisonChart(message, index, selected) +
    failures +
    `<div data-research-parameters></div>${attempts}</section>`
  );
}

export {
  researchFitColors,
  hubResearchGroup,
  hubResearchVisible,
  hubResearchColor,
  hubResearchProgressText,
  hubOmpScopeText,
  hubResearchSelected,
  hubResearchHtml,
  hubOmpReason,
};
