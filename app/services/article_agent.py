from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

from app.config import (
    ARTICLE_LLM_MAX_RETRIES,
    ARTICLE_LLM_TIMEOUT,
    ARTICLE_LLM_NUM_CTX,
    ARTICLE_LLM_NUM_PREDICT,
    ARTICLE_MAX_CHARS,
    OLLAMA_MODEL,
)
from app.services.kb_store import append_article_extraction, ingest_article_extraction
from app.services.local_llm import LocalLLMError, generate_json, generate_text, status as llm_status
from app.services.nuclear_utils import extract_entities


SYSTEM = """Ты - агент извлечения инженерных знаний для NRV Nuclear Reactions Vision.
Верни только валидный JSON-объект. Не выдумывай числа, DOI, авторов, диапазоны применимости и результаты.
Разделяй: (1) факты публикации, (2) карточки описанных моделей, (3) кандидатные правила.
Правило допустимо только если условие содержит конкретный projectile, тип реакции, энергию, диапазон мишеней,
модель или явно сформулированное ограничение. Не создавай фразу вида «система попадает в описанную область».
Каждое правило должно опираться на короткий дословный фрагмент исходного текста.
Если сведений нет, оставляй поле null/[] и не заполняй его общеизвестными знаниями.
"""

PROMPT = """Извлеки проверяемую информацию из научного текста по схеме:
{
  "title": null,
  "publication": {"authors": [], "year": null, "journal": null, "doi": null},
  "task_type": "ELASTIC_SCATTERING_TASK|FUSION_TASK|Q_VALUE_TASK|DECAY_TASK|TRANSFER_TASK|UNKNOWN_TASK",
  "reactions": [],
  "energies": [],
  "observables": [],
  "models": [],
  "facts": [
    {"statement": "", "evidence": "", "confidence": 0.0}
  ],
  "model_cards": [
    {
      "name": "",
      "model_family": "",
      "projectiles": [],
      "target_scope": null,
      "energy_range_mev": {"min": null, "max": null},
      "reaction_type": null,
      "observables": [],
      "validation": null,
      "limitations": [],
      "evidence": "",
      "confidence": 0.0
    }
  ],
  "dataset_frames": [],
  "knowledge_frame": {
    "summary": "",
    "applicability": [],
    "limitations": [],
    "nrv_modules": []
  },
  "rules": [
    {
      "if": "конкретное условие применимости",
      "then": "конкретное действие для NRV: включить систематику в benchmark, выбрать solver или проверить ограничение",
      "applicability": {
        "projectiles": [], "target_scope": null,
        "energy_min_mev": null, "energy_max_mev": null,
        "reaction_type": null
      },
      "confidence": 0.0,
      "evidence": "короткий дословный фрагмент",
      "evidence_page": null,
      "limitations": []
    }
  ],
  "confidence": 0.0
}

Требования:
- Не создавай DatasetFrame без численной таблицы или явно перечисленных точек.
- Название статьи можно использовать как доказательство только для projectile, типа модели и явно написанного диапазона.
- Нельзя на основании одного названия утверждать, что модель точна или успешно описывает эксперимент.
- Правила из аннотации сразу сохраняются в KB, но должны явно содержать ограничение: область применимости подтверждена только доступным фрагментом.
- Если есть только общая фраза «сравнено с экспериментом», создай факт/ModelCard, но не правило о точности.
- Evidence не длиннее 500 символов.

Текст:
---
{text}
---
"""

ARTICLE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": ["string", "null"]},
        "publication": {"type": "object"},
        "task_type": {"type": "string"},
        "reactions": {"type": "array"},
        "energies": {"type": "array"},
        "observables": {"type": "array"},
        "models": {"type": "array"},
        "facts": {"type": "array"},
        "model_cards": {"type": "array"},
        "dataset_frames": {"type": "array"},
        "knowledge_frame": {"type": "object"},
        "rules": {"type": "array"},
        "confidence": {"type": "number"},
    },
    "required": ["task_type", "facts", "model_cards", "rules", "confidence"],
}


LINE_SYSTEM = """Ты - агент извлечения знаний для NRV.
Работай только с данными из переданного названия и аннотации. Не выдумывай числа, диапазоны, модели и выводы.
Ответь короткими строками строго по протоколу. Не используй JSON, Markdown, таблицы и пояснения.
Допустимые строки:
TASK: <ELASTIC_SCATTERING_TASK|FUSION_TASK|Q_VALUE_TASK|DECAY_TASK|TRANSFER_TASK|UNKNOWN_TASK>
MODEL: <name> || <family> || <projectiles comma-separated or UNKNOWN> || <target scope or UNKNOWN> || <energy min or UNKNOWN> || <energy max or UNKNOWN> || <validation or UNKNOWN> || <verbatim evidence>
FACT: <statement> || <verbatim evidence> || <confidence 0..1>
RULE: <benchmark_candidate|applicability_rule|limitation_rule> || <specific IF condition> || <specific THEN action> || <verbatim evidence> || <confidence 0..1>
SUMMARY: <one short summary>
Каждый evidence должен дословно встречаться во входном тексте. Если данных нет, строку не выводи.
"""

