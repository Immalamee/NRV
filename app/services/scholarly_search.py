from __future__ import annotations

import hashlib
import html
import json
import logging
import math
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import date
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.parse import quote, urlparse

import requests

from app.config import (
    OPENALEX_API_KEY,
    SCHOLAR_CONTACT_EMAIL,
    SCHOLAR_MAX_DOWNLOAD_BYTES,
    SCHOLAR_TIMEOUT,
    SCHOLAR_USER_AGENT,
)

OPENALEX_URL = "https://api.openalex.org/works"
CROSSREF_URL = "https://api.crossref.org/works"
ARXIV_URL = "https://export.arxiv.org/api/query"

_ARXIV_LOCK = threading.Lock()
_ARXIV_LAST_REQUEST = 0.0


class ScholarlySearchError(RuntimeError):
    pass


@dataclass
class ScholarlyRecord:
    id: str
    source: str
    title: str
    abstract: str
    authors: list[str]
    year: int | None
    doi: str | None
    landing_url: str | None
    fulltext_url: str | None
    fulltext_type: str | None
    is_open_access: bool
    cited_by_count: int
    publication_type: str | None
    venue: str | None
    source_record_id: str | None
    search_query: str
    relevance_score: float = 0.0
    discovery_sources: list[str] | None = None
    raw: dict[str, Any] | None = None

    def public_dict(self, *, include_raw: bool = False) -> dict[str, Any]:
        payload = asdict(self)
        if not include_raw:
            payload.pop("raw", None)
        return payload


