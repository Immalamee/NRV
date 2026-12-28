import { chartExports, chartRenderers, state } from "./core/state.js";
import { esc, toast } from "./core/controls.js";
import { api } from "./core/api.js";
import { showPage } from "./core/navigation.js";
import { localText, tr } from "./core/language.js";
import { fmt } from "./charts/axes.js";
import { drawPotentialPreview } from "./charts/potential.js";
import { drawLinearSeries } from "./charts/series.js";
import { datasetById } from "./experiments/datasets.js";
import { drawExperimentOnly, setCurrentDatasetLocal } from "./experiments/workspace.js";
import { pointUncertainty } from "./experiments/search.js";
import { opticalSeriesForDisplay } from "./optical/request.js";
import { opticalObservableLabel } from "./optical/decision.js";
import { updateScientificFitAvailability } from "./optical/availability.js";
import { hubMessageNodes, renderHubMessages, saveHubMessages } from "./hub/messages.js";
import { hubExforLink, hubResultEnergy } from "./hub/plan-data.js";
import {
  describeOpticalExperiment,
  fitParameterDescription,
  fitParameterRows,
  opticalOutcome,
} from "./hub/fit-summary.js";
import { hubPotentialDisplayName } from "./hub/results.js";
import {
  getHubPlanFrame,
  hubPlanDataset,
  optionalPlanFrame,
  presentHubOpticalResult,
} from "./hub/plan-workspace.js";
import { confirmingHubPlans, hubPlanRequest } from "./hub/execution.js";
import {
  researchFitColors,
  hubResearchGroup,
  hubResearchVisible,
  hubResearchColor,
  hubResearchProgressText,
  hubOmpScopeText,
  hubResearchSelected,
} from "./hub/research-view.js";

const hubResearchCache = new WeakMap();

function hubResearchState(message) {
  if (!hubResearchCache.has(message)) hubResearchCache.set(message, { curves: new Map() });
  return hubResearchCache.get(message);
}

function hubResearchUrl(message, options = {}) {
  const plan = message.plan;
  const params = new URLSearchParams({
    conversation_id: state.hub.conversationId,
    revision: plan.revision,
    ...options,
  });
  return (
    "/hub/plans/" + encodeURIComponent(plan.id) + "/jobs/" + encodeURIComponent(plan.job_id) + "?" + params
  );
}

async function confirmHubResearch(message) {
  if (
    message.plan.job_id ||
    confirmingHubPlans.has(message) ||
    message.planDismissed ||
    message.planSuperseded
  )
    return;
  const generation = state.hub.generation;
  confirmingHubPlans.add(message);
  try {
    const stage = message.plan.review_stage;
    const confirmed = await hubPlanRequest(
      message.plan,
      "confirm",
      ["data", "potential"].includes(stage) ? { stage } : {},
    );
    if (generation !== state.hub.generation) return;
    message.plan = confirmed;
    message.planStatus = confirmed.job_id ? "queued" : "";
    message.planOpenStep = undefined;
    delete message.planError;
    saveHubMessages();
    renderHubMessages();
    if (confirmed.job_id) void watchHubResearch(message);
  } catch (error) {
    if (generation === state.hub.generation) {
      message.planError = error.message;
      renderHubMessages();
    }
  } finally {
    confirmingHubPlans.delete(message);
  }
}

async function updateHubResearchChoice(message, action, changes) {
  if (confirmingHubPlans.has(message) || message.planSuperseded || message.planDismissed) return;
  const generation = state.hub.generation;
  confirmingHubPlans.add(message);
  try {
    const { plan } = await hubPlanRequest(message.plan, action, changes);
    if (generation !== state.hub.generation) return;
    const updated = message.plan.job_id ? { role: "assistant", content: message.content } : message;
    if (updated !== message) {
      message.planSuperseded = true;
      state.hub.messages.push(updated);
    }
    updated.plan = plan;
    updated.planOpenStep =
      action === "dataset-choice"
        ? String(plan.steps.findIndex((step) => step.action === "data"))
        : undefined;
    if (action === "dataset-choice") updated.standardDatasetKey = changes.dataset_key;
    delete updated.planError;
    saveHubMessages();
    renderHubMessages({ scrollToEnd: updated !== message });
    return updated;
  } catch (error) {
    if (generation === state.hub.generation) toast(error.message);
  } finally {
    confirmingHubPlans.delete(message);
  }
}