LINE_PROMPT = """Извлеки факты, карточки моделей и правила для NRV.
Правило benchmark_candidate означает только включение модели в сравнительный расчёт.
applicability_rule допустимо лишь при явном projectile, target/массовой области или диапазоне энергии.
limitation_rule допустимо лишь при явном fails, disagreement, underprediction, overprediction или ограничении.
Не превращай общую фразу о сравнении с экспериментом в утверждение о точности.

Текст:
---
{text}
---
"""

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
ISOTOPE_RE = re.compile(rf"(?<![A-Za-z0-9])(?P<a>\d{{1,3}})\s*(?P<symbol>{ELEMENT_ALT})(?![A-Za-z])")
ISOTOPE_PAIR_CAPTURE_RE = re.compile(
    rf"(?P<a1>\d{{1,3}})\s*(?P<s1>{ELEMENT_ALT})\s*\+\s*(?P<a2>\d{{1,3}})\s*(?P<s2>{ELEMENT_ALT})"
)
ISOTOPE_SERIES_RE = re.compile(
    rf"(?<!\d)(?P<a1>\d{{1,3}})\s*,\s*(?P<a2>\d{{1,3}})\s*(?P<symbol>{ELEMENT_ALT})(?![A-Za-z])"
)
ENERGY_RANGE_PATTERNS = (
    re.compile(r"(?:from|between)\s+(\d+(?:\.\d+)?)\s+(?:to|and)\s+(\d+(?:\.\d+)?)\s*MeV", re.I),
    re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|\u2013|\u2014|to)\s*(\d+(?:\.\d+)?)\s*MeV", re.I),
)
UP_TO_ENERGY_RE = re.compile(r"up\s+to\s+(\d+(?:\.\d+)?)\s*MeV", re.I)


def _stable_id(text: str, prefix: str) -> str:
    return f"{prefix}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]}"


def _source_title(text: str, context: dict[str, Any]) -> str:
    title = str(context.get("title") or "").strip()
    if title:
        return title
    match = re.search(r"^Title:\s*(.+)$", text, flags=re.I | re.M)
    return match.group(1).strip() if match else ""


def _normalize_nuclear_text(text: str) -> str:
    value = str(text or "")
    value = re.sub(r"\\ensuremath\{([^{}]+)\}", r"\1", value)
    value = re.sub(r"\$?\^\{(\d{1,3})\}\\mathrm\{([A-Z][a-z]?)\}\$?", r"\1\2", value)
    value = re.sub(r"\^\{(\d{1,3})\}\s*([A-Z][a-z]?)", r"\1\2", value)
    value = (
        value.replace("\\textdegree", " degree ")
        .replace("\\ifmmode", " ")
        .replace("\\else", " ")
        .replace("\\fi", " ")
    )
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _named_projectiles(text: str, *, strict_context: bool = False) -> list[str]:
    low = text.lower()
    patterns = {
        "n": r"\bneutrons?\b",
        "p": r"\bprotons?\b",
        "d": r"\bdeuterons?\b",
        "t": r"\btritons?\b",
        "alpha": r"\balpha(?: particles?)?\b",
        "pion": r"\bpions?\b",
        "nucleon": r"\bnucleons?\b",
    }
    result: list[str] = []
    for normalized, token in patterns.items():
        for match in re.finditer(token, low):
            if not strict_context:
                result.append(normalized)
                break
            left = low[max(0, match.start() - 25) : match.start()]
            right = low[match.end() : match.end() + 55]
            context = f"{left} {right}"
            if re.search(r"projectile|induced|scattering|[- ]nucleus|incident|beam", context):
                result.append(normalized)
                break
    return result


def _projectiles(text: str, title: str | None = None) -> list[str]:
    normalized = _normalize_nuclear_text(text)
    title_text = _normalize_nuclear_text(title or "")
    values: list[str] = []

    # В аннотации нейтроны и протоны могут относиться к потенциалу, а не к пучку
    if title_text:
        pair = ISOTOPE_PAIR_CAPTURE_RE.search(title_text)
        if pair:
            return [f"{pair.group('a1')}{pair.group('s1')}"]
        for match in ISOTOPE_SERIES_RE.finditer(title_text):
            values.extend(
                [
                    f"{match.group('a1')}{match.group('symbol')}",
                    f"{match.group('a2')}{match.group('symbol')}",
                ]
            )
        for match in ISOTOPE_RE.finditer(title_text):
            isotope = f"{match.group('a')}{match.group('symbol')}"
            tail = title_text[match.end() : match.end() + 36].lower()
            if (
                re.search(r"^\s*(?:-|\u2013)?\s*nucleus", tail)
                or "projectile" in tail
                or re.search(r"^\s+(?:elastic\s+)?scattering", tail)
            ):
                values.append(isotope)
        values.extend(_named_projectiles(title_text, strict_context=True))
        if values:
            return list(dict.fromkeys(values))

    pair_spans: list[tuple[int, int]] = []
    for match in ISOTOPE_PAIR_CAPTURE_RE.finditer(normalized):
        values.append(f"{match.group('a1')}{match.group('s1')}")
        pair_spans.append(match.span())
    for match in ISOTOPE_SERIES_RE.finditer(normalized):
        values.extend(
            [
                f"{match.group('a1')}{match.group('symbol')}",
                f"{match.group('a2')}{match.group('symbol')}",
            ]
        )
    for match in ISOTOPE_RE.finditer(normalized):
        if any(left <= match.start() < right for left, right in pair_spans):
            continue
        isotope = f"{match.group('a')}{match.group('symbol')}"
        tail = normalized[match.end() : match.end() + 36].lower()
        if re.search(r"^\s*(?:-|\u2013)?\s*nucleus", tail) or "projectile" in tail:
            values.append(isotope)
    values.extend(_named_projectiles(normalized, strict_context=True))
    return list(dict.fromkeys(values))


