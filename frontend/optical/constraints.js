import { focusOpticalField } from "../elastic-template.js";
import { $, val } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { FIT_PARAMS } from "./parameters.js";

let rules = {};
const checks = () => document.querySelectorAll("#fitChecks input");
const smart = () => $("solverMode").value === "nrv_original" && val("fitEngine") === "smart";

function restoreRules(profile) {
  rules = {};
  for (const [key] of FIT_PARAMS) {
    rules[key] = {
      fixed: profile.fit_fixed?.includes(key),
      allowed: profile.fit_allowed?.includes(key),
      required: profile.fit_required?.includes(key),
      bounds: profile.fit_bounds?.[key],
    };
  }
  syncRules();
}

function constraints() {
  const values = {};
  for (const field of ["fixed", "allowed", "required"])
    values["fit_" + field] = FIT_PARAMS.map(([key]) => key).filter((key) => rules[key]?.[field]);
  const bounds = {};
  for (const [key, rule] of Object.entries(rules)) {
    if (!rule.bounds) continue;
    if (rule.bounds.some((v) => v == null || !Number.isFinite(v))) {
      $("fitBoundField").value = key;
      showBounds();
      focusOpticalField($(Number.isFinite(rule.bounds[0]) ? "fitUpper" : "fitLower"));
      throw Error(localText("Укажите обе границы", "Enter both bounds"));
    }
    bounds[key] = rule.bounds;
  }
  return { ...values, fit_bounds: bounds };
}

function showBounds() {
  const pair = rules[val("fitBoundField")]?.bounds;
  $("fitLower").value = pair?.[0] ?? "";
  $("fitUpper").value = pair?.[1] ?? "";
}

function syncRules() {
  const select = $("fitRule");
  if (!select) return;
  const on = smart();
  const current = val("fitBoundField");
  $("fitBoundField").replaceChildren(...FIT_PARAMS.map(([k, t]) => new Option(tr(t), k)));
  $("fitBoundField").value = current || "v0";
  for (const input of checks()) {
    if (on) {
      if (input.dataset.standard == null) input.dataset.standard = String(input.checked);
      input.checked = !!rules[input.value]?.[select.value];
    } else if (input.dataset.standard != null) {
      input.checked = input.dataset.standard === "true";
      delete input.dataset.standard;
    }
  }
  const texts = [
    localText("Зафиксировать", "Keep fixed"),
    localText("Разрешить только", "Allow only"),
    localText("Обязательно пробовать", "Must try"),
  ];
  [...select.options].forEach((opt, i) => (opt.textContent = texts[i]));
  $("fitBounds").querySelector("summary").textContent = localText("Границы параметров", "Parameter bounds");
  $("fitLower").placeholder = localText("От", "Min");
  $("fitUpper").placeholder = localText("До", "Max");
  showBounds();
  updateCount();
}

function updateCount() {
  const n = [...checks()].filter((input) => input.checked).length;
  $("fitCount").textContent = smart() ? String(n) : n + " / 5";
}

function mountRules(header, settings) {
  const rule = document.createElement("select");
  rule.id = "fitRule";
  rule.append(new Option("", "fixed"), new Option("", "allowed"), new Option("", "required"));
  rule.onchange = syncRules;
  header.prepend(rule);
  const bounds = document.createElement("details");
  bounds.id = "fitBounds";
  bounds.innerHTML =
    '<summary></summary><select id="fitBoundField"></select><div><input id="fitLower" type="number" step="any"><input id="fitUpper" type="number" step="any"></div>';
  settings.append(bounds);
  bounds.querySelector("select").onchange = showBounds;
  bounds.addEventListener("input", (event) => {
    if (event.target.tagName !== "INPUT") return;
    const pair = [$("fitLower"), $("fitUpper")];
    const record = (rules[val("fitBoundField")] ??= {});
    record.bounds = pair.some((el) => el.value) ? pair.map((el) => el.valueAsNumber) : null;
  });
  $("fitChecks").addEventListener("change", ({ target }) => {
    if (!smart()) return;
    const record = (rules[target.value] ??= {});
    record[rule.value] = target.checked;
    updateCount();
  });
  $("fitChecks").addEventListener("nrv:fit-rendered", syncRules);
}

export { constraints, mountRules, restoreRules, syncRules, smart, updateCount };
