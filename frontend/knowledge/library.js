import { state } from "../core/state.js";
import { $, esc, toast, val } from "../core/controls.js";
import { api } from "../core/api.js";
import { tr } from "../core/language.js";
import { fmt } from "../charts/axes.js";

const KB_COUNT_LABELS = {
  article_inbox: "Article results",
  rules: "Rules",
  datasets: "Datasets",
  generated_frames: "Knowledge frames",
  validations: "Validations",
  agent_runs: "Agent runs",
  publications: "Publications",
  systematics_reports: "Systematics reports",
  article_reviews: "Legacy audit records",
};

function renderKnowledgeRuleTypes() {
  const select = $("knowledgeRuleType");
  if (!select) return;
  const current = select.value;
  const types = [
    ...new Set(state.knowledgeRules.map((r) => String(r.rule_type || "rule")).filter(Boolean)),
  ].sort();
  select.innerHTML =
    `<option value="">${esc(tr("all_rule_types"))}</option>` +
    types.map((t) => `<option value="${esc(t)}">${esc(t)}</option>`).join("");
  if (types.includes(current)) select.value = current;
}

function ruleEvidence(rule) {
  const evidence = rule.evidence || {};
  return typeof evidence === "object"
    ? evidence.fragment || evidence.text || rule.evidence_text || ""
    : rule.evidence_text || evidence || "";
}

function filterKnowledgeRules() {
  const query = (val("knowledgeRuleSearch") || "").trim().toLowerCase();
  const type = val("knowledgeRuleType");
  state.visibleKnowledgeRules = state.knowledgeRules.filter((rule) => {
    if (type && String(rule.rule_type || "rule") !== type) return false;
    const blob = [
      rule.id,
      rule.rule_type,
      rule.if,
      rule.then,
      rule.human_readable,
      rule.task_type,
      rule.source,
      rule.source_article_id,
      ruleEvidence(rule),
      JSON.stringify(rule.applicability || {}),
    ]
      .join(" ")
      .toLowerCase();
    return !query || blob.includes(query);
  });
  $("knowledgeRuleCount").textContent = state.visibleKnowledgeRules.length;
  $("knowledgeRuleList").innerHTML =
    state.visibleKnowledgeRules
      .map(
        (rule, index) =>
          `<div class="selection-item rule-card ${state.selectedKnowledgeRule?.id === rule.id ? "active" : ""}"` +
          ` data-click="selectKnowledgeRule" data-arg="${index}">` +
          `<div class="rule-card-head"><b>${esc(rule.rule_type || "rule")}</b>` +
          `<span class="pill">${fmt(Number(rule.confidence || 0) * 100)}%</span></div>` +
          `<small>${esc(rule.if || "")}</small><div class="rule-arrow">${esc(rule.then || "")}</div>` +
          `<small>${esc(rule.source || rule.source_article_id || "")}</small></div>`,
      )
      .join("") || `<div class="empty">${esc(tr("no_rules"))}</div>`;
  if (
    state.selectedKnowledgeRule &&
    !state.visibleKnowledgeRules.some((r) => r.id === state.selectedKnowledgeRule.id)
  ) {
    state.selectedKnowledgeRule = null;
    $("knowledgeRuleDetail").className = "rule-detail empty";
    $("knowledgeRuleDetail").textContent = tr("select_rule");
  }
}

function selectKnowledgeRule(index) {
  state.selectedKnowledgeRule = state.visibleKnowledgeRules[index] || null;
  filterKnowledgeRules();
  renderKnowledgeRuleDetail();
}

