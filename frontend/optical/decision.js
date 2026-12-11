import { state } from "../core/state.js";
import { $, esc } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { opticalNumber } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import { comparisonPointErrors } from "./request.js";
import { fitOutcomeStatus, fitProbeEvidenceText, ompSelectionReason } from "../hub/fit-summary.js";

function opticalObservableLabel(observable) {
  if (observable === "ratio_to_mott") return "dσ/dσM";
  if (observable === "ratio_to_rutherford") return "dσ/dσR";
  if (observable === "unknown_dimensionless") return "dσ (ratio)";
  return "dσ/dΩ, mb/sr";
}

function physicalDecisionHtml(decision, omp, { full = false } = {}) {
  if (!decision) return "";
  const reasons = {
    wins_final_comparison: [
      "Улучшение согласия с данными подтверждено на общей расчётной сетке.",
      "Improved agreement with the measurements was confirmed on a common computational grid.",
    ],
    baseline_not_verified: [
      "Исходный расчёт требует численной или физической проверки",
      "Baseline requires numerical or physical review",
    ],
    no_fit_beats_baseline: [
      "Ни один прошедший проверку фит не улучшил исходную кривую",
      "No verified fit improved on the baseline",
    ],
    no_eligible_local_fit: [
      "Нет попыток, прошедших локальные проверки",
      "No attempt passed the local checks",
    ],
    no_compatible_dataset: ["Нет совместимого набора", "No compatible dataset"],
    fit_not_requested: ["Подгонка отключена", "Fitting is disabled"],
    all_fit_attempts_failed: ["Попытки завершились ошибкой", "Fit attempts failed"],
    verification_incomplete_or_unstable: [
      "Контроль не завершён или результат чувствителен к сетке либо весам",
      "Verification is incomplete or sensitive to grids or weights",
    ],
    common_refinement_unavailable: [
      "Уточнение общей сетки недоступно",
      "Common-grid refinement is unavailable",
    ],
  };
  const explanations = {
    insufficient_data: [
      "Данных для физической интерпретации недостаточно",
      "Insufficient data for physical attribution",
    ],
    possible: ["Физическая интерпретация остаётся гипотезой", "Physical attribution remains tentative"],
    not_separable: ["Не удалось разделить вклады", "Contributions could not be separated"],
    confirmed_probe: [
      "Подтверждено пробным расчётом при фиксированных остальных параметрах",
      "Confirmed by a probe with other parameters fixed",
    ],
  };
  const label = (dict, key) => (dict[key] ? localText(...dict[key]) : "");
  const row = (ru, en, value) =>
    value ? "<div><dt>" + esc(localText(ru, en)) + "</dt><dd>" + esc(value) + "</dd></div>" : "";
  const status = fitOutcomeStatus({ decision });
  const explanation = decision.explanation;
  const physicalReason =
    (explanation?.status === "confirmed_probe"
      ? fitProbeEvidenceText(explanation.confirmed?.map(({ parameter }) => parameter))
      : "") ||
    label(explanations, explanation?.status) ||
    (decision.status === "fit_skipped" ? "" : tr("decision_the_physical_basis_for_the_parameter"));
  const ompText = [
    omp?.source?.name || decision.baseline_id,
    ompSelectionReason(omp?.reason, omp?.usable, decision.baseline_quality?.available),
  ]
    .filter(Boolean)
    .join(". ");
  const decisionText = [status, label(reasons, decision.reason)].filter(Boolean).join(". ");
  const context = decision.context || decision.measurement;
  const energy =
    context?.energy_mev == null
      ? ""
      : context.energy_mev +
        " " +
        (context.energy_frame === "per_nucleon" ? tr("decision_mev_nucleon") : tr("hub_research_mev")) +
        (context.energy_frame && context.energy_frame !== "per_nucleon"
          ? " " + context.energy_frame.toUpperCase()
          : "");
  const size = decision.comparison_points?.length;
  const sections = full
    ? '<dl class="fit-decision-details">' +
      row("Обоснование выбора ОМП", "Basis for OMP selection", ompText) +
      row("Обоснование варьирования параметров", "Basis for parameter variation", physicalReason) +
      row("Решение по результатам подгонки", "Fit decision", decisionText) +
      "</dl>"
    : "";
  const counts = [
    energy,
    size == null ? "" : size + " " + tr("decision_points"),
    decision.fallback_points > 0 ? decision.fallback_points + " " + tr("decision_with_8_fallback") : "",
    decision.native_calls == null ? "" : decision.native_calls + " " + tr("decision_opticmod_calls"),
    decision.elapsed_seconds == null ? "" : opticalNumber(decision.elapsed_seconds) + " " + tr("decision_s"),
  ].filter(Boolean);
  const requested = decision.requested;
  const requestEnergy =
    requested?.energy_mev == null
      ? ""
      : requested.energy_mev +
        " " +
        (requested.energy_frame === "per_nucleon"
          ? tr("decision_mev_nucleon")
          : tr("hub_research_mev") + " " + String(requested.energy_frame || "").toUpperCase());
  const prediction =
    decision.requested_baseline && full
      ? `<details><summary>${esc(
          decision.prediction
            ? tr("decision_prediction_at_the_requested_energy")
            : tr("decision_baseline_at_the_requested_energy"),
        )}, ${esc(requestEnergy)}</summary>
      <div class="chart" id="physicalFitPredictionChart"></div></details>`
      : "";
  const evidence = full
    ? `<details><summary>${esc(tr("decision_protocol_alternatives_and_probes"))}</summary>
      ${physicalOmpAlternativesHtml(omp)}${physicalProbeDetailsHtml(decision)}
      <details><summary>${esc(tr("decision_full_protocol_data"))}</summary>` +
      `<pre>${esc(JSON.stringify({ omp, decision }, null, 2))}</pre></details></details>`
    : "";
  const metrics = counts.length ? "<small>" + esc(counts.join(", ")) + "</small>" : "";
  const content = full
    ? sections + metrics + prediction + evidence
    : '<button type="button" data-click="openPhysicalFitProtocol">' +
      esc(tr("decision_open_protocol")) +
      "</button>" +
      metrics;
  return (
    '<section class="physical-fit-decision' +
    (full ? "" : " fit-protocol-link") +
    '">' +
    content +
    "</section>"
  );
}