def _energy_range(text: str) -> dict[str, float | None]:
    normalized = _normalize_nuclear_text(text)
    ranges: list[tuple[float, float]] = []
    for pattern in ENERGY_RANGE_PATTERNS:
        for match in pattern.finditer(normalized):
            left, right = float(match.group(1)), float(match.group(2))
            ranges.append((min(left, right), max(left, right)))
    for match in re.finditer(
        r"energy\s+range\s+from\s+(\d+(?:\.\d+)?)\s+(?:to|through|-)\s+(\d+(?:\.\d+)?)\s*MeV",
        normalized,
        re.I,
    ):
        left, right = float(match.group(1)), float(match.group(2))
        ranges.append((min(left, right), max(left, right)))
    upper_values = [float(match.group(1)) for match in UP_TO_ENERGY_RE.finditer(normalized)]
    exact_values = [
        float(match.group(1))
        for match in re.finditer(r"(?:at|energy of)\s+(\d+(?:\.\d+)?)\s*MeV", normalized, re.I)
    ]
    if ranges:
        minimum = min(value[0] for value in ranges)
        maximum = max([value[1] for value in ranges] + upper_values)
        return {"min": minimum, "max": maximum}
    if upper_values:
        return {"min": None, "max": max(upper_values)}
    if exact_values:
        value = exact_values[0]
        return {"min": value, "max": value}
    return {"min": None, "max": None}


def _target_scope(text: str, title: str | None = None) -> str | None:
    normalized = _normalize_nuclear_text(text)
    title_text = _normalize_nuclear_text(title or "")
    pair = ISOTOPE_PAIR_CAPTURE_RE.search(title_text)
    if pair:
        return f"{pair.group('a2')}{pair.group('s2')}"
    patterns = (
        rf"targets?\s+(?:ranging\s+in\s+mass\s+)?from\s+(\d{{1,3}}\s*(?:{ELEMENT_ALT}))\s+to\s+(\d{{1,3}}\s*(?:{ELEMENT_ALT}))",
        rf"from\s+(\d{{1,3}}\s*(?:{ELEMENT_ALT}))\s+to\s+(\d{{1,3}}\s*(?:{ELEMENT_ALT}))",
        r"mass\s+range\s+(?:from\s+)?(\d{1,3})\s*(?:to|through|-)\s*(\d{1,3})",
        r"wide\s+mass\s+range",
        r"actinides?",
    )
    for scope_pattern in patterns:
        match = re.search(scope_pattern, normalized, flags=re.I)
        if match:
            if len(match.groups()) >= 2 and match.group(1) and match.group(2):
                left = re.sub(r"\s+", "", match.group(1))
                right = re.sub(r"\s+", "", match.group(2))
                return f"{left}-{right}"
            return re.sub(r"\s+", " ", match.group(0)).strip()
    named = re.search(r"scattering\s+from\s+([A-Za-z][A-Za-z -]{1,30})$", title_text, re.I)
    if named:
        return named.group(1).strip()
    return None


def _model_family(text: str) -> str:
    low = text.lower()
    if "dispersive" in low and ("coupled-channel" in low or "coupled channel" in low):
        return "dispersive_coupled_channels_optical_potential"
    if "coupled-channel" in low or "coupled channel" in low:
        return "coupled_channels_optical_potential"
    if "semi-microscopic" in low or "semimicroscopic" in low:
        return "semi_microscopic_optical_potential"
    if "microscopic" in low:
        return "microscopic_optical_potential"
    if "global" in low and "phenomenological" in low:
        return "global_phenomenological_optical_potential"
    if "global" in low and (
        "optical model" in low
        or "optical potential" in low
        or ("global potential" in low and "elastic scattering" in low)
    ):
        return "global_optical_potential"
    if "optical model" in low or "optical-model" in low or "optical potential" in low:
        return "optical_model_potential"
    return ""


def _task_type(text: str) -> str:
    low = text.lower()
    if any(
        value in low
        for value in (
            "elastic scattering",
            "elastic-scattering",
            "optical model",
            "optical-model",
            "optical potential",
        )
    ):
        return "ELASTIC_SCATTERING_TASK"
    if any(value in low for value in ("fusion", "compound nucleus", "evaporation residue", "слияние")):
        return "FUSION_TASK"
    if any(value in low for value in ("q-value", "q value", "энергетический выход")):
        return "Q_VALUE_TASK"
    if any(value in low for value in ("decay", "half-life", "распад")):
        return "DECAY_TASK"
    if any(value in low for value in ("transfer", "dwba", "stripping", "pickup")):
        return "TRANSFER_TASK"
    return "UNKNOWN_TASK"


def _claim_sentences(text: str) -> list[str]:
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if item.strip()]
    terms = (
        "valid for",
        "applicable",
        "describes",
        "reproduces",
        "agreement",
        "disagreement",
        "fails",
        "underpredict",
        "overpredict",
        "improves",
        "derived",
        "parameterization",
        "systematics",
        "compared with",
        "comparison with",
        "range from",
        "up to",
        "применим",
        "описывает",
        "соглас",
        "расхожд",
        "заниж",
        "завыш",
        "получен",
    )
    return [sentence for sentence in sentences if any(term in sentence.lower() for term in terms)]