async function continueHubResearch(message) {
  if (message.planStatus !== "review_baseline" || message.planSuperseded || confirmingHubPlans.has(message))
    return;
  const generation = state.hub.generation;
  confirmingHubPlans.add(message);
  try {
    const next = await hubPlanRequest(message.plan, "continue", { job_id: message.plan.job_id });
    if (generation !== state.hub.generation) return;
    Object.assign(message.plan, next);
    delete message.standardVariants;
    delete message.standardSelection;
    delete message.standardCurves;
    hubResearchState(message).curves.clear();
    message.planStatus = "queued";
    delete message.planError;
    saveHubMessages();
    renderHubMessages();
    void watchHubResearch(message);
  } catch (error) {
    if (generation === state.hub.generation) {
      message.planError = error.message;
      renderHubMessages();
    }
  } finally {
    confirmingHubPlans.delete(message);
  }
}

async function watchHubResearch(message) {
  const cache = hubResearchState(message);
  const generation = state.hub.generation,
    jobId = message.plan.job_id;
  if (cache.watching === jobId) return;
  cache.watching = jobId;
  let unavailable = 0;
  try {
    while (generation === state.hub.generation && message.plan.job_id === jobId) {
      const previous = message.planStatus;
      const disconnected = Boolean(message.standardDisconnected);
      try {
        const job = await api(hubResearchUrl(message));
        if (generation !== state.hub.generation || message.plan.job_id !== jobId) return;
        unavailable = 0;
        if (["completed", "failed"].includes(job.status)) {
          const result = await api(hubResearchUrl(message, { summary: false }));
          if (generation !== state.hub.generation || message.plan.job_id !== jobId) return;
          message.standardVariants = result.variants || [];
          message.planStatus =
            job.status === "failed"
              ? "failed"
              : result.partial
                ? "partial"
                : result.checkpoint === "baseline"
                  ? "review_baseline"
                  : "completed";
          const report = result.report || [];
          message.ompComparisons = report
            .map((row, step) => ({
              step,
              action: row.action,
              energy: row.result?.input?.energy_mev,
              frame: row.result?.input?.energy_frame,
              ...row.result?.omp_comparison,
            }))
            .filter((row) => Number.isInteger(row.checked));
          message.planStepResults = report.map(({ action, branch, energy, status }) => ({
            action,
            branch,
            energy,
            status,
          }));
          const dataset = hubPlanDataset(message.plan);
          const frame = dataset ? await optionalPlanFrame(message, dataset.dataset_key) : null;
          if (generation !== state.hub.generation || message.plan.job_id !== jobId) return;
          message.planOutcomes = report.map(({ action, branch, energy, status, result: calc }) => ({
            action,
            branch,
            energy: calc?.input?.energy_mev ?? energy,
            frame: calc?.input?.energy_frame,
            status,
            potential: calc?.omp_selection?.name,
            outcome: action === "fit" ? opticalOutcome(calc, status) : undefined,
            experiment: describeOpticalExperiment(calc, frame),
          }));
          for (const step of result.checkpoint ? [] : message.plan.skipped_steps || []) {
            if (step.action === "fit")
              message.planOutcomes.push({
                action: "fit",
                status: "skipped",
                energy: step.energy,
                frame: message.plan.frame,
                outcome: {
                  ...opticalOutcome(null, "skipped"),
                  decision: { status: "fit_skipped", reason: "no_compatible_dataset" },
                },
              });
          }
          delete message.standardProgress;
          if (job.status === "failed" && !message.ompComparisons.length)
            message.planError = job.error || job.status;
          else delete message.planError;
          saveHubMessages();
          renderHubMessages();
          return;
        }
        message.planStatus = job.status;
        message.standardProgress = { progress: job.progress, stage: job.stage };
        delete message.standardDisconnected;
        if (["failed", "cancelled"].includes(job.status)) {
          message.planError = job.error || job.status;
          saveHubMessages();
          renderHubMessages();
          return;
        }
      } catch (error) {
        if (generation !== state.hub.generation) return;
        message.standardDisconnected = true;
        if (error.message.includes("Job is unavailable in this conversation")) unavailable++;
        if (unavailable >= 3 || error.message.includes("No chat session")) {
          message.planError = error.message;
          message.planStatus = "failed";
          saveHubMessages();
          renderHubMessages();
          return;
        }
      }
      saveHubMessages();
      const root = hubMessageNodes.get(message)?.node.querySelector(".hub-research-progress");
      if (root && previous === message.planStatus && disconnected === Boolean(message.standardDisconnected)) {
        root.querySelector("progress").value = message.standardProgress?.progress || 0;
        root.querySelector("[data-research-progress-text]").textContent = hubResearchProgressText(message);
      } else renderHubMessages();
      await new Promise((resolve) => setTimeout(resolve, message.standardDisconnected ? 2200 : 850));
    }
  } finally {
    if (cache.watching === jobId) delete cache.watching;
  }
}