def _clean_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _normalize_doi(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", raw, flags=re.I)
    raw = re.sub(r"^doi:\s*", "", raw, flags=re.I)
    return raw.lower().rstrip(" .;,)") or None


def _normalized_title(value: str) -> str:
    value = _clean_text(value).lower()
    value = re.sub(r"[^a-zа-яё0-9]+", " ", value, flags=re.I)
    return re.sub(r"\s+", " ", value).strip()


def _stable_id(source: str, doi: str | None, source_id: str | None, title: str) -> str:
    seed = doi or source_id or _normalized_title(title)
    return f"SCHOLAR-{source.upper()}-{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:14]}"


def _safe_year(value: Any) -> int | None:
    try:
        year = int(value)
        if 1800 <= year <= date.today().year + 2:
            return year
    except (TypeError, ValueError, OverflowError):
        logging.getLogger(__name__).debug("Год публикации", exc_info=True)
    return None


def _authors_openalex(items: Iterable[dict[str, Any]]) -> list[str]:
    authors: list[str] = []
    for item in items or []:
        author = item.get("author") or {}
        name = _clean_text(author.get("display_name") or item.get("raw_author_name"))
        if name and name not in authors:
            authors.append(name)
    return authors


def _authors_crossref(items: Iterable[dict[str, Any]]) -> list[str]:
    authors: list[str] = []
    for item in items or []:
        name = " ".join(
            filter(None, [_clean_text(item.get("given")), _clean_text(item.get("family"))])
        ).strip()
        if name and name not in authors:
            authors.append(name)
    return authors


def _abstract_from_inverted_index(index: Any) -> str:
    if not isinstance(index, dict):
        return ""
    words: list[tuple[int, str]] = []
    for word, positions in index.items():
        if not isinstance(positions, list):
            continue
        for position in positions:
            try:
                words.append((int(position), str(word)))
            except (TypeError, ValueError, OverflowError):
                continue
    words.sort(key=lambda item: item[0])
    return _clean_text(" ".join(word for _, word in words))


def _openalex_location(record: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    candidates = [record.get("best_oa_location"), record.get("primary_location")]
    for location in candidates:
        if not isinstance(location, dict):
            continue
        pdf_url = location.get("pdf_url")
        landing = location.get("landing_page_url")
        if pdf_url:
            return str(landing or pdf_url), str(pdf_url), "pdf"
        if landing:
            return str(landing), None, None
    doi = _normalize_doi(record.get("doi"))
    return (f"https://doi.org/{doi}" if doi else None), None, None


def search_openalex(
    query: str,
    *,
    limit: int = 20,
    from_year: int | None = None,
    to_year: int | None = None,
    open_access_only: bool = False,
) -> list[ScholarlyRecord]:
    if not OPENALEX_API_KEY:
        raise ScholarlySearchError("OPENALEX_API_KEY не задан; источник OpenAlex пропущен.")

    filters: list[str] = []
    if from_year:
        filters.append(f"from_publication_date:{int(from_year)}-01-01")
    if to_year:
        filters.append(f"to_publication_date:{int(to_year)}-12-31")
    if open_access_only:
        filters.append("is_oa:true")

    params: dict[str, Any] = {
        "api_key": OPENALEX_API_KEY,
        "search": query,
        "per-page": max(1, min(int(limit), 100)),
        "select": ",".join(
            [
                "id",
                "doi",
                "display_name",
                "publication_year",
                "publication_date",
                "authorships",
                "primary_location",
                "best_oa_location",
                "open_access",
                "abstract_inverted_index",
                "type",
                "cited_by_count",
                "keywords",
                "topics",
            ]
        ),
    }
    if filters:
        params["filter"] = ",".join(filters)

    response = requests.get(
        OPENALEX_URL,
        params=params,
        timeout=SCHOLAR_TIMEOUT,
        headers={"User-Agent": SCHOLAR_USER_AGENT},
    )
    if response.status_code == 409:
        raise ScholarlySearchError("OpenAlex отклонил запрос: проверь OPENALEX_API_KEY и квоту.")
    response.raise_for_status()

    records: list[ScholarlyRecord] = []
    for item in response.json().get("results", []) or []:
        title = _clean_text(item.get("display_name"))
        if not title:
            continue
        doi = _normalize_doi(item.get("doi"))
        landing, fulltext, fulltext_type = _openalex_location(item)
        oa = item.get("open_access") or {}
        venue = _clean_text(((item.get("primary_location") or {}).get("source") or {}).get("display_name"))
        source_id = str(item.get("id") or "") or None
        records.append(
            ScholarlyRecord(
                id=_stable_id("openalex", doi, source_id, title),
                source="openalex",
                title=title,
                abstract=_abstract_from_inverted_index(item.get("abstract_inverted_index")),
                authors=_authors_openalex(item.get("authorships") or []),
                year=_safe_year(item.get("publication_year")),
                doi=doi,
                landing_url=landing,
                fulltext_url=fulltext,
                fulltext_type=fulltext_type,
                is_open_access=bool(oa.get("is_oa") or fulltext),
                cited_by_count=int(item.get("cited_by_count") or 0),
                publication_type=_clean_text(item.get("type")) or None,
                venue=venue or None,
                source_record_id=source_id,
                search_query=query,
                discovery_sources=["openalex"],
                raw=item,
            )
        )
    return records


def _crossref_year(item: dict[str, Any]) -> int | None:
    for key in ("published-print", "published-online", "published", "issued", "created"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0]:
            year = _safe_year(parts[0][0])
            if year:
                return year
    return None


def search_crossref(
    query: str,
    *,
    limit: int = 20,
    from_year: int | None = None,
    to_year: int | None = None,
    open_access_only: bool = False,
) -> list[ScholarlyRecord]:
    filters = ["type:journal-article"]
    if from_year:
        filters.append(f"from-pub-date:{int(from_year)}-01-01")
    if to_year:
        filters.append(f"until-pub-date:{int(to_year)}-12-31")

    params: dict[str, Any] = {
        "query.bibliographic": query,
        "rows": max(1, min(int(limit), 100)),
        "filter": ",".join(filters),
        "select": ",".join(
            [
                "DOI",
                "title",
                "author",
                "published",
                "published-print",
                "published-online",
                "issued",
                "created",
                "container-title",
                "abstract",
                "URL",
                "type",
                "link",
                "license",
                "is-referenced-by-count",
            ]
        ),
    }
    if SCHOLAR_CONTACT_EMAIL:
        params["mailto"] = SCHOLAR_CONTACT_EMAIL

    response = requests.get(
        CROSSREF_URL,
        params=params,
        timeout=SCHOLAR_TIMEOUT,
        headers={"User-Agent": SCHOLAR_USER_AGENT},
    )
    response.raise_for_status()

    records: list[ScholarlyRecord] = []
    items = (response.json().get("message") or {}).get("items") or []
    for item in items:
        title_values = item.get("title") or []
        title = _clean_text(title_values[0] if title_values else "")
        if not title:
            continue
        doi = _normalize_doi(item.get("DOI"))
        landing = str(item.get("URL") or (f"https://doi.org/{doi}" if doi else "")) or None
        abstract = _clean_text(item.get("abstract"))
        licenses = item.get("license") or []
        is_oa = bool(licenses)
        if open_access_only and not is_oa:
            continue
        containers = item.get("container-title") or []
        venue = _clean_text(containers[0] if containers else "")
        source_id = doi
        records.append(
            ScholarlyRecord(
                id=_stable_id("crossref", doi, source_id, title),
                source="crossref",
                title=title,
                abstract=abstract,
                authors=_authors_crossref(item.get("author") or []),
                year=_crossref_year(item),
                doi=doi,
                landing_url=landing,
                fulltext_url=None,
                fulltext_type=None,
                is_open_access=is_oa,
                cited_by_count=int(item.get("is-referenced-by-count") or 0),
                publication_type=_clean_text(item.get("type")) or None,
                venue=venue or None,
                source_record_id=source_id,
                search_query=query,
                discovery_sources=["crossref"],
                raw=item,
            )
        )
    return records


def _arxiv_wait() -> None:
    global _ARXIV_LAST_REQUEST
    with _ARXIV_LOCK:
        elapsed = time.monotonic() - _ARXIV_LAST_REQUEST
        if elapsed < 3.0:
            time.sleep(3.0 - elapsed)
        _ARXIV_LAST_REQUEST = time.monotonic()


def search_arxiv(
    query: str,
    *,
    limit: int = 20,
    from_year: int | None = None,
    to_year: int | None = None,
    open_access_only: bool = False,
) -> list[ScholarlyRecord]:
    del open_access_only
    safe_query = query.replace('"', " ").strip()
    params = {
        "search_query": f'all:"{safe_query}"',
        "start": 0,
        "max_results": max(1, min(int(limit), 100)),
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    _arxiv_wait()
    response = requests.get(
        ARXIV_URL,
        params=params,
        timeout=SCHOLAR_TIMEOUT,
        headers={"User-Agent": SCHOLAR_USER_AGENT},
    )
    response.raise_for_status()

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }
    root = ET.fromstring(response.content)
    records: list[ScholarlyRecord] = []
    for entry in root.findall("atom:entry", ns):
        title = _clean_text(entry.findtext("atom:title", default="", namespaces=ns))
        abstract = _clean_text(entry.findtext("atom:summary", default="", namespaces=ns))
        published = entry.findtext("atom:published", default="", namespaces=ns)
        year = _safe_year(published[:4])
        if from_year and year and year < int(from_year):
            continue
        if to_year and year and year > int(to_year):
            continue
        entry_id = _clean_text(entry.findtext("atom:id", default="", namespaces=ns))
        arxiv_id = entry_id.rstrip("/").split("/")[-1] if entry_id else None
        doi = _normalize_doi(entry.findtext("arxiv:doi", default="", namespaces=ns))
        authors = [
            _clean_text(node.findtext("atom:name", default="", namespaces=ns))
            for node in entry.findall("atom:author", ns)
        ]
        authors = [name for name in authors if name]
        pdf_url = None
        landing = entry_id or None
        for link in entry.findall("atom:link", ns):
            href = link.attrib.get("href")
            if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
                pdf_url = href
            if link.attrib.get("rel") == "alternate" and href:
                landing = href
        if not pdf_url and arxiv_id:
            pdf_url = f"https://arxiv.org/pdf/{quote(arxiv_id)}"
        venue = _clean_text(entry.findtext("arxiv:journal_ref", default="", namespaces=ns))
        records.append(
            ScholarlyRecord(
                id=_stable_id("arxiv", doi, arxiv_id, title),
                source="arxiv",
                title=title,
                abstract=abstract,
                authors=authors,
                year=year,
                doi=doi,
                landing_url=landing,
                fulltext_url=pdf_url,
                fulltext_type="pdf",
                is_open_access=True,
                cited_by_count=0,
                publication_type="preprint",
                venue=venue or "arXiv",
                source_record_id=arxiv_id,
                search_query=query,
                discovery_sources=["arxiv"],
                raw={"entry_id": entry_id},
            )
        )
    return records


def _record_key(record: ScholarlyRecord) -> str:
    if record.doi:
        return f"doi:{record.doi}"
    if record.source == "arxiv" and record.source_record_id:
        return f"arxiv:{record.source_record_id.split('v')[0]}"
    return f"title:{_normalized_title(record.title)}"


def _merge_record(current: ScholarlyRecord, candidate: ScholarlyRecord) -> ScholarlyRecord:
    """У одной статьи DOI и аннотация могут прийти из разных источников"""

    sources = list(
        dict.fromkeys(
            (current.discovery_sources or [current.source])
            + (candidate.discovery_sources or [candidate.source])
        )
    )
    if len(candidate.abstract or "") > len(current.abstract or ""):
        current.abstract = candidate.abstract
        current.source = candidate.source
    if not current.title or len(candidate.title) > len(current.title):
        current.title = candidate.title or current.title
    current.discovery_sources = sources
    current.cited_by_count = max(current.cited_by_count, candidate.cited_by_count)
    current.is_open_access = current.is_open_access or candidate.is_open_access
    current.doi = current.doi or candidate.doi
    current.landing_url = current.landing_url or candidate.landing_url
    if candidate.fulltext_url and not current.fulltext_url:
        current.fulltext_url = candidate.fulltext_url
        current.fulltext_type = candidate.fulltext_type
    current.authors = current.authors or candidate.authors
    current.venue = current.venue or candidate.venue
    current.year = current.year or candidate.year
    current.publication_type = current.publication_type or candidate.publication_type
    raw_sources = {}
    for source_record in (current, candidate):
        if source_record.raw:
            raw_sources[source_record.source] = source_record.raw
    if raw_sources:
        current.raw = {"merged_sources": raw_sources}
    return current


class _MetadataHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.json_ld: list[str] = []
        self._json_ld = False
        self._json_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {str(k).lower(): str(v or "") for k, v in attrs}
        if tag.lower() == "meta":
            key = (
                attributes.get("name") or attributes.get("property") or attributes.get("http-equiv") or ""
            ).lower()
            content = attributes.get("content") or ""
            if key and content and key not in self.meta:
                self.meta[key] = content
        if tag.lower() == "script" and "ld+json" in attributes.get("type", "").lower():
            self._json_ld = True
            self._json_chunks = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._json_ld:
            self.json_ld.append("".join(self._json_chunks))
            self._json_ld = False
            self._json_chunks = []

    def handle_data(self, data: str) -> None:
        if self._json_ld:
            self._json_chunks.append(data)


def _description_from_json_ld(raw_values: list[str]) -> str:
    candidates: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if str(key).lower() in {"description", "abstract"} and isinstance(item, str):
                    candidates.append(_clean_text(item))
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for raw in raw_values:
        try:
            walk(json.loads(raw))
        except (ValueError, RecursionError, TypeError):
            continue
    return max(candidates, key=len, default="")


def fetch_landing_metadata(url: str | None) -> dict[str, Any]:
    if not url:
        return {"status": "skipped", "reason": "no landing URL"}
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return {"status": "skipped", "reason": "unsupported URL scheme"}
    try:
        response = requests.get(
            url,
            timeout=min(SCHOLAR_TIMEOUT, 30.0),
            headers={
                "User-Agent": SCHOLAR_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
            },
            allow_redirects=True,
        )
        response.raise_for_status()
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "html" not in content_type and not response.text.lstrip().startswith("<"):
            return {"status": "skipped", "reason": f"not HTML: {content_type}", "final_url": response.url}
        text = response.text[:2_500_000]
        parser = _MetadataHTMLParser()
        parser.feed(text)
        keys = (
            "citation_abstract",
            "dc.description",
            "dcterms.abstract",
            "dcterms.description",
            "description",
            "og:description",
            "twitter:description",
            "eprints.abstract",
        )
        descriptions = [_clean_text(parser.meta.get(key)) for key in keys if parser.meta.get(key)]
        json_ld_description = _description_from_json_ld(parser.json_ld)
        if json_ld_description:
            descriptions.append(json_ld_description)
        abstract = max(descriptions, key=len, default="")
        return {
            "status": "ok",
            "abstract": abstract,
            "final_url": response.url,
            "meta_keys": sorted(parser.meta.keys()),
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc), "url": url}


def lookup_crossref_doi(doi: str | None) -> ScholarlyRecord | None:
    doi = _normalize_doi(doi)
    if not doi:
        return None
    try:
        params = {"mailto": SCHOLAR_CONTACT_EMAIL} if SCHOLAR_CONTACT_EMAIL else None
        response = requests.get(
            f"{CROSSREF_URL}/{quote(doi, safe='')}",
            params=params,
            timeout=SCHOLAR_TIMEOUT,
            headers={"User-Agent": SCHOLAR_USER_AGENT},
        )
        response.raise_for_status()
        item = response.json().get("message") or {}
        title_values = item.get("title") or []
        title = _clean_text(title_values[0] if title_values else "")
        if not title:
            return None
        containers = item.get("container-title") or []
        return ScholarlyRecord(
            id=_stable_id("crossref", doi, doi, title),
            source="crossref",
            title=title,
            abstract=_clean_text(item.get("abstract")),
            authors=_authors_crossref(item.get("author") or []),
            year=_crossref_year(item),
            doi=doi,
            landing_url=str(item.get("URL") or f"https://doi.org/{doi}"),
            fulltext_url=None,
            fulltext_type=None,
            is_open_access=bool(item.get("license")),
            cited_by_count=int(item.get("is-referenced-by-count") or 0),
            publication_type=_clean_text(item.get("type")) or None,
            venue=_clean_text(containers[0] if containers else "") or None,
            source_record_id=doi,
            search_query=f"doi:{doi}",
            discovery_sources=["crossref_direct"],
            raw=item,
        )
    except Exception as exc:
        logging.getLogger(__name__).debug("Поиск DOI в Crossref: %s", type(exc).__name__)
        return None


def lookup_openalex_doi(doi: str | None) -> ScholarlyRecord | None:
    doi = _normalize_doi(doi)
    if not doi or not OPENALEX_API_KEY:
        return None
    try:
        response = requests.get(
            f"{OPENALEX_URL}/https://doi.org/{doi}",
            params={"api_key": OPENALEX_API_KEY},
            timeout=SCHOLAR_TIMEOUT,
            headers={"User-Agent": SCHOLAR_USER_AGENT},
        )
        response.raise_for_status()
        item = response.json()
        title = _clean_text(item.get("display_name"))
        if not title:
            return None
        landing, fulltext, fulltext_type = _openalex_location(item)
        oa = item.get("open_access") or {}
        venue = _clean_text(((item.get("primary_location") or {}).get("source") or {}).get("display_name"))
        source_id = str(item.get("id") or "") or None
        return ScholarlyRecord(
            id=_stable_id("openalex", doi, source_id, title),
            source="openalex",
            title=title,
            abstract=_abstract_from_inverted_index(item.get("abstract_inverted_index")),
            authors=_authors_openalex(item.get("authorships") or []),
            year=_safe_year(item.get("publication_year")),
            doi=doi,
            landing_url=landing or f"https://doi.org/{doi}",
            fulltext_url=fulltext,
            fulltext_type=fulltext_type,
            is_open_access=bool(oa.get("is_oa") or fulltext),
            cited_by_count=int(item.get("cited_by_count") or 0),
            publication_type=_clean_text(item.get("type")) or None,
            venue=venue or None,
            source_record_id=source_id,
            search_query=f"doi:{doi}",
            discovery_sources=["openalex_direct"],
            raw=item,
        )
    except Exception as exc:
        logging.getLogger(__name__).debug("Поиск DOI в OpenAlex: %s", type(exc).__name__)
        return None


def enrich_scholarly_record(
    record: ScholarlyRecord, *, use_landing_html: bool = True
) -> tuple[ScholarlyRecord, dict[str, Any]]:
    """Дополняем библиографическую запись без загрузки PDF"""

    before = len(record.abstract or "")
    diagnostics: list[dict[str, Any]] = []
    if before >= 120:
        return record, {
            "attempted": False,
            "abstract_before_chars": before,
            "abstract_after_chars": before,
            "abstract_added": False,
            "diagnostics": [{"status": "skipped", "reason": "abstract already available"}],
        }

    for source_name, loader in (
        ("openalex_direct", lookup_openalex_doi),
        ("crossref_direct", lookup_crossref_doi),
    ):
        candidate = loader(record.doi)
        if candidate:
            record = _merge_record(record, candidate)
            diagnostics.append(
                {"source": source_name, "status": "ok", "abstract_chars": len(candidate.abstract or "")}
            )
        else:
            diagnostics.append({"source": source_name, "status": "not_found_or_unavailable"})
        if len(record.abstract or "") >= 120:
            break

    if use_landing_html and len(record.abstract or "") < 120:
        html_result = fetch_landing_metadata(
            record.landing_url or (f"https://doi.org/{record.doi}" if record.doi else None)
        )
        diagnostics.append({"source": "landing_html", **html_result})
        abstract = _clean_text(html_result.get("abstract"))
        if len(abstract) > len(record.abstract or ""):
            record.abstract = abstract
        final_url = html_result.get("final_url")
        if final_url and not record.landing_url:
            record.landing_url = str(final_url)

    after = len(record.abstract or "")
    return record, {
        "attempted": True,
        "abstract_before_chars": before,
        "abstract_after_chars": after,
        "abstract_added": after > before,
        "diagnostics": diagnostics,
    }


def _query_tokens(query: str) -> set[str]:
    tokens = re.findall(r"[A-Za-zА-Яа-яЁё0-9+\-]{3,}", query.lower())
    stop = {
        "the",
        "and",
        "for",
        "with",
        "from",
        "using",
        "model",
        "data",
        "nuclear",
        "reaction",
        "study",
        "analysis",
    }
    return {token for token in tokens if token not in stop}


def score_record(record: ScholarlyRecord, objective: str) -> float:
    tokens = _query_tokens(objective)
    title = record.title.lower()
    abstract = record.abstract.lower()
    title_hits = sum(1 for token in tokens if token in title)
    abstract_hits = sum(1 for token in tokens if token in abstract)
    score = title_hits * 4.0 + abstract_hits * 1.25
    if record.fulltext_url:
        score += 3.0
    elif record.abstract:
        score += 1.0
    if record.is_open_access:
        score += 1.5
    score += min(3.0, math.log10(record.cited_by_count + 1.0))
    if record.year:
        age = max(0, date.today().year - record.year)
        score += max(0.0, 1.5 - age / 20.0)
    if len(record.abstract) < 120:
        score -= 1.5
    return round(score, 4)


def search_scholarly_sources(
    queries: list[str],
    *,
    sources: list[str],
    limit_per_query: int = 15,
    from_year: int | None = None,
    to_year: int | None = None,
    open_access_only: bool = False,
) -> dict[str, Any]:
    registry = {
        "openalex": search_openalex,
        "crossref": search_crossref,
        "arxiv": search_arxiv,
    }
    merged: dict[str, ScholarlyRecord] = {}
    diagnostics: list[dict[str, Any]] = []

    for query in queries:
        for source in sources:
            handler = registry.get(source)
            if not handler:
                diagnostics.append({"source": source, "query": query, "status": "unsupported"})
                continue
            try:
                items = handler(
                    query,
                    limit=limit_per_query,
                    from_year=from_year,
                    to_year=to_year,
                    open_access_only=open_access_only,
                )
                diagnostics.append({"source": source, "query": query, "status": "ok", "found": len(items)})
                for item in items:
                    key = _record_key(item)
                    merged[key] = _merge_record(merged[key], item) if key in merged else item
            except Exception as exc:
                diagnostics.append({"source": source, "query": query, "status": "error", "error": str(exc)})

    objective = " ".join(queries)
    records = list(merged.values())
    for record in records:
        record.relevance_score = score_record(record, objective)
    records.sort(
        key=lambda item: (item.relevance_score, bool(item.fulltext_url), item.cited_by_count), reverse=True
    )
    return {
        "records": records,
        "diagnostics": diagnostics,
        "sources_requested": sources,
        "queries": queries,
    }


def download_open_fulltext(url: str) -> tuple[bytes, str, dict[str, Any]]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ScholarlySearchError("Разрешены только http/https ссылки на открытый полный текст.")

    response = requests.get(
        url,
        timeout=SCHOLAR_TIMEOUT,
        headers={
            "User-Agent": SCHOLAR_USER_AGENT,
            "Accept": "application/pdf,text/html,text/plain;q=0.9,*/*;q=0.1",
        },
        stream=True,
        allow_redirects=True,
    )
    response.raise_for_status()
    content_type = (response.headers.get("Content-Type") or "").split(";", 1)[0].lower()
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_content(1024 * 128):
        if not chunk:
            continue
        total += len(chunk)
        if total > SCHOLAR_MAX_DOWNLOAD_BYTES:
            raise ScholarlySearchError(
                f"Открытый файл больше лимита {SCHOLAR_MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB."
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    if "pdf" in content_type or content.startswith(b"%PDF"):
        suffix = ".pdf"
    elif "html" in content_type:
        suffix = ".html"
    elif content_type.startswith("text/"):
        suffix = ".txt"
    else:
        path = parsed.path.lower()
        suffix = ".pdf" if path.endswith(".pdf") else ".html" if path.endswith((".html", ".htm")) else ".txt"

    return (
        content,
        suffix,
        {
            "requested_url": url,
            "final_url": response.url,
            "content_type": content_type,
            "size_bytes": len(content),
        },
    )
