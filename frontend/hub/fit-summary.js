import { state } from "../core/state.js";
import { esc, localizedText } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { opticalNumber } from "../charts/axes.js";
import { datasetById } from "../experiments/datasets.js";
import { datasetSourceUrl } from "../experiments/search.js";
import { FIT_PARAMS } from "../optical/parameters.js";
import { hubExforLink, hubResultEnergy } from "./plan-data.js";
import { hubPotentialDisplayName } from "./results.js";

function describeOpticalExperiment(result, frame) {
  const input = result?.input,
    card = result?.data_card;
  if (!input || !card?.experimental_points_used) return null;
  const source = result.physical_fit_decision?.experiment_source;
  const id = card.dataset_frame_id || input.dataset_frame_id || source?.id;
  const dataset = (frame && id === frame.id ? frame : datasetById(id)) || source;
  return {
    id: dataset?.source_id || id,
    title: dataset?.title,
    energy: dataset?.energy_mev ?? input.energy_mev,
    frame: dataset?.energy_frame || input.energy_frame,
    points: card.comparison_points?.length || result.series?.experimental?.length,
    angles: card.experimental_angle_range_deg,
    url: hubExforLink(dataset?.source_url || datasetSourceUrl(dataset)),
  };
}

function experimentDescriptionHtml(experiment) {
  if (!experiment) return "";
  const { id, title, energy, frame, points, angles, url } = experiment;
  const dataset = title || id;
  const conditions = [
    hubResultEnergy(energy, frame),
    Number.isInteger(points)
      ? localText(`Число измеренных точек: ${points}`, `Measured points: ${points}`)
      : "",
    angles?.length === 2 ? `θ (CM) ${opticalNumber(angles[0])}-${opticalNumber(angles[1])}°` : "",
  ].filter(Boolean);
  return `${dataset ? `<p>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(dataset)}</a>` : esc(dataset)}</p>` : ""}
    ${conditions.length ? `<p>${esc(conditions.join(", "))}</p>` : ""}`;
}

function fitParameterRows(result) {
  const fit = result?.fit;
  return Object.entries(fit?.parameters || {}).flatMap(([key, after]) => {
    const parameter = FIT_PARAMS.find((row) => row[0] === key);
    return parameter && Number.isFinite(after)
      ? [{ key, before: fit.starting_parameters?.[key] ?? result.input?.[key], after }]
      : [];
  });
}

function fitParameterDescription(rows = []) {
  if (!rows.length) return "";
  return `<dl class="fit-parameter-description">${rows
    .map(({ key, before, after }) => {
      const parameter = FIT_PARAMS.find((row) => row[0] === key);
      if (!parameter) return "";
      const [, symbol] = parameter;
      const digits = key.includes("r0") ? 3 : 2;
      const unit =
        key.includes("r0") ||
        ["a", "imag_a", "surface_real_a", "surface_imag_a", "spin_orbit_real_a"].includes(key)
          ? tr("plan_data_fm")
          : tr("hub_research_mev");
      return `<div><dt>${esc(tr(symbol))}</dt><dd>${
        Number.isFinite(before) ? esc(opticalNumber(before, digits)) + " / " : ""
      }${esc(opticalNumber(after, digits))} ${esc(unit)}</dd></div>`;
    })
    .join("")}</dl>`;
}

function hubPlanFitSentence(fit) {
  const energy = fit.experiment ? "" : hubResultEnergy(fit.energy, fit.frame);
  const fitted = energy
    ? localText(`Подгонка к данным при ${energy}`, `The fit to measurements at ${energy}`)
    : tr("fit_summary_the_fit_to_measurements");
  if (fit.decision?.status === "review") return tr("fit_summary_the_fit_needs_researcher_review_the");
  if (fit.status === "failed" || fit.error) return tr("fit_summary_the_fit_could_not_be_completed");
  if (fit.status === "skipped" || fit.decision?.status === "fit_skipped")
    return tr("fit_summary_the_fit_was_skipped");
  if (fit.accepted === true) {
    if (fit.decision?.status === "fit_accepted" && !fit.decision.reason)
      return localText(
        `${fitted} принята. Подогнанная кривая лучше согласуется с измерениями, чем исходная.`,
        `${fitted} was accepted. The fitted curve agrees better with the measurements than the original curve.`,
      );
    return localText(`${fitted} принята.`, `${fitted} was accepted.`);
  }
  if (fit.decision?.status === "baseline_retained") return tr("fit_summary_the_original_curve_was_kept");
  return fit.accepted === false ? localText(`${fitted} не принята.`, `${fitted} was not accepted.`) : "";
}

const hubFitReasonText = {
  wins_final_comparison: [
    "Подогнанная кривая лучше согласуется с измерениями. Улучшение подтвердилось при повторном расчёте.",
    "The fitted curve agrees better with the measurements. A repeat calculation confirmed the improvement.",
  ],
  no_fit_beats_baseline: [
    "Ни одна из проверенных подгонок не улучшила согласие с измерениями настолько, чтобы заменить исходную кривую.",
    "None of the verified fits improved agreement enough to replace the original curve.",
  ],
  no_eligible_local_fit: [
    "Ни один из найденных вариантов подгонки не прошёл все проверки.",
    "None of the fitted variants passed all the checks.",
  ],
  baseline_not_verified: [
    "Сначала нужно проверить исходный расчёт. Пока сравнение с ним не даёт надёжного вывода.",
    "The original calculation needs review before it can serve as a reliable basis for comparison.",
  ],
  all_fit_attempts_failed: [
    "Ни одну из попыток подгонки не удалось завершить.",
    "None of the fit attempts completed successfully.",
  ],
  verification_incomplete_or_unstable: [
    "Проверка не подтвердила, что улучшение воспроизводится при повторном расчёте.",
    "Verification did not establish that the improvement holds up in a repeat calculation.",
  ],
  common_refinement_unavailable: [
    "Не удалось перепроверить исходную и подогнанную кривые в одинаковых условиях.",
    "The original and fitted curves could not be rechecked under the same conditions.",
  ],
  no_compatible_dataset: [
    "Подходящих измерений для подгонки не было.",
    "No suitable measurements were available for fitting.",
  ],
  legacy_accepted: [
    "По критериям сравнения подгонка улучшила согласие с измерениями и прошла проверки качества.",
    "The fit improved agreement with the measurements and passed the quality checks.",
  ],
  legacy_rejected: [
    "Ни один из проверенных вариантов не дал улучшения, достаточного для принятия подгонки.",
    "None of the checked variants met the criteria for accepting the fit.",
  ],
};

const hubFitParameterNames = {
  r0: ["радиус действительной части потенциала", "the radius of the real potential"],
  v0: ["глубина действительной части потенциала", "the depth of the real potential"],
  w0: ["глубина объёмного поглощения", "the strength of volume absorption"],
  surface_w0: ["сила поверхностного поглощения", "the strength of surface absorption"],
};

const ompSelectionReasons = {
  best_baseline_score: [
    "ОМП занял первое место в сравнении исходных расчётов с учётом применимости и численной валидации.",
    "This OMP ranked first among the baseline calculations after accounting for applicability and numerical validation.",
  ],
  scope_and_record_order: [
    "При близких кривых учтены область применимости ОМП и порядок записей в каталоге.",
    "For similar curves, the OMP scope and catalogue order were taken into account.",
  ],
  researcher_choice: ["ОМП задан исследователем.", "The OMP was specified by the researcher."],
  starting_scope: [
    "Стартовый ОМП выбран по области применимости и происхождению.",
    "The starting OMP was selected by applicability and provenance.",
  ],
};

function ompSelectionReason(reason, usable, measured) {
  if (!Object.hasOwn(ompSelectionReasons, reason)) return "";
  const text =
    reason === "best_baseline_score" && measured
      ? tr("fit_summary_this_omp_ranked_first_on_robust")
      : localText(...ompSelectionReasons[reason]);
  return usable === false
    ? text + " " + tr("fit_summary_the_baseline_calculation_requires_validation")
    : text;
}

const fitOutcomeStatuses = {
  fit_accepted: ["Подгонка принята", "Fit accepted"],
  baseline_retained: ["Подгонка отклонена", "Fit rejected"],
  review: ["Подгонка требует проверки", "Fit requires review"],
  fit_skipped: ["Подгонка пропущена", "Fit skipped"],
  failed: ["Подгонка завершилась ошибкой", "Fit failed"],
};

function fitOutcomeStatus({ decision }) {
  const label = fitOutcomeStatuses[decision?.status];
  return label ? localText(...label) : "";
}

function opticalOutcome(result, stepStatus) {
  const fit = result?.fit;
  const physical = hubFitDecisionSummary(result);
  const status =
    physical?.status ||
    (stepStatus === "skipped"
      ? "fit_skipped"
      : stepStatus === "failed"
        ? "failed"
        : fit?.accepted === true
          ? "fit_accepted"
          : fit?.success
            ? "baseline_retained"
            : fit
              ? "failed"
              : null);
  const omp = result?.physical_omp_decision;
  const potential = result?.omp_selection;
  const workflow = state.ompComparisonRun?.result === result ? state.ompComparisonRun : null;
  const legacyBaseline = result?.adaptive_trace?.find((node) => node.id === "baseline") || workflow?.baseline;
  const selectedId = legacyBaseline?.output_summary?.selected_candidate_id;
  const initial = (result?.omp_trials || workflow?.trials || []).find(
    (trial) => trial.candidate_id === selectedId,
  )?.omp_selection;
  const initialPotential = omp?.source?.name || omp?.candidate_id || initial?.name || selectedId;
  return {
    decision: status ? { ...physical, status } : null,
    accepted: status === "fit_accepted",
    initialPotential,
    potential: potential?.name || potential?.candidate_id,
    ompReason:
      omp?.reason ||
      (selectedId === "manual" ? "researcher_choice" : selectedId ? "best_baseline_score" : null),
    ompUsable: omp?.usable,
    ompMeasured:
      result?.physical_fit_decision?.baseline_quality?.available ??
      legacyBaseline?.output_summary?.quality?.available,
    ompDetail: potential?.reason,
    fitDetail: fit?.quality_decision?.reason || fit?.message,
    parameters: fitParameterRows(result),
    hasCurve: Boolean(result?.series?.calculated_before?.length),
  };
}

function opticalOutcomeHtml(outcome) {
  const status = fitOutcomeStatus(outcome);
  const initial = hubPotentialDisplayName(outcome.initialPotential);
  const potential = hubPotentialDisplayName(outcome.potential);
  const selection =
    ompSelectionReason(outcome.ompReason, outcome.ompUsable, outcome.ompMeasured) ||
    localizedText(outcome.ompDetail || "");
  const reason = hubPlanFitComment(outcome) || localizedText(outcome.fitDetail || "");
  const baseline = initial || potential;
  const chosen = baseline ? localText(`Исходный ОМП - ${baseline}.`, `Baseline OMP - ${baseline}.`) : "";
  const retained =
    outcome.hasCurve && status
      ? outcome.accepted
        ? potential && potential !== baseline
          ? localText(
              `Сохранена подогнанная кривая на основе ${potential}.`,
              `The fitted curve based on ${potential} was retained.`,
            )
          : tr("fit_summary_the_fitted_curve_was_retained")
        : tr("fit_summary_the_baseline_curve_was_retained")
      : "";
  const trialPotential =
    !outcome.accepted && initial && potential && initial !== potential
      ? localText(`Пробная подгонка выполнена с ОМП ${potential}.`, `The trial fit used ${potential}.`)
      : "";
  const parameters = outcome.parameters?.length
    ? `<div class="fit-outcome-parameters"><p class="fit-parameter-label">${esc(
        outcome.accepted ? tr("fit_summary_accepted_fit_parameters") : tr("fit_summary_trial_fit_parameters"),
      )}</p>${fitParameterDescription(outcome.parameters)}</div>`
    : "";
  if (!status && !chosen && !selection && !reason && !parameters) return "";
  return `<div class="fit-outcome"><div class="fit-outcome-report">${status ? `<p><strong>${esc(status)}</strong></p>` : ""}
    ${[chosen, selection, reason, retained, trialPotential]
      .filter(Boolean)
      .map((line) => `<p>${esc(line)}</p>`)
      .join("")}</div>${parameters}</div>`;
}

function hubFitDecisionSummary(result) {
  const decision = result?.physical_fit_decision;
  if (!decision) {
    if (!result?.adaptive_fit_trials?.length) return null;
    if (result.fit?.accepted === true) return { reason: "legacy_accepted" };
    if (result.fit?.accepted === false) return { reason: "legacy_rejected" };
    return null;
  }
  const { status, reason, explanation } = decision;
  return {
    status,
    reason: Object.hasOwn(hubFitReasonText, reason) ? reason : null,
    explanation: explanation
      ? {
          status: explanation.status,
          confirmedParameters: explanation.confirmed
            ?.map(({ parameter }) => parameter)
            .filter((key) => Object.hasOwn(hubFitParameterNames, key)),
        }
      : null,
  };
}

function fitProbeEvidenceText(keys) {
  const parameters = [...new Set(keys || [])].filter((key) => Object.hasOwn(hubFitParameterNames, key));
  if (!parameters.length) return "";
  const named = new Intl.ListFormat(state.lang === "ru" ? "ru" : "en").format(
    parameters.map((key) => localText(...hubFitParameterNames[key])),
  );
  return localText(
    `Расчёты с фиксированными остальными параметрами подтвердили вклад в описание дифракционного минимума. Вклад установлен для следующих параметров - ${named}.`,
    `Tests with the other parameters held fixed confirmed that changes in ${named} helped reproduce the measured minimum.`,
  );
}

function hubPlanFitComment(fit) {
  const decision = fit.decision;
  if (!decision) return "";
  const reason = Object.hasOwn(hubFitReasonText, decision.reason)
    ? localText(...hubFitReasonText[decision.reason])
    : "";
  if (fit.accepted !== true) return reason;
  const evidence = decision.explanation;
  let physics = "";
  if (evidence?.status === "confirmed_probe") {
    physics = fitProbeEvidenceText(evidence.confirmedParameters);
  } else if (evidence?.status === "not_separable") {
    physics = tr("fit_summary_several_parameter_changes_affect_the_curve");
  } else if (evidence?.status === "possible" || evidence?.status === "insufficient_data") {
    physics = tr("fit_summary_the_checks_did_not_establish_which");
  }
  return [reason, physics].filter(Boolean).join(" ");
}

export {
  describeOpticalExperiment,
  experimentDescriptionHtml,
  fitOutcomeStatus,
  fitParameterDescription,
  fitParameterRows,
  fitProbeEvidenceText,
  hubPlanFitComment,
  hubPlanFitSentence,
  ompSelectionReason,
  opticalOutcome,
  opticalOutcomeHtml,
};