function hubPlanDatasetRows(out) {
  const rows = (out.candidates || []).filter((row) => row.dataset_key);
  return out.selected?.dataset_key && !rows.some((row) => row.dataset_key === out.selected.dataset_key)
    ? [out.selected, ...rows]
    : rows;
}

function hubPlanDatasetPicker(out, { index, stepKey, editable }) {
  const rows = hubPlanDatasetRows(out);
  if (!rows.length)
    return `<a href="https://www-nds.iaea.org/exfor/" target="_blank" rel="noopener noreferrer">
    ${esc(tr("hub_research_open_exfor_database"))}</a>`;
  const limitations = {
    energy_tolerance: tr("hub_research_outside_the_energy_tolerance"),
    observable_incompatible: tr("hub_research_incompatible_observable"),
    units_incompatible: tr("hub_research_incompatible_units"),
    frame_incompatible: tr("hub_research_incompatible_reference_frame"),
    unusable_points: tr("hub_research_point_set_is_unsuitable_for_fitting"),
  };
  return (
    `<fieldset class="hub-dataset-picker">
    ${editable ? `<legend>${esc(tr("hub_research_dataset_for_fitting"))}</legend>` : ""}
    <div class="hub-dataset-view" data-dataset-step="${esc(stepKey)}">
      <ul class="hub-research-dataset hub-dataset-options">${rows
        .map((row) => {
          const key = esc(row.dataset_key);
          const title =
            [row.source === "exfor_api" ? "EXFOR" : "", row.source_id || row.id].filter(Boolean).join(" ") ||
            tr("hub_research_measurement_dataset");
          const details = [
            hubResultEnergy(row.energy_mev, row.energy_frame),
            limitations[row.selection_issue],
          ]
            .filter(Boolean)
            .join(". ");
          const choice =
            editable && row.can_select
              ? row.dataset_key === out.selected?.dataset_key
                ? `<b>${esc(tr("hub_research_selected"))}</b>`
                : `<button type="button" data-hub-action="research-dataset-choice" data-dataset-key="${key}">${esc(tr("hub_research_select"))}</button>`
              : "";
          return (
            `<li><button class="hub-candidate-entry" type="button" data-hub-action="research-dataset-preview"
          data-dataset-key="${key}" aria-pressed="false">` +
            `<span>${esc(title)}</span>${details ? `<small>${esc(details)}</small>` : ""}</button>${choice}</li>`
          );
        })
        .join("")}</ul>
      <section class="hub-dataset-inline">
        <p data-dataset-status class="muted" role="status" hidden></p>
        <div id="hubDatasetPreview${index}_${stepKey}" class="chart" data-dataset-chart hidden></div>
        <footer>
          <a data-dataset-source class="source-link" target="_blank" rel="noopener noreferrer" hidden>EXFOR</a>
          <details data-dataset-points hidden>` +
    `<summary>${esc(tr("hub_research_points_and_uncertainties"))}</summary>
            <div class="hub-data-table" tabindex="0"></div>
          </details>
        </footer>
      </section>
    </div>
  </fieldset>`
  );
}

