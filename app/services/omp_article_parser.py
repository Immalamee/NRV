from __future__ import annotations

"""Structured OMP-systematics extraction layered on the existing article agent.

The generic article parser remains the source of article text/metadata.  This
module adds a deterministic, auditable pass that finds optical-model formulas,
coefficient assignments, Woods–Saxon component forms and applicability ranges.
It never promotes an extraction to an executable global potential by itself;
all records remain review-required until a researcher verifies the source.
"""

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from app.config import STORAGE_ROOT

STORE_PATH = STORAGE_ROOT / "knowledge" / "omp_article_systematics.jsonl"

_FORMULA_HINTS = re.compile(
    r"(?i)(woods[–-]?saxon|optical\s+(?:model|potential)|global\s+(?:potential|parameteri[sz]ation)|"
    r"real\s+(?:volume|surface)|imaginary\s+(?:volume|surface)|absorptive|spin[–-]?orbit|"
    r"V\s*\([^\n]{0,80}\)|W\s*\([^\n]{0,80}\)|U\s*\([^\n]{0,80}\))"
)
_ASSIGNMENT_RE = re.compile(
    r"(?P<name>V(?:_?(?:0|v|s|so))?|W(?:_?(?:0|v|s|so))?|r(?:_?(?:0|v|w|s|so|c))?|a(?:_?(?:v|w|s|so))?|"
    r"E(?:min|max)?|A(?:min|max)?|Z(?:min|max)?|beta[_\d]*|\u03b2[_\d]*)\s*"
    r"(?:=|:|\u2248)\s*(?P<value>[+\-]?\d+(?:[.,]\d+)?(?:[eEdD][+\-]?\d+)?)\s*(?P<unit>MeV|fm|keV|GeV|%)?",
    re.I,
)
_RANGE_RE = re.compile(
    r"(?i)(?P<quantity>energy|E|mass|A|charge|Z)\s*(?:range|region|=|:)?.{0,20}?"
    r"(?P<lo>[+\-]?\d+(?:[.,]\d+)?)\s*(?:-|–|to|\u2026)\s*(?P<hi>[+\-]?\d+(?:[.,]\d+)?)\s*(?P<unit>MeV|keV|GeV)?"
)
_REFERENCE_RE = re.compile(r"(?i)(doi\s*:\s*10\.\d{4,9}/\S+|10\.\d{4,9}/[-._;()/:A-Z0-9]+)")


def _sentences(text: str) -> list[str]:
    compact = re.sub(r"[\t ]+", " ", text.replace("\r", "\n"))
    chunks = re.split(r"(?<=[.!?;])\s+|\n+", compact)
    return [chunk.strip() for chunk in chunks if len(chunk.strip()) >= 12]


def _component_forms(text: str) -> dict[str, str | None]:
    low = text.lower().replace("–", "-")
    real_volume = "real volume" in low or "volume real" in low
    real_surface = "real surface" in low or "surface real" in low
    imag_volume = any(term in low for term in ("imaginary volume", "volume imaginary", "volume absorption", "volume absorptive"))
    imag_surface = any(term in low for term in ("imaginary surface", "surface imaginary", "surface absorption", "surface absorptive"))
    def form(volume: bool, surface: bool) -> str | None:
        if volume and surface:
            return "superposition"
        if volume:
            return "volume"
        if surface:
            return "surface"
        return None
    return {"real_form": form(real_volume, real_surface), "imaginary_form": form(imag_volume, imag_surface)}


def extract_omp_systematics(text: str, *, source_name: str = "article", save: bool = False) -> dict[str, Any]:
    clean = str(text or "")
    evidence = [sentence for sentence in _sentences(clean) if _FORMULA_HINTS.search(sentence)]
    assignments: list[dict[str, Any]] = []
    for match in _ASSIGNMENT_RE.finditer(clean):
        raw = match.group("value").replace(",", ".").replace("D", "E").replace("d", "e")
        try:
            value = float(raw)
        except ValueError:
            continue
        assignments.append({"symbol": match.group("name"), "value": value, "unit": match.group("unit")})
    ranges: list[dict[str, Any]] = []
    for match in _RANGE_RE.finditer(clean):
        ranges.append({
            "quantity": match.group("quantity"),
            "minimum": float(match.group("lo").replace(",", ".")),
            "maximum": float(match.group("hi").replace(",", ".")),
            "unit": match.group("unit"),
        })
    doi = next((match.group(1).replace("doi:", "").strip() for match in _REFERENCE_RE.finditer(clean)), None)
    forms = _component_forms("\n".join(evidence) if evidence else clean)
    record = {
        "id": hashlib.sha256((source_name + "\n" + clean[:20000]).encode("utf-8", errors="ignore")).hexdigest()[:20],
        "source_name": source_name,
        "created_at": int(time.time()),
        "kind": "omp_systematic_article_extraction_v1",
        "review_required": True,
        "executable": False,
        "doi": doi,
        "forms": forms,
        "coefficients": assignments[:250],
        "applicability_ranges": ranges[:100],
        "formula_evidence": evidence[:80],
        "formula_count": len(evidence),
        "coefficient_count": len(assignments),
        "warnings": [
            "Article-derived values are not executable until units, signs, radius convention and applicability are reviewed.",
            "Equations split across PDF layout columns may require manual correction.",
        ],
    }
    if save and (evidence or assignments or ranges):
        STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with STORE_PATH.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_omp_systematic_extractions(limit: int = 100) -> list[dict[str, Any]]:
    if not STORE_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in STORE_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows[-max(1, int(limit)):][::-1]
