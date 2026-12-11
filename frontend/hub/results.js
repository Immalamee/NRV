import { esc } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { scientificLabel } from "../charts/interaction.js";
import { hubResultEnergy } from "./plan-data.js";
import {
  experimentDescriptionHtml,
  fitParameterDescription,
  hubPlanFitComment,
  hubPlanFitSentence,
  opticalOutcomeHtml,
} from "./fit-summary.js";

function hubPotentialDisplayName(name) {
  return name?.replace(/\s+(?:proton|neutron)\s+OMP$/i, "");
}

function hubPlanResultHtml(message) {
  const results = message.planOutcomes || [];
  // В старых диалогах статус подбора и проверки кандидатов хранятся отдельно
  const fitRows = results.length ? results.filter((row) => row.action === "fit") : message.planFits || [];
  const recorded = fitRows.filter((fit) => fit.outcome);
  const fits = fitRows
    .filter((fit) => !fit.outcome)
    .map((fit) => ({
      sentence: hubPlanFitSentence(fit),
      comment: hubPlanFitComment(fit),
      parameters: fit.parameters,
      experiment: fit.experiment,
    }))
    .filter((fit) => fit.sentence || fit.comment);
  const selected = results.filter(
    (row) => row.status === "completed" && row.potential && (row.action !== "fit" || row.accepted === true),
  );
  const separate = selected.filter(
    (row) =>
      !recorded.some(
        (fit) =>
          fit.branch === row.branch &&
          fit.energy === row.energy &&
          fit.frame === row.frame &&
          fit.outcome.hasCurve &&
          [fit.outcome.initialPotential, fit.outcome.potential].includes(row.potential),
      ),
  );
  const names = [...new Set(separate.map((row) => hubPotentialDisplayName(row.potential)))];
  const summary = [];
  const singleCalculation = separate.length === 1 && separate[0].action === "calculate" ? separate[0] : null;
  if (singleCalculation) {
    const energy = hubResultEnergy(singleCalculation.energy, singleCalculation.frame);
    summary.push(
      localText(
        `Исходный расчёт при ${energy} выполнен с ОМП ${names[0]}.`,
        `The baseline calculation at ${energy} used the ${names[0]} OMP.`,
      ),
    );
  } else if (names.length === 1)
    summary.push(
      localText(`В расчёте использован потенциал ${names[0]}.`, `The result uses the ${names[0]} potential.`),
    );
  else if (names.length > 1)
    for (const row of separate) {
      const lane = message.plan.branches?.[(row.branch ?? 1) - 1] || message.plan;
      const reaction =
        typeof scientificLabel === "function"
          ? scientificLabel([lane.projectile, lane.target].filter(Boolean).join(" + "))
          : [lane.projectile, lane.target].filter(Boolean).join(" + ");
      const conditions = [reaction, hubResultEnergy(row.energy, row.frame)].filter(Boolean).join(", ");
      const potential = hubPotentialDisplayName(row.potential);
      summary.push(
        localText(
          `${conditions}. Использован потенциал ${potential}.`,
          `${conditions}. The ${potential} potential was used.`,
        ),
      );
    }
  const baseline = results.filter((row) => row.action === "calculate" && row.status === "completed");
  if (baseline.length === 1 && !singleCalculation) {
    const energy = hubResultEnergy(baseline[0].energy, baseline[0].frame);
    if (energy)
      summary.push(
        localText(`Расчёт выполнен при ${energy}.`, `The calculation was completed at ${energy}.`),
      );
  }
  const standaloneExperiment =
    !fits.length && !recorded.some((row) => row.experiment)
      ? experimentDescriptionHtml(baseline.find((row) => row.experiment)?.experiment)
      : "";
  const heading =
    message.planStatus === "review_baseline"
      ? tr("results_baseline_calculation")
      : tr("results_research_result");
  return summary.length || fits.length || recorded.length
    ? `<section class="hub-plan-result"><h4>${esc(heading)}</h4>
    ${[...new Set(summary)].map((line) => `<p>${esc(line)}</p>`).join("")}
    ${standaloneExperiment}
    ${recorded
      .map((row) => {
        const lane = message.plan.branches?.[(row.branch ?? 1) - 1] || message.plan;
        const reaction =
          recorded.length > 1
            ? scientificLabel([lane.projectile, lane.target].filter(Boolean).join(" + "))
            : "";
        const conditions = [reaction, row.experiment ? "" : hubResultEnergy(row.energy, row.frame)]
          .filter(Boolean)
          .join(", ");
        return `<div class="hub-plan-fit-comment">
        ${conditions ? `<p>${esc(conditions)}</p>` : ""}${experimentDescriptionHtml(row.experiment)}
        ${opticalOutcomeHtml(row.outcome)}</div>`;
      })
      .join("")}
    ${fits
      .map(
        ({ sentence, comment, parameters, experiment }) => `<div class="hub-plan-fit-comment">
      ${sentence ? `<p><strong>${esc(sentence)}</strong></p>` : ""}
      ${experimentDescriptionHtml(experiment)}${fitParameterDescription(parameters)}
      ${comment ? `<p>${esc(comment)}</p>` : ""}</div>`,
      )
      .join("")}</section>`
    : "";
}

function hubPlanMissingData(energy) {
  const label = hubResultEnergy(energy, "lab");
  return localText(
    `Для подгонки при ${label} подходящих измерений не найдено.`,
    `No suitable measurements were found for a fit at ${label}.`,
  );
}

export { hubPlanMissingData, hubPlanResultHtml, hubPotentialDisplayName };