function bindHubPlanDatasetViews(message, node) {
  for (const view of node.querySelectorAll(".hub-dataset-view")) {
    const details = view.closest(".hub-dataset-review");
    if (details)
      details.addEventListener("toggle", () => {
        if (details.open) void paintHubPlanDataset(message, view);
      });
    if (!details || details.open) void paintHubPlanDataset(message, view);
  }
}

function clearHubPlanDatasetCharts(node) {
  for (const chart of node.querySelectorAll("[data-dataset-chart], .hub-research .chart")) {
    chartRenderers.delete(chart.id);
    chartExports.delete(chart.id);
  }
}

async function paintHubPlanDataset(message, view, key) {
  if (!view?.isConnected) return;
  const output = message.plan.steps[Number(view.dataset.datasetStep)]?.output || {};
  const rows = hubPlanDatasetRows(output);
  const row =
    rows.find((item) => item.dataset_key === (key || message.standardDatasetKey)) ||
    output.selected ||
    rows[0];
  if (!row?.dataset_key) return;
  const chart = view.querySelector("[data-dataset-chart]"),
    status = view.querySelector("[data-dataset-status]");
  const source = view.querySelector("[data-dataset-source]"),
    points = view.querySelector("[data-dataset-points]");
  if (view.dataset.previewKey === row.dataset_key && !chart.hidden) return;
  const request = Symbol();
  const previous = hubResearchState(message);
  (previous.datasetPreviews ??= new WeakMap()).set(view, request);
  view.dataset.previewKey = row.dataset_key;
  view.querySelectorAll('[data-hub-action="research-dataset-preview"]').forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.datasetKey === row.dataset_key));
  });
  if (key) {
    message.standardDatasetKey = row.dataset_key;
    saveHubMessages();
  }
  status.hidden = false;
  status.textContent = tr("hub_loading");
  chart.hidden = points.hidden = true;
  chart.replaceChildren();
  chartRenderers.delete(chart.id);
  chartExports.delete(chart.id);
  const url = hubExforLink(row.source_url);
  source.hidden = !url;
  if (url) source.href = url;
  const current = () => view.isConnected && previous.datasetPreviews.get(view) === request;
  try {
    const frame = await getHubPlanFrame(message, row.dataset_key);
    if (!current()) return;
    if (!frame.points?.length) throw new Error("Empty experimental dataset");
    chart.dataset.exportTitle = [
      frame.source_id || frame.id,
      hubResultEnergy(frame.energy_mev, frame.energy_frame),
    ]
      .filter(Boolean)
      .join(", ");
    chart.setAttribute("aria-label", chart.dataset.exportTitle);
    chart.hidden = false;
    status.hidden = true;
    drawExperimentOnly(chart.id, frame);
    points.querySelector(".hub-data-table").innerHTML = `<table><thead><tr><th scope="col">θ, °</th>
      <th scope="col">${esc(frame.y_unit)}</th><th scope="col">±</th></tr></thead><tbody>${frame.points
        .map(
          (point) =>
            `<tr><td>${esc(fmt(point.angle_deg ?? point.angle))}</td><td>${esc(fmt(point.value ?? point.data))}</td>
          <td>${esc(fmt(pointUncertainty(point)))}</td></tr>`,
        )
        .join("")}</tbody></table>`;
    points.hidden = false;
  } catch (error) {
    if (!current()) return;
    chart.hidden = true;
    status.hidden = false;
    status.textContent = tr("hub_research_dataset_is_unavailable");
  }
}

