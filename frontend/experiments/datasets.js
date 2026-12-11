import { state } from "../core/state.js";
import { num, val } from "../core/controls.js";
import { tr } from "../core/language.js";
import { pointUncertainty } from "./search.js";

function solverParticleAlias(value) {
  const raw = String(value ?? "").trim(),
    key = raw
      .toLowerCase()
      .replace(/[\s_]+/g, "")
      .replace(/[\u2013\u2014]/g, "-");
  const compact = key.replace(/[^a-zа-я0-9]+/g, "");
  const aliases = {
    p: "H-1",
    p1: "H-1",
    h1: "H-1",
    proton: "H-1",
    d: "H-2",
    d2: "H-2",
    h2: "H-2",
    deuteron: "H-2",
    t: "H-3",
    t3: "H-3",
    h3: "H-3",
    triton: "H-3",
    a: "He-4",
    alpha: "He-4",
    he4: "He-4",
    n: "n",
    n1: "n",
    neutron: "n",
  };
  return aliases[compact] || raw;
}

function particleText(value) {
  if (value && typeof value === "object")
    return solverParticleAlias(
      value.solver_normalized || value.normalized || value.compact || value.raw || "",
    );
  return solverParticleAlias(value);
}

function normalizedParticle(value) {
  const canonical = solverParticleAlias(particleText(value))
    .toLowerCase()
    .replace(/[^a-zа-я0-9]+/g, "");
  const aliases = {
    p: "h1",
    p1: "h1",
    proton: "h1",
    d: "h2",
    d2: "h2",
    deuteron: "h2",
    t: "h3",
    t3: "h3",
    triton: "h3",
    a: "he4",
    alpha: "he4",
  };
  return aliases[canonical] || canonical;
}

function observableDisplay(d) {
  const observable = String(d?.observable || d?.metadata?.observable || "").toLowerCase(),
    unit = String(d?.y_unit || d?.metadata?.y_unit || "").toLowerCase();
  if (observable.includes("rutherford")) return "σ/σR · ratio";
  if (observable.includes("mott")) return "σ/σM · ratio";
  if (observable.includes("dimensionless") || unit.includes("ratio") || unit.includes("no-dim"))
    return "dimensionless ratio · review";
  return "dσ/dΩ · mb/sr";
}

function datasetAuthors(d) {
  const meta = d?.metadata || {},
    raw = d?.authors ?? meta.authors ?? meta.author ?? meta.exfor_record?.A1 ?? meta.exfor_record?.authors;
  return Array.isArray(raw)
    ? raw.filter(Boolean).map(String)
    : String(raw || "")
        .split(/\s*;\s*|\s*\|\s*|\s+AND\s+/i)
        .filter(Boolean);
}

function datasetComment(d) {
  const meta = d?.metadata || {};
  return (
    d?.comment || meta.comment || meta.comments || meta.exfor_record?.CMT || meta.exfor_record?.comment || ""
  );
}

function datasetReference(d) {
  const meta = d?.metadata || {},
    prov = d?.provenance || {};
  return d?.reference || meta.reference || meta.doi || prov.reference || meta.exfor_record?.ref || "";
}

function datasetQuality(d) {
  if (!d) return { score: 0, label: "low", reasons: [] };
  const ready = d.quality_summary;
  if (ready?.score !== undefined) {
    const reasons = state.lang === "ru" ? ready.reasons_ru || ready.reasons || [] : ready.reasons || [];
    return {
      ...ready,
      reasons,
      labelKey: Number(ready.score) >= 75 ? "high" : Number(ready.score) >= 45 ? "medium" : "low",
    };
  }
  const pts = d.points || [],
    q = d.quality || {};
  let score = Math.min(45, pts.length * 1.5);
  const reasons = [];
  const uncertaintyCount = pts.filter((p) => Number.isFinite(pointUncertainty(p))).length;
  if (uncertaintyCount) {
    score += 20;
    reasons.push(`${uncertaintyCount}/${pts.length} ${tr("quality_uncertainties")}`);
  }
  if (
    q.experimental ||
    String(d.source || "")
      .toLowerCase()
      .includes("exfor")
  ) {
    score += 20;
    reasons.push(tr("quality_experimental"));
  }
  if (datasetReference(d) || d.source_id) {
    score += 10;
    reasons.push(tr("quality_source"));
  }
  if (d.energy_mev !== undefined && d.energy_mev !== null) score += 5;
  if (q.demo_only) score = Math.min(score, 20);
  score = Math.max(0, Math.min(100, Math.round(score)));
  return { score, labelKey: score >= 75 ? "high" : score >= 45 ? "medium" : "low", reasons };
}

function datasetSystem(d) {
  return `${particleText(d?.projectile) || "?"} + ${particleText(d?.target) || "?"}`;
}

function datasetById(id) {
  return (
    state.datasets.find((d) => String(d.id) === String(id)) ||
    (state.currentDataset && String(state.currentDataset.id) === String(id) ? state.currentDataset : null)
  );
}

function datasetCompatibleWithWorkspace(d) {
  if (!d) return false;
  const p = normalizedParticle(d.projectile),
    t = normalizedParticle(d.target),
    wp = normalizedParticle(val("wsProjectile")),
    wt = normalizedParticle(val("wsTarget"));
  if (!p || !t || p !== wp || t !== wt) return false;
  const de = Number(d.energy_mev),
    we = num("wsEnergy");
  if (Number.isFinite(de) && Number.isFinite(we)) {
    const tol = Math.max(2, 0.25 * Math.max(Math.abs(we), 1));
    if (Math.abs(de - we) > tol) return false;
  }
  return true;
}

export {
  datasetAuthors,
  datasetById,
  datasetComment,
  datasetCompatibleWithWorkspace,
  datasetQuality,
  datasetReference,
  datasetSystem,
  normalizedParticle,
  observableDisplay,
  particleText,
};
