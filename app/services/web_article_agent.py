from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from app.config import (
    ARTICLES_ROOT,
    OLLAMA_MODEL,
    OPENALEX_API_KEY,
    WEB_HTTP_WORKERS,
)
from app.services.article_agent import parse_article_file, parse_article_text
from app.services.json_files import append_record, latest_records, read_object, write_object
from app.services.kb_store import append_article_extraction, ingest_article_extraction
from app.services.local_llm import LocalLLMError, generate_text
from app.services.local_llm import status as llm_status
from app.services.scholarly_search import (
    ScholarlyRecord,
    download_open_fulltext,
    enrich_scholarly_record,
    search_scholarly_sources,
)

WEB_JOBS_DIR = ARTICLES_ROOT / "web_jobs"
WEB_MANIFEST_PATH = ARTICLES_ROOT / "web_discovery_manifest.jsonl"
WEB_JOBS_DIR.mkdir(parents=True, exist_ok=True)
_LOCK = threading.Lock()

WEB_AGENT_PROFILES: dict[str, dict[str, Any]] = {
    "fast": {
        "planner_llm": False,
        "max_queries": 3,
        "search_rounds": 1,
        "use_arxiv": False,
        "landing_html": False,
        "enrich_limit": 10,
        "llm_limit": 8,
        "llm_num_ctx": 3072,
        "llm_num_predict": 550,
        "llm_max_retries": 0,
        "llm_timeout": 120,
        "http_workers": 6,
    },
    "balanced": {
        "planner_llm": True,
        "max_queries": 5,
        "search_rounds": 1,
        "use_arxiv": True,
        "landing_html": True,
        "enrich_limit": 18,
        "llm_limit": 12,
        "llm_num_ctx": 4096,
        "llm_num_predict": 750,
        "llm_max_retries": 0,
        "llm_timeout": 180,
        "http_workers": 6,
    },
    "deep": {
        "planner_llm": True,
        "max_queries": 9,
        "search_rounds": 2,
        "use_arxiv": True,
        "landing_html": True,
        "enrich_limit": 100,
        "llm_limit": 100,
        "llm_num_ctx": 12288,
        "llm_num_predict": 1200,
        "llm_max_retries": 1,
        "llm_timeout": 300,
        "http_workers": 4,
    },
}

SEARCH_PLANNER_SYSTEM = """Ты планировщик научного поиска NRV по ядерным реакциям.
Не выдумывай статьи, DOI и авторов. Ответь только строками вида QUERY: <англоязычный запрос>.
Никакого JSON, Markdown и пояснений. Нужны короткие запросы для OpenAlex, Crossref и arXiv.
"""
SEARCH_PLANNER_PROMPT = """Цель поиска: {objective}

Сформируй 3-7 поисковых запросов. Покрой основной предмет, projectile/target, global optical potential,
область применимости, failures/limitations, elastic angular distributions и coupled channels, если уместно.
Каждая строка строго: QUERY: ...
"""
REFINEMENT_PROMPT = """Цель поиска: {objective}
Уже найденные публикации:
{papers}

Предложи до 4 новых запросов, которые помогут найти аннотации, параметры, диапазоны применимости или независимую проверку.
Не повторяй исходные формулировки. Каждая строка строго: QUERY: ...
"""

NUCLEAR_POSITIVE_TERMS = (
    "nuclear",
    "nucleus",
    "nuclei",
    "nucleon",
    "neutron",
    "proton",
    "deuteron",
    "triton",
    "alpha-nucleus",
    "alpha nucleus",
    "pion-nucleus",
    "pion nucleus",
    "heavy ion",
    "heavy-ion",
    "isotope",
    "isotopic",
    "compound nucleus",
    "nucleus scattering",
    "nucleus elastic",
    "coupled-channel",
    "coupled channel",
    "reaction cross section",
    "fusion reaction",
    "fission",
    "radioactive",
    "ripl",
    "exfor",
    "hauser-feshbach",
    "dwba",
    "actinide",
)
NON_NUCLEAR_PATTERNS = (
    r"electron(?:s)? and positron(?:s)?.*by atoms",
    r"electron.*scattering by atoms",
    r"positron.*scattering by atoms",
    r"electron[- ]nucleus scattering",
    r"atomic optical potential",
    r"molecular scattering",
    r"light scattering",
    r"optical fiber",
    r"photonics",
    r"refractive index",
    r"computer vision",
)
ELEMENTS = (
    "H",
    "He",
    "Li",
    "Be",
    "B",
    "C",
    "N",
    "O",
    "F",
    "Ne",
    "Na",
    "Mg",
    "Al",
    "Si",
    "P",
    "S",
    "Cl",
    "Ar",
    "K",
    "Ca",
    "Sc",
    "Ti",
    "V",
    "Cr",
    "Mn",
    "Fe",
    "Co",
    "Ni",
    "Cu",
    "Zn",
    "Ga",
    "Ge",
    "As",
    "Se",
    "Br",
    "Kr",
    "Rb",
    "Sr",
    "Y",
    "Zr",
    "Nb",
    "Mo",
    "Tc",
    "Ru",
    "Rh",
    "Pd",
    "Ag",
    "Cd",
    "In",
    "Sn",
    "Sb",
    "Te",
    "I",
    "Xe",
    "Cs",
    "Ba",
    "La",
    "Ce",
    "Pr",
    "Nd",
    "Pm",
    "Sm",
    "Eu",
    "Gd",
    "Tb",
    "Dy",
    "Ho",
    "Er",
    "Tm",
    "Yb",
    "Lu",
    "Hf",
    "Ta",
    "W",
    "Re",
    "Os",
    "Ir",
    "Pt",
    "Au",
    "Hg",
    "Tl",
    "Pb",
    "Bi",
    "Po",
    "At",
    "Rn",
    "Fr",
    "Ra",
    "Ac",
    "Th",
    "Pa",
    "U",
    "Np",
    "Pu",
    "Am",
    "Cm",
    "Bk",
    "Cf",
    "Es",
    "Fm",
    "Md",
    "No",
    "Lr",
)
ELEMENT_ALT = "|".join(sorted(ELEMENTS, key=len, reverse=True))
ISOTOPE = rf"\d{{1,3}}\s*(?:{ELEMENT_ALT})"
ISOTOPE_PAIR_RE = re.compile(rf"{ISOTOPE}\s*\+\s*{ISOTOPE}")
ISOTOPE_PROJECTILE_RE = re.compile(rf"(?:{ISOTOPE})(?:\s*[-\u2013]\s*nucleus|\s+projectiles?)", re.I)
ISOTOPE_SERIES_RE = re.compile(rf"\d{{1,3}}\s*,\s*\d{{1,3}}\s*(?:{ELEMENT_ALT})", re.I)
ANY_ISOTOPE_RE = re.compile(ISOTOPE)