async function chooseHubResearchDataset(message, choice) {
  const fieldset = choice.closest("fieldset");
  fieldset.disabled = true;
  try {
    const updated = await updateHubResearchChoice(message, "dataset-choice", {
      dataset_key: choice.dataset.datasetKey,
    });
    if (updated) {
      hubMessageNodes
        .get(updated)
        ?.node.querySelector('.hub-dataset-options [aria-pressed="true"]')
        ?.focus({ preventScroll: true });
    }
  } finally {
    fieldset.disabled = false;
  }
}

// Ordinary jobs return the curves with the result. Persist only step references in chat.
function attachHubCalculations(message, jobId, steps, dataset) {
  const cache = hubResearchState(message);
  cache.steps = steps;
  cache.dataset = dataset;
  message.calculationJob = jobId;
  message.standardVariants = steps.flatMap(({ result, action }, step) => {
    const input = result?.input;
    const series = result?.series;
    if (!input || !series?.angles_deg?.length || !series.calculated_before?.length) return [];
    return [
      {
        id: jobId + ":" + step,
        step,
        action,
        kind: result.fit ? "fit" : "calculation",
        name: [input.projectile + " + " + input.target, result.omp_selection?.name]
          .filter(Boolean)
          .join(" · "),
        energy: input.energy_mev,
        frame: input.energy_frame,
        status: "available",
        has_curve: true,
      },
    ];
  });
  const fit = message.standardVariants.find(
    (row) => row.kind === "fit" && steps[row.step].result.fit.accepted,
  );
  if (fit) message.standardSelection = fit.id;
}

async function savedCalculation(message, row) {
  const cache = hubResearchState(message);
  if (!cache.steps) {
    const job = await api("/jobs/" + encodeURIComponent(message.calculationJob));
    cache.steps = job.result.steps || [{ result: job.result }];
  }
  return cache.steps[row.step].result;
}

function loadHubResearchCurve(message, id) {
  const cache = hubResearchState(message).curves;
  if (!cache.has(id))
    cache.set(
      id,
      (message.calculationJob
        ? savedCalculation(
            message,
            message.standardVariants.find((row) => row.id === id),
          )
        : api(hubResearchUrl(message, { variant: id, curve_only: true }))
      ).catch((error) => {
        cache.delete(id);
        throw error;
      }),
    );
  return cache.get(id);
}

