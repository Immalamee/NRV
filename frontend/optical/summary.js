import { state } from "../core/state.js";
import { $, esc, localizedText } from "../core/controls.js";
import { tr } from "../core/language.js";
import { experimentSeriesLabel, opticalNumber } from "../charts/axes.js";

function seriesQualityHtml(result, quality) {
  if (!quality?.by_series || !result.experimental_series?.length) return "";
  const rows = result.experimental_series
    .map((series) => {
      const row = quality.by_series[series.series_id];
      return row
        ? `<li>${esc(experimentSeriesLabel(series, result.experimental_series))} · χ² ${opticalNumber(row.chi2)} · ${row.points} ${tr("points")}</li>`
        : "";
    })
    .join("");
  return `<div class="es-series-quality"><b>${tr("summary_total")} χ² ${opticalNumber(quality.chi2)} · ${quality.points} ${tr("points")}</b>
    <ul>${rows}</ul></div>`;
}

function qualityMetrics(q) {
  if (!q?.available) return `<div class="notice">${esc(tr("no_quality"))}</div>`;
  return [
    [tr("chi2_point"), q.chi2_per_point],
    [tr("reduced_chi2"), q.reduced_chi2],
    [tr("p90_residual"), q.p90_abs_sigma],
    [tr("worst_residual"), q.max_abs_sigma],
    [tr("backward_chi2"), q.angle_bands?.backward?.chi2_per_point],
    [tr("robust_score"), q.robust_score],
    [tr("acceptable"), q.acceptable ? tr("yes") : tr("no")],
  ]
    .map(
      ([k, v]) =>
        `<div class="metric"><b>${typeof v === "number" ? opticalNumber(v) : esc(v)}</b><span>${esc(k)}</span></div>`,
    )
    .join("");
}

function resolvedParameterValue(values, key, fallback = null) {
  if (values?.[key] !== undefined && values?.[key] !== null) return values[key];
  if (fallback && values?.[fallback] !== undefined && values?.[fallback] !== null) return values[fallback];
  return null;
}

function opticalParameterMatrixHtml(initial = {}, fitted = {}) {
  const merged = { ...initial, ...fitted },
    realForm = merged.real_form || "superposition",
    imagForm = merged.imaginary_form || "superposition";
  const rows = [
    {
      label: tr("real_volume"),
      v: "v0",
      r: "r0",
      a: "a",
      active: realForm !== "surface" && Math.abs(Number(merged.v0 || 0)) > 1e-12,
    },
    {
      label: tr("real_surface"),
      v: "surface_v0",
      r: "surface_real_r0",
      rf: "surface_r0",
      a: "surface_real_a",
      af: "surface_a",
      active: realForm !== "volume" && Math.abs(Number(merged.surface_v0 || 0)) > 1e-12,
    },
    {
      label: tr("imag_volume"),
      w: "w0",
      r: "imag_r0",
      rf: "r0",
      a: "imag_a",
      af: "a",
      active: imagForm !== "surface" && Math.abs(Number(merged.w0 || 0)) > 1e-12,
    },
    {
      label: tr("imag_surface"),
      w: "surface_w0",
      r: "surface_imag_r0",
      rf: "surface_r0",
      a: "surface_imag_a",
      af: "surface_a",
      active: imagForm !== "volume" && Math.abs(Number(merged.surface_w0 || 0)) > 1e-12,
    },
    {
      label: tr("spin_orbit"),
      v: "spin_orbit_v0",
      w: "spin_orbit_w0",
      r: "spin_orbit_real_r0",
      rf: "spin_orbit_r0",
      a: "spin_orbit_real_a",
      af: "spin_orbit_a",
      active:
        Math.max(Math.abs(Number(merged.spin_orbit_v0 || 0)), Math.abs(Number(merged.spin_orbit_w0 || 0))) >
        1e-12,
    },
    { label: tr("coulomb"), r: "coulomb_r0", active: true },
  ];
  const cell = (key, fallback) => {
    if (!key) return '<span class="muted">-</span>';
    const before = resolvedParameterValue(initial, key, fallback),
      after = resolvedParameterValue(merged, key, fallback),
      changed =
        Object.prototype.hasOwnProperty.call(fitted, key) ||
        (fallback && Object.prototype.hasOwnProperty.call(fitted, fallback));
    if (after === null) return '<span class="muted">-</span>';
    return changed && String(before) !== String(after)
      ? `<span class="muted">${opticalNumber(before, key.includes("r0") ? 3 : 2)}</span> / <b>${opticalNumber(after, key.includes("r0") ? 3 : 2)}</b>`
      : opticalNumber(after, key.includes("r0") ? 3 : 2);
  };
  return (
    `<div class="table-scroll"><table class="parameter-table omp-matrix-table">` +
    `<thead><tr><th>${esc(tr("component"))}</th><th>V₀, MeV</th>` +
    `<th>W₀, MeV</th><th>${esc(tr("radius_fm"))}</th>` +
    `<th>${esc(tr("diffuseness_fm"))}</th><th>${esc(tr("state"))}</th></tr></thead>` +
    `<tbody>${rows
      .map(
        (row) =>
          `<tr><th>${esc(row.label)}</th><td>${cell(row.v)}</td>` +
          `<td>${cell(row.w)}</td><td>${cell(row.r, row.rf)}</td>` +
          `<td>${cell(row.a, row.af)}</td><td><span class="${row.active ? "component-on" : "component-off"}">${esc(row.active ? tr("active") : tr("off"))}</span></td></tr>`,
      )
      .join("")}</tbody></table></div>`
  );
}

