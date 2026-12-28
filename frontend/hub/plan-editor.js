import { esc } from "../core/controls.js";
import { localText, tr } from "../core/language.js";
import { hubResearchHtml, hubResearchSelected } from "./research-view.js";
import { opticalNumber } from "../charts/axes.js";
import { hubPlanMessages, hubPlanStatusLabel } from "./plan-data.js";
import { hubPlanMissingData, hubPlanResultHtml } from "./results.js";
import { hubPlanDiagram } from "./diagram.js";
import { hubPlanDataset } from "./plan-workspace.js";
import { checkpointLabel } from "../history/workflows.js";

function hubPlanEditor(plan, index) {
  const label = (ru, en) => esc(localText(ru, en));
  const field = (name, title, value) => {
    const choices = plan.participant_suggestions?.[name]?.choices || [];
    const list = "researchIsotopes" + index + name;
    return `<label>${title}<input name="${name}" maxlength="32" ${plan.standard ? "" : "required"}
      ${choices.length ? `list="${list}"` : ""} value="${esc(value || "")}"></label>
      ${choices.length ? `<datalist id="${list}">${choices.map((choice) => `<option value="${esc(choice)}"></option>`).join("")}</datalist>` : ""}`;
  };
  const choice = (name, title, value, options) =>
    `<label>${title}<select name="${name}">${options
      .map(([key, text]) => `<option value="${key}"${key === value ? " selected" : ""}>${text}</option>`)
      .join("")}</select></label>`;
  return `<form class="hub-plan-editor" id="hubReactionEdit${index}" hidden>
    <fieldset>
      ${field("projectile", label("Снаряд", "Projectile"), plan.projectile || plan.participant_suggestions?.projectile?.raw)}
      ${field("target", label("Мишень", "Target"), plan.target || plan.participant_suggestions?.target?.raw)}
      ${
        plan.review_stage === "mode"
          ? ""
          : choice("channel", label("Тип реакции", "Reaction type"), plan.channel || "", [
              ...(plan.standard && !plan.channel ? [["", label("Выберите канал", "Choose channel")]] : []),
              ["elastic", label("Упругое рассеяние", "Elastic scattering")],
              ["inelastic", label("Неупругое рассеяние", "Inelastic scattering")],
              ["transfer", label("Передача", "Transfer")],
            ])
      }
      <label>${label("Энергия, МэВ", "Energy, MeV")}<input name="energies" ${plan.standard ? "" : "required"} maxlength="100"
        value="${esc((plan.energies || []).join("; "))}" placeholder="30.3"></label>
      ${choice("frame", label("Система отсчёта", "Energy frame"), plan.frame, [
        ["lab", "LAB"],
        ["cm", "CM"],
        ["per_nucleon", label("На нуклон", "Per nucleon")],
      ])}
      <div class="hub-msg-actions">
        <button type="submit">${label("Обновить план", "Update plan")}</button>
        <button type="button" data-hub-action="cancel-reaction-edit">${label("Закрыть", "Close")}</button>
      </div>
    </fieldset>
    <p role="alert"></p>
  </form>`;
}