async function paintHubResearch(message, node, index) {
  const root = node.querySelector(".hub-research");
  const selected = hubResearchSelected(message);
  if (!root || !selected) return;
  const chart = root.querySelector(".chart");
  const group = hubResearchGroup(message, selected);
  const visible = hubResearchVisible(message, selected, group);
  const rows = group.filter((row) => visible.includes(row.id));
  try {
    const [reference, curves] = await Promise.all([
      loadHubResearchCurve(message, selected.id),
      Promise.all(rows.map((row) => loadHubResearchCurve(message, row.id))),
    ]);
    if (!root.isConnected) return;
    const source = opticalSeriesForDisplay(reference);
    const series = rows.flatMap((row, i) => {
      const saved = curves[i];
      if (
        (saved.series.observable || "absolute") !== (reference.series.observable || "absolute") ||
        !["projectile", "target", "energy_mev", "energy_frame", "solver_mode", "dataset_frame_id"].every(
          (key) => saved.input[key] === reference.input[key],
        )
      )
        return [];
      const curve = opticalSeriesForDisplay(saved),
        number = group.indexOf(row);
      const color = hubResearchColor(row, number);
      if (row.kind === "calculation")
        return [{ r: curve.angles_deg, y: curve.calculated_before, label: tr("calculated_current"), color }];
      if (row.kind === "omp")
        return [{ r: curve.angles_deg, y: curve.calculated_before, label: "OMP " + (number + 1), color }];
      const suffix = number ? " (" + (number + 1) + ")" : "";
      const before = {
        r: curve.angles_deg,
        y: curve.calculated_before,
        label: tr("hub_research_before_fit") + suffix,
        color: number === 0 ? researchFitColors.before : color,
        dash: "5 3",
      };
      const after = {
        r: curve.angles_deg,
        y: curve.calculated_after,
        label: tr("hub_research_after_fit") + suffix,
        color,
      };
      return [before, after].filter((item) => item.y?.length);
    });
    if (source.experimental?.length)
      series.push({
        r: source.experimental_angles_deg || source.angles_deg,
        y: source.experimental,
        label: tr("hub_research_measurements"),
        errors: source.experimental_uncertainty,
        color: "#172d29",
        pointsOnly: true,
      });
    if (series.length)
      drawLinearSeries(chart.id, series, "θ (CM), °", opticalObservableLabel(source.observable), {
        logY: true,
        angleX: true,
      });
    else chart.innerHTML = '<div class="empty">' + esc(tr("hub_research_select_curves")) + "</div>";
    const params = root.querySelector("[data-research-parameters]");
    if (params && selected.kind === "fit" && !selected.recommended && reference.parameters) {
      params.innerHTML = fitParameterDescription(
        fitParameterRows({
          input: reference.input,
          fit: { parameters: reference.parameters, starting_parameters: reference.starting_parameters },
        }),
      );
    }
  } catch (error) {
    if (root.isConnected) chart.textContent = error.message;
  }
}

function selectHubResearchVariant(message, id, showCurve = false) {
  const row = message.standardVariants?.find((row) => row.id === id && row.has_curve);
  if (!row) return;
  message.standardSelection = id;
  if (showCurve) {
    const visible = hubResearchVisible(message, row);
    (message.standardCurves ||= {})[row.step] = [...new Set([...visible, id])];
  }
  saveHubMessages();
  renderHubMessages();
}

function changeHubResearchControl(message, control) {
  if (control.matches("[data-research-selection]")) selectHubResearchVariant(message, control.value, true);
  if (control.matches("[data-research-curve]")) {
    const selected = hubResearchSelected(message);
    const visible = new Set(hubResearchVisible(message, selected));
    if (control.checked) visible.add(control.dataset.researchCurve);
    else visible.delete(control.dataset.researchCurve);
    (message.standardCurves ||= {})[selected.step] = [...visible];
    saveHubMessages();
    renderHubMessages();
    hubMessageNodes
      .get(message)
      ?.node.querySelector('[data-research-curve="' + CSS.escape(control.dataset.researchCurve) + '"]')
      ?.focus({ preventScroll: true });
  }
}

async function openHubResearchCalculator(message, button) {
  const selected = hubResearchSelected(message),
    generation = state.hub.generation;
  if (!selected) return;
  button.disabled = true;
  try {
    const cache = hubResearchState(message);
    const plan = message.plan;
    const jobId = plan?.job_id;
    const revision = plan?.revision;
    const inputs = state.opticalInputRevision;
    const opening = Symbol();
    state.hub.openingResult = opening;
    let calculation, dataset;
    if (message.calculationJob) {
      calculation = await savedCalculation(message, selected);
      const id = calculation.input.dataset_frame_id;
      dataset = id ? (cache.dataset?.id === id ? cache.dataset : datasetById(id)) : null;
      if (id && !dataset && plan) {
        const candidate = hubPlanDataset(plan, plan.steps[selected.step]);
        if (candidate) dataset = await getHubPlanFrame(message, candidate.dataset_key);
      }
    } else {
      ({ calculation, dataset } = await api(hubResearchUrl(message, { variant: selected.id })));
    }
    if (
      generation !== state.hub.generation ||
      state.hub.openingResult !== opening ||
      !button.isConnected ||
      message.plan !== plan ||
      plan?.job_id !== jobId ||
      plan?.revision !== revision ||
      hubResearchSelected(message)?.id !== selected.id ||
      state.opticalInputRevision !== inputs
    )
      return;
    setCurrentDatasetLocal(dataset || null, { syncSystem: false, renderCharts: false, preview: false });
    showPage("optical");
    if (!state.hub.opticalRun?.results.includes(calculation)) state.hub.opticalRun = null;
    presentHubOpticalResult(calculation);
    updateScientificFitAvailability();
  } catch (error) {
    if (generation === state.hub.generation) toast(error.message);
  } finally {
    button.disabled = false;
  }
}
function hubPlanOmpRows(step) {
  const output = step.output || {};
  return output.options?.length
    ? output.options
    : output.shortlist?.length
      ? output.shortlist
      : output.id
        ? [output]
        : [];
}

