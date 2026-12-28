import { state } from "./state.js";
import { tr } from "./language.js";
import { opticalFormats } from "../charts/axes.js";

const $ = (id) => document.getElementById(id);

const exactValues = new WeakMap();
function setExactField(id, value) {
  setOpticalField(id, value);
  const el = $(id);
  if (!el || el.type !== "number" || !Number.isFinite(value) || Number(el.value) === value) return;
  exactValues.set(el, { display: el.value, value });
  el.title = String(value);
}
function clearExact(el) {
  if (exactValues.delete(el)) el.removeAttribute("title");
}
document.addEventListener("input", (event) => clearExact(event.target), true);

const num = (id) => {
  const el = $(id),
    raw = String(el?.value ?? "")
      .trim()
      .replace(",", ".");
  if (!raw || !Number.isFinite(Number(raw))) return NaN;
  const saved = exactValues.get(el);
  return saved?.display === el.value ? saved.value : Number(raw);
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
  clearExact(field);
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
  "Select series at the same energy": "Выберите серии с одинаковой энергией",
  "Select 4 to 100 experimental points": "Выберите от 4 до 100 точек",
  "Absolute differential cross sections required": "Нужны абсолютные дифференциальные сечения",
  "Use angles from 1 to 179 degrees and positive measurements and uncertainties":
    "Нужны углы от 1 до 179° и положительные сечения и погрешности",
  "Fit requires positive sigma or explicit_relative policy": "Укажите положительные погрешности измерений",
  "Invalid published fit result": "Результат не прошёл проверку",
  "Smart Fit request or protection check failed":
    "Не удалось проверить входные данные или запустить защищённый расчёт",
  "Smart Fit timed out": "Время расчёта истекло",
  "No valid fit result": "Допустимый результат не найден",
  "Smart Fit module unavailable": "Модуль подгонки недоступен",
  "Smart Fit environment unavailable": "Среда расчёта недоступна",
  "Smart Fit integrity check failed": "Нарушена целостность модуля или данных",
  "Check the Standard parameter selection": "Проверьте выбор параметров Standard",
  "Selected potential was not verified": "Начальный потенциал не прошёл проверку",
  "cannot vary required parameter": "обязательный параметр зафиксирован или исключён",
  "inactive or linked parameter": "параметр неактивен или связан",
  "linked field in Standard mask": "связанный параметр выбран в Standard",
  "invalid bounds": "некорректные границы",
  "incompatible bounds": "границы несовместимы со стартом или обязательным полем",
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

let toastTimer;
function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3500);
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

export {
  setExactField,
  $,
  esc,
  localizedText,
  nrvNumberValue,
  num,
  reportOpticalFailure,
  setOpticalField,
  toast,
  val,
};