def _deterministic(text: str, source_context: dict[str, Any] | None = None) -> dict[str, Any]:
    context = source_context or {}
    title = _source_title(text, context)
    combined = f"{title}\n{text}" if title else text
    low = combined.lower()
    entities = extract_entities(combined)
    task = _task_type(combined)
    projectiles = _projectiles(combined, title=title)
    energy = _energy_range(combined)
    target_scope = _target_scope(combined, title=title)
    model_family = _model_family(combined)

    models: list[str] = []
    labels = {
        "Optical Model": ("optical model", "optical-model", "optical potential"),
        "Coupled Channels": ("coupled channel", "coupled-channel"),
        "Dispersive Optical Model": ("dispersive optical", "dispersive coupled"),
        "DWBA": ("dwba",),
        "Hauser-Feshbach": ("hauser", "statistical model"),
    }
    for label, terms in labels.items():
        if any(term in low for term in terms):
            models.append(label)

    observables: list[str] = []
    if any(
        term in low
        for term in ("angular distribution", "differential cross section", "dσ/dω", "dσ/dω", "dσ/dω")
    ):
        observables.append("differential_cross_section")
    if "excitation function" in low:
        observables.append("excitation_function")
    if "total cross section" in low:
        observables.append("total_cross_section")

    doi_match = re.search(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", combined)
    years = re.findall(r"\b(?:19|20)\d{2}\b", combined)
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+|\n+", combined.strip()) if item.strip()]
    summary = " ".join(sentences[:3])[:900]
    claims = _claim_sentences(combined)

    facts = [
        {
            "id": _stable_id(sentence, "FACT"),
            "statement": sentence[:700],
            "evidence": sentence[:500],
            "confidence": 0.55 if "abstract" in str(context.get("source_mode") or "") else 0.35,
        }
        for sentence in claims[:6]
    ]

    model_cards: list[dict[str, Any]] = []
    if model_family and task == "ELASTIC_SCATTERING_TASK":
        evidence = claims[0] if claims else title
        model_cards.append(
            {
                "id": _stable_id(f"{title}|{model_family}|{projectiles}|{target_scope}|{energy}", "MODEL"),
                "name": title or model_family.replace("_", " "),
                "model_family": model_family,
                "projectiles": projectiles,
                "target_scope": target_scope,
                "energy_range_mev": energy,
                "reaction_type": "elastic_scattering",
                "observables": observables,
                "validation": "compared_with_experiment"
                if any("compar" in item.lower() or "reproduc" in item.lower() for item in claims)
                else None,
                "limitations": [
                    value
                    for value in (
                        "Точный диапазон мишеней не указан в доступном фрагменте."
                        if not target_scope
                        else "",
                        "Точный энергетический диапазон не указан в доступном фрагменте."
                        if energy["min"] is None and energy["max"] is None
                        else "",
                    )
                    if value
                ],
                "evidence": evidence[:500],
                "confidence": 0.55 if claims else 0.30,
                "completeness": "partial"
                if not target_scope or (energy["min"] is None and energy["max"] is None)
                else "scoped",
            }
        )

    rules: list[dict[str, Any]] = []
    source_mode = str(context.get("source_mode") or "manual_or_local")
    title_only = source_mode in {"title_only", "metadata_title"}
    for card in model_cards:
        concrete = bool(
            card["projectiles"]
            or card["target_scope"]
            or card["energy_range_mev"]["min"] is not None
            or card["energy_range_mev"]["max"] is not None
        )
        if not concrete:
            continue
        parts = []
        if card["projectiles"]:
            parts.append(f"projectile относится к {', '.join(card['projectiles'])}")
        if card["reaction_type"]:
            parts.append("задача - упругое рассеяние")
        if card["target_scope"]:
            parts.append(f"мишень входит в область «{card['target_scope']}»")
        emin, emax = card["energy_range_mev"]["min"], card["energy_range_mev"]["max"]
        if emin is not None and emax is not None:
            if abs(float(emin) - float(emax)) < 1e-12:
                parts.append(f"энергия равна примерно {emin:g} МэВ")
            else:
                parts.append(f"энергия находится в диапазоне {emin:g}-{emax:g} МэВ")
        elif emax is not None:
            parts.append(f"энергия не превышает {emax:g} МэВ")
        condition = " и ".join(parts)
        evidence = card["evidence"]
        applicability = {
            "projectiles": card["projectiles"],
            "target_scope": card["target_scope"],
            "energy_min_mev": emin,
            "energy_max_mev": emax,
            "reaction_type": card["reaction_type"],
            "model_family": card.get("model_family"),
        }
        rules.append(
            {
                "id": _stable_id(f"benchmark|{condition}|{card['name']}", "AUTO"),
                "rule_type": "benchmark_candidate",
                "task_type": task,
                "if": condition,
                "then": f"включить систематику «{card['name']}» в сравнительный benchmark NRV как кандидатную модель",
                "applicability": applicability,
                "confidence": 0.30 if title_only or not claims else 0.52,
                "evidence": evidence,
                "evidence_page": None,
                "limitations": [
                    "Это правило предлагает включение систематики в benchmark, а не утверждает её точность.",
                    "Параметры и полную область применимости нужно проверить по RIPL-4 или публикации.",
                ],
            }
        )
        if not title_only and claims and (card["target_scope"] or emin is not None or emax is not None):
            rules.append(
                {
                    "id": _stable_id(f"applicability|{condition}|{card['name']}", "AUTO"),
                    "rule_type": "applicability_rule",
                    "task_type": task,
                    "if": condition,
                    "then": f"проверять применимость «{card['name']}» внутри указанной области и сравнивать расчёт с экспериментальными данными",
                    "applicability": applicability,
                    "confidence": 0.48,
                    "evidence": evidence,
                    "evidence_page": None,
                    "limitations": [
                        "Граница применимости извлечена только из доступной аннотации; источник и confidence сохранены вместе с правилом."
                    ],
                }
            )

    for claim in claims:
        low_claim = claim.lower()
        if not any(
            marker in low_claim
            for marker in (
                " fails",
                "failed",
                "disagreement",
                "underpredict",
                "overpredict",
                "systematically better agreement",
            )
        ):
            continue
        model_match = re.search(r"([A-Z][A-Za-z-]+(?:[- ][A-Z][A-Za-z-]+){0,3})\s+potential", claim)
        model_name = model_match.group(1).strip() if model_match else "модель из доказательного фрагмента"
        rules.append(
            {
                "id": _stable_id(f"limitation|{claim}", "AUTO"),
                "rule_type": "limitation_rule",
                "task_type": task,
                "if": f"для исследуемой системы рассматривается {model_name}",
                "then": "зафиксировать указанное расхождение или сравнительное преимущество и не принимать модель без проверки по эксперименту",
                "applicability": {
                    "projectiles": projectiles,
                    "target_scope": target_scope,
                    "energy_min_mev": energy.get("min"),
                    "energy_max_mev": energy.get("max"),
                },
                "confidence": 0.50,
                "evidence": claim[:500],
                "evidence_page": None,
                "limitations": [
                    "Правило отражает только явно сформулированный в источнике сравнительный вывод."
                ],
            }
        )

    return {
        "title": title or None,
        "publication": {
            "authors": [],
            "year": int(years[0]) if years else None,
            "journal": None,
            "doi": doi_match.group(0) if doi_match else None,
        },
        "task_type": task,
        "reactions": entities["reactions"],
        "energies": entities["energies"],
        "observables": observables,
        "models": models,
        "facts": facts,
        "model_cards": model_cards,
        "dataset_frames": [],
        "knowledge_frame": {
            "id": _stable_id(summary or title or "empty", "KF"),
            "summary": summary,
            "applicability": [task] if task != "UNKNOWN_TASK" else [],
            "limitations": [
                "Автоматическое извлечение сразу видимо в KB; provenance, confidence и ограничения сохранены для последующей корректировки."
            ],
            "nrv_modules": models,
        },
        "rules": rules,
        "confidence": 0.52 if claims and task != "UNKNOWN_TASK" else 0.30 if model_cards else 0.10,
    }


def _merge_unique(left: list[Any], right: list[Any]) -> list[Any]:
    result: list[Any] = []
    seen: set[str] = set()
    for item in [*left, *right]:
        try:
            key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        except TypeError:
            key = str(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _merge(base: dict[str, Any], llm: dict[str, Any] | None) -> dict[str, Any]:
    if not llm:
        return base
    result = {**base}
    for key, value in llm.items():
        if value not in (None, "", [], {}):
            result[key] = value
    for key in ("reactions", "energies", "observables", "models", "facts", "model_cards", "dataset_frames"):
        result[key] = _merge_unique(base.get(key) or [], llm.get(key) or [])
    merged_rules: list[dict[str, Any]] = []
    seen_rules: set[str] = set()
    for raw in [*(llm.get("rules") or []), *(base.get("rules") or [])]:
        if not isinstance(raw, dict):
            continue
        key = re.sub(r"\s+", " ", f"{raw.get('if', '')}|{raw.get('then', '')}".lower()).strip()
        if not key or key in seen_rules:
            continue
        seen_rules.add(key)
        merged_rules.append(raw)
    result["rules"] = merged_rules
    result["confidence"] = max(float(base.get("confidence", 0)), float(llm.get("confidence", 0) or 0))
    return result


def _evidence_text(raw: Any) -> str:
    if isinstance(raw, dict):
        return str(raw.get("fragment") or raw.get("text") or "")
    return str(raw or "")


def _normalize_model_cards(result: dict[str, Any]) -> None:
    normalized: list[dict[str, Any]] = []
    index_by_key: dict[str, int] = {}
    for raw in result.get("model_cards") or []:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        family = str(item.get("model_family") or "").strip()
        name = str(item.get("name") or family).strip()
        if not family and not name:
            continue
        projectiles = list(
            dict.fromkeys(
                str(value).strip() for value in (item.get("projectiles") or []) if str(value).strip()
            )
        )
        energy = item.get("energy_range_mev") if isinstance(item.get("energy_range_mev"), dict) else {}
        item["id"] = str(item.get("id") or _stable_id(f"{name}|{family}", "MODEL"))
        item["name"] = name
        item["model_family"] = family
        item["projectiles"] = projectiles
        item["energy_range_mev"] = {"min": energy.get("min"), "max": energy.get("max")}
        item["limitations"] = list(
            dict.fromkeys(str(v) for v in (item.get("limitations") or []) if str(v).strip())
        )
        item["evidence"] = _evidence_text(item.get("evidence"))[:500]
        item["confidence"] = max(0.0, min(1.0, float(item.get("confidence") or 0.0)))
        key = re.sub(r"\s+", " ", f"{name}|{family}".lower()).strip()
        if key not in index_by_key:
            index_by_key[key] = len(normalized)
            normalized.append(item)
            continue
        current = normalized[index_by_key[key]]
        current["projectiles"] = list(dict.fromkeys([*(current.get("projectiles") or []), *projectiles]))
        if not current.get("target_scope") or len(str(item.get("target_scope") or "")) > len(
            str(current.get("target_scope") or "")
        ):
            current["target_scope"] = item.get("target_scope") or current.get("target_scope")
        current_energy = current.get("energy_range_mev") or {}
        minima = [value for value in (current_energy.get("min"), energy.get("min")) if value is not None]
        maxima = [value for value in (current_energy.get("max"), energy.get("max")) if value is not None]
        current["energy_range_mev"] = {
            "min": min(minima) if minima else None,
            "max": max(maxima) if maxima else None,
        }
        current["validation"] = current.get("validation") or item.get("validation")
        current["limitations"] = list(
            dict.fromkeys([*(current.get("limitations") or []), *(item.get("limitations") or [])])
        )
        if len(item.get("evidence") or "") > len(current.get("evidence") or ""):
            current["evidence"] = item.get("evidence")
        current["confidence"] = max(float(current.get("confidence") or 0), float(item.get("confidence") or 0))
    result["model_cards"] = normalized


def _normalize_facts(result: dict[str, Any]) -> None:
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in result.get("facts") or []:
        if isinstance(raw, str):
            raw = {"statement": raw, "evidence": raw, "confidence": 0.4}
        if not isinstance(raw, dict):
            continue
        statement = str(raw.get("statement") or "").strip()
        evidence = _evidence_text(raw.get("evidence"))[:500]
        if not statement or not evidence:
            continue
        key = re.sub(r"\s+", " ", statement.lower())
        if key in seen:
            continue
        seen.add(key)
        normalized.append(
            {
                "id": str(raw.get("id") or _stable_id(statement, "FACT")),
                "statement": statement[:700],
                "evidence": evidence,
                "confidence": max(0.0, min(1.0, float(raw.get("confidence") or 0.0))),
            }
        )
    result["facts"] = normalized


def _rule_is_specific(condition: str, conclusion: str, result: dict[str, Any]) -> bool:
    generic = (
        "попадает в область, описанную",
        "проверить применимость моделей",
        "область, описанную в доказательном",
        "system falls within the area described",
        "check applicability of models",
    )
    combined = f"{condition} {conclusion}".lower()
    if any(marker in combined for marker in generic):
        return False
    if re.search(r"\d+(?:\.\d+)?\s*(?:mev|мэв)", combined):
        return True
    explicit_values = [
        *[
            str(value).lower()
            for card in result.get("model_cards") or []
            for value in card.get("projectiles") or []
        ],
        *[
            str(card.get("model_family") or "").lower().replace("_", " ")
            for card in result.get("model_cards") or []
        ],
        *[str(value).lower() for value in result.get("models") or []],
    ]
    return any(value and value in combined for value in explicit_values) or bool(
        re.search(r"\b(?:neutron|proton|deuteron|alpha|pion|nucleon|\d{1,3}[a-z]{1,2})\b", combined, re.I)
    )


def _normalize_rules(
    result: dict[str, Any], article_id: str, source_context: dict[str, Any] | None = None
) -> None:
    context = source_context or {}
    source_mode = str(context.get("source_mode") or "manual_or_local")
    abstract_based = "abstract" in source_mode
    title_based = source_mode in {"title_only", "metadata_title"}
    fulltext_based = "fulltext" in source_mode
    confidence_cap = 0.35 if title_based else 0.60 if abstract_based else 0.90 if fulltext_based else 0.75

    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(result.get("rules") or [], start=1):
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        condition = str(item.get("if") or "").strip()
        conclusion = str(item.get("then") or "").strip()
        evidence_text = _evidence_text(item.get("evidence"))[:500]
        if (
            not condition
            or not conclusion
            or not evidence_text
            or not _rule_is_specific(condition, conclusion, result)
        ):
            continue
        duplicate_key = re.sub(r"\s+", " ", f"{condition}|{conclusion}".lower()).strip()
        if duplicate_key in seen:
            continue
        seen.add(duplicate_key)
        seed = f"{article_id}|{index}|{condition}|{conclusion}"
        item["id"] = _stable_id(seed, "RULE-CANDIDATE")
        item["rule_type"] = str(item.get("rule_type") or "benchmark_candidate")
        item["status"] = "active"
        item["governance_status"] = "active"
        item["review_required"] = False
        item["visibility"] = "immediate"
        item["if"] = condition
        item["then"] = conclusion
        item["human_readable"] = f"ЕСЛИ {condition}, ТО {conclusion}"
        item["confidence"] = min(confidence_cap, max(0.0, min(1.0, float(item.get("confidence") or 0.0))))
        limitations = [str(value) for value in (item.get("limitations") or []) if str(value).strip()]
        if abstract_based:
            limitations.append(
                "Правило извлечено из аннотации; полную область применимости нужно проверить по статье или RIPL-4."
            )
        if title_based:
            limitations.append(
                "Правило построено только по названию и используется лишь как кандидат для benchmark."
            )
        item["limitations"] = list(dict.fromkeys(limitations))
        item["evidence_text"] = evidence_text
        item["evidence_page"] = item.get("evidence_page")
        item["evidence"] = {
            "fragment": evidence_text,
            "source_mode": source_mode,
            "article_id": article_id,
            "doi": context.get("doi"),
            "url": context.get("url") or context.get("landing_url"),
            "page": item.get("evidence_page"),
        }
        item["source_article_id"] = article_id
        applicability = item.get("applicability") if isinstance(item.get("applicability"), dict) else {}
        if not applicability and result.get("model_cards"):
            card = result["model_cards"][0]
            energy = card.get("energy_range_mev") or {}
            applicability = {
                "projectiles": card.get("projectiles") or [],
                "target_scope": card.get("target_scope"),
                "energy_min_mev": energy.get("min"),
                "energy_max_mev": energy.get("max"),
                "reaction_type": card.get("reaction_type"),
                "model_family": card.get("model_family"),
            }
        item["applicability"] = applicability
        normalized.append(item)
    result["rules"] = normalized


def _safe_float(value: str, default: float | None = None) -> float | None:
    value = str(value or "").strip()
    if not value or value.upper() in {"UNKNOWN", "NONE", "NULL", "-", "-"}:
        return default
    match = re.search(r"-?\d+(?:\.\d+)?", value)
    return float(match.group(0)) if match else default


def _parse_line_protocol(
    raw: str, *, title: str, source_context: dict[str, Any], source_text: str
) -> dict[str, Any]:
    text = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.I | re.S)
    text = re.sub(r"```[A-Za-z]*", "", text).replace("```", "")
    result: dict[str, Any] = {
        "task_type": "UNKNOWN_TASK",
        "facts": [],
        "model_cards": [],
        "rules": [],
        "knowledge_frame": {"summary": "", "applicability": [], "limitations": [], "nrv_modules": []},
        "confidence": 0.0,
    }
    recognized = 0
    normalized_source = re.sub(r"\s+", " ", _normalize_nuclear_text(source_text)).lower()

    def supported(fragment: str) -> bool:
        normalized_fragment = re.sub(r"\s+", " ", _normalize_nuclear_text(fragment)).strip().lower()
        if len(normalized_fragment) < 12:
            return False
        return normalized_fragment in normalized_source or normalized_fragment[:80] in normalized_source

    for raw_line in text.splitlines():
        line = raw_line.strip().lstrip("-*• ")
        if not line or ":" not in line:
            continue
        key, payload = line.split(":", 1)
        key = key.strip().upper()
        key = {
            "ЗАДАЧА": "TASK",
            "МОДЕЛЬ": "MODEL",
            "ФАКТ": "FACT",
            "ПРАВИЛО": "RULE",
            "РЕЗЮМЕ": "SUMMARY",
        }.get(key, key)
        payload = payload.strip()
        if key == "TASK":
            task = payload.split()[0].strip().upper()
            if task in {
                "ELASTIC_SCATTERING_TASK",
                "FUSION_TASK",
                "Q_VALUE_TASK",
                "DECAY_TASK",
                "TRANSFER_TASK",
                "UNKNOWN_TASK",
            }:
                result["task_type"] = task
                recognized += 1
        elif key == "SUMMARY" and payload:
            result["knowledge_frame"]["summary"] = payload[:900]
            recognized += 1
        elif key == "MODEL":
            parts = [part.strip() for part in re.split(r"\s*\|\|\s*|\s+\|\s+", payload)]
            if len(parts) < 8:
                continue
            name, family, projectiles_raw, target, emin_raw, emax_raw, validation, evidence = parts[:8]
            if not evidence or evidence.upper() == "UNKNOWN" or not supported(evidence):
                continue
            projectiles = (
                []
                if projectiles_raw.upper() == "UNKNOWN"
                else [v.strip() for v in projectiles_raw.split(",") if v.strip()]
            )
            target_scope = None if target.upper() == "UNKNOWN" else target
            result["model_cards"].append(
                {
                    "name": title if name.upper() == "TITLE" or not name else name,
                    "model_family": "" if family.upper() == "UNKNOWN" else family,
                    "projectiles": projectiles,
                    "target_scope": target_scope,
                    "energy_range_mev": {"min": _safe_float(emin_raw), "max": _safe_float(emax_raw)},
                    "reaction_type": "elastic_scattering"
                    if result["task_type"] == "ELASTIC_SCATTERING_TASK"
                    else None,
                    "observables": [],
                    "validation": None if validation.upper() == "UNKNOWN" else validation,
                    "limitations": [],
                    "evidence": evidence[:500],
                    "confidence": 0.62,
                }
            )
            recognized += 1
        elif key == "FACT":
            parts = [part.strip() for part in re.split(r"\s*\|\|\s*|\s+\|\s+", payload)]
            if len(parts) < 3 or not parts[0] or not parts[1] or not supported(parts[1]):
                continue
            result["facts"].append(
                {
                    "statement": parts[0],
                    "evidence": parts[1][:500],
                    "confidence": _safe_float(parts[2], 0.55) or 0.55,
                }
            )
            recognized += 1
        elif key == "RULE":
            parts = [part.strip() for part in re.split(r"\s*\|\|\s*|\s+\|\s+", payload)]
            if len(parts) < 5 or not all(parts[1:4]) or not supported(parts[3]):
                continue
            rule_type = (
                parts[0]
                if parts[0] in {"benchmark_candidate", "applicability_rule", "limitation_rule"}
                else "benchmark_candidate"
            )
            result["rules"].append(
                {
                    "rule_type": rule_type,
                    "if": parts[1],
                    "then": parts[2],
                    "evidence": parts[3][:500],
                    "confidence": _safe_float(parts[4], 0.55) or 0.55,
                    "applicability": {},
                    "limitations": [],
                }
            )
            recognized += 1
    if recognized == 0:
        raise LocalLLMError("Ollama did not follow the line extraction protocol")
    confidences = [
        float(item.get("confidence") or 0)
        for item in [*result["facts"], *result["model_cards"], *result["rules"]]
    ]
    result["confidence"] = max(confidences, default=0.45)
    result["title"] = title or None
    return result


def _extract_with_line_protocol(
    text: str, context: dict[str, Any], *, num_ctx: int, num_predict: int, timeout: float
) -> dict[str, Any]:
    title = _source_title(text, context)
    raw = generate_text(
        LINE_PROMPT.replace("{text}", text[:ARTICLE_MAX_CHARS]),
        system=LINE_SYSTEM,
        temperature=0.0,
        num_ctx=num_ctx,
        num_predict=num_predict,
        timeout=timeout,
    )
    return _parse_line_protocol(raw, title=title, source_context=context, source_text=text)


def parse_article_text(
    text: str,
    *,
    use_llm: bool = True,
    save: bool = True,
    source_name: str = "manual_text",
    source_path: str | None = None,
    source_sha256: str | None = None,
    source_context: dict[str, Any] | None = None,
    llm_num_ctx: int | None = None,
    llm_num_predict: int | None = None,
    llm_max_retries: int | None = None,
    llm_timeout: float | None = None,
) -> dict[str, Any]:
    text = text or ""
    context = source_context or {}
    base = _deterministic(text, context)
    llm_result = None
    llm_error = None
    llm_info = llm_status()

    title_only = str(context.get("source_mode") or "") in {"title_only", "metadata_title"}
    if use_llm and not title_only and llm_info.get("available"):
        try:
            selected_ctx = int(llm_num_ctx or ARTICLE_LLM_NUM_CTX)
            selected_predict = int(llm_num_predict or ARTICLE_LLM_NUM_PREDICT)
            protocol = str(context.get("llm_protocol") or "auto")
            if protocol in {"lines", "lines_v3"} or "abstract" in str(context.get("source_mode") or ""):
                llm_result = _extract_with_line_protocol(
                    text,
                    context,
                    num_ctx=selected_ctx,
                    num_predict=selected_predict,
                    timeout=float(llm_timeout or ARTICLE_LLM_TIMEOUT),
                )
            else:
                llm_result = generate_json(
                    PROMPT.replace("{text}", text[:ARTICLE_MAX_CHARS]),
                    system=SYSTEM,
                    schema=ARTICLE_SCHEMA,
                    num_ctx=selected_ctx,
                    num_predict=selected_predict,
                    max_retries=(
                        ARTICLE_LLM_MAX_RETRIES if llm_max_retries is None else max(0, int(llm_max_retries))
                    ),
                    timeout=float(llm_timeout or ARTICLE_LLM_TIMEOUT),
                )
        except (LocalLLMError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            llm_error = str(exc)
    elif use_llm and not title_only:
        llm_error = "Ollama недоступна; использовано детерминированное извлечение."

    result = _merge(base, llm_result)
    article_id = _stable_id((source_sha256 or source_name) + text[:1000], "ARTICLE")
    _normalize_model_cards(result)
    _normalize_facts(result)
    _normalize_rules(result, article_id, context)

    result.update(
        {
            "id": article_id,
            "source_name": source_name,
            "source_path": source_path,
            "source_sha256": source_sha256,
            "source_context": context,
            "agent": "NRVArticleAgent",
            "mode": "local_llm_plus_deterministic" if llm_result else "deterministic",
            "analysis_status": "title_only" if title_only else "analyzed",
            "llm": {
                "requested": bool(use_llm and not title_only),
                "model": OLLAMA_MODEL,
                "available": bool(llm_info.get("available")),
                "configured_model_installed": llm_info.get("configured_model_installed"),
                "used": bool(llm_result),
                "error": llm_error,
            },
            "review_status": "not_required",
            "kb_status": "visible",
            "review_required": False,
            "text_excerpt": text[:1600],
            "chars_analyzed": min(len(text), ARTICLE_MAX_CHARS),
            "chars_total": len(text),
        }
    )
    if save:
        result["storage"] = append_article_extraction(result)
        result["kb_ingestion"] = ingest_article_extraction(result, source="article_agent_auto")
    return result


def extract_text(filename: str, content: bytes) -> tuple[str, list[dict[str, Any]]]:
    suffix = Path(filename).suffix.lower()
    pages: list[dict[str, Any]] = []
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        chunks = []
        for number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            pages.append({"page": number, "chars": len(page_text)})
            chunks.append(f"\n[PAGE {number}]\n{page_text}")
        return "".join(chunks), pages

    raw = ""
    for encoding in ("utf-8", "cp1251", "latin-1"):
        try:
            raw = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if not raw:
        raw = content.decode("utf-8", errors="ignore")
    if suffix in {".html", ".htm"}:
        raw = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.I | re.S)
        raw = re.sub(r"<[^>]+>", " ", raw)
    return raw, pages


def parse_article_file(
    filename: str,
    content: bytes,
    *,
    use_llm: bool = True,
    save: bool = True,
    source_path: str | None = None,
    source_sha256: str | None = None,
    source_context: dict[str, Any] | None = None,
    llm_num_ctx: int | None = None,
    llm_num_predict: int | None = None,
    llm_max_retries: int | None = None,
    llm_timeout: float | None = None,
) -> dict[str, Any]:
    text, pages = extract_text(filename, content)
    result = parse_article_text(
        text,
        use_llm=use_llm,
        save=save,
        source_name=filename,
        source_path=source_path,
        source_sha256=source_sha256,
        source_context=source_context,
        llm_num_ctx=llm_num_ctx,
        llm_num_predict=llm_num_predict,
        llm_max_retries=llm_max_retries,
        llm_timeout=llm_timeout,
    )
    result["chars_extracted"] = len(text)
    result["pages"] = pages
    result["pages_count"] = len(pages)
    return result