function hubOmpPreviewConditions(plan, step) {
  const branch = plan.branches?.[(step.branch ?? 1) - 1] || plan;
  const [projectile, target] = step.system || [branch.projectile, branch.target];
  const energy =
    step.energy ?? step.input?.energy_mev ?? (branch.energies?.length === 1 ? branch.energies[0] : null);
  const frame = step.energy != null ? branch.frame : step.input?.energy_frame || branch.frame;
  return { projectile, target, energy, frame: frame || "lab" };
}

function hubOmpPreviewParams(id, { projectile, target, energy, frame }) {
  if (
    !/^(?:builtin|rose|ripl|ripl-analogue):[\w-]+$/.test(id || "") ||
    !projectile ||
    !target ||
    !Number.isFinite(Number(energy)) ||
    Number(energy) <= 0 ||
    !["lab", "cm", "per_nucleon"].includes(frame)
  )
    return null;
  return new URLSearchParams({ projectile, target, energy_mev: energy, energy_frame: frame });
}

function hubPlanOmpOptions(plan, step, stepKey, index, editable) {
  const rows = hubPlanOmpRows(step);
  if (!rows.length) return "";
  const conditions = hubOmpPreviewConditions(plan, step);
  const canPreview = rows.some((row) => hubOmpPreviewParams(row.id, conditions));
  const list =
    '<ul class="hub-research-dataset hub-omp-options">' +
    rows
      .map((row) => {
        const name = hubPotentialDisplayName(row.name) || row.name || row.id;
        const label =
          "<span>" +
          esc(name) +
          "</span><small>" +
          esc([row.source, hubOmpScopeText(row)].filter(Boolean).join(". ")) +
          "</small>";
        const entry = hubOmpPreviewParams(row.id, conditions)
          ? '<button class="hub-candidate-entry" type="button" data-hub-action="research-omp-preview" aria-pressed="false"' +
            ' data-candidate-id="' +
            esc(row.id) +
            '">' +
            label +
            "</button>"
          : '<div class="hub-candidate-entry">' + label + "</div>";
        const choice =
          editable && row.id
            ? row.id === step.output.id
              ? "<b>" + esc(tr("hub_research_selected")) + "</b>"
              : '<button type="button" data-hub-action="research-omp-choice" data-candidate-id="' +
                esc(row.id) +
                '">' +
                esc(tr("hub_research_select")) +
                "</button>"
            : "";
        return "<li>" + entry + choice + "</li>";
      })
      .join("") +
    "</ul>";
  return canPreview
    ? `<div class="hub-omp-view" data-omp-step="${esc(stepKey)}">${list}
    <section class="hub-omp-inline">
      <p data-omp-status class="muted" role="status" hidden></p>
      <div id="hubOmpPreviewChart${index}" class="chart" data-omp-chart hidden></div>
      <footer>
        <span data-omp-reference class="muted"></span>
        <a data-omp-source class="source-link" target="_blank" rel="noopener noreferrer" hidden></a>
      </footer>
    </section>
  </div>`
    : list;
}

