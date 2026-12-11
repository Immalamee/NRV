from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HubSection:
    id: str
    group: str
    title_ru: str
    title_en: str
    description_ru: str
    description_en: str
    kind: str = "placeholder"
    target_page: str | None = None
    aliases: tuple[str, ...] = ()


SECTIONS: tuple[HubSection, ...] = (
    HubSection(
        "nuclide_map",
        "nuclear_properties",
        "Карта ядер",
        "Nuclide map",
        "Интерактивная карта изотопов и карточки ядерных свойств.",
        "Interactive nuclide map and isotope-property cards.",
        "working",
        aliases=("карта ядер", "карта нуклидов", "изотоп", "нуклид", "nuclide", "isotope", "nuclear map"),
    ),
    HubSection(
        "systematics",
        "nuclear_properties",
        "Систематики",
        "Systematics",
        "Систематики ядерных свойств и параметров.",
        "Systematics of nuclear properties and parameters.",
        aliases=("систематик", "systematic"),
    ),
    HubSection(
        "shell_model",
        "nuclear_models",
        "Оболочечная модель",
        "Shell model",
        "Раздел оболочечной модели.",
        "Shell-model section.",
        aliases=("оболочеч", "shell model"),
    ),
    HubSection(
        "liquid_drop",
        "nuclear_models",
        "Капельная модель",
        "Liquid-drop model",
        "Раздел капельной модели ядра.",
        "Liquid-drop nuclear-model section.",
        aliases=("капельн", "liquid drop"),
    ),
    HubSection(
        "two_center_shell",
        "nuclear_models",
        "Двухцентровая оболочечная модель",
        "Two-center shell model",
        "Раздел двухцентровой оболочечной модели.",
        "Two-center shell-model section.",
        aliases=("двухцентр", "two-center", "two center"),
    ),
    HubSection(
        "alpha_decay",
        "nuclear_decays",
        "Альфа-распад",
        "Alpha decay",
        "Расчёт Qα, T1/2, линий, барьера, волновой функции и α-цепочки.",
        "Qα, half-life, lines, barrier, wave-function and alpha-chain calculations.",
        "working",
        aliases=("альфа распад", "альфа-распад", "alpha decay", "alpha", "q alpha", "qα"),
    ),
    HubSection(
        "beta_decay",
        "nuclear_decays",
        "Бета-распад",
        "Beta decay",
        "Свойства и расчёты бета-распада.",
        "Beta-decay properties and calculations.",
        "working",
        aliases=(
            "бета распад",
            "бета-распад",
            "beta decay",
            "beta+",
            "beta-",
            "электронный захват",
            "electron capture",
        ),
    ),
    HubSection(
        "fission",
        "nuclear_decays",
        "Деление",
        "Fission",
        "Раздел ядерного деления.",
        "Nuclear-fission section.",
        aliases=("деление", "fission"),
    ),
    HubSection(
        "excited_decay",
        "nuclear_decays",
        "Распад возбуждённых ядер",
        "Decay of excited nuclei",
        "Переходы и распады возбуждённых состояний.",
        "Transitions and decays of excited states.",
        aliases=("возбужденн", "возбуждённ", "excited"),
    ),
    HubSection(
        "available_beams",
        "nuclear_reactions",
        "Доступные пучки",
        "Available beams",
        "Информационный раздел по доступным пучкам и установкам.",
        "Information on available beams and facilities.",
        aliases=("доступные пучки", "пучок", "beam", "available beams"),
    ),
    HubSection(
        "elastic",
        "nuclear_reactions",
        "Упругое рассеяние",
        "Elastic scattering",
        "Оптическая модель, фазовый анализ и расчёт упругого рассеяния.",
        "Optical model, phase analysis, and elastic-scattering calculations.",
        "existing",
        "optical",
        aliases=("упругое", "упруг", "elastic", "full pipeline", "no-fit", "без подгонки"),
    ),
    HubSection(
        "experimental_data",
        "nuclear_reactions",
        "Экспериментальные данные",
        "Experimental data",
        "Поиск и просмотр экспериментальных наборов.",
        "Search and inspect experimental datasets.",
        "existing",
        "experiments",
        aliases=("эксперимент", "exfor", "данные", "experimental data", "cross section data"),
    ),
    HubSection(
        "inelastic",
        "nuclear_reactions",
        "Неупругое рассеяние",
        "Inelastic scattering",
        "DWBA, кулоновское возбуждение и другие неупругие процессы.",
        "DWBA, Coulomb excitation, and other inelastic processes.",
        aliases=(
            "неупруг",
            "inelastic",
            "dwba",
            "кулоновское возбуждение",
            "coulomb excitation",
            "глубоко неупруг",
            "частицы налетают, но не полностью",
            "не полностью упруго",
        ),
    ),
    HubSection(
        "transfer",
        "nuclear_reactions",
        "Реакции передачи",
        "Transfer reactions",
        "Одно- и двухнуклонные передачи, DWBA и связанные модели.",
        "One- and two-nucleon transfer, DWBA, and related models.",
        aliases=("передач", "transfer", "нуклон"),
    ),
    HubSection(
        "fragmentation",
        "nuclear_reactions",
        "Фрагментация",
        "Fragmentation",
        "Фрагментация, breakup и полуклассические модели.",
        "Fragmentation, breakup, and semiclassical models.",
        aliases=("фрагментац", "fragmentation", "breakup", "развал"),
    ),
    HubSection(
        "fusion",
        "nuclear_reactions",
        "Слияние",
        "Fusion",
        "Слияние ядер, эмпирические оценки и связанные модели.",
        "Nuclear fusion, empirical estimates, and related models.",
        aliases=("слияни", "fusion", "барьер"),
    ),
    HubSection(
        "driving_potentials",
        "nuclear_reactions",
        "Движущие потенциалы",
        "Driving potentials",
        "Раздел движущих потенциалов и синтеза сверхтяжёлых элементов.",
        "Driving potentials and superheavy-element synthesis.",
        aliases=("движущ", "driving potential", "сверхтяж"),
    ),
    HubSection(
        "evaporation_residues",
        "nuclear_reactions",
        "Испарительные остатки",
        "Evaporation residues",
        "Монте-Карло и оценки испарительных остатков.",
        "Monte-Carlo and evaporation-residue estimates.",
        aliases=("испарительн", "evaporation residue"),
    ),
    HubSection(
        "radiative_capture",
        "nuclear_reactions",
        "Радиационный захват",
        "Radiative capture",
        "Потенциальная модель радиационного захвата.",
        "Potential-model radiative capture.",
        aliases=("радиационн", "захват", "radiative capture"),
    ),
    HubSection(
        "pre_equilibrium",
        "nuclear_reactions",
        "Предравновесные процессы",
        "Pre-equilibrium",
        "Предравновесное образование лёгких частиц.",
        "Pre-equilibrium light-particle formation.",
        aliases=("предравновес", "pre-equilibrium", "pre equilibrium"),
    ),
    HubSection(
        "kinematics",
        "nuclear_reactions",
        "Кинематика и Q-value",
        "Kinematics and Q-value",
        "Кинематика каналов, Q-value и энергетический баланс.",
        "Channel kinematics, Q-values, and energy balance.",
        aliases=("кинематик", "q-value", "q value", "qvalue", "энергетический баланс"),
    ),
    HubSection(
        "optical_model",
        "research_tools",
        "Оптическая модель",
        "Optical model",
        "Ручная настройка потенциала и расчёт угловых распределений.",
        "Manual potential setup and angular-distribution calculation.",
        "existing",
        "optical",
        aliases=("оптическая модель", "потенциал", "woods saxon", "woods-saxon", "omp"),
    ),
    HubSection(
        "agent_trace",
        "research_tools",
        "Решения агента",
        "Agent trace",
        "Прозрачная трассировка решений и этапов расчёта.",
        "Transparent trace of decisions and calculation stages.",
        "existing",
        "trace",
        aliases=("решения агента", "agent trace", "трассировка", "почему агент"),
    ),
    HubSection(
        "modules",
        "research_tools",
        "Модули",
        "Modules",
        "Подключаемые научные исполняемые модули.",
        "Pluggable scientific executable modules.",
        "existing",
        "modules",
        aliases=("модул", "module", "fresco", "ecis", "optman"),
    ),
    HubSection(
        "knowledge",
        "research_tools",
        "База знаний",
        "Knowledge base",
        "Правила, статьи и извлечённые знания NRV.",
        "NRV rules, articles, and extracted knowledge.",
        "existing",
        "knowledge",
        aliases=("база знаний", "knowledge", "статьи", "правила"),
    ),
)

