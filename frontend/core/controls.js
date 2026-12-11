import { state } from "./state.js";
import { tr } from "./language.js";
import { opticalFormats } from "../charts/axes.js";

const $ = (id) => document.getElementById(id);

const num = (id) => {
  const el = $(id),
    raw = String(el?.value ?? "")
      .trim()
      .replace(",", ".");
  if (!raw || !Number.isFinite(Number(raw))) return NaN;
  return Number(raw);
};

const val = (id) => $(id)?.value ?? "";

function nrvNumberValue(value) {
  if (value == null || value === "") return "";
  const number = Number(value);
  if (!Number.isFinite(number)) return "";
  const rounded = opticalFormats.en[1].format(number);
  return rounded === "-0" ? "0" : rounded;
}

function setOpticalField(id, value) {
  const field = $(id);
  if (!field) return;
  let next = value ?? "";
  if (field.type === "number") {
    next = nrvNumberValue(next);
    if (field.min === "0.001" && next !== "" && Number(next) >= 0 && Number(next) < 0.001) next = "0.001";
  }
  if (field.value !== String(next)) field.value = next;
}

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );

const fitReasonsRu = {
  "experimental data are unavailable": "Нет экспериментальных данных",
  "quality metrics are unavailable": "Оценки качества недоступны",
  "robust score did not improve": "Робастная оценка не улучшилась",
  "mean chi-square became worse": "Среднее значение χ² выросло",
  "a local residual became unacceptably large": "Локальное отклонение превысило допуск",
  "the number of catastrophic point mismatches increased": "Стало больше точек с критическим расхождением",
  "the fit created a long contiguous region of poor agreement":
    "После подгонки на протяжённом участке кривая расходится с экспериментом",
  "the improvement does not justify the added parameter complexity":
    "Улучшение слишком мало для добавления новых параметров",
  "fit improved both global and local quality": "Подгонка улучшила общее и локальное согласие",
};

function localizedText(value) {
  if (value && typeof value === "object")
    return state.lang === "ru"
      ? value.message_ru ||
          value.description_ru ||
          value.message ||
          value.description ||
          JSON.stringify(value)
      : value.message ||
          value.description ||
          value.message_ru ||
          value.description_ru ||
          JSON.stringify(value);
  const text = String(value ?? "");
  if (
    state.lang === "ru" &&
    (Object.hasOwn(fitReasonsRu, text) ||
      (text.includes("; ") && Object.hasOwn(fitReasonsRu, text.split("; ")[0])) ||
      text.startsWith("one or more potential parameters moved"))
  ) {
    return text
      .split("; ")
      .map((s) =>
        Object.hasOwn(fitReasonsRu, s)
          ? fitReasonsRu[s]
          : s.replace(
              /^one or more potential parameters moved by more than /,
              "Изменение параметров потенциала превысило ",
            ),
      )
      .join(". ");
  }
  const parts = text.split(/\s+\/\s+/);
  if (parts.length > 1 && /[А-Яа-яЁё]/.test(parts[parts.length - 1]))
    return state.lang === "ru" ? parts.slice(1).join(" / ") : parts[0];
  return text;
}

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3500);
}

function reportOpticalFailure(error) {
  const raw = String(error?.message || error);
  if (!/\b0002\b.*\bEcm\b.*\bRmax\b/is.test(raw)) {
    $("opticalSummary").textContent = raw;
    toast(raw);
    return;
  }
  const title = tr("controls_calculation_failed");
  $("opticalSummary").textContent = title;
  if (!$("optical").classList.contains("active")) {
    toast(title);
    return;
  }
  $("opticalErrorTitle").textContent = title;
  $("opticalErrorReason").textContent = tr("controls_the_center_of_mass_collision_energy");
  $("opticalErrorAction").textContent = tr("controls_check_the_reaction_energy_and_its");
  $("opticalErrorClose").setAttribute("aria-label", tr("controls_close"));
  $("opticalErrorDetails").textContent = tr("controls_solver_code_and_message");
  $("opticalErrorCode").textContent = raw;
  const dialog = $("opticalError");
  if (!dialog.open) dialog.showModal();
}

export { $, esc, localizedText, nrvNumberValue, num, reportOpticalFailure, setOpticalField, toast, val };
