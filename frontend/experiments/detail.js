import { state } from "../core/state.js";
import { $, esc, toast } from "../core/controls.js";
import { tr } from "../core/language.js";
import { downloadBlob, safeFilename } from "../charts/export.js";
import { fmt } from "../charts/axes.js";
import { drawCrossSection } from "../charts/cross-section.js";
import {
  datasetAuthors,
  datasetComment,
  datasetQuality,
  datasetReference,
  datasetSystem,
  observableDisplay,
  particleText,
} from "./datasets.js";
import {
  datasetSourceUrl,
  formatExforSubentry,
  pointUncertainty,
  pointUncertaintyPercent,
} from "./search.js";

function downloadExperimentData() {
  const d = state.currentExperiment;
  if (!d) return toast(tr("no_data"));
  const rows = (d.points || []).map((point) => [
    point.angle_deg ?? point.angle,
    point.source_angle_deg ?? "",
    point.source_angle_frame ?? d.metadata?.source_angle_frame ?? d.angle_frame ?? "",
    point.value ?? point.data,
    Number.isFinite(pointUncertaintyPercent(point)) ? pointUncertaintyPercent(point) : "",
    Number.isFinite(pointUncertainty(point)) ? pointUncertainty(point) : "",
  ]);
  const quote = (value) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const metadata = [
    ["dataset_id", d.id || d.source_id || ""],
    ["projectile", particleText(d.projectile)],
    ["target", particleText(d.target)],
    ["energy_mev", d.energy_mev ?? ""],
    ["energy_frame", d.energy_frame || ""],
    ["angle_frame", "cm"],
    ["source_angle_frame", d.metadata?.source_angle_frame || ""],
    ["observable", d.observable || ""],
    ["unit", d.y_unit || ""],
    ["reaction", d.reaction || d.metadata?.reaction || ""],
    ["source_url", datasetSourceUrl(d)],
  ];
  const lines = [
    ...metadata.map((row) => `# ${row[0]}: ${row[1]}`),
    [
      "theta_cm_deg",
      "theta_source_deg",
      "source_angle_frame",
      "value",
      "uncertainty_percent",
      "uncertainty_absolute",
    ]
      .map(quote)
      .join(","),
    ...rows.map((row) => row.map(quote).join(",")),
  ];
  downloadBlob(
    new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }),
    `${safeFilename(d.title || d.id || "nrv_experiment")}.csv`,
  );
}