def _stable_key(record: ScholarlyRecord) -> str:
    seed = record.doi or record.source_record_id or re.sub(r"\W+", " ", record.title.lower()).strip()
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _article_id(record: ScholarlyRecord) -> str:
    return f"ARTICLE-{hashlib.sha1(_stable_key(record).encode('utf-8')).hexdigest()[:12]}"


def _record_manifest(item: dict[str, Any]) -> None:
    with _LOCK:
        append_record(WEB_MANIFEST_PATH, item)


def _dedupe_queries(values: list[str], maximum: int = 8) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        query = re.sub(r"\s+", " ", str(value or "")).strip(' -•\t\r\n"')
        key = query.lower()
        if len(query) < 3 or key in seen:
            continue
        seen.add(key)
        result.append(query[:160])
        if len(result) >= maximum:
            break
    return result


def _parse_query_lines(raw: str, maximum: int) -> list[str]:
    text = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.I | re.S)
    text = re.sub(r"```[A-Za-z]*", "", text).replace("```", "")
    values: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = re.match(r"^(?:QUERY|SEARCH QUERY)\s*:\s*(.+)$", line, flags=re.I)
        if match:
            values.append(match.group(1))
            continue
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line).strip()
        if 3 <= len(line) <= 180 and not line.lower().startswith(("note:", "queries:", "here are")):
            values.append(line)
    return _dedupe_queries(values, maximum=maximum)


def deterministic_search_queries(objective: str) -> list[str]:
    objective = re.sub(r"\s+", " ", objective).strip()
    low = objective.lower()
    queries = [objective]
    if any(term in low for term in ("оптичес", "optical", "потенциал", "potential")):
        queries.extend(
            [
                f"{objective} nuclear optical model",
                f"{objective} global optical potential systematics",
                f"{objective} elastic scattering angular distribution nucleus",
                f"{objective} coupled channels dispersive optical model nuclear",
                f"{objective} limitations failure applicability range",
            ]
        )
    elif any(term in low for term in ("упруг", "elastic", "рассеян", "scattering")):
        queries.extend(
            [
                f"{objective} nuclear optical model analysis",
                f"{objective} differential cross section angular distribution nucleus",
                f"{objective} global potential parameters nuclear",
            ]
        )
    elif any(term in low for term in ("fusion", "слиян", "evaporation", "compound")):
        queries.extend(
            [
                f"{objective} heavy ion fusion excitation function",
                f"{objective} coupled channels fusion barrier",
                f"{objective} evaporation residue cross section",
            ]
        )
    else:
        queries.extend(
            [
                f"{objective} nuclear reaction",
                f"{objective} experimental nuclear cross section",
                f"{objective} nuclear reaction model",
            ]
        )
    return _dedupe_queries(queries)


def plan_search_queries(objective: str, *, use_llm: bool = True, maximum_queries: int = 7) -> dict[str, Any]:
    fallback = deterministic_search_queries(objective)[: max(1, int(maximum_queries))]
    info = llm_status()
    if not use_llm or not info.get("available"):
        return {
            "queries": fallback,
            "planner": "deterministic",
            "protocol": "query_lines_v2",
            "model": OLLAMA_MODEL,
            "error": None if not use_llm else "Ollama недоступна; использован deterministic planner.",
        }
    try:
        raw = generate_text(
            SEARCH_PLANNER_PROMPT.format(objective=objective),
            system=SEARCH_PLANNER_SYSTEM,
            temperature=0.1,
        )
        model_queries = _parse_query_lines(raw, maximum=max(1, int(maximum_queries)))
        if not model_queries:
            raise LocalLLMError("Модель не вернула ни одной строки QUERY.")
        return {
            "queries": _dedupe_queries(model_queries + fallback, maximum=max(1, int(maximum_queries))),
            "planner": "local_llm_query_lines_plus_deterministic",
            "protocol": "query_lines_v2",
            "model": OLLAMA_MODEL,
            "raw_preview": raw[:500],
            "error": None,
        }
    except Exception as exc:
        return {
            "queries": fallback,
            "planner": "deterministic_after_llm_error",
            "protocol": "query_lines_v2",
            "model": OLLAMA_MODEL,
            "error": str(exc),
        }


def refine_queries(objective: str, records: list[ScholarlyRecord], *, use_llm: bool = True) -> list[str]:
    deterministic = [record.title for record in records if not record.abstract][:4]
    if not use_llm or not records or not llm_status().get("available"):
        return _dedupe_queries(deterministic, maximum=4)
    papers = "\n".join(
        f"- {item.title} ({item.year or 'n.d.'}): {(item.abstract or 'no abstract')[:260]}"
        for item in records[:10]
    )
    try:
        raw = generate_text(
            REFINEMENT_PROMPT.format(objective=objective, papers=papers[:7000]),
            system=SEARCH_PLANNER_SYSTEM,
            temperature=0.1,
        )
        return _dedupe_queries(_parse_query_lines(raw, maximum=4) + deterministic, maximum=6)
    except Exception as exc:
        logging.getLogger(__name__).debug("Уточнение поискового запроса: %s", type(exc).__name__)
        return _dedupe_queries(deterministic, maximum=4)