function hubPlanHtml(message, index) {
  const p = message.plan;
  if (!p) return "";
  const activeDraft = !p.job_id && !message.planDismissed && !message.planSuperseded;
  const canEdit =
    (activeDraft || (p.standard && p.job_id && !message.planSuperseded)) &&
    (p.can_edit_reaction ?? (!p.branches && ["elastic", "inelastic", "transfer"].includes(p.channel)));
  const canRun = p.ready && activeDraft;
  const lines = [];
  for (const line of [...(p.issues || []), ...(p.warnings || [])]) {
    if (
      line === "Choose an execution mode." ||
      line === "LAB is proposed for the entered energy." ||
      line.startsWith("Search scope:") ||
      (p.standard && !p.channel && line === "Choose a reaction channel.")
    )
      continue;
    if (p.review_stage === "data" && line.startsWith("Fit uses experiment energy")) continue;
    const unavailable = line.match(/^No compatible fit dataset within 2% of ([\d.]+) MeV LAB/);
    if (unavailable) {
      lines.push(hubPlanMissingData(Number(unavailable[1])));
      continue;
    }
    if (Object.hasOwn(hubPlanMessages, line)) {
      lines.push(localText(hubPlanMessages[line], line));
      continue;
    }
    if (line.startsWith("Fit uses experiment energy")) {
      lines.push(tr("plan_editor_the_fit_uses_measurements_at_a"));
    } else if (line.startsWith("No compatible in-scope OMP")) {
      lines.push(tr("plan_editor_no_omp_could_be_prepared_for"));
    } else if (line.startsWith("No confirmed experiment")) {
      lines.push(tr("plan_editor_no_confirmed_measurements_were_found_for"));
    } else if (p.issues?.includes(line)) {
      lines.push(tr("plan_editor_refine_the_plan_before_running_it"));
    }
  }
  const runLabel =
    p.review_stage === "data"
      ? hubPlanDataset(p)
        ? tr("plan_editor_confirm_dataset")
        : tr("plan_editor_continue_without_data")
      : p.review_stage === "potential"
        ? tr("plan_editor_run_baseline")
        : tr("plan_editor_confirm_and_run");
  const controls = canRun
    ? `<button type="button" data-hub-action="confirm-plan">${esc(runLabel)}</button>`
    : "";
  const describeOptions = (options = {}) =>
    [
      options.interpret_only && tr("interpret_only"),
      options.data_source && options.data_source !== "auto" && tr("plan_data_" + options.data_source),
      options.omp_source && options.omp_source !== "auto" && tr("plan_omp_" + options.omp_source),
      options.observable && tr("plan_observable_" + options.observable),
      options.solver === "compare" ? tr("solver_agent_compare") : options.solver,
      options.pause_after && tr("checkpoint_" + options.pause_after),
      options.radius && `${options.radius}, Δ ${options.radius_delta} fm`,
    ]
      .filter(Boolean)
      .join(", ");
  const draftOptions = p.standard
    ? `${Object.entries(p.participant_suggestions || {})
        .map(([role, item]) => {
          const name = role === "projectile" ? tr("plan_editor_projectile") : tr("plan_editor_target");
          if (item.proposed)
            return (
              `<p>${esc(name)}, ${esc(tr("plan_editor_suggested"))} ${esc(item.proposed)} (${esc(opticalNumber(item.abundance))}%, ` +
              `<a href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.source)}</a>)</p>`
            );
          return `<p>${esc(name)}, ${esc(item.raw)} ${esc(item.choices?.join(", ") || tr("plan_editor_needs_clarification"))}</p>`;
        })
        .join("")}
  ${
    activeDraft && p.review_stage === "mode"
      ? `<div class="hub-msg-actions" role="group" aria-label="${esc(tr("plan_editor_execution_mode"))}">
    <button type="button" data-hub-action="research-mode" data-mode="automatic">${esc(tr("plan_editor_automatic"))}</button>
    <button type="button" data-hub-action="research-mode" data-mode="semi_automatic">${esc(tr("plan_editor_semi_automatic"))}</button></div>`
      : activeDraft && !p.channel
        ? `<div class="hub-msg-actions">${[
            tr("plan_editor_elastic_scattering"),
            tr("plan_editor_inelastic_scattering"),
            tr("plan_editor_transfer_reaction"),
          ]
            .map((label) => `<button type="button" data-hub-action="research-channel">${esc(label)}</button>`)
            .join("")}</div>`
        : ""
  }`
    : "";
  const planStatus = message.planStatus || (canRun ? "pending" : "");
  return `<section class="hub-plan">
    <div class="hub-plan-header"><span>${esc(tr("plan_editor_plan"))} v${esc(p.revision)}</span>
      ${
        p.execution_mode
          ? `<span>${esc(p.execution_mode === "semi_automatic" ? tr("plan_editor_semi_automatic") : tr("plan_editor_automatic"))}</span>`
          : ""
      }
      <span class="hub-plan-state" role="status" data-status="${esc(planStatus)}">${esc(hubPlanStatusLabel(planStatus))}</span></div>
    ${
      message.planReactionChange
        ? `<p class="hub-plan-reaction-change">${esc(message.planReactionChange)}</p>`
        : ""
    }
    ${
      message.planEnergyChange
        ? `<p class="hub-plan-revision">${esc(tr("plan_editor_energy"))}, ${esc(message.planEnergyChange)}</p>`
        : ""
    }
    ${hubPlanDiagram(message, index, describeOptions)}
    ${draftOptions}
    ${hubPlanResultHtml(message)}
    ${hubResearchHtml(message, index)}
    ${
      lines.length
        ? `<div class="hub-plan-notes">${[...new Set(lines)].map((line) => `<p>${esc(line)}</p>`).join("")}</div>`
        : ""
    }
    ${(message.checkpoints || [])
      .map(
        (checkpoint) => `<p class="hub-msg-actions"><span>${esc(checkpointLabel(checkpoint))}</span>
      ${
        checkpoint.resumedJob
          ? ""
          : `<button type="button" data-hub-action="resume-plan" data-workflow-id="${esc(checkpoint.id)}">${esc(tr("resume_workflow"))}</button>`
      }</p>`,
      )
      .join("")}
    ${
      message.planError
        ? `<p class="notice">${esc(
            planStatus === "cancelled"
              ? tr("plan_editor_the_calculation_was_cancelled")
              : p.job_id
                ? tr("plan_editor_the_calculation_could_not_be_completed")
                : tr("plan_editor_the_action_could_not_be_completed"),
          )}</p>`
        : ""
    }
    ${
      activeDraft
        ? `<div class="hub-msg-actions">${controls}<button type="button" data-hub-action="edit-plan"${
            canEdit ? ` aria-expanded="false" aria-controls="hubReactionEdit${index}"` : ""
          }>${esc(canEdit ? tr("plan_editor_edit_reaction") : tr("plan_editor_revise"))}</button>
      <button type="button" data-hub-action="cancel-plan">${esc(tr("plan_editor_discard"))}</button></div>`
        : ""
    }
    ${
      (p.standard || message.standardVariants?.length) && p.job_id
        ? `<div class="hub-msg-actions">
      ${
        message.planStatus === "review_baseline" && !message.planSuperseded
          ? `<button type="button" data-hub-action="research-continue">${esc(tr("plan_editor_continue_to_fit"))}</button>`
          : ""
      }
      ${
        canEdit
          ? `<button type="button" data-hub-action="edit-plan" aria-expanded="false" aria-controls="hubReactionEdit${index}">${esc(tr("plan_editor_edit_conditions"))}</button>`
          : ""
      }
      ${
        hubResearchSelected(message)
          ? `<button type="button" data-hub-action="research-calculator">${esc(tr("plan_editor_open_in_calculator"))}</button>`
          : ""
      }
    </div>`
        : ""
    }
    ${canEdit ? hubPlanEditor(p, index) : ""}</section>`;
}

export { hubPlanHtml };