function fitNormalizationEnabled(fit = {}) {
  return Boolean(
    fit?.normalization_diagnostics?.enabled || (fit?.nuisance_parameters || []).includes("normalization"),
  );
}

function normalizationNoticeHtml(r) {
  const fit = r?.fit || {},
    norm = fit.normalization_diagnostics || {};
  if (!fitNormalizationEnabled(fit)) return "";
  const before = norm.input_scale ?? r?.metrics?.normalization_before ?? 1,
    after = norm.fitted_scale ?? r?.metrics?.normalization_after ?? before;
  return `<div class="notice fit-scale-notice"><b>${esc(tr("normalization"))}:</b> ${opticalNumber(before)} / ${opticalNumber(after)}${
    norm.large_scale_correction ? `, ${esc(localizedText(norm.interpretation || ""))}` : ""
  }</div>`;
}

function resolvedDriftAssessment(value = {}) {
  return (
    value?.parameter_drift_assessment ||
    value?.fit?.parameter_drift_assessment ||
    value?.autofit_metadata?.parameter_drift_assessment ||
    {}
  );
}

function driftNoticeHtml(value = {}) {
  const drift = resolvedDriftAssessment(value);
  if (!drift || !Object.keys(drift).length) return "";
  const severity = String(drift.severity || "normal"),
    title = tr(`drift_${severity}`),
    pct = Number(drift.maximum_percent);
  const pctText = Number.isFinite(pct) ? `${opticalNumber(pct)}%` : "∞";
  const limitText = drift.limit_enabled
    ? `${tr("drift_limit_enabled")} ≤ ${opticalNumber(Number(drift.limit || 0) * 100)}%`
    : tr("drift_limit_disabled");
  return (
    `<div class="notice fit-drift fit-drift-${esc(severity)}">` +
    `<b>${esc(title)}.</b> ${esc(tr("maximum_change"))}: ${esc(pctText)}. ${esc(limitText)}.${
      drift.message_ru || drift.message
        ? ` ${esc(localizedText({ message: drift.message, message_ru: drift.message_ru }))}`
        : ""
    }</div>`
  );
}

function resolvedPhysicalAssessment(value = {}) {
  return (
    value?.physical_assessment ||
    value?.fit?.physical_assessment ||
    value?.autofit_metadata?.physical_assessment ||
    {}
  );
}

function physicalNoticeHtml(value = {}) {
  const assessment = resolvedPhysicalAssessment(value);
  if (!assessment || !Object.keys(assessment).length) return "";
  const policy =
    assessment.policy ||
    value?.physical_policy ||
    value?.fit?.physical_policy ||
    value?.autofit_metadata?.physical_policy ||
    {};
  const errors = (assessment.errors || []).length,
    reviews = (assessment.review_items || []).length,
    enforced = assessment.enforced !== false;
  const title = assessment.ok !== false ? tr("physical_checks_ok") : tr("physical_checks_failed");
  return (
    `<div class="notice physical-check ${assessment.ok === false ? "physical-check-failed" : "physical-check-ok"}">` +
    `<b>${esc(title)}.</b> ${esc(tr("physical_protocol"))}: ${esc(policy.id || policy.title || "-")} (${esc(
      enforced ? tr("protocol_enforced") : tr("protocol_advisory"),
    )}). ${esc(tr("physical_review"))}: ${reviews}${errors ? `, errors: ${errors}` : ""}.</div>`
  );
}