function physicalOmpAlternativesHtml(omp) {
  if (!omp?.alternatives?.length) return "";
  const comparison = {
    close: ["Близкие кривые", "Close curves"],
    limited_close: ["Близки при ограниченных данных", "Close with limited data"],
    distinct: ["Различимые кривые", "Distinct curves"],
    limited_distinct: ["Различаются при ограниченных данных", "Distinct with limited data"],
    incomparable: ["Сравнение недоступно", "Comparison unavailable"],
  };
  const rows = omp.alternatives
    .map((item) => {
      const status = item.same_effective_input
        ? tr("decision_same_calculation_input")
        : comparison[item.comparison?.classification]
          ? localText(...comparison[item.comparison.classification])
          : "-";
      const scope =
        item.scope?.applicability_match === "declared_range"
          ? tr("decision_in_declared_scope")
          : item.scope?.applicability_match
            ? tr("decision_scope_needs_review")
            : "-";
      return (
        `<tr><td>${esc(item.source?.name || item.candidate_id)}</td>` +
        `<td>${esc(status)}</td><td>${esc(scope)}</td>
      <td>${esc(opticalNumber(item.angle_bands?.forward?.chi2_per_point))}</td>` +
        `<td>${esc(opticalNumber(item.angle_bands?.backward?.chi2_per_point))}</td></tr>`
      );
    })
    .join("");
  return `<div class="physical-fit-table"><table><thead><tr>
    <th>${esc(tr("decision_alternative_omp"))}</th><th>${esc(tr("decision_comparison"))}</th>
    <th>${esc(tr("decision_applicability"))}</th><th>χ²/N, ${esc(tr("decision_forward"))}</th><th>χ²/N, ${esc(tr("decision_backward"))}</th>
    </tr></thead><tbody>${rows}</tbody></table></div>`;
}

