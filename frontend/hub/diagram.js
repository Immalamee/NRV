import { esc } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { hubOmpReason } from "./research-view.js";
import { hubPlanOmpOptions } from "../hub-research.js";
import { opticalNumber } from "../charts/axes.js";
import { scientificLabel } from "../charts/interaction.js";
import { opticalSolverLabel } from "../optical/calculators.js";
import { fittingEngineName } from "../optical/request.js";
import {
  hubPlanDataHtml,
  hubPlanEnergy,
  hubPlanNames,
  hubPlanStatusLabel,
  hubPlanStepIdentity,
  hubResultEnergy,
  hubScientificOutput,
} from "./plan-data.js";
import { hubPotentialDisplayName } from "./results.js";

function hubPlanDiagram(message, index, describeOptions) {
  const plan = message.plan;
  const stage = plan.review_stage;
  const shown =
    stage === "data"
      ? ["data"]
      : stage === "potential"
        ? ["data", "potential"]
        : stage === "baseline"
          ? ["data", "potential", "calculate"]
          : null;
  const entries = (plan.steps || [])
    .map((step, i) => ({ step, key: String(i) }))
    .filter(({ step }) => !shown || shown.includes(step.action));
  const available = entries.filter(({ step }) => step.input || step.output);
  const datasetEntry = available.find(
    ({ step }) =>
      step.action === "data" &&
      (step.output?.candidates?.some((row) => Object.hasOwn(row, "can_select")) ||
        step.output?.selected?.can_select),
  );
  const canChooseDataset = (entry) =>
    !message.planSuperseded && !message.planDismissed && !plan.branches && entry === datasetEntry;
  const datasetView = (entry) =>
    plan.standard ? { index, stepKey: entry.key, editable: canChooseDataset(entry) } : null;
  const scientificActions = ["q_value", "kinematics", "channels", "fusion"];
  const defaultAction =
    stage === "potential"
      ? "potential"
      : stage === "baseline"
        ? "calculate"
        : plan.standard && !plan.job_id
          ? "data"
          : null;
  const initial =
    available.find(({ step }) => step.action === "potential" && step.output?.failure_reason) ||
    available.find(({ step }) => step.action === defaultAction || scientificActions.includes(step.action)) ||
    (!plan.job_id && !plan.branches
      ? available.find(
          ({ step }) => step.action === "data" && step.output?.candidates?.some((row) => row.can_select),
        )
      : null);
  const active = available.find(({ key }) => key === (message.planOpenStep ?? initial?.key));
  const panelId = "hubPlanDetails" + index;
  const results = new Map((message.planStepResults || []).map((row) => [hubPlanStepIdentity(row), row]));
  const name = (action) => (hubPlanNames[action] ? localText(...hubPlanNames[action]) : action);
  const energyText = (energies, frame) =>
    [hubPlanEnergy(energies, frame), ["lab", "cm"].includes(frame) ? frame.toUpperCase() : ""]
      .filter(Boolean)
      .join(", ");
  const arrow = (conditional) =>
    '<span class="hub-plan-arrow' + (conditional ? " conditional" : "") + '" aria-hidden="true"></span>';
  const span = (text, className = "hub-plan-meta") =>
    text ? '<span class="' + className + '">' + esc(text) + "</span>" : "";
  const card = ({ step, key }) => {
    const input = step.input || {},
      out = step.output || {},
      dataset = out.selected;
    const result = results.get(hubPlanStepIdentity(step));
    const status =
      step.reason === "no_fit_data"
        ? "skipped"
        : result?.status || (out.error ? "failed" : step.output && !step.input ? "completed" : "");
    const solver = step.compare_solvers ? tr("solver_agent_compare") : opticalSolverLabel({ input });
    const energy = input.energy_mev == null ? "" : energyText([input.energy_mev], input.energy_frame);
    const detail =
      step.reason === "no_fit_data"
        ? tr("diagram_no_compatible_data")
        : dataset
          ? [
              dataset.source === "exfor_api" ? "EXFOR" : tr("results_experimental_data"),
              dataset.energy_mev == null ? "" : energyText([dataset.energy_mev], dataset.energy_frame),
            ]
              .filter(Boolean)
              .join(", ")
          : step.action === "data"
            ? tr("diagram_no_dataset_selected")
            : step.action === "fit"
              ? [input.fit_engine ? fittingEngineName(input.fit_engine) : "", energy]
                  .filter(Boolean)
                  .join(", ")
              : [
                  hubPotentialDisplayName(out.name) ||
                    (out.library_id ? "RIPL‑4 #" + out.library_id : "") ||
                    solver,
                  energy,
                ]
                  .filter(Boolean)
                  .join(", ");
    const label =
      "<strong>" +
      esc(name(step.action)) +
      "</strong>" +
      span(detail) +
      span(step.conditional ? tr("diagram_if_data_is_available") : "", "hub-plan-condition") +
      (status
        ? '<span class="hub-plan-state" data-status="' +
          esc(status) +
          '">' +
          esc(hubPlanStatusLabel(status)) +
          "</span>"
        : "");
    if (key === undefined || (!step.input && !step.output))
      return '<div class="hub-plan-card">' + label + "</div>";
    return (
      '<button type="button" class="hub-plan-card" data-hub-action="plan-step" data-plan-step="' +
      esc(key) +
      '" aria-controls="' +
      panelId +
      '" aria-expanded="' +
      (active?.key === key) +
      '">' +
      label +
      "</button>"
    );
  };
  const lane = (items, origin = "") => {
    const parts = [
      ...(origin ? [{ html: origin }] : []),
      ...items.map((entry) => ({ html: card(entry), conditional: entry.step.conditional })),
    ];
    if (!parts.length) return "";
    return (
      '<div class="hub-plan-lane' +
      (parts.length > 5 ? " long" : "") +
      '">' +
      parts.map(({ html, conditional }, i) => (i || !origin ? arrow(conditional) : "") + html).join("") +
      "</div>"
    );
  };
  const branches = plan.branches?.length ? plan.branches : [plan];
  const diagrams = branches
    .map((branch, i) => {
      const own = entries.filter(({ step }) => (step.branch ?? 1) === i + 1);
      const skipped = (plan.skipped_steps || [])
        .filter((step) => (step.branch ?? 1) === i + 1 && (!shown || shown.includes(step.action)))
        .map((step) => ({ step }));
      const energies = branch.energies || [];
      const showEnergy =
        energies.length ||
        ["elastic", "inelastic", "transfer"].includes(branch.channel) ||
        own.some(({ step }) => step.action === "kinematics");
      const reaction = [branch.projectile, branch.target].filter(Boolean).join(" + ");
      const products = branch.products?.join(" + ");
      const notation = products ? (reaction ? reaction + " / " : "") + products : reaction;
      const reactionLabel = typeof scientificLabel === "function" ? scientificLabel(notation) : notation;
      const channelLabels = {
        elastic: ["Упругое рассеяние", "Elastic scattering"],
        inelastic: ["Неупругое рассеяние", "Inelastic scattering"],
        transfer: ["Передача", "Transfer"],
      };
      const channel =
        stage === "mode"
          ? ""
          : channelLabels[branch.channel]
            ? localText(...channelLabels[branch.channel])
            : name(branch.channel);
      const frame = energies.length ? branch.frame : null;
      const frameLabel =
        frame === "lab"
          ? tr("diagram_laboratory_frame_lab")
          : frame === "cm"
            ? tr("diagram_center_of_mass_frame_cm")
            : frame === "per_nucleon"
              ? tr("diagram_energy_per_nucleon")
              : tr("diagram_specify_reference_frame");
      const proposed =
        branch.frame_proposed ?? (plan.warnings || []).includes("LAB is proposed for the entered energy.");
      const condition =
        '<div class="hub-plan-card hub-plan-origin"><strong>' +
        esc(tr("diagram_reaction_and_conditions")) +
        "</strong>" +
        span(reactionLabel || tr("diagram_specify_the_subject"), "hub-plan-reaction") +
        span(products ? "" : channel) +
        (showEnergy
          ? span(
              (branch.approximate_energy ? "≈ " : "") +
                (hubPlanEnergy(energies, branch.frame) || tr("diagram_specify_energy")),
              "hub-plan-energy",
            ) + span(frameLabel + (frame === "lab" && proposed ? ", " + tr("diagram_proposed") : ""))
          : "") +
        "</div>";
      const options = describeOptions(branch.options);
      const list = [...own, ...skipped];
      const draft =
        !list.length && branch.options?.interpret_only
          ? (branch.actions || []).map((action) => ({ step: { action } }))
          : [];
      const lanes =
        energies.length > 1 && list.some(({ step }) => step.energy != null)
          ? lane(
              list.filter(({ step }) => step.energy == null),
              condition,
            ) +
            energies
              .map((energy) => {
                const items = list.filter(({ step }) => step.energy === energy);
                return items.length
                  ? '<div class="hub-plan-branch">' +
                      span(energyText([energy], branch.frame)) +
                      lane(items) +
                      "</div>"
                  : "";
              })
              .join("")
          : lane(list.length ? list : draft, condition);
      return (
        '<div class="hub-plan-flow">' +
        lanes +
        (options ? '<p class="hub-plan-meta">' + esc(options) + "</p>" : "") +
        "</div>"
      );
    })
    .join("");
  let panel = '<div id="' + panelId + '" hidden></div>';
  if (active) {
    const { step } = active;
    const outcome = results.get(hubPlanStepIdentity(step));
    const editable =
      !message.planSuperseded &&
      !message.planDismissed &&
      (plan.execution_mode !== "semi_automatic" || !plan.job_id || message.planStatus === "review_baseline");
    const data =
      step.action === "data"
        ? hubPlanDataHtml(step.output || {}, datasetView(active))
        : scientificActions.includes(step.action) && !step.output?.error && step.output?.ok !== false
          ? hubScientificOutput(step.action, step.output)
          : "";
    const ompOptions =
      step.action === "potential"
        ? hubPlanOmpOptions(
            plan,
            step,
            active.key,
            index,
            editable && (stage === "potential" || stage === "baseline"),
          )
        : "";
    const exclusions =
      step.action === "potential" && step.output?.exclusions?.length
        ? "<details><summary>" +
          esc(tr("diagram_excluded_omps")) +
          "</summary><ul>" +
          step.output.exclusions
            .map(
              (row) =>
                "<li>" +
                esc([row.name || row.candidate_id, hubOmpReason(row.reason)].filter(Boolean).join(". ")) +
                "</li>",
            )
            .join("") +
          "</ul></details>"
        : "";
    const ompParameters =
      step.action === "potential" && step.output?.parameters
        ? '<dl class="hub-plan-values">' +
          Object.entries(step.output.parameters)
            .map(
              ([key, value]) =>
                "<div><dt>" +
                esc(key) +
                "</dt><dd>" +
                esc(opticalNumber(value)) +
                " " +
                (key === "r0" || key === "a" ? "fm" : "MeV") +
                "</dd></div>",
            )
            .join("") +
          "</dl>"
        : "";
    const energy = hubResultEnergy(step.input?.energy_mev, step.input?.energy_frame);
    const potential = hubPotentialDisplayName(step.output?.name || step.output?.preferred_omp);
    const detail = [
      step.action !== "potential" &&
        energy &&
        localText(`Энергия этого шага - ${energy}.`, `This step uses ${energy}.`),
      step.action !== "potential" &&
        potential &&
        localText(`Стартовый ОМП - ${potential}.`, `Starting OMP - ${potential}.`),
      step.action === "potential" && hubOmpReason(step.output?.failure_reason),
    ]
      .filter(Boolean)
      .map((text) => "<p>" + esc(text) + "</p>")
      .join("");
    const failed = outcome?.status === "failed" || step.output?.error || step.output?.ok === false;
    const stateText = failed
      ? tr("diagram_this_step_could_not_be_completed")
      : outcome?.status
        ? hubPlanStatusLabel(outcome.status)
        : "";
    panel =
      '<div class="hub-plan-step-body" id="' +
      panelId +
      '"><strong>' +
      esc(name(step.action)) +
      "</strong>" +
      detail +
      data +
      ompOptions +
      ompParameters +
      exclusions +
      (stateText ? "<p>" + esc(stateText) + "</p>" : "") +
      "</div>";
  }
  const datasets =
    datasetEntry && canChooseDataset(datasetEntry) && active?.step.action !== "data"
      ? `<details class="hub-plan-step-body hub-dataset-review"><summary>${esc(tr("diagram_select_dataset"))}</summary>
    ${hubPlanDataHtml(datasetEntry.step.output, datasetView(datasetEntry))}</details>`
      : "";
  return '<div class="hub-plan-diagram">' + diagrams + panel + datasets + "</div>";
}

export { hubPlanDiagram };
