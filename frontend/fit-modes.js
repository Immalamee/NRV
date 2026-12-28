import { focusOpticalField } from "./elastic-template.js";
import { renderFitChecks } from "./optical/parameters.js";
import { constraints, restoreRules, syncRules } from "./optical/constraints.js";
import { state, serverSession } from "./core/state.js";
import { num, setOpticalField, toast, val } from "./core/controls.js";
import { api } from "./core/api.js";
import { downloadBlob } from "./charts/export.js";
import { opticalNumber } from "./charts/axes.js";
import { datasetById } from "./experiments/datasets.js";
import { renderSelectedDatasetCharts } from "./experiments/workspace.js";
import { renderSolverComparison } from "./optical/workflow.js";
import { selectedCalculator } from "./optical/calculators.js";
import { syncOpticalDiagnostics } from "./optical-diagnostics.js";

const fitModes = (() => {
  const get = (id) => document.getElementById(id);
  const label = (ru, en) => (state.lang === "ru" ? ru : en);
  let previous,
    previousSolver,
    revision = 0;
  const driftBySolver = new Map();
  const fields = ["fitSteps", "fitStop", "legacyFitSteps", "legacyFitAccuracy", "fitCalls"];

  function settings() {
    return Object.fromEntries(fields.filter(get).map((k) => [k, get(k).value]));
  }
  function sync() {
    const engine = get("fitEngine");
    if (!engine) return;
    const solver = get("solverMode").value;
    const native = solver === "nrv_original";
    const old = engine.querySelector('[value="nrv_ai"]');
    old.hidden = old.disabled = native;
    if (native && (!engine.value || engine.value === "nrv_ai")) {
      engine.selectedIndex = -1;
      toast(
        label(
          "Прежний метод недоступен. Выберите Standard или Smart Fit",
          "Previous method unavailable. Select Standard or Smart Fit",
        ),
      );
    }
    const smart = engine.value === "smart";
    const standard = engine.querySelector('[value="nrv_legacy"]');
    if (native) standard.textContent = "Standard";
    get("optical").classList.toggle("opticmod", native);
    const drift = get("fitLimitDrift");
    if (drift && solver !== previousSolver) {
      if (previousSolver) driftBySolver.set(previousSolver, drift.checked);
      drift.checked = driftBySolver.get(solver) ?? solver !== "nrv_original";
      get("fitDrift").disabled = !drift.checked;
      previousSolver = solver;
    }
    const key = serverSession + "nrv.fit." + solver + "." + engine.value;
    if (previous !== key) {
      try {
        if (previous) localStorage.setItem(previous, JSON.stringify(settings()));
        const saved = JSON.parse(localStorage.getItem(key) || "{}");
        for (const k of fields) if (get(k) && saved[k] != null) get(k).value = saved[k];
      } catch (error) {
        console.debug("Чтение параметров подгонки", error);
      }
      previous = key;
    }
    const calls = get("fitCalls");
    if (calls) {
      calls.parentElement.hidden = !smart || native;
      calls.parentElement.firstChild.textContent = label("Вызовы решателя", "Solver calls");
    }
    get("optical").classList.toggle("smart-fit", smart);
    const agent = get("agentParameterControl")?.closest("label");
    if (agent) agent.hidden = smart;
    syncRules();
  }
  function init() {
    const engine = get("fitEngine");
    if (!engine || engine.dataset.modes) return;
    engine.dataset.modes = "1";
    engine.addEventListener("change", () => {
      sync();
      if (get("solverMode").value === "nrv_original" && state.opticalResult?.smart_fit) return;
      state.opticalResult = null;
      get("opticalStale")?.remove();
      renderSolverComparison(null);
      renderSelectedDatasetCharts(datasetById(val("wsDataset")));
      syncOpticalDiagnostics?.();
    });
    get("optical").addEventListener("input", () => {
      revision++;
      get("fitProtocol")?.remove();
    });
    window.addEventListener("pagehide", () => {
      try {
        if (previous) localStorage.setItem(previous, JSON.stringify(settings()));
      } catch (error) {
        console.debug("Запись параметров подгонки", error);
      }
    });
  }
  function mount(footer) {
    const calls = document.createElement("label");
    calls.className = "fit-budget";
    calls.innerHTML = '<span></span><input type="number" id="fitCalls" min="1" step="1" value="250">';
    footer.append(calls);
    new MutationObserver(sync).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["lang"],
    });
    sync();
  }
  function restore(input) {
    if (!input?.fit_engine) return;
    get("fitEngine").value = input.fit_strategy === "smart" ? "smart" : input.fit_engine;
    sync();
    if (input.fit_budget_calls && get("fitCalls")) get("fitCalls").value = input.fit_budget_calls;
  }
  function restoreProfile(input) {
    if (Array.isArray(input.fit_parameters)) renderFitChecks(input.fit_parameters);
    restore(input);
    if (input.legacy_fit_accuracy != null) setOpticalField("legacyFitAccuracy", input.legacy_fit_accuracy);
    if (input.legacy_fit_steps != null) setOpticalField("legacyFitSteps", input.legacy_fit_steps);
    restoreRules(input);
  }
  function options(fit, manual = false) {
    const value = get("fitEngine").value;
    if (manual && get("solverMode").value === "nrv_original" && fit) {
      if (!["nrv_legacy", "smart"].includes(value))
        throw Error(label("Выберите Standard или Smart Fit", "Select Standard or Smart Fit"));
      const smart = value === "smart";
      return {
        fit_engine: smart ? "nrv_ai" : "nrv_legacy",
        fit_strategy: smart ? "smart" : "standard",
        fit_kernel: "smart_fit_rc",
        legacy_fit_steps: num("legacyFitSteps"),
        legacy_fit_accuracy: num("legacyFitAccuracy"),
        series_locale: state.lang,
        ...(smart ? constraints() : {}),
      };
    }
    if (value === "smart") {
      if (!fit) return { fit_engine: "nrv_ai" };
      const budget = get("fitCalls").valueAsNumber;
      if (!Number.isSafeInteger(budget) || budget < 1) {
        focusOpticalField(get("fitCalls"));
        throw Error(label("Укажите целое число вызовов", "Enter a positive call budget"));
      }
      return {
        fit_engine: "nrv_ai",
        fit_strategy: "smart",
        fit_kernel: "scipy_trf",
        fit_budget_calls: budget,
      };
    }
    if (value === "nrv_ai") return { fit_engine: value };
    const external = Boolean(selectedCalculator());
    const config = { fit_engine: "nrv_legacy" };
    if (!external)
      Object.assign(config, {
        legacy_fit_steps: num("legacyFitSteps"),
        legacy_fit_accuracy: num("legacyFitAccuracy"),
      });
    if (fit)
      Object.assign(config, {
        fit_strategy: "standard",
        fit_kernel: external ? "portable_standard" : "native_legacy",
      });
    return config;
  }
  function busy(on) {
    const nodes = document.querySelectorAll(
      "#optical input:not([type=file]),#optical select,#addCalculator,#clearDataset,#optical .es-spin-choices button,#optical .es-integration button,#optical [data-click='clearWorkspaceDataset']",
    );
    for (const node of nodes) {
      if (serverSession && node.matches("#wsEnergy,#wsProjectile,#wsTarget,#wsEnergyFrame")) continue;
      if (on && !node.disabled) {
        node.dataset.fitLocked = "1";
        node.disabled = true;
      }
      if (!on && node.dataset.fitLocked) {
        delete node.dataset.fitLocked;
        node.disabled = false;
      }
    }
  }
  function exportRows(session, rows) {
    const keys = [
      "session_id",
      "action_id",
      "group",
      "predicted",
      "actual",
      "chi2",
      "calls",
      "local_accepted",
      "final_accepted",
      "solver_calls",
    ];
    const quote = (value) => '"' + String(value ?? "").replaceAll('"', '""') + '"';
    const csv = [keys.join(","), ...rows.map((row) => [session, ...row].map(quote).join(","))].join("\r\n");
    downloadBlob(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }), "fit-" + session + ".csv");
  }
  async function report(result) {
    const seq = ++revision;
    get("fitProtocol")?.remove();
    const id = result.fit_session_id;
    if (!id || result.smart_fit) return;
    const smart = result.fit_configuration?.fit_strategy === "smart";
    const mode = smart
      ? "Smart Fit"
      : result.fit_configuration?.fit_strategy === "standard"
        ? "Standard Fit"
        : "NRV-AI";
    let events;
    try {
      events = await api("/optical/fit-sessions/" + encodeURIComponent(id));
    } catch (e) {
      if (seq === revision) toast(e.message);
      return;
    }
    if (seq !== revision) return;
    const final = events.find((e) => e.event_type === "verification_finished")?.payload;
    const usage = result.fit_usage || events.at(-1)?.payload.usage;
    const accepted = final?.accepted ?? result.fit_accepted ?? result.fit?.accepted;
    const q = (accepted ? final?.after : final?.before)?.chi2_per_point;
    const box = document.createElement("details");
    box.id = "fitProtocol";
    const head = document.createElement("summary");
    const status = accepted
      ? label("принято", "accepted")
      : !final?.points?.length
        ? label("нет данных", "no data")
        : label("сохранён старт", "start retained");
    head.textContent = mode + " - " + status;
    const stats = document.createElement("p");
    stats.textContent =
      (Number.isFinite(q) ? "χ²/N " + opticalNumber(q) + ", " : "") +
      label("вызовов ", "solver calls ") +
      (usage?.spent ?? "-") +
      (usage?.limit ? " / " + usage.limit : "");
    box.append(head, stats);
    const rows = [];
    const grid = document.createElement("div");
    grid.className = "fit-attempts";
    function cell(text) {
      const node = document.createElement("span");
      node.textContent = text;
      grid.append(node);
    }
    const actions = events.filter((e) => e.event_type === "action_selected");
    if (actions.length) {
      if (smart) {
        const note = document.createElement("p");
        note.textContent = label(
          "Приоритет по ожидаемому снижению ошибки на вызов решателя",
          "Ranked by predicted error reduction per solver call",
        );
        box.append(note);
      }
      cell(label("Параметры", "Parameters"));
      cell(label("Прогноз", "Forecast"));
      cell(label("Снижение", "Reduction"));
      cell(label("Решение", "Decision"));
    }
    const deferred = new Set();
    for (const event of actions) {
      const a = event.payload;
      const b = events.find(
        (e) => e.event_type === "action_evaluated" && e.action_id === event.action_id,
      )?.payload;
      const group = (a.choice || []).join(", ");
      const gain =
        Number.isFinite(a.features?.objective) && Number.isFinite(b?.objective)
          ? a.features.objective - b.objective
          : null;
      const action = !b
        ? label("прервано", "interrupted")
        : b.accepted
          ? label("принято локально", "locally accepted")
          : label("отклонено", "rejected");
      cell(group || "-");
      cell(Number.isFinite(a.score) ? opticalNumber(a.score) : "-");
      cell(gain == null ? "-" : opticalNumber(gain));
      cell(action);
      for (const name of Object.keys(a.excluded || {})) deferred.add(name);
      rows.push([
        event.action_id,
        group,
        a.score,
        gain,
        b?.chi2,
        b?.calls,
        b?.accepted,
        accepted,
        usage?.spent,
      ]);
    }
    box.append(grid);
    if (deferred.size) {
      const note = document.createElement("p");
      note.textContent = label("Отложены ", "Deferred ") + [...deferred].join(", ");
      box.append(note);
    }
    if (!rows.length) rows.push([null, null, null, null, null, null, null, accepted, usage?.spent]);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label("Скачать CSV", "Download CSV");
    button.onclick = () => exportRows(id, rows);
    box.append(button);
    get("opticalResults").prepend(box);
  }
  return { init, mount, sync, busy, restore, restoreProfile, options, report };
})();

export { fitModes };
