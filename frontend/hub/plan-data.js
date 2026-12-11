import { state } from "../core/state.js";
import { esc, localizedText } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { hubPlanDatasetPicker } from "../hub-research.js";
import { fmt } from "../charts/axes.js";

const hubPlanNames = {
  data: ["Поиск эксперимента", "Find experiment"],
  potential: ["Подбор потенциала", "Select potential"],
  calculate: ["Расчёт упругого рассеяния", "Elastic calculation"],
  fit: ["Подгонка", "Fit"],
  properties: ["Свойства ядра", "Nuclide properties"],
  q_value: ["Q-значение", "Q value"],
  kinematics: ["Кинематика", "Kinematics"],
  channels: ["Поиск каналов", "Find channels"],
  fusion: ["Оценка слияния", "Fusion estimate"],
  alpha: ["α-распад", "α decay"],
  omp_screen: ["Сравнение потенциалов", "Compare potentials"],
  beta: ["β-распад", "β decay"],
  ec: ["Электронный захват", "Electron capture"],
};

const hubPlanMessages = {
  "Choose a reaction channel.": "Выберите канал реакции.",
  "This reaction channel has no registered calculation adapter.": "Расчёт для этого канала пока недоступен.",
  "EXFOR search incomplete; available records retained.":
    "Поиск в EXFOR не завершён. Показаны доступные записи.",
  "Automatic OMP selection is proposed as a prerequisite for the requested calculation.":
    "Для запрошенного расчёта предложен автоматический подбор ОМП.",
  "Specify the stage to pause after.": "Укажите этап, после которого нужно поставить расчёт на паузу.",
  "Specify a solver and integration settings for the requested accuracy.":
    "Уточните решатель и параметры интегрирования для нужной точности.",
  "Choose one solver for a workflow that must pause and resume.":
    "Для паузы и продолжения выберите один решатель.",
  "The requested pause conflicts with the excluded calculation step.":
    "Запрошенный этап паузы исключён из расчёта.",
  "The requested pause stage is unavailable for this plan.":
    "Запрошенный этап паузы недоступен для этого плана.",
  "Request OMP selection to apply the requested potential source.":
    "Чтобы применить указанный источник, включите подбор ОМП.",
  "LAB is proposed for the entered energy.": "Для введённой энергии предложена лабораторная система отсчёта.",
  "Elastic scattering is proposed for this plan.": "Для этого плана предложено упругое рассеяние.",
  "Specify projectile, target and energy with units.": "Укажите снаряд, мишень и энергию с единицами.",
  "Specify the reaction channel.": "Укажите канал реакции.",
  "Specify the decaying nuclide.": "Укажите распадающееся ядро.",
  "Specify real or imaginary r0 and the radius change in fm.":
    "Уточните, меняется ли r₀ действительной или мнимой части, и задайте приращение в фм.",
  "This reaction channel has no registered calculation adapter. Specify the final state and exit channel for the draft.":
    "Расчётный адаптер для этого канала пока недоступен. Для черновика уточните конечное состояние и выходной канал.",
  "Choose the current potential explicitly or request OMP selection.":
    "Укажите, использовать ли текущий потенциал или выполнить подбор ОМП.",
  "Search scope: first 2000 local records and up to 12 EXFOR downloads.":
    "Область поиска ограничена 2000 локальными записями и 12 выгрузками EXFOR.",
  "EXFOR unavailable; searched local records.": "EXFOR недоступен. Выполнен поиск по локальным записям.",
  "EXFOR search capacity is busy; searched local records.":
    "Очередь поиска EXFOR занята. Выполнен поиск по локальным записям.",
};

function hubExforLink(value) {
  try {
    const url = new URL(value);
    if (
      url.protocol === "https:" &&
      ["www-nds.iaea.org", "nds.iaea.org", "www.nndc.bnl.gov", "github.com"].includes(url.hostname)
    )
      return url.href;
  } catch (error) {
    console.debug("Адрес источника", error);
  }
  return "";
}