function renderExperiment(d) {
  const meta = d.metadata || {},
    prov = d.provenance || {},
    authors = datasetAuthors(d),
    comment = datasetComment(d),
    reference = datasetReference(d),
    q = datasetQuality(d);
  state.currentExperiment = d;
  $("experimentDownloadBtn").disabled = !(d.points || []).length;
  const sourceUrl = datasetSourceUrl(d);
  $("experimentHeader").innerHTML =
    `<h2>${esc(d.title || d.id)}</h2><div class="muted">${esc(datasetSystem(d))} · ${esc(d.energy_mev ?? "?")} MeV (${esc(d.energy_frame || "lab")}) · ${esc(observableDisplay(d))}</div>${
      sourceUrl
        ? `<a class="source-link" href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer">${esc(tr("open_exfor"))}</a>`
        : ""
    }`;
  const pts = d.points || [],
    uncertaintyCount = pts.filter((p) => Number.isFinite(pointUncertainty(p))).length,
    coverage = Math.round((uncertaintyCount / Math.max(1, pts.length)) * 100);
  const errors = pts.map(pointUncertainty);
  drawCrossSection(
    "experimentChart",
    pts.map((p) => Number(p.angle_deg ?? p.angle)),
    pts.map((p) => Number(p.value ?? p.data)),
    errors,
    [],
    [],
    {
      experimentOnly: true,
      yLabel: String(d.observable || "").includes("rutherford")
        ? "σ/σR"
        : String(d.observable || "").includes("mott")
          ? "σ/σM"
          : String(d.observable || "").includes("ratio")
            ? "ratio"
            : "dσ/dΩ, mb/sr",
    },
  );
  $("experimentQuality").innerHTML =
    `<div class="quality-badge ${q.labelKey || ""}">` +
    `<b>${esc(tr("dataset_quality"))}: ${q.score}/100</b>` +
    `<div>${esc(tr(`quality_${q.labelKey || "low"}`))}</div></div>` +
    `<div class="quality-reasons">${esc((q.reasons || []).join(" · ") || `${pts.length} ${tr("points")}`)}</div>`;
  $("uncertaintyCoverage").textContent = uncertaintyCount ? `σ ${coverage}%` : "σ -";
  const entry =
    meta.exfor_entry_display ||
    meta.dataset_id_display ||
    formatExforSubentry(
      meta.exfor_entry || meta.entry || meta.dataset_id || meta.exfor_record?.Entry || d.source_id || d.id,
    );
  const identity = meta.reaction_identity || {},
    audit = meta.point_count_audit || {},
    literature = meta.literature_point_count_audit;
  const identityText = identity.parsed
    ? `${identity.projectile} + ${identity.target}`
    : d.reaction || meta.reaction || "-";
  const pointAudit =
    [
      audit.raw_points_count ?? audit.downloaded_points,
      audit.retained_points_count ?? pts.length,
      audit.unique_angles_count,
    ]
      .filter((x) => x !== undefined)
      .join(" / ") || String(pts.length);
  const conversion = meta.unit_conversion || {},
    conversionText =
      [
        conversion.raw_unit,
        conversion.canonical_unit,
        conversion.scale_to_mb_sr !== undefined ? `×${conversion.scale_to_mb_sr}` : null,
      ]
        .filter(Boolean)
        .join(" / ") || "-",
    coord = meta.coordinate_conversion || meta.reference_frame_audit || {};
  const coordinateText = `θ: ${
    coord.source_angle_frame || meta.source_angle_frame || "?"
  } / ${coord.canonical_angle_frame || d.angle_frame || "cm"}; dσ/dΩ: ${
    coord.source_value_frame || meta.source_value_frame || "?"
  } / ${coord.canonical_value_frame || d.value_frame || "cm"}${
    coord.cross_section_jacobian_applied ? " (Jacobian)" : ""
  }`;
  const values = [
    [tr("authors"), authors.join(", ") || tr("authors_unavailable")],
    [tr("comment"), comment || "-"],
    [tr("source"), prov.source || d.source || "-"],
    [tr("entry"), entry],
    [
      "Actual beam energy",
      `${meta.actual_energy_mev ?? d.energy_mev ?? "-"} MeV (${meta.energy_frame || d.energy_frame || "lab"})`,
    ],
    [tr("coordinate_audit"), coordinateText],
    [tr("units"), `${d.x_unit || "deg"} / ${d.y_unit || "-"}`],
    ["Observable", `${observableDisplay(d)} · ${meta.observable_inference || ""}`],
    ["Unit conversion", conversionText],
    ["Reaction identity", identityText],
    ["Point audit", pointAudit],
    [
      tr("uncertainty_coverage"),
      uncertaintyCount
        ? `${uncertaintyCount}/${pts.length} (${coverage}%)`
        : `0/${pts.length} (not reported)`,
    ],
    [
      "Uncertainty semantics",
      `${meta.uncertainty_schema?.primary_mode || "missing"}; ${
        (meta.uncertainty_schema?.columns || [])
          .map((x) => `${x.name}${x.unit ? ` [${x.unit}]` : ""}`)
          .join(", ") || "no reported error column"
      }`,
    ],
    [tr("reference"), reference || "-"],
  ];
  $("experimentMeta").innerHTML =
    values.map(([k, v]) => `<div><b>${esc(k)}</b>${esc(v)}</div>`).join("") +
    (meta.identity_warning ? `<div class="notice full-width">${esc(meta.identity_warning)}</div>` : "") +
    (literature
      ? `<div class="notice full-width"><b>${esc(literature.benchmark)}</b>: EXFOR ${esc(literature.exfor_retained_rows)}, article ${esc(literature.article_points)}; Δ=${esc(literature.difference)}. ${esc(literature.note || "")}</div>`
      : "");
  $("pointTable").innerHTML = pts
    .map(
      (p) =>
        `<tr><td>${fmt(p.angle_deg ?? p.angle)}</td><td>${p.source_angle_deg !== undefined ? `${fmt(p.source_angle_deg)}` : "-"}</td>` +
        `<td>${fmt(p.value ?? p.data)}</td><td>${fmt(pointUncertaintyPercent(p))}</td></tr>`,
    )
    .join("");
}

export { downloadExperimentData, renderExperiment };