function agentActionsHtml(actions = []) {
  if (!Array.isArray(actions) || !actions.length)
    return `<div class="notice">${esc(tr("no_agent_actions"))}</div>`;
  return (
    `<h4>${esc(tr("agent_actions"))}</h4><table class="agent-actions-table">` +
    `<thead><tr><th>${esc(tr("quantity"))}</th><th>${esc(tr("before_fit"))}</th>` +
    `<th>${esc(tr("after_fit"))}</th><th>${esc(tr("action"))}</th></tr></thead>` +
    `<tbody>${actions
      .map(
        (action) =>
          `<tr><td><b>${esc(action.parameter || "-")}</b></td>` +
          `<td>${tableDisplayValue(action.before)}</td><td>${tableDisplayValue(action.after ?? action.requested)}</td>` +
          `<td>${esc(localizedText(action.reason || "-"))}</td></tr>`,
      )
      .join("")}</tbody></table>`
  );
}

function renderParameterComparison(r) {
  const original = r.input || {},
    fitted = r.fit?.parameters || {};
  if (!Object.keys(original).length) {
    $("parameterComparison").innerHTML = "";
    return;
  }
  $("parameterComparison").innerHTML =
    `<h3>${esc(tr("optical_parameters"))}</h3>${opticalParameterMatrixHtml(original, fitted)}${driftNoticeHtml(r)}${physicalNoticeHtml(r)}${normalizationNoticeHtml(r)}`;
}

function renderOmpParameterTable(payload = {}) {
  return opticalParameterMatrixHtml(payload, {});
}

function tableDisplayValue(value, digits = 2) {
  if (value === undefined || value === null || value === "") return "-";
  if (typeof value === "boolean") return value ? tr("yes") : tr("no");
  if (Array.isArray(value)) return value.map((item) => tableDisplayValue(item, digits)).join(", ");
  if (typeof value === "number") return opticalNumber(value, digits);
  return esc(value);
}

function opticalDigitsForLabel(label) {
  return /^(?:r₀|R(?:max| )|rso)|радиус|radius/i.test(label) ? 3 : 2;
}

function summaryTableHtml(rows) {
  return `<div class="table-scroll"><table><tbody>${rows
    .filter(([, value]) => value !== undefined && value !== null && value !== "")
    .map(
      ([label, value, unit]) =>
        `<tr><td>${esc(label)}</td><td>${tableDisplayValue(value, opticalDigitsForLabel(label))}</td><td>${esc(unit || "")}</td></tr>`,
    )
    .join("")}</tbody></table></div>`;
}

function selectionSummaryHtml(r) {
  const selection = r.omp_selection || r.selection?.systematic || {},
    fit = r.fit || {},
    meta = r.autofit_metadata || {},
    input = { ...(r.input || {}), ...(fit.parameters || {}) };
  const selectedName = selection.name || selection.candidate_id || selection.id || tr("manual");
  const selectedSource = selection.source || tr("manual");
  const status = fit.success ? (fit.accepted ? tr("accepted") : tr("rejected")) : tr("no_fit");
  const drift = resolvedDriftAssessment(r),
    physical = resolvedPhysicalAssessment(r),
    policy = physical.policy || fit.physical_policy || meta.physical_policy || {};
  const rows = [
    [tr("global_omp"), selectedName, ""],
    [tr("source"), selectedSource, ""],
    [tr("real_form"), selection.real_form || input.real_form || "-", ""],
    [tr("imag_form"), selection.imaginary_form || input.imaginary_form || "-", ""],
    [tr("reference"), selection.reference || "-", ""],
    [tr("fit_enabled"), status, ""],
    [tr("physical_protocol"), policy.id || policy.title || "-", ""],
  ];
  if (Object.keys(drift).length)
    rows.push([
      tr("maximum_change"),
      Number.isFinite(Number(drift.maximum_percent)) ? `${opticalNumber(drift.maximum_percent)}%` : "∞",
      "",
    ]);
  if (fitNormalizationEnabled(fit))
    rows.push([
      tr("normalization"),
      fit.normalization_diagnostics?.fitted_scale ?? r.metrics?.normalization_after,
      "",
    ]);
  return `<h3>${esc(tr("final_choice"))}</h3>${summaryTableHtml(rows)}${driftNoticeHtml(r)}${physicalNoticeHtml(r)}`;
}