function renderKnowledgeRuleDetail() {
  const rule = state.selectedKnowledgeRule;
  const root = $("knowledgeRuleDetail");
  if (!rule) {
    root.className = "rule-detail empty";
    root.textContent = tr("select_rule");
    return;
  }
  const evidence = rule.evidence || {};
  const sourceUrl =
    (typeof evidence === "object" && (evidence.url || (evidence.doi && `https://doi.org/${evidence.doi}`))) ||
    rule.url ||
    "";
  const limitations = (rule.limitations || []).map((x) => `<li>${esc(x)}</li>`).join("");
  root.className = "rule-detail";
  root.innerHTML =
    `<div class="rule-detail-title"><div><span class="pill">${esc(rule.rule_type || "rule")}</span> ` +
    `<b>${esc(rule.id || "")}</b></div><span>${esc(tr("confidence"))}: ` +
    `<b>${fmt(Number(rule.confidence || 0) * 100)}%</b></span></div>` +
    `<section><h3>${esc(tr("condition"))}</h3><p>${esc(rule.if || "")}</p></section>` +
    `<section><h3>${esc(tr("action"))}</h3><p>${esc(rule.then || "")}</p></section>` +
    `<section><h3>${esc(tr("applicability"))}</h3>` +
    `<pre>${esc(JSON.stringify(rule.applicability || {}, null, 2))}</pre></section>` +
    `<section><h3>${esc(tr("evidence"))}</h3><p>${esc(ruleEvidence(rule) || "-")}</p></section>` +
    `<section><h3>${esc(tr("source"))}</h3><p>${sourceUrl ? `<a href="${esc(sourceUrl)}" target="_blank" rel="noopener">${esc(sourceUrl)}</a>` : "-"}</p>` +
    `<small>${esc(rule.source_article_id || rule.source || "")}</small></section>${
      limitations ? `<section><h3>${esc(tr("limitations"))}</h3><ul>${limitations}</ul></section>` : ""
    }`;
}

function renderArticleExtractions() {
  const root = $("articleExtractionList");
  if (!root) return;
  root.innerHTML =
    state.articleExtractions
      .slice(0, 12)
      .map(
        (item) =>
          `<div class="selection-item"><b>${esc(item.title || item.source_name || item.id)}</b>` +
          `<small>${(item.rules || []).length} ${esc(tr("active_rules"))} · ${esc(item.kb_status || "visible")}</small>` +
          `<small>${esc(item.publication?.doi || item.source_path || "")}</small></div>`,
      )
      .join("") || `<div class="empty">${esc(tr("no_article_results"))}</div>`;
}

function renderKnowledgeView() {
  renderKnowledgeRuleTypes();
  filterKnowledgeRules();
  renderKnowledgeRuleDetail();
  renderArticleExtractions();
}

async function loadKnowledgeRules() {
  try {
    const data = await api("/kb/rules?limit=5000");
    state.knowledgeRules = data.items || [];
    renderKnowledgeView();
  } catch (e) {
    toast(e.message);
  }
}

async function syncSavedArticleResults() {
  try {
    const result = await api("/kb/sync-articles", { method: "POST", body: "{}" });
    toast(tr("sync_complete"));
    $("knowledgeSyncState").textContent =
      `${result.articles_checked || 0} ${tr("saved_article_results")}; +${result.rules || 0} rules`;
    await loadKnowledge();
  } catch (e) {
    toast(e.message);
  }
}

async function loadKnowledge() {
  try {
    const [kb, runs, rules, articles] = await Promise.all([
      api("/kb/overview"),
      api("/research-runs?limit=20"),
      api("/kb/rules?limit=5000"),
      api("/articles/extractions?limit=200"),
    ]);
    state.knowledgeRules = rules.items || [];
    state.articleExtractions = articles.items || [];
    $("kbOverview").innerHTML = Object.entries(kb.counts || {})
      .filter(([k]) => k !== "article_reviews")
      .map(([k, v]) => `<div class="metric"><b>${v}</b><span>${esc(KB_COUNT_LABELS[k] || k)}</span></div>`)
      .join("");
    const sync = kb.automatic_ingestion || {};
    $("knowledgeSyncState").textContent =
      `${tr("rules_added_automatically")} · ${sync.articles_checked || 0} ${tr("saved_article_results")}`;
    $("recentRuns").innerHTML =
      (runs.items || [])
        .map(
          (r) =>
            `<div class="selection-item"><b>${esc(r.name || r.id)}</b>` +
            `<small>${esc(r.kind)} · ${new Date((r.created_at || r.saved_at || 0) * 1000).toLocaleString()}</small></div>`,
        )
        .join("") || `<div class="empty">-</div>`;
    renderKnowledgeView();
  } catch (e) {
    toast(e.message);
  }
}

export {
  filterKnowledgeRules,
  loadKnowledge,
  loadKnowledgeRules,
  renderKnowledgeView,
  selectKnowledgeRule,
  syncSavedArticleResults,
};