function hubPlanDataHtml(out, view = null) {
  if (view) return hubPlanDatasetPicker(out, view);
  const external = "https://www-nds.iaea.org/exfor/";
  const renderRow = (item) => {
    const selected = item.dataset_key === out.selected?.dataset_key;
    const source = item.source === "exfor_api" ? "EXFOR" : tr("hub_research_measurement_dataset");
    const title = [source, hubResultEnergy(item.energy_mev, item.energy_frame)].filter(Boolean).join(", ");
    const description = (selected ? `<b>${esc(tr("hub_research_selected"))}</b>, ` : "") + esc(title);
    return (
      `<li>${description}
      <div class="hub-msg-actions"><button type="button" data-hub-action="plan-dataset"` +
      ` data-dataset-key="${esc(item.dataset_key)}">
      ${esc(tr("plan_data_open_dataset"))}</button>
      ${
        hubExforLink(item.source_url)
          ? `<a href="${esc(hubExforLink(item.source_url))}" target="_blank" rel="noopener noreferrer">EXFOR</a>`
          : ""
      }</div></li>`
    );
  };
  const candidates = out.candidates || [];
  const openExfor = `<a href="${external}" target="_blank" rel="noopener noreferrer">${esc(tr("hub_research_open_exfor_database"))}</a>`;
  return `${candidates.length ? `<ol>${candidates.map(renderRow).join("")}</ol>` : ""}${openExfor}`;
}

function hubScientificOutput(action, out) {
  if (!out) return "";
  if (out.ok === false || out.error)
    return `<p class="notice">${esc(localizedText(out.error || out.message || tr("plan_data_calculation_unavailable")))}</p>`;
  const unit = tr("hub_research_mev");
  const rows = [
    ["Q", out.q_value_mev, unit],
    ["E LAB", out.beam_energy_mev ?? out.energy_lab_mev, unit],
    ["E CM", out.energy_cm_mev, unit],
    [tr("plan_data_available_energy"), out.available_energy_mev, unit],
    [tr("plan_data_lab_threshold"), out.threshold_lab_mev, unit],
    [tr("plan_data_coulomb_barrier"), out.coulomb_barrier_mev, unit],
    [tr("plan_data_contact_radius"), out.contact_radius_fm, tr("plan_data_fm")],
  ].filter(([, value]) => Number.isFinite(value));
  const channels = Array.isArray(out.channels) ? out.channels.slice(0, 12) : [];
  return `${
    rows.length
      ? `<dl class="hub-plan-values">${rows
          .map(
            ([label, value, suffix]) =>
              `<div><dt>${esc(label)}</dt><dd>${esc(fmt(value))} ${esc(suffix)}</dd></div>`,
          )
          .join("")}</dl>`
      : ""
  }
    ${
      action === "channels"
        ? `<p>${esc(tr("plan_data_channels_found"))}, ${out.channels?.length || 0}</p>`
        : ""
    }
    ${
      channels.length
        ? `<ul>${channels
            .map(
              (row) =>
                `<li>${esc(row.label || row.channel || row.reaction || row.id || "")} ${
                  Number.isFinite(row.q_value_mev) ? `· Q = ${esc(fmt(row.q_value_mev))} ${esc(unit)}` : ""
                }</li>`,
            )
            .join("")}</ul>`
        : ""
    }`;
}

function hubPlanStatusLabel(status) {
  const labels = {
    queued: ["Ожидает", "Queued"],
    pending: ["Ожидает", "Pending"],
    running: ["Выполняется", "Running"],
    completed: ["Готово", "Done"],
    paused: ["На паузе", "Paused"],
    skipped: ["Пропущено", "Skipped"],
    failed: ["Ошибка", "Failed"],
    cancelled: ["Отменено", "Cancelled"],
    partial: ["Частично выполнен", "Partially completed"],
    review_baseline: ["Расчёт готов к проверке", "Baseline ready for review"],
  };
  return labels[status] ? localText(...labels[status]) : status || "";
}

function hubPlanEnergy(energies, frame) {
  const unit = frame === "per_nucleon" ? tr("decision_mev_nucleon") : tr("hub_research_mev");
  return energies.length ? energies.join(", ") + " " + unit : "";
}

function hubPlanStepIdentity(step) {
  return JSON.stringify([step.branch ?? 1, step.energy ?? null, step.action]);
}

function hubResultEnergy(energy, frame) {
  if (!Number.isFinite(energy)) return "";
  const value = new Intl.NumberFormat(state.lang === "ru" ? "ru-RU" : "en", {
    maximumFractionDigits: 2,
  }).format(energy);
  const conditions =
    frame === "lab"
      ? tr("plan_data_in_the_lab_frame")
      : frame === "cm"
        ? tr("plan_data_in_the_center_of_mass_frame")
        : "";
  return hubPlanEnergy([value], frame) + conditions;
}

export {
  hubExforLink,
  hubPlanDataHtml,
  hubPlanEnergy,
  hubPlanMessages,
  hubPlanNames,
  hubPlanStatusLabel,
  hubPlanStepIdentity,
  hubResultEnergy,
  hubScientificOutput,
};