def assess_nuclear_domain(record: ScholarlyRecord) -> dict[str, Any]:
    title = record.title
    abstract = record.abstract or ""
    text = f"{title}\n{abstract}"
    low = text.lower()
    negative_hits = [pattern for pattern in NON_NUCLEAR_PATTERNS if re.search(pattern, text, flags=re.I)]
    positive_hits = [term for term in NUCLEAR_POSITIVE_TERMS if term in low]
    isotope_pair = bool(ISOTOPE_PAIR_RE.search(text))
    isotope_projectile = bool(ISOTOPE_PROJECTILE_RE.search(text) or ISOTOPE_SERIES_RE.search(text))
    isotope_count = len(ANY_ISOTOPE_RE.findall(text))
    explicit_reaction = isotope_pair or isotope_projectile or (isotope_count >= 2 and "scattering" in low)
    projectile_nucleus = bool(
        re.search(r"(?:neutron|proton|deuteron|triton|alpha|pion|nucleon)[- ]nucleus", low)
    )
    optical_elastic = bool(
        re.search(r"optical[- ]model|optical potential", low) and "elastic scattering" in low
    )
    query_low = str(record.search_query or "").lower()
    nuclear_search_context = bool(
        re.search(r"optical[- ]model|optical potential", low)
        and any(
            term in query_low
            for term in ("nuclear", "nucleus", "neutron", "proton", "heavy ion", "elastic scattering")
        )
    )
    strong_nuclear = bool(positive_hits or explicit_reaction or projectile_nucleus)

    accepted = not negative_hits and (strong_nuclear or optical_elastic or nuclear_search_context)
    score = (
        len(set(positive_hits))
        + 4 * int(explicit_reaction)
        + 3 * int(projectile_nucleus)
        + 2 * int(optical_elastic)
        + int(nuclear_search_context)
        - 8 * len(negative_hits)
    )
    signals = []
    if explicit_reaction:
        signals.append("isotope_reaction_notation")
    if projectile_nucleus:
        signals.append("projectile_nucleus_phrase")
    if optical_elastic:
        signals.append("optical_model_elastic_scattering")
    if nuclear_search_context:
        signals.append("nuclear_search_context")
    signals.extend(sorted(set(positive_hits))[:10])
    return {
        "accepted": accepted,
        "score": score,
        "signals": signals,
        "negative_hits": negative_hits,
        "reason": (
            "Ядерная тематика подтверждена изотопной записью, projectile-nucleus конструкцией или предметными терминами."
            if accepted
            else "Запись отклонена: найден явный неядерный контекст либо отсутствуют признаки ядерной реакции."
        ),
    }


OBJECTIVE_STOPWORDS = {
    "the",
    "and",
    "for",
    "from",
    "with",
    "into",
    "about",
    "global",
    "systematics",
    "analysis",
    "model",
    "models",
    "potential",
    "potentials",
    "scattering",
    "elastic",
    "nuclear",
    "nucleus",
    "поиск",
    "статьи",
    "модель",
    "модели",
    "потенциал",
    "рассеяние",
    "упругое",
    "ядерный",
}
OUT_OF_SCOPE_PATTERNS = (
    r"optical tweezer",
    r"qubits?",
    r"quantum espresso",
    r"climate model",
    r"glass transition",
    r"optical lattices?",
    r"micro-combs?",
    r"materials modelling",
    r"fission and fusion nuclear data library",
)


def assess_research_scope(record: ScholarlyRecord, objective: str) -> dict[str, Any]:
    text = f"{record.title}\n{record.abstract or ''}".lower()
    objective_low = str(objective or "").lower()
    negative_hits = [pattern for pattern in OUT_OF_SCOPE_PATTERNS if re.search(pattern, text, re.I)]
    optical_objective = any(
        term in objective_low for term in ("optical model", "optical potential", "оптическ")
    )
    elastic_objective = any(term in objective_low for term in ("elastic", "упруг"))
    fusion_objective = any(term in objective_low for term in ("fusion", "слиян"))

    core_hits: list[str] = []
    if re.search(r"optical[- ]model|optical potential|global potential", text):
        core_hits.append("optical_model_or_potential")
    if any(
        term in text
        for term in (
            "elastic scattering",
            "nucleus-nucleus",
            "neutron scattering",
            "proton scattering",
            "deuteron scattering",
            "alpha-nucleus",
            "pion-nucleus",
        )
    ):
        core_hits.append("reaction_scattering")
    if any(
        term in text
        for term in (
            "systematics",
            "global",
            "parameterization",
            "applicability",
            "dispersive",
            "coupled-channel",
            "microscopic",
            "developments",
            "review",
        )
    ):
        core_hits.append("systematics_or_model_family")
    if "fusion" in text or "fusion barrier" in text or "evaporation residue" in text:
        core_hits.append("fusion")

    tokens = {
        token for token in re.findall(r"[a-zа-я0-9-]{4,}", objective_low) if token not in OBJECTIVE_STOPWORDS
    }
    token_hits = sorted(token for token in tokens if token in text)

    if optical_objective:
        accepted = "optical_model_or_potential" in core_hits and (
            not elastic_objective
            or "reaction_scattering" in core_hits
            or "systematics_or_model_family" in core_hits
        )
    elif fusion_objective:
        accepted = "fusion" in core_hits
    else:
        accepted = len(token_hits) >= min(2, max(1, len(tokens))) or bool(core_hits)
    accepted = bool(accepted and not negative_hits)
    score = 3 * len(core_hits) + len(token_hits) - 10 * len(negative_hits)
    return {
        "accepted": accepted,
        "score": score,
        "signals": core_hits + token_hits[:8],
        "negative_hits": negative_hits,
        "reason": (
            "Публикация соответствует предмету текущего исследовательского запроса."
            if accepted
            else "Публикация относится к ядерной тематике формально, но не соответствует текущему предмету поиска."
        ),
    }