const hubOmpPreviewRequests = new WeakMap();
function clearHubOmpPreview(host) {
  if (!host) return;
  hubOmpPreviewRequests.get(host)?.abort();
  const chartId = host.querySelector("[data-omp-chart]")?.id;
  chartRenderers.delete(chartId);
  chartExports.delete(chartId);
}

function showHubPlanOmpPreview(message, view, id) {
  if (!view) return;
  const stepKey = view.dataset.ompStep;
  const plan = message.plan,
    step = plan?.steps?.[Number(stepKey)];
  if (step?.action !== "potential") return;
  const conditions = hubOmpPreviewConditions(plan, step);
  const choices = hubPlanOmpRows(step).filter((row) => hubOmpPreviewParams(row.id, conditions));
  const cache = hubResearchState(message);
  const picks = (cache.ompPreviewPicks ??= new Map());
  const selectionKey = JSON.stringify([stepKey, step.output.id]);
  const row =
    choices.find((row) => row.id === (id || picks.get(selectionKey))) ||
    choices.find((row) => row.id === step.output.id) ||
    choices[0];
  if (!row) return;
  picks.set(selectionKey, row.id);
  view.querySelectorAll('[data-hub-action="research-omp-preview"]').forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.candidateId === row.id));
  });
  void paintHubOmpPreview(view.querySelector(".hub-omp-inline"), row, conditions);
}

async function paintHubOmpPreview(host, row, conditions) {
  const params = hubOmpPreviewParams(row.id, conditions);
  if (!params) return;
  clearHubOmpPreview(host);
  const controller = new AbortController();
  hubOmpPreviewRequests.set(host, controller);
  const part = (name) => host.querySelector("[data-omp-" + name + "]");
  const chart = part("chart"),
    status = part("status"),
    source = part("source"),
    reference = part("reference");
  const showSource = (entry) => {
    if (!entry.reference_url?.startsWith("https://")) return;
    source.href = entry.reference_url;
    source.textContent = entry.reference_kind === "catalog" ? "RIPL-4" : tr("hub_research_publication");
    source.hidden = false;
  };
  reference.textContent = row.reference || "";
  source.hidden = chart.hidden = true;
  showSource(row);
  chart.replaceChildren();
  status.hidden = false;
  status.textContent = tr("hub_loading");
  const current = () => !controller.signal.aborted && host.isConnected;
  try {
    const data = await api("/global-omp/evaluate/" + encodeURIComponent(row.id) + "?" + params, {
      signal: controller.signal,
    });
    if (!current()) return;
    const candidate = data.candidate || {};
    reference.textContent = candidate.reference || row.reference || "";
    showSource(candidate);
    if (!data.preview?.r_fm?.length) throw new Error("Empty potential preview");
    chart.dataset.exportTitle = hubPotentialDisplayName(row.name || candidate.name) || row.id;
    chart.setAttribute("aria-label", chart.dataset.exportTitle);
    chart.hidden = false;
    status.hidden = true;
    drawPotentialPreview(chart.id, data.preview);
  } catch (error) {
    if (current()) {
      status.textContent = tr("hub_research_potential_graph_is_unavailable");
      chart.hidden = true;
    }
  }
}

export {
  attachHubCalculations,
  bindHubPlanDatasetViews,
  changeHubResearchControl,
  chooseHubResearchDataset,
  clearHubOmpPreview,
  clearHubPlanDatasetCharts,
  confirmHubResearch,
  continueHubResearch,
  hubPlanDatasetPicker,
  hubPlanOmpOptions,
  hubResearchState,
  openHubResearchCalculator,
  paintHubPlanDataset,
  paintHubResearch,
  watchHubResearch,
  selectHubResearchVariant,
  showHubPlanOmpPreview,
  updateHubResearchChoice,
};