function openPhysicalFitProtocol() {
  const result = state.opticalResult;
  if (!result?.physical_fit_decision) return;
  let dialog = $("physicalFitDialog");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "physicalFitDialog";
    dialog.className = "physical-fit-dialog";
    dialog.setAttribute("aria-labelledby", "physicalFitTitle");
    document.body.append(dialog);
  }
  const close = tr("controls_close");
  dialog.innerHTML =
    `<div class="panel-head"><h2 id="physicalFitTitle">${esc(tr("decision_fit_protocol"))}</h2>
    <form method="dialog"><button autofocus>${esc(close)}</button></form></div>` +
    physicalDecisionHtml(result.physical_fit_decision, result.physical_omp_decision, { full: true });
  dialog.showModal();
  bindPhysicalFitProbeChart(result.physical_fit_decision);
}

function physicalProbeDetailsHtml(decision) {
  const feature = decision.explanation?.features?.[0];
  if (!feature) return "";
  const probes = (decision.explanation.probes || []).filter((probe) => probe.status === "calculated");
  const rows = probes
    .map(
      (probe) =>
        "<tr><td>" +
        esc(probe.parameter) +
        "</td><td>" +
        esc(probe.kind === "revert" ? tr("decision_revert") : probe.kind === "positive" ? "+" : "−") +
        "</td><td>" +
        esc(opticalNumber(probe.effective) + " " + probe.unit) +
        "</td><td>" +
        esc(opticalNumber(probe.metrics.minimum_offset_deg)) +
        "</td><td>" +
        esc(opticalNumber(probe.metrics.log_contrast)) +
        "</td></tr>",
    )
    .join("");
  return (
    '<div class="chart" id="physicalFitProbeChart"></div><p>' +
    esc(tr("decision_measured_structure_interval")) +
    ", " +
    esc(feature.angle_interval_deg.join("-")) +
    "°</p>" +
    (rows
      ? "<table><thead><tr><th>" +
        esc(tr("decision_parameter")) +
        "</th><th>" +
        esc(tr("decision_probe")) +
        "</th><th>" +
        esc(tr("decision_value")) +
        "</th><th>" +
        esc(tr("decision_shift")) +
        "</th><th>" +
        esc(tr("decision_log_contrast")) +
        "</th></tr></thead><tbody>" +
        rows +
        "</tbody></table>"
      : "")
  );
}

function bindPhysicalFitProbeChart(decision) {
  const predictionChart = $("physicalFitPredictionChart");
  if (predictionChart) {
    const card = predictionChart.closest("details");
    const before = decision.requested_baseline,
      after = decision.prediction?.series;
    card.addEventListener("toggle", () => {
      if (!card.open || predictionChart.querySelector("svg")) return;
      drawCrossSection(
        predictionChart.id,
        before.angles_deg,
        [],
        [],
        before.calculated_before,
        after?.calculated_before || [],
        {
          yLabel: opticalObservableLabel(before.observable),
          beforeLabel: tr("decision_baseline"),
          afterLabel: tr("decision_prediction"),
        },
      );
    });
  }
  const chart = $("physicalFitProbeChart");
  const curves = decision?.explanation?.curves;
  if (!chart || !curves) return;
  const details = chart.closest("details");
  const probe = decision.explanation.probes?.find(
    (item) => item.kind === "revert" && item.status === "calculated",
  );
  const draw = () => {
    if (!details.open || chart.querySelector("svg")) return;
    const values = probe?.curve_at_experiment || curves.baseline;
    const errors =
      curves.experimental_uncertainty || comparisonPointErrors(decision.comparison_points, curves.angles_deg);
    drawCrossSection(chart.id, curves.angles_deg, curves.experiment, errors, values, curves.fit, {
      yLabel: decision.context?.units,
      beforeLabel: probe ? tr("decision_revert_2") + probe.parameter : tr("decision_baseline"),
    });
  };
  details.addEventListener("toggle", draw);
  draw();
}

export { openPhysicalFitProtocol, opticalObservableLabel, physicalDecisionHtml };