def combined_domain_assessment(record: ScholarlyRecord, objective: str) -> dict[str, Any]:
    nuclear = assess_nuclear_domain(record)
    objective_scope = assess_research_scope(record, objective)
    accepted = bool(nuclear.get("accepted") and objective_scope.get("accepted"))
    return {
        "accepted": accepted,
        "score": float(nuclear.get("score") or 0) + float(objective_scope.get("score") or 0),
        "signals": list(
            dict.fromkeys([*(nuclear.get("signals") or []), *(objective_scope.get("signals") or [])])
        ),
        "negative_hits": list(
            dict.fromkeys(
                [*(nuclear.get("negative_hits") or []), *(objective_scope.get("negative_hits") or [])]
            )
        ),
        "nuclear": nuclear,
        "objective_scope": objective_scope,
        "reason": (
            "Ядерная тематика и соответствие исследовательской цели подтверждены."
            if accepted
            else f"{nuclear.get('reason', '')} {objective_scope.get('reason', '')}".strip()
        ),
    }


def _llm_information_score(record: ScholarlyRecord, objective: str) -> float:
    abstract = record.abstract or ""
    low = f"{record.title} {abstract}".lower()
    information_terms = (
        "range",
        "mev",
        "target",
        "mass",
        "reproduces",
        "agreement",
        "fails",
        "disagreement",
        "underpredict",
        "overpredict",
        "parameter",
        "systematics",
        "valid",
        "applicable",
        "compared",
    )
    return (
        float(record.relevance_score)
        + min(len(abstract), 3000) / 300.0
        + 1.5 * sum(1 for term in information_terms if term in low)
        + 2.0 * float(assess_research_scope(record, objective).get("score") or 0)
    )


def create_web_job(
    objective: str,
    *,
    sources: list[str] | None = None,
    from_year: int | None = None,
    to_year: int | None = None,
    open_access_only: bool = False,
    analyze_full_text: bool = False,
    use_llm: bool = True,
    search_rounds: int = 1,
    limit_per_query: int = 12,
    max_articles: int = 12,
    min_relevance: float = 1.0,
    force: bool = False,
    domain_filter: bool = True,
    performance_mode: str = "fast",
    max_llm_articles: int | None = None,
    console_progress: bool = False,
) -> dict[str, Any]:
    objective = re.sub(r"\s+", " ", objective or "").strip()
    if len(objective) < 3:
        raise ValueError("Цель поиска слишком короткая.")
    selected_sources = [
        source
        for source in (sources or ["openalex", "crossref", "arxiv"])
        if source in {"openalex", "crossref", "arxiv"}
    ]
    if not selected_sources:
        raise ValueError("Нужно выбрать хотя бы один источник.")
    performance_mode = str(performance_mode or "fast").lower()
    if performance_mode not in WEB_AGENT_PROFILES:
        raise ValueError("performance_mode должен быть fast, balanced или deep")
    profile = dict(WEB_AGENT_PROFILES[performance_mode])
    if max_llm_articles is not None:
        profile["llm_limit"] = max(0, min(int(max_llm_articles), 100))
    job_id = f"WEB-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    job = {
        "id": job_id,
        "kind": "AutonomousWebArticleAgent",
        "status": "queued",
        "objective": objective,
        "sources": selected_sources,
        "from_year": from_year,
        "to_year": to_year,
        "open_access_only": bool(open_access_only),
        "analyze_full_text": bool(analyze_full_text),
        "storage_policy": "metadata_links_abstracts; full text is never persisted",
        "use_llm": bool(use_llm),
        "model": OLLAMA_MODEL,
        "performance_mode": performance_mode,
        "performance_profile": profile,
        "console_progress": bool(console_progress),
        "search_rounds": max(1, min(int(search_rounds), 2)),
        "limit_per_query": max(1, min(int(limit_per_query), 50)),
        "max_articles": max(1, min(int(max_articles), 100)),
        "min_relevance": float(min_relevance),
        "force": bool(force),
        "domain_filter": bool(domain_filter),
        "created_at": int(time.time()),
        "started_at": None,
        "finished_at": None,
        "phase": "queued",
        "planner": None,
        "queries": [],
        "diagnostics": [],
        "found": 0,
        "relevance_eligible": 0,
        "eligible": 0,
        "selected": 0,
        "processed_total": 0,
        "analyzed": 0,
        "analyzed_by_llm": 0,
        "analyzed_deterministic": 0,
        "llm_attempted": 0,
        "llm_failed": 0,
        "llm_selected_articles": [],
        "fulltext_analyzed": 0,
        "abstract_analyzed": 0,
        "title_only": 0,
        "metadata_only": 0,
        "enrichment_attempted": 0,
        "abstracts_enriched": 0,
        "facts_extracted": 0,
        "model_cards_extracted": 0,
        "rules_extracted": 0,
        "rules_added_to_kb": 0,
        "rejected_domain": 0,
        "skipped": 0,
        "failed": 0,
        "current_article": None,
        "cancel_requested": False,
        "progress_message": "Ожидание запуска",
        "progress_current": 0,
        "progress_total": 0,
        "results": [],
        "rejected_items": [],
        "errors": [],
        "openalex_configured": bool(OPENALEX_API_KEY),
    }
    write_object(WEB_JOBS_DIR / f"{job_id}.json", job)
    return job


def read_web_job(job_id: str) -> dict[str, Any] | None:
    return read_object(WEB_JOBS_DIR / f"{job_id}.json")