GROUPS = (
    ("nuclear_properties", "Ядерные свойства", "Nuclear properties"),
    ("nuclear_models", "Ядерные модели", "Nuclear models"),
    ("nuclear_decays", "Ядерные распады", "Nuclear decays"),
    ("nuclear_reactions", "Ядерные реакции", "Nuclear reactions"),
    ("research_tools", "Инструменты исследования", "Research tools"),
)

SECTION_BY_ID = {section.id: section for section in SECTIONS}


def public_sections() -> dict[str, Any]:
    by_group: dict[str, list[dict[str, Any]]] = {gid: [] for gid, _, _ in GROUPS}
    for section in SECTIONS:
        by_group.setdefault(section.group, []).append(
            {
                "id": section.id,
                "title_ru": section.title_ru,
                "title_en": section.title_en,
                "description_ru": section.description_ru,
                "description_en": section.description_en,
                "kind": section.kind,
                "target_page": section.target_page,
            }
        )
    return {
        "groups": [
            {"id": gid, "title_ru": ru, "title_en": en, "sections": by_group.get(gid, [])}
            for gid, ru, en in GROUPS
        ]
    }


def _normalize(text: str) -> str:
    value = (text or "").lower().replace("ё", "е")
    value = re.sub(r"[\u2012-\u2015]", "-", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _history_text(history: list[dict[str, Any]] | None) -> str:
    if not history:
        return ""
    chunks: list[str] = []
    for item in history[-6:]:
        role = str(item.get("role") or "")
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            chunks.append(f"{role}: {content[:500]}")
    return "\n".join(chunks)


def _score_sections(query: str) -> list[tuple[HubSection, float, list[str]]]:
    q = _normalize(query)
    scored: list[tuple[HubSection, float, list[str]]] = []
    for section in SECTIONS:
        score = 0.0
        reasons: list[str] = []
        for alias in section.aliases:
            a = _normalize(alias)
            if not a:
                continue
            if a in q:
                weight = 3.0 if " " in a else 2.0
                score += weight
                reasons.append(alias)
        # Общие слова нужны только для выбора между равными оценками
        if section.id == "experimental_data" and any(
            x in q for x in ("найди данные", "найти данные", "точки", "dataset", "эксфор")
        ):
            score += 3.1
        if section.id == "kinematics" and any(x in q for x in ("энергия реакции", "порог", "канал реакции")):
            score += 1.5
        if section.id == "elastic" and "рассеяни" in q and "неупруг" not in q:
            score += 0.75
        if section.id == "inelastic" and ("возбуж" in q or "не полностью" in q):
            score += 1.5
        if section.id == "nuclide_map" and re.search(r"\b(?:[a-z]{1,3}|[а-я]{1,3})[- ]?\d{1,3}\b", q):
            score += 0.35
        if score > 0:
            scored.append((section, score, reasons))
    scored.sort(key=lambda item: (-item[1], item[0].id))
    return scored


def _llm_route(
    query: str, history: list[dict[str, Any]] | None, context: dict[str, Any] | None
) -> dict[str, Any] | None:
    try:
        from app.services.local_llm import LocalLLMError, generate_json
        from app.services.local_llm import status as llm_status
    except ImportError:
        logging.getLogger(__name__).debug("Загрузка клиента локальной модели", exc_info=True)
        return None
    try:
        if not llm_status().get("configured_model_installed"):
            return None
        allowed = ", ".join(section.id for section in SECTIONS)
        payload = generate_json(
            prompt=(
                "Route a user request inside the NRV nuclear-reaction research application. "
                "Choose exactly one section_id from the allowed IDs, or null if the request is genuinely outside NRV. "
                "Understand Russian/English technical and colloquial formulations. Use conversation history and workspace context, "
                "but never invent a reaction or energy that is not present. Return a short Russian explanation when locale is ru.\n"
                f"Allowed section IDs: {allowed}\n"
                f"Conversation history:\n{_history_text(history)}\n"
                f"Workspace context: {context or {}}\n"
                f"Current request: {query}"
            ),
            system="You are the NRV hub router. You route; you do not perform numerical nuclear calculations.",
            schema={
                "type": "object",
                "properties": {
                    "section_id": {"type": ["string", "null"]},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                    "normalized_query": {"type": "string"},
                },
                "required": ["section_id", "confidence", "reason"],
            },
            max_retries=1,
            num_predict=220,
            timeout=60,
        )
        sid = payload.get("section_id")
        if sid not in SECTION_BY_ID:
            return None
        return {
            "section": SECTION_BY_ID[sid],
            "confidence": max(0.0, min(1.0, float(payload.get("confidence") or 0.0))),
            "reason": str(payload.get("reason") or ""),
            "mode": "local_llm",
            "normalized_query": str(payload.get("normalized_query") or query),
        }
    except (LocalLLMError, Exception):
        return None


def route_hub_query(
    query: str,
    *,
    history: list[dict[str, Any]] | None = None,
    context: dict[str, Any] | None = None,
    use_llm: bool = True,
    locale: str = "ru",
) -> dict[str, Any]:
    scored = _score_sections(query)
    top = scored[0] if scored else None
    ambiguous = bool(len(scored) > 1 and top and abs(top[1] - scored[1][1]) < 1.25)
    llm_result = (
        _llm_route(query, history, context) if use_llm and (not top or top[1] < 3.0 or ambiguous) else None
    )

    if llm_result:
        section = llm_result["section"]
        confidence = llm_result["confidence"] or 0.65
        reason = llm_result["reason"]
        mode = llm_result["mode"]
    elif top:
        section, raw_score, reasons = top
        confidence = min(0.98, 0.45 + raw_score * 0.12)
        matched = ", ".join(reasons[:3])
        reason = (
            f"Распознаны признаки раздела: {matched}."
            if locale == "ru"
            else f"Matched section cues: {matched}."
        )
        mode = "deterministic"
    else:
        section = SECTION_BY_ID["knowledge"]
        confidence = 0.30
        reason = (
            "Точный раздел не распознан; запрос можно начать с базы знаний и уточнить задачу."
            if locale == "ru"
            else "No exact section was recognized; start in the knowledge base and refine the task."
        )
        mode = "fallback"

    title = section.title_ru if locale == "ru" else section.title_en
    description = section.description_ru if locale == "ru" else section.description_en
    if locale == "ru":
        message = f"Похоже, здесь нужен раздел «{title}». {description}"
    else:
        message = f"This looks like a job for “{title}”. {description}"

    return {
        "ok": True,
        "section": {
            "id": section.id,
            "group": section.group,
            "title": title,
            "description": description,
            "kind": section.kind,
            "target_page": section.target_page,
        },
        "message": message,
        "confidence": round(confidence, 3),
        "routing_mode": mode,
        "reason": reason,
        "context_used": bool(context),
    }


def _first(mapping: dict[str, Any], *paths: str) -> Any:
    for path in paths:
        cur: Any = mapping
        ok = True
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                ok = False
                break
        if ok and cur not in (None, "", [], {}):
            return cur
    return None


def normalize_nuclide_card(notation: str, card: dict[str, Any]) -> dict[str, Any]:
    a = _first(card, "nucleus.a", "nucleus.A", "a", "A", "mass_number")
    z = _first(card, "nucleus.z", "nucleus.Z", "z", "Z", "proton_number")
    try:
        n = int(a) - int(z) if a is not None and z is not None else _first(card, "nucleus.n", "n")
    except (TypeError, ValueError):
        n = _first(card, "nucleus.n", "n")

    excited = _first(card, "excited_states", "levels", "nucleus.excited_states") or []
    decays = _first(card, "decays", "known_decays", "nucleus.decays") or []
    q_values = _first(card, "q_values", "qvalues", "decay_q_values") or {}
    deformation = _first(card, "deformation", "derived.deformation", "nucleus.deformation") or {}

    source_audit = [
        {
            "id": "NRV_LOCAL",
            "name": "NRV local nuclear-data card",
            "role": "the data actually present in the current NRV installation",
            "role_ru": "данные, реально доступные в текущей локальной установке NRV",
            "adapter": "local",
            "status": "active",
        },
        {
            "id": "ENSDF",
            "name": "Evaluated Nuclear Structure Data File",
            "role": "target adapter for levels, spins/parities, half-lives and decay information",
            "role_ru": "целевой адаптер для уровней, спинов/чётностей, периодов полураспада и распадов",
            "adapter": "nuclear-data",
            "status": "adapter-ready",
        },
        {
            "id": "TUNL",
            "name": "TUNL Nuclear Data",
            "role": "target adapter for evaluated light-nucleus structure and reaction information",
            "role_ru": "целевой адаптер для оценённых данных по структуре и реакциям лёгких ядер",
            "adapter": "nuclear-data",
            "status": "adapter-ready",
        },
        {
            "id": "NUCLEAR_DATA_MCP",
            "name": "Nuclear Data Services MCP",
            "role": "optional future connector layer; not required for local map operation",
            "role_ru": "опциональный будущий слой подключения; для локальной карты не требуется",
            "adapter": "mcp-candidate",
            "status": "optional",
        },
    ]

    reference_half_s = None
    if _first(card, "nucleus.half_life", "half_life", "t12", "T12", "half_life_text") is None:
        try:
            from app.services.alpha_decay import REFERENCE

            reference_half_s = (REFERENCE.get(notation) or {}).get("exp_half_life_s")
            if reference_half_s is None:
                from app.services.beta_decay import _snapshot

                reference_half_s = (_snapshot()["nuclides"].get(notation) or {}).get("half_life_s")
        except Exception:
            logging.getLogger(__name__).debug("Справочный период полураспада", exc_info=True)
    reference_half = None
    if reference_half_s:
        reference_half = f"{reference_half_s / 3.1557e7:.5g} years (NRV reference)"

    return {
        "ok": True,
        "notation": notation,
        "summary": {
            "label": _first(card, "nucleus.normalized", "nucleus.notation", "normalized", "notation", "name")
            or notation,
            "symbol": _first(card, "nucleus.symbol", "symbol", "element"),
            "a": a,
            "z": z,
            "n": n,
            "jpi": _first(card, "nucleus.jpi", "nucleus.spin_parity", "spin_parity", "jpi"),
            "half_life": _first(
                card,
                "nucleus.half_life",
                "nucleus.half_life_text",
                "half_life",
                "t12",
                "T12",
                "half_life_text",
                "half_life_seconds",
                "half_life_s",
            )
            or reference_half,
            "half_life_source": "NRV_REFERENCE" if reference_half else "NRV_LOCAL",
            "mass_excess_kev": _first(
                card,
                "mass_excess_kev",
                "nucleus.mass_excess_kev",
                "mass.mass_excess_kev",
                "derived.mass_excess_kev",
            ),
            "binding_energy_mev": _first(
                card, "binding_energy_mev", "nucleus.binding_energy_mev", "derived.binding_energy_mev"
            ),
            "binding_energy_per_a_mev": _first(
                card, "binding_energy_per_a_mev", "derived.binding_energy_per_a_mev", "be_per_a"
            ),
            "charge_radius_fm": _first(
                card,
                "charge_radius_fm",
                "derived.charge_radius_fm",
                "derived.radius_fm_estimate",
                "radius_fm",
            ),
            "stability": _first(card, "nucleus.stability", "stability", "decay_mode"),
        },
        "excited_states": excited,
        "decays": decays,
        "q_values": q_values,
        "deformation": deformation,
        "source_audit": source_audit,
        "raw": card,
    }
