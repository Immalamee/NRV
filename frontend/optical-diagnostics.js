import { state } from "./core/state.js";
import { $ } from "./core/controls.js";
import { api } from "./core/api.js";
import { localText, tr } from "./core/language.js";
import { exportActiveChartPng, exportActiveChartSvg, exportChartTable } from "./charts/export.js";
import { drawLinearSeries } from "./charts/series.js";

let syncOpticalDiagnostics;

function initOpticalDiagnostics() {
  const dialog = $("opticalDiagnosticDialog");
  const title = $("opticalDiagnosticTitle");
  const chart = $("opticalDiagnosticChart");
  const status = $("opticalDiagnosticStatus");
  const downloads = $("opticalDiagnosticDownloads");
  const stage = $("opticalWaveStage");
  const level = $("opticalWaveL");
  const sources = new WeakMap();
  let result, mode, controller, source;
  const selected = new Map();
  const text = localText;
  const colors = ["#22534a", "#356aa0", "#a24e3d", "#815792", "#796017"];

  function message(value) {
    status.hidden = !value;
    status.textContent = value;
  }

  function unavailable(kind, current = state.opticalResult) {
    if (!current || current === state.staleOpticalResult) {
      return text("Выполните расчёт для текущих условий.", "Calculate the current conditions first.");
    }
    const meta = current.solver_meta;
    const spin = meta?.native_requested_input?.potential?.spin2;
    if (meta?.backend_id !== "nrv_original" || spin == null) {
      return text("Нужен результат NRV1 (OpticMod).", "A result from NRV1 (OpticMod) is required.");
    }
    if (kind === "wave") {
      if (spin !== 0)
        return text(
          "Парциальные волны доступны при нулевом спине.",
          "Partial waves are available at spin zero.",
        );
      if (!waveSource(meta))
        return text(
          "В этом результате нет источника парциальных волн.",
          "This result has no partial-wave source.",
        );
    } else {
      if (spin === 0)
        return text(
          "Поляризация показывается при ненулевом спине.",
          "Polarization is shown for nonzero spin.",
        );
      if (!polarizationSeries(current).length)
        return text("В этом результате нет ряда поляризации.", "This result has no polarization data.");
    }
    return "";
  }

  function waveSource(meta) {
    if (meta?.backend_id !== "nrv_original" || meta.native_requested_input?.potential?.spin2 !== 0)
      return null;
    if (meta.fit_mode === "legacy") {
      return meta.partial_wave_request ? { request: meta.partial_wave_request } : null;
    }
    const id = meta.native_calls?.[0]?.call_id;
    return /^NRV-[a-f0-9]{32}$/.test(id || "") ? { id } : null;
  }

  function polarizationSeries(current) {
    const s = current?.series;
    if (!s?.angles_deg?.length) return [];
    return ["before", "after"].flatMap((part, index) => {
      const values = index ? s.polarization_after : s.polarization;
      return values?.length === s.angles_deg.length && values.every(Number.isFinite)
        ? [
            {
              part,
              r: s.angles_deg,
              y: values,
              label: tr("optical_diagnostic_" + part),
              color: colors[index],
            },
          ]
        : [];
    });
  }

  function plot() {
    if (!dialog.open || !result || result !== state.opticalResult || result === state.staleOpticalResult)
      return;
    const polarization = mode === "polarization";
    const series = polarization
      ? polarizationSeries(result).filter(
          (row) =>
            $(row.part === "before" ? "opticalPolarizationBefore" : "opticalPolarizationAfter").checked,
        )
      : [...selected].flatMap(([l, wave], index) => {
          const color = colors[index % colors.length];
          return [
            $("opticalWaveReal").checked && {
              r: wave.radius_fm,
              y: wave.real,
              color,
              label: "Re · L = " + l,
            },
            $("opticalWaveImag").checked && {
              r: wave.radius_fm,
              y: wave.imaginary,
              color,
              label: "Im · L = " + l,
              dash: "8 4",
            },
          ].filter(Boolean);
        });
    chart.hidden = series.length === 0;
    downloads.hidden = chart.hidden;
    if (series.length) {
      drawLinearSeries(
        chart.id,
        series,
        polarization ? "θ (CM), °" : text("r, фм", "r, fm"),
        polarization ? tr("elastic_polarization") : "ψ(k,r)",
        {
          optical: true,
          radiusX: !polarization,
          xTicks: polarization ? [0, 30, 60, 90, 120, 150, 180] : undefined,
        },
      );
    } else {
      chart.replaceChildren();
    }
  }

  function setBusy(busy) {
    stage.disabled = busy;
    const unavailable = busy || !level.options.length;
    level.disabled = unavailable;
    $("opticalWaveReplace").disabled = unavailable;
    $("opticalWaveAdd").disabled = unavailable;
  }

  async function loadStage() {
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    const part = stage.value;
    const meta = part === "after" ? result.solver_meta_after : result.solver_meta;
    selected.clear();
    source = null;
    level.replaceChildren();
    setBusy(true);
    plot();
    message(text("Загружаем волны…", "Loading partial waves…"));
    try {
      let stages = sources.get(result);
      if (!stages) {
        stages = new Map();
        sources.set(result, stages);
      }
      source = stages.get(part);
      if (!source) {
        const spec = waveSource(meta);
        let id = spec.id;
        if (spec.request) {
          const run = await api("/original/partial", {
            method: "POST",
            signal,
            body: JSON.stringify({ ...spec.request, wavefunctions: { partial_l: [0] } }),
          });
          id = run.call_id;
        }
        const path = "/original/calls/" + encodeURIComponent(id) + "/partial";
        const { available_l: levels } = await api(path, { signal });
        if (signal.aborted) return;
        source = { path, levels, waves: new Map() };
        stages.set(part, source);
      }
      for (const l of source.levels) level.add(new Option(String(l), String(l)));
      if (level.options.length) await showWave(false, signal);
      else
        message(
          text(
            "Для этого расчёта нет файлов парциальных волн.",
            "This calculation has no partial-wave files.",
          ),
        );
    } catch {
      if (!signal.aborted)
        message(
          text("Не удалось загрузить волны для этого расчёта.", "Could not load waves for this calculation."),
        );
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  async function showWave(add, signal = controller?.signal) {
    if (!source || !level.options.length || signal?.aborted) return;
    const l = Number(level.value),
      current = source;
    setBusy(true);
    message(text("Загружаем волну…", "Loading the wave…"));
    try {
      if (!current.waves.has(l)) {
        const wave = await api(current.path + "?l=" + l, { signal });
        if (signal?.aborted) return;
        current.waves.set(l, wave);
      }
      if (!add) selected.clear();
      selected.set(l, current.waves.get(l));
      message("");
      plot();
    } catch {
      if (!signal?.aborted)
        message(text("Файл выбранной волны недоступен.", "The selected wave file is unavailable."));
    } finally {
      if (!signal?.aborted) setBusy(false);
    }
  }

  function open(kind, trigger) {
    result = state.opticalResult;
    mode = kind;
    const error = unavailable(kind, result);
    title.textContent = tr(kind === "wave" ? "partial_waves" : "elastic_polarization");
    $("opticalWaveControls").hidden = !!error || kind !== "wave";
    $("opticalPolarizationControls").hidden = !!error || kind !== "polarization";
    chart.hidden = downloads.hidden = true;
    chart.replaceChildren();
    dialog.returnFocus = trigger;
    message(error);
    dialog.showModal();
    if (error) return;
    if (kind === "wave") {
      stage.value = "before";
      $("opticalWaveStageLabel").hidden = !waveSource(result.solver_meta_after);
      $("opticalWaveReal").checked = $("opticalWaveImag").checked = true;
      void loadStage();
    } else {
      const before = $("opticalPolarizationBefore"),
        after = $("opticalPolarizationAfter");
      const enabled = polarizationSeries(result).map((row) => row.part);
      before.disabled = !enabled.includes("before");
      after.disabled = !enabled.includes("after");
      before.checked = !before.disabled;
      after.checked = before.disabled && !after.disabled;
      plot();
    }
  }

  for (const [id, kind] of [
    ["partialWaveButton", "wave"],
    ["polarizationButton", "polarization"],
  ]) {
    $(id).addEventListener("click", () => open(kind, $(id)));
  }
  downloads.addEventListener("click", (event) => {
    const format = event.target.closest("button[data-format]")?.dataset.format;
    if (!format || downloads.hidden || result !== state.opticalResult || result === state.staleOpticalResult)
      return;
    if (format === "png") exportActiveChartPng(chart.id);
    else if (format === "svg") exportActiveChartSvg(chart.id);
    else exportChartTable(chart.id, format);
  });
  stage.addEventListener("change", () => void loadStage());
  $("opticalWaveReplace").addEventListener("click", () => void showWave(false));
  $("opticalWaveAdd").addEventListener("click", () => void showWave(true));
  for (const id of [
    "opticalWaveReal",
    "opticalWaveImag",
    "opticalPolarizationBefore",
    "opticalPolarizationAfter",
  ]) {
    $(id).addEventListener("change", plot);
  }
  dialog.addEventListener("close", () => {
    controller?.abort();
    controller = null;
    source = result = null;
    selected.clear();
    dialog.returnFocus?.focus({ preventScroll: true });
  });
  window.addEventListener("resize", plot);
  syncOpticalDiagnostics = () => {
    $("partialWaveButton").title = unavailable("wave");
    $("polarizationButton").title = unavailable("polarization");
    if (dialog.open && (!result || result !== state.opticalResult || result === state.staleOpticalResult))
      dialog.close();
  };
  syncOpticalDiagnostics();
}

export { initOpticalDiagnostics, syncOpticalDiagnostics };