def list_web_jobs(limit: int = 30) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    paths = sorted(WEB_JOBS_DIR.glob("WEB-*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in paths:
        item = read_object(path)
        if item:
            jobs.append(item)
        if len(jobs) >= max(1, limit):
            break
    return jobs


def _save_job(job: dict[str, Any]) -> None:
    write_object(WEB_JOBS_DIR / f"{job['id']}.json", job)


def _metadata_text(record: ScholarlyRecord) -> str:
    return (
        f"Title: {record.title}\n"
        f"Authors: {', '.join(record.authors)}\n"
        f"Year: {record.year or ''}\n"
        f"Journal or repository: {record.venue or ''}\n"
        f"DOI: {record.doi or ''}\n"
        f"Source: {record.source}\n"
        f"Abstract:\n{record.abstract}\n"
    )


def _source_context(record: ScholarlyRecord, source_mode: str) -> dict[str, Any]:
    return {
        "source_mode": source_mode,
        "title": record.title,
        "authors": record.authors,
        "year": record.year,
        "doi": record.doi,
        "url": record.landing_url,
        "landing_url": record.landing_url,
        "fulltext_url": record.fulltext_url,
        "source": record.source,
        "llm_protocol": "lines_v3",
    }


def _discovery_payload(
    record: ScholarlyRecord,
    job: dict[str, Any],
    *,
    source_mode: str,
    domain: dict[str, Any],
    enrichment: dict[str, Any] | None = None,
    download_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "agent": "AutonomousWebArticleAgent",
        "objective": job.get("objective"),
        "search_queries": job.get("queries") or [],
        "source": record.source,
        "discovery_sources": record.discovery_sources or [record.source],
        "source_record_id": record.source_record_id,
        "landing_url": record.landing_url,
        "fulltext_url": record.fulltext_url,
        "source_mode": source_mode,
        "is_open_access": record.is_open_access,
        "relevance_score": record.relevance_score,
        "cited_by_count": record.cited_by_count,
        "domain_assessment": domain,
        "enrichment": enrichment,
        "download": download_meta,
        "file_persisted": False,
    }


def _finalize_extraction(
    record: ScholarlyRecord,
    result: dict[str, Any],
    job: dict[str, Any],
    source_mode: str,
    domain: dict[str, Any],
    enrichment: dict[str, Any] | None,
    download_meta: dict[str, Any] | None,
) -> dict[str, Any]:
    publication = result.get("publication") or {}
    publication.update(
        {
            "title": publication.get("title") or record.title,
            "authors": publication.get("authors") or record.authors,
            "year": publication.get("year") or record.year,
            "journal": publication.get("journal") or record.venue,
            "doi": publication.get("doi") or record.doi,
            "url": publication.get("url") or record.landing_url,
        }
    )
    result["publication"] = publication
    result["title"] = result.get("title") or record.title
    result["source_name"] = record.title
    result["source_path"] = record.landing_url or record.fulltext_url
    result["discovery"] = _discovery_payload(
        record,
        job,
        source_mode=source_mode,
        domain=domain,
        enrichment=enrichment,
        download_meta=download_meta,
    )
    result["review_status"] = "not_required"
    result["kb_status"] = "visible"
    result["review_required"] = False
    result["storage"] = append_article_extraction(result)
    result["kb_ingestion"] = ingest_article_extraction(result, source="web_article_agent_auto")
    return result


def _title_or_metadata_extraction(
    record: ScholarlyRecord, job: dict[str, Any], domain: dict[str, Any], enrichment: dict[str, Any] | None
) -> tuple[dict[str, Any], str, None]:
    result = parse_article_text(
        _metadata_text(record),
        use_llm=False,
        save=False,
        source_name=record.title,
        source_path=record.landing_url,
        source_sha256=_stable_key(record),
        source_context=_source_context(record, "title_only"),
    )
    has_knowledge = bool(result.get("model_cards") or result.get("rules") or result.get("facts"))
    source_mode = "title_only" if has_knowledge else "metadata_only"
    if not has_knowledge:
        result["analysis_status"] = "metadata_only"
        result["knowledge_frame"] = {
            "summary": "Аннотация недоступна. Сохранены библиографические метаданные и ссылка.",
            "applicability": [],
            "limitations": ["Содержательные правила не извлекались: доступно только название."],
            "nrv_modules": [],
        }
    return _finalize_extraction(record, result, job, source_mode, domain, enrichment, None), source_mode, None


def _rule_summaries(extraction: dict[str, Any]) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for rule in extraction.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        evidence = rule.get("evidence") or {}
        fragment = (
            evidence.get("fragment") if isinstance(evidence, dict) else rule.get("evidence_text") or evidence
        )
        summaries.append(
            {
                "id": rule.get("id"),
                "status": rule.get("status", "active"),
                "rule_type": rule.get("rule_type", "candidate_rule"),
                "if": rule.get("if"),
                "then": rule.get("then"),
                "human_readable": rule.get("human_readable")
                or f"ЕСЛИ {rule.get('if', '')}, ТО {rule.get('then', '')}",
                "applicability": rule.get("applicability") or {},
                "confidence": rule.get("confidence"),
                "evidence_fragment": fragment,
                "limitations": rule.get("limitations") or [],
            }
        )
    return summaries


def _analyze_record(
    record: ScholarlyRecord,
    job: dict[str, Any],
    domain: dict[str, Any],
    enrichment: dict[str, Any] | None,
    *,
    use_llm_override: bool | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any] | None]:
    source_mode = "abstract_only"
    download_meta = None
    profile = dict(job.get("performance_profile") or WEB_AGENT_PROFILES["fast"])
    use_llm_now = bool(job.get("use_llm", True)) if use_llm_override is None else bool(use_llm_override)
    llm_kwargs = {
        "llm_num_ctx": int(profile.get("llm_num_ctx", 4096)),
        "llm_num_predict": int(profile.get("llm_num_predict", 700)),
        "llm_max_retries": int(profile.get("llm_max_retries", 0)),
        "llm_timeout": float(profile.get("llm_timeout", 120)),
    }
    if job.get("analyze_full_text") and record.fulltext_url:
        try:
            content, suffix, download_meta = download_open_fulltext(record.fulltext_url)
            download_meta = {**(download_meta or {}), "persisted": False}
            source_mode = "open_access_fulltext_ephemeral"
            result = parse_article_file(
                f"{record.id}{suffix}",
                content,
                use_llm=use_llm_now,
                save=False,
                source_path=record.fulltext_url,
                source_sha256=hashlib.sha256(content).hexdigest(),
                source_context=_source_context(record, source_mode),
                **llm_kwargs,
            )
        except Exception as exc:
            download_meta = {"error": str(exc), "url": record.fulltext_url, "persisted": False}
            if not record.abstract:
                return _title_or_metadata_extraction(record, job, domain, enrichment)
            source_mode = "abstract_after_fulltext_error"
            result = parse_article_text(
                _metadata_text(record),
                use_llm=use_llm_now,
                save=False,
                source_name=record.title,
                source_path=record.landing_url,
                source_sha256=_stable_key(record),
                source_context=_source_context(record, source_mode),
                **llm_kwargs,
            )
    elif record.abstract:
        result = parse_article_text(
            _metadata_text(record),
            use_llm=use_llm_now,
            save=False,
            source_name=record.title,
            source_path=record.landing_url,
            source_sha256=_stable_key(record),
            source_context=_source_context(record, source_mode),
            **llm_kwargs,
        )
    else:
        return _title_or_metadata_extraction(record, job, domain, enrichment)
    return (
        _finalize_extraction(record, result, job, source_mode, domain, enrichment, download_meta),
        source_mode,
        download_meta,
    )


def _merge_round_records(records: list[ScholarlyRecord]) -> list[ScholarlyRecord]:
    combined: dict[str, ScholarlyRecord] = {}
    for item in records:
        key = _stable_key(item)
        current = combined.get(key)
        if current is None:
            combined[key] = item
            continue
        if len(item.abstract or "") > len(current.abstract or ""):
            current.abstract = item.abstract
            current.source = item.source
        current.discovery_sources = list(
            dict.fromkeys(
                (current.discovery_sources or [current.source]) + (item.discovery_sources or [item.source])
            )
        )
        current.fulltext_url = current.fulltext_url or item.fulltext_url
        current.landing_url = current.landing_url or item.landing_url
        current.authors = current.authors or item.authors
        current.venue = current.venue or item.venue
        current.year = current.year or item.year
        current.cited_by_count = max(current.cited_by_count, item.cited_by_count)
        current.relevance_score = max(current.relevance_score, item.relevance_score)
    return sorted(combined.values(), key=lambda value: value.relevance_score, reverse=True)


def _emit_progress(
    job: dict[str, Any], message: str, current: int | None = None, total: int | None = None
) -> None:
    job["progress_message"] = message
    if current is not None:
        job["progress_current"] = int(current)
    if total is not None:
        job["progress_total"] = int(total)
    _save_job(job)
    if job.get("console_progress"):
        prefix = ""
        if current is not None and total:
            prefix = f"[{current}/{total}] "
        print(f"{prefix}{message}", flush=True)


def _parallel_enrich(
    records: list[ScholarlyRecord], *, use_landing_html: bool, workers: int
) -> dict[str, tuple[ScholarlyRecord, dict[str, Any]]]:
    if not records:
        return {}
    result: dict[str, tuple[ScholarlyRecord, dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(int(workers), 12))) as pool:
        futures = {
            pool.submit(enrich_scholarly_record, record, use_landing_html=use_landing_html): _stable_key(
                record
            )
            for record in records
        }
        for future in as_completed(futures):
            key = futures[future]
            try:
                result[key] = future.result()
            except Exception as exc:
                original = next(item for item in records if _stable_key(item) == key)
                result[key] = (
                    original,
                    {"attempted": True, "abstract_added": False, "error": str(exc), "diagnostics": []},
                )
    return result


def run_web_job(job_id: str) -> dict[str, Any]:
    job = read_web_job(job_id)
    if not job:
        raise FileNotFoundError(f"Web article job {job_id} not found")
    job["status"] = "running"
    job["started_at"] = int(time.time())
    job["phase"] = "planning"
    _save_job(job)
    try:
        profile = dict(job.get("performance_profile") or WEB_AGENT_PROFILES["fast"])
        _emit_progress(job, f"Планирование поиска ({job.get('performance_mode', 'fast')})")
        planner = plan_search_queries(
            job["objective"],
            use_llm=bool(job.get("use_llm", True) and profile.get("planner_llm", False)),
            maximum_queries=int(profile.get("max_queries", 3)),
        )
        queries = list(planner.get("queries") or [])[: int(profile.get("max_queries", 3))]
        effective_sources = list(job["sources"])
        if not profile.get("use_arxiv", True) and "arxiv" in effective_sources and len(effective_sources) > 1:
            effective_sources = [source for source in effective_sources if source != "arxiv"]
        job["sources_effective"] = effective_sources
        job["planner"] = planner
        job["queries"] = queries
        job["phase"] = "searching"
        _emit_progress(job, f"Поиск: {len(queries)} запросов × {len(effective_sources)} источников")
        search = search_scholarly_sources(
            queries,
            sources=effective_sources,
            limit_per_query=job["limit_per_query"],
            from_year=job.get("from_year"),
            to_year=job.get("to_year"),
            open_access_only=bool(job.get("open_access_only")),
        )
        records: list[ScholarlyRecord] = search["records"]
        job["diagnostics"].extend(search["diagnostics"])
        if min(int(job.get("search_rounds", 1)), int(profile.get("search_rounds", 1))) > 1:
            refinements = refine_queries(job["objective"], records, use_llm=bool(job.get("use_llm", True)))
            refinements = [
                query for query in refinements if query.lower() not in {item.lower() for item in queries}
            ]
            if refinements:
                job["queries"] = _dedupe_queries(queries + refinements, maximum=14)
                _save_job(job)
                refined = search_scholarly_sources(
                    refinements,
                    sources=effective_sources,
                    limit_per_query=job["limit_per_query"],
                    from_year=job.get("from_year"),
                    to_year=job.get("to_year"),
                    open_access_only=bool(job.get("open_access_only")),
                )
                job["diagnostics"].extend(refined["diagnostics"])
                records = _merge_round_records(records + refined["records"])

        job["found"] = len(records)
        relevance_eligible = [
            item for item in records if item.relevance_score >= float(job.get("min_relevance", 0.0))
        ]
        job["relevance_eligible"] = len(relevance_eligible)
        domain_map: dict[str, dict[str, Any]] = {}
        eligible: list[ScholarlyRecord] = []
        for record in relevance_eligible:
            assessment = combined_domain_assessment(record, job["objective"])
            domain_map[_stable_key(record)] = assessment
            if not job.get("domain_filter", True) or assessment["accepted"]:
                eligible.append(record)
            else:
                job["rejected_domain"] += 1
                rejected = {
                    "record_key": _stable_key(record),
                    "status": "domain_rejected",
                    "title": record.title,
                    "doi": record.doi,
                    "year": record.year,
                    "landing_url": record.landing_url,
                    "domain_assessment": assessment,
                }
                job["rejected_items"].append(rejected)
                _record_manifest({"timestamp": int(time.time()), **rejected})

        job["eligible"] = len(eligible)
        selected = eligible[: int(job["max_articles"])]
        job["selected"] = len(selected)
        known = latest_records(WEB_MANIFEST_PATH, "record_key")
        job["phase"] = "enriching_and_analyzing"
        pending_records = [
            record
            for record in selected
            if not (
                known.get(_stable_key(record))
                and known[_stable_key(record)].get("status") in {"processed", "title_only", "metadata_only"}
                and not job.get("force")
            )
        ]
        enrich_limit = min(len(pending_records), int(profile.get("enrich_limit", len(pending_records))))
        to_enrich = pending_records[:enrich_limit]
        _emit_progress(job, f"Обогащение метаданных: {len(to_enrich)} записей параллельно", 0, len(to_enrich))
        enrichment_map = _parallel_enrich(
            to_enrich,
            use_landing_html=bool(profile.get("landing_html", False)),
            workers=int(profile.get("http_workers", WEB_HTTP_WORKERS)),
        )
        llm_info = llm_status()
        llm_limit = (
            min(int(profile.get("llm_limit", 0)), len(selected))
            if job.get("use_llm", True) and llm_info.get("available")
            else 0
        )
        effective_records = [enrichment_map.get(_stable_key(record), (record, {}))[0] for record in selected]
        llm_candidates = [
            record for record in effective_records if record.abstract and len(record.abstract.strip()) >= 180
        ]
        llm_candidates.sort(key=lambda record: _llm_information_score(record, job["objective"]), reverse=True)
        llm_keys = {_stable_key(record) for record in llm_candidates[:llm_limit]}
        job["llm_budget"] = llm_limit
        job["llm_selected_articles"] = [record.title for record in llm_candidates[:llm_limit]]
        job["llm_status"] = llm_info
        job["progress_total"] = len(selected)
        _save_job(job)

        for article_index, original_record in enumerate(selected, start=1):
            fresh = read_web_job(job_id) or {}
            if fresh.get("cancel_requested"):
                job["status"] = "cancelled"
                job["phase"] = "cancelled"
                job["message"] = "Остановлено пользователем"
                break
            job["current_article"] = original_record.title
            _emit_progress(job, f"Обработка: {original_record.title[:90]}", article_index, len(selected))
            record = original_record
            key = _stable_key(record)
            previous = known.get(key)
            if (
                previous
                and previous.get("status") in {"processed", "title_only", "metadata_only"}
                and not job.get("force")
            ):
                job["skipped"] += 1
                job["results"].append(
                    {
                        "record_key": key,
                        "status": "skipped_duplicate",
                        "title": record.title,
                        "doi": record.doi,
                        "article_id": previous.get("article_id"),
                        "rules_count": previous.get("rules_count", 0),
                    }
                )
                _save_job(job)
                continue
            try:
                if key in enrichment_map:
                    record, enrichment = enrichment_map[key]
                else:
                    enrichment = {
                        "attempted": False,
                        "abstract_before_chars": len(record.abstract or ""),
                        "abstract_after_chars": len(record.abstract or ""),
                        "abstract_added": False,
                        "diagnostics": [
                            {"status": "skipped", "reason": "performance profile enrichment limit"}
                        ],
                    }
                job["enrichment_attempted"] += int(bool(enrichment.get("attempted")))
                if enrichment.get("abstract_added"):
                    job["abstracts_enriched"] += 1
                domain = combined_domain_assessment(record, job["objective"])
                if job.get("domain_filter", True) and not domain["accepted"]:
                    job["rejected_domain"] += 1
                    rejected = {
                        "record_key": key,
                        "status": "domain_rejected_after_enrichment",
                        "title": record.title,
                        "doi": record.doi,
                        "year": record.year,
                        "landing_url": record.landing_url,
                        "domain_assessment": domain,
                    }
                    job["rejected_items"].append(rejected)
                    _record_manifest({"timestamp": int(time.time()), **rejected})
                    _save_job(job)
                    continue
                use_llm_for_record = bool(job.get("use_llm", True) and key in llm_keys)
                extraction, source_mode, download_meta = _analyze_record(
                    record,
                    job,
                    domain,
                    enrichment,
                    use_llm_override=use_llm_for_record,
                )
                if use_llm_for_record:
                    job["llm_attempted"] += 1
                rule_candidates = _rule_summaries(extraction)
                model_cards = extraction.get("model_cards") or []
                facts = extraction.get("facts") or []
                status = "processed" if source_mode not in {"title_only", "metadata_only"} else source_mode
                llm_used = bool((extraction.get("llm") or {}).get("used"))
                if use_llm_for_record and not llm_used:
                    job["llm_failed"] += 1
                item = {
                    "timestamp": int(time.time()),
                    "record_key": key,
                    "status": status,
                    "title": record.title,
                    "doi": record.doi,
                    "year": record.year,
                    "source": record.source,
                    "discovery_sources": record.discovery_sources,
                    "source_mode": source_mode,
                    "relevance_score": record.relevance_score,
                    "article_id": extraction.get("id"),
                    "analysis_status": extraction.get("analysis_status", source_mode),
                    "task_type": extraction.get("task_type"),
                    "rules_count": len(rule_candidates),
                    "rule_candidates": rule_candidates,
                    "model_cards_count": len(model_cards),
                    "model_cards": model_cards,
                    "facts_count": len(facts),
                    "facts": facts,
                    "confidence": extraction.get("confidence"),
                    "model": (extraction.get("llm") or {}).get("model"),
                    "llm_requested": use_llm_for_record,
                    "llm_used": llm_used,
                    "llm_error": (extraction.get("llm") or {}).get("error"),
                    "summary": (extraction.get("knowledge_frame") or {}).get("summary"),
                    "landing_url": record.landing_url,
                    "fulltext_url": record.fulltext_url,
                    "enrichment": enrichment,
                    "download": download_meta,
                    "domain_assessment": domain,
                }
                _record_manifest(item)
                known[key] = item
                job["processed_total"] += 1
                job["rules_extracted"] += len(rule_candidates)
                job["rules_added_to_kb"] += len(rule_candidates)
                job["model_cards_extracted"] += len(model_cards)
                job["facts_extracted"] += len(facts)
                if source_mode == "open_access_fulltext_ephemeral":
                    job["analyzed"] += 1
                    job["fulltext_analyzed"] += 1
                elif "abstract" in source_mode:
                    job["analyzed"] += 1
                    job["abstract_analyzed"] += 1
                elif source_mode == "title_only":
                    job["title_only"] += 1
                else:
                    job["metadata_only"] += 1
                if llm_used:
                    job["analyzed_by_llm"] += 1
                elif "abstract" in source_mode or "fulltext" in source_mode:
                    job["analyzed_deterministic"] += 1
                job["results"].append(item)
            except Exception as exc:
                error = {
                    "timestamp": int(time.time()),
                    "record_key": key,
                    "status": "failed",
                    "title": record.title,
                    "doi": record.doi,
                    "source": record.source,
                    "error": str(exc),
                }
                job["failed"] += 1
                job["errors"].append(error)
                _record_manifest(error)
            _save_job(job)
        if job.get("status") != "cancelled":
            job["status"] = "completed" if job["failed"] == 0 else "completed_with_errors"
            job["phase"] = "completed"
            _emit_progress(job, "Готово", len(selected), len(selected))
    except Exception as exc:
        job["status"] = "failed"
        job["phase"] = "failed"
        job["errors"].append({"timestamp": int(time.time()), "error": str(exc)})
    finally:
        job["current_article"] = None
        job["finished_at"] = int(time.time())
        _save_job(job)
    return job


def start_web_job(job_id: str) -> dict[str, Any]:
    job = read_web_job(job_id)
    if not job:
        raise FileNotFoundError(f"Web article job {job_id} not found")
    thread = threading.Thread(target=run_web_job, args=(job_id,), daemon=True, name=job_id)
    thread.start()
    return job


def web_manifest_summary(limit: int = 100) -> dict[str, Any]:
    latest = list(latest_records(WEB_MANIFEST_PATH, "record_key").values())
    latest.sort(key=lambda item: int(item.get("timestamp") or 0), reverse=True)
    return {
        "manifest": str(WEB_MANIFEST_PATH),
        "unique_records": len(latest),
        "processed": sum(1 for item in latest if item.get("status") == "processed"),
        "title_only": sum(1 for item in latest if item.get("status") == "title_only"),
        "metadata_only": sum(1 for item in latest if item.get("status") == "metadata_only"),
        "domain_rejected": sum(
            1 for item in latest if str(item.get("status", "")).startswith("domain_rejected")
        ),
        "failed": sum(1 for item in latest if item.get("status") == "failed"),
        "fulltext": sum(1 for item in latest if item.get("source_mode") == "open_access_fulltext_ephemeral"),
        "abstract_only": sum(1 for item in latest if "abstract" in str(item.get("source_mode") or "")),
        "model_cards_extracted": sum(int(item.get("model_cards_count") or 0) for item in latest),
        "facts_extracted": sum(int(item.get("facts_count") or 0) for item in latest),
        "rules_extracted": sum(int(item.get("rules_count") or 0) for item in latest),
        "items": latest[: max(1, limit)],
    }


def web_source_status() -> dict[str, Any]:
    return {
        "sources": {
            "openalex": {
                "enabled": True,
                "configured": bool(OPENALEX_API_KEY),
                "requires_api_key": True,
                "capabilities": [
                    "metadata",
                    "abstract",
                    "open_access_link",
                    "citation_count",
                    "direct DOI enrichment",
                ],
            },
            "crossref": {
                "enabled": True,
                "configured": True,
                "requires_api_key": False,
                "capabilities": ["metadata", "abstract_when_deposited", "doi", "direct DOI enrichment"],
            },
            "arxiv": {
                "enabled": True,
                "configured": True,
                "requires_api_key": False,
                "capabilities": ["metadata", "abstract", "open_access_link"],
                "rate_limit_note": "Не чаще одного API-запроса примерно в 3 секунды.",
            },
            "landing_html": {
                "enabled": True,
                "configured": True,
                "requires_api_key": False,
                "capabilities": ["citation_abstract", "description", "JSON-LD metadata"],
                "rate_limit_note": "Читаются только HTML-метаданные; PDF не скачивается.",
            },
        },
        "model": OLLAMA_MODEL,
        "storage_policy": "Сохраняются метаданные, DOI, ссылки, аннотации, факты, ModelCard и кандидатные правила. PDF не сохраняются.",
        "workflow": [
            "local LLM search planning with QUERY-line protocol",
            "bibliographic API search and DOI deduplication",
            "exact-title refinement search",
            "direct DOI and landing-page metadata enrichment",
            "isotope-aware nuclear-domain filtering",
            "ArticleCard + facts + ModelCard extraction",
            "specific candidate rule extraction",
            "expert review queue",
        ],
    }


def cancel_web_job(job_id: str) -> dict[str, Any]:
    job = read_web_job(job_id)
    if not job:
        raise FileNotFoundError(job_id)
    job["cancel_requested"] = True
    job["message"] = "Запрошена остановка"
    _save_job(job)
    return job