function calculationSummaryHtml(r) {
  const input = { ...(r.input || {}), ...(r.fit?.parameters || {}) },
    meta = r.solver_meta_after || r.solver_meta || {},
    frames = meta.energy_frames || {},
    sm = meta.s_matrix_diagnostics || {};
  const outputRange = r.data_card?.effective_series_angle_range_deg ||
    r.data_card?.output_angle_range_deg || [input.output_angle_min_deg, input.output_angle_max_deg];
  const fitRange = [input.fit_angle_min_deg, input.fit_angle_max_deg];
  const selectedPhysical = r.fit?.selected_physical_parameters || r.fit?.selected_parameters || [];
  const setup = [
    [tr("projectile"), input.projectile, ""],
    [tr("target"), input.target, ""],
    [tr("energy_lab"), frames.energy_lab_mev ?? input.energy_mev, "MeV"],
    [tr("energy_cm"), frames.energy_cm_mev, "MeV"],
    [tr("energy_frame"), input.energy_frame || "lab", ""],
    [tr("solver"), input.solver_mode || "numerov", ""],
    [tr("real_form"), input.real_form, ""],
    [tr("imag_form"), input.imaginary_form, ""],
  ];
  const integration = [
    [
      tr("output_angle_range"),
      Array.isArray(outputRange)
        ? `${opticalNumber(outputRange[0])}-${opticalNumber(outputRange[1])}`
        : outputRange,
      "deg",
    ],
    [tr("angle_step"), input.output_angle_step_deg, "deg"],
    [
      tr("fit_angle_range"),
      fitRange.every(Number.isFinite) ? `${opticalNumber(fitRange[0])}-${opticalNumber(fitRange[1])}` : "-",
      "deg",
    ],
    [tr("auto_integration_grid"), Boolean(input.auto_integration_grid), ""],
    [tr("auto_angle_padding"), input.auto_angle_padding_deg, "deg"],
    ["Rmax", input.rmax, "fm"],
    [tr("dr_fm").replace(/,.*$/, ""), input.radial_step, "fm"],
    ["Lcut", input.lcut, ""],
    ["Lmax", input.lmax ?? sm.partial_waves, ""],
  ];
  const drift = resolvedDriftAssessment(r),
    physical = resolvedPhysicalAssessment(r),
    metaFit = r.autofit_metadata || {};
  const fitRows = [
    [
      tr("fit_enabled"),
      r.fit?.success ? (r.fit.accepted ? tr("accepted") : tr("rejected")) : tr("no_fit"),
      "",
    ],
    [tr("fit_parameters_label"), selectedPhysical.join(", ") || "-", ""],
    [tr("limit_parameter_drift"), drift.limit_enabled ? tr("yes") : tr("no"), ""],
    [
      tr("maximum_change"),
      Object.keys(drift).length
        ? Number.isFinite(Number(drift.maximum_percent))
          ? opticalNumber(drift.maximum_percent)
          : "∞"
        : null,
      "%",
    ],
    [tr("enforce_physical_bounds"), physical.enforced === false ? tr("no") : tr("yes"), ""],
    [tr("agent_variant"), metaFit.agent_variant || null, ""],
    [tr("bound_parameters"), (metaFit.parameters_fixed_at_bounds || []).join(", ") || null, ""],
  ];
  if (fitNormalizationEnabled(r.fit || {}))
    fitRows.push([
      tr("normalization"),
      r.fit?.normalization_diagnostics?.fitted_scale ?? r.metrics?.normalization_after,
      "",
    ]);
  return (
    `<h3>${esc(tr("calculation_parameters"))}</h3>` +
    `<div class="result-detail-grid"><section class="result-detail-section">` +
    `<h4>${esc(tr("current_calculation"))}</h4>${summaryTableHtml(setup)}</section>` +
    `<section class="result-detail-section"><h4>${esc(tr("integration"))}</h4>${summaryTableHtml(integration)}</section>` +
    `<section class="result-detail-section"><h4>${esc(tr("fitting"))}</h4>${summaryTableHtml(fitRows)}</section></div>`
  );
}

function resultSections(r) {
  const meta = r.solver_meta || {},
    frames = meta.energy_frames || {},
    intsBefore = r.integral_cross_sections || {},
    intsAfter = r.integral_cross_sections_after || {},
    validation = r.validation_after || r.validation_before || {},
    quality = r.quality_after || r.quality_before || {},
    stats = r.fit?.statistical_diagnostics || {},
    sm = (r.solver_meta_after || meta).s_matrix_diagnostics || {};
  const potential = r.potential_after || r.potential || {},
    geometry = potential.geometry || {},
    vols = validation.volume_integrals || {},
    input = r.fit?.parameters ? { ...(r.input || {}), ...(r.fit.parameters || {}) } : r.input || {};
  return [
    {
      title: tr("kinematics"),
      rows: [
        [tr("energy_lab"), frames.energy_lab_mev, "MeV"],
        [tr("energy_cm"), frames.energy_cm_mev, "MeV"],
        [tr("wave_number"), meta.k_fm_minus_1, "fm⁻¹"],
        [tr("sommerfeld"), meta.eta, ""],
      ],
    },
    {
      title: tr("cross_sections"),
      rows: [
        [tr("sigma_reaction"), intsAfter.sigma_reaction_mb ?? intsBefore.sigma_reaction_mb, "mb"],
        [tr("sigma_elastic"), intsAfter.sigma_elastic_mb ?? intsBefore.sigma_elastic_mb, "mb"],
        [tr("partial_waves"), sm.partial_waves, ""],
      ],
    },
    {
      title: tr("fit_quality"),
      rows: [
        [tr("chi2_point"), quality.chi2_per_point, ""],
        [tr("aicc"), quality.aicc, ""],
        [tr("bic"), quality.bic, ""],
        [tr("validation"), validation.score, validation.ok ? "OK" : "CHECK"],
      ],
    },
    {
      title: tr("geometry_short"),
      rows: [
        ["Rmax", r.input?.rmax, "fm"],
        [tr("dr_fm").replace(/,.*$/, ""), r.input?.radial_step, "fm"],
        ["Lmax", r.input?.lmax || sm.partial_waves, ""],
        ["r₀ projectile", geometry.projectile_radius_r0, "fm"],
        ["R projectile", geometry.projectile_radius_fm, "fm"],
        ["r₀ target", geometry.target_radius_r0, "fm"],
        ["R target", geometry.target_radius_fm, "fm"],
        ["r₀ Coulomb", geometry.coulomb_r0 ?? input.coulomb_r0, "fm"],
      ],
    },
    {
      title: tr("real_spin_orbit"),
      rows: [
        ["Vso", input.spin_orbit_v0, "MeV"],
        ["Wso", input.spin_orbit_w0, "MeV"],
        ["rso", input.spin_orbit_real_r0 ?? input.spin_orbit_r0, "fm"],
        ["aso", input.spin_orbit_real_a ?? input.spin_orbit_a, "fm"],
      ],
    },
    {
      title: tr("volume_integrals"),
      rows: Object.entries(vols).map(([key, value]) => [key, value, "MeV·fm³"]),
    },
    {
      title: tr("fit_statistics"),
      rows: [
        [tr("matrix_rank"), stats.jacobian_rank ?? stats.rank, ""],
        [tr("condition_number"), stats.normal_matrix_condition ?? stats.condition_number, ""],
      ],
    },
  ].map((section) => ({
    ...section,
    rows: section.rows.filter(([, value]) => value !== undefined && value !== null),
  }));
}

function renderLegacyResultTable(r) {
  const sections = resultSections(r),
    priority = sections.slice(0, 4);
  $("legacyResultTable").innerHTML =
    `<h3>${esc(tr("physics_summary"))}</h3><div class="result-summary-grid">${priority
      .flatMap((section) =>
        section.rows
          .slice(0, 3)
          .map(
            ([label, value, unit]) =>
              `<div class="result-summary-card"><b>${opticalNumber(value)}${unit ? ` ${esc(unit)}` : ""}</b><span>${esc(label)}</span></div>`,
          ),
      )
      .join("")}</div>`;
  const warnings = [
    ...((r.validation_after || r.validation_before || {}).errors || []),
    ...((r.validation_after || r.validation_before || {}).warnings || []),
  ];
  state.resultDetailHtml =
    selectionSummaryHtml(r) +
    calculationSummaryHtml(r) +
    sections
      .map(
        (section) =>
          `<section class="result-detail-section"><h3>${esc(section.title)}</h3>` +
          `<div class="table-scroll"><table><tbody>${section.rows
            .map(
              ([label, value, unit]) =>
                `<tr><td>${esc(label)}</td><td>${opticalNumber(value, opticalDigitsForLabel(label))}</td><td>${esc(unit || "")}</td></tr>`,
            )
            .join("")}</tbody></table></div></section>`,
      )
      .join("") +
    warnings.map((w) => `<div class="notice">${esc(localizedText(w.message || w.code || w))}</div>`).join("");
}

function openResultDetails() {
  if (!state.opticalResult) return;
  $("resultModalContent").innerHTML = state.resultDetailHtml || "";
  $("resultModal").classList.remove("hidden");
}

export {
  agentActionsHtml,
  driftNoticeHtml,
  fitNormalizationEnabled,
  normalizationNoticeHtml,
  openResultDetails,
  opticalParameterMatrixHtml,
  physicalNoticeHtml,
  qualityMetrics,
  renderLegacyResultTable,
  renderOmpParameterTable,
  renderParameterComparison,
  resolvedDriftAssessment,
  seriesQualityHtml,
  summaryTableHtml,
};
