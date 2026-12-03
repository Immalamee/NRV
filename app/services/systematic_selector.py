from __future__ import annotations

from typing import Any

from app.services.nuclear_utils import parse_nucleus
from app.services.ripl4 import RIPL4Library, RIPL4Error

# These historical heavy-ion entries remain visible only as manually selected
# exploratory starts.  They are not silently treated as published formulas.
_HEAVY_ION = [
    {
        "id": "GLOBAL-AKYUZ-WINTER",
        "name": "Akyüz–Winther exploratory start",
        "name_ru": "Akyüz–Winther — исследовательское стартовое приближение",
        "family": "heavy_ion_exploratory",
        "projectiles": "A >= 4",
        "energy_scope": "near and above the Coulomb barrier",
        "parameters": {"v0": 50.0, "w0": 25.0, "r0": 1.17, "a": 0.63, "imag_r0": 1.20, "imag_a": 0.70},
        "source": "unverified_legacy_start",
        "automatic_use_disabled": True,
        "warning": "Exploratory Woods–Saxon start only. It is not the published Akyüz–Winther interaction and must not be used automatically.",
    },
    {
        "id": "GLOBAL-BROGLIA-WINTER",
        "name": "Broglia–Winther exploratory start",
        "name_ru": "Broglia–Winther — исследовательское стартовое приближение",
        "family": "heavy_ion_exploratory",
        "projectiles": "heavy ions",
        "energy_scope": "barrier region",
        "parameters": {"v0": 55.0, "w0": 30.0, "r0": 1.16, "a": 0.65, "imag_r0": 1.20, "imag_a": 0.72},
        "source": "unverified_legacy_start",
        "automatic_use_disabled": True,
        "warning": "Exploratory start only; it is not a reconstruction of the original published parameterisation.",
    },
]


def _candidate_score(item: dict[str, Any]) -> float:
    score = float(item.get("compatibility_score") or item.get("score") or 0.0)
    adapter = str(item.get("adapter_status") or item.get("adapter_class") or item.get("adapter") or "")
    if adapter == "native":
        score += 30
    elif adapter == "adapted":
        score += 12
    elif adapter == "external_solver_only":
        score -= 20
    scope = str(item.get("declared_validation_scope") or "")
    score += {"target_specific": 25, "regional": 12, "global_range": 6}.get(scope, 0)
    return score


def _reason(item: dict[str, Any], locale: str = "en") -> str:
    ru = str(locale).lower().startswith("ru")
    parts = []
    scope = item.get("declared_validation_scope")
    if scope == "target_specific":
        parts.append("точное совпадение мишени" if ru else "exact target match")
    elif scope == "regional":
        parts.append("региональная область применимости" if ru else "regional applicability")
    elif scope:
        parts.append("глобальная область применимости" if ru else "global applicability range")
    adapter = item.get("adapter_status") or item.get("adapter_class") or item.get("adapter")
    if adapter == "native":
        parts.append("поддерживается текущим решателем" if ru else "natively supported by the current solver")
    elif adapter == "adapted":
        parts.append("доступна через адаптер с предупреждениями" if ru else "available through an adapter with warnings")
    elif adapter == "external_solver_only":
        parts.append("требуется OPTMAN" if ru else "requires OPTMAN")
    return ", ".join(parts) or ("совпадение по частице, мишени и энергии" if ru else "projectile, target and energy match")


def recommend_systematics(projectile: str, target: str, energy_mev: float, *, limit: int = 20, include_external: bool = True) -> dict[str, Any]:
    p, t = parse_nucleus(projectile), parse_nucleus(target)
    if not p or not t:
        raise ValueError("Could not parse the projectile or target.")
    library = RIPL4Library()
    try:
        ripl = library.candidates(projectile=projectile, target=target, energy_mev=energy_mev, include_external=include_external, limit=max(limit * 3, 30))
    except RIPL4Error:
        ripl = []
    ranked = []
    for item in ripl:
        row = dict(item)
        row["recommendation_score"] = round(_candidate_score(row), 3)
        row["recommendation_reason"] = _reason(row, "en")
        row["recommendation_reason_ru"] = _reason(row, "ru")
        row["source_kind"] = "RIPL-4"
        row["calculation_kind"] = "published_formula"
        ranked.append(row)
    ranked.sort(key=lambda x: x["recommendation_score"], reverse=True)

    nearby_ranked = []
    nearby_limit = max(0, min(8, limit - len(ranked)))
    if nearby_limit:
        try:
            nearby = library.nearby_candidates(
                projectile=projectile,
                target=target,
                energy_mev=energy_mev,
                include_external=include_external,
                limit=max(nearby_limit, 8),
            )
        except RIPL4Error:
            nearby = []
        for item in nearby[:nearby_limit]:
            row = dict(item)
            distance = float(row.get("distance_score") or 0.0)
            row["recommendation_score"] = round(max(-80.0, 12.0 - distance), 3)
            row["recommendation_reason"] = (
                "Nearest published RIPL-4 record for the same projectile; "
                "outside the declared target or energy range and retained for experiment-validated comparison."
            )
            row["recommendation_reason_ru"] = (
                "Ближайшая опубликованная запись RIPL-4 для той же налетающей частицы; "
                "мишень или энергия вне заявленной области, поэтому запись проверяется только по эксперименту."
            )
            row["source_kind"] = "RIPL-4"
            row["calculation_kind"] = "published_formula_outside_scope"
            row["automatic_use_disabled"] = row.get("adapter_status") not in {"native", "adapted"}
            row["requires_experimental_validation"] = True
            nearby_ranked.append(row)

    analogue_ranked = []
    # Unsupported projectiles (for example Li-6) have no projectile-specific
    # RIPL records. Also add a few analogue references when the exact/same-
    # projectile catalogue is too small, so the browser never collapses to the
    # four built-in starts.
    catalogue_count = len(ranked) + len(nearby_ranked)
    analogue_limit = max(0, min(12, limit - catalogue_count)) if catalogue_count == 0 else 0
    if analogue_limit:
        try:
            analogues = library.projectile_analogue_candidates(
                projectile=projectile,
                target=target,
                energy_mev=energy_mev,
                include_external=include_external,
                limit=max(analogue_limit, 12),
            )
        except RIPL4Error:
            analogues = []
        for item in analogues[:analogue_limit]:
            row = dict(item)
            distance = float(row.get("distance_score") or 0.0)
            source_projectile = str(row.get("source_projectile") or row.get("projectile") or "?")
            row["recommendation_score"] = round(max(-120.0, 8.0 - distance), 3)
            row["recommendation_reason"] = (
                f"Published RIPL-4 formula for analogue projectile {source_projectile}; "
                "outside the declared projectile scope and retained for experiment-validated comparison."
            )
            row["recommendation_reason_ru"] = (
                f"Опубликованная формула RIPL-4 для частицы-аналога {source_projectile}; "
                "она вне заявленной области по налетающей частице и проверяется только по эксперименту."
            )
            row["source_kind"] = "RIPL-4"
            row["calculation_kind"] = "published_formula_projectile_analogue"
            row["automatic_use_disabled"] = row.get("adapter_status") not in {"native", "adapted"}
            row["requires_experimental_validation"] = True
            analogue_ranked.append(row)

    heavy = []
    if p.a >= 4 and t.a >= 12:
        for index, item in enumerate(_HEAVY_ION):
            heavy.append({
                **item,
                "recommendation_score": 25 - index * 2,
                "recommendation_reason": "Manual exploratory heavy-ion start; excluded from automatic scientific selection.",
                "recommendation_reason_ru": "Ручное исследовательское стартовое приближение; исключено из автоматического научного выбора.",
            })
    return {
        "query": {"projectile": p.as_dict(), "target": t.as_dict(), "energy_mev": energy_mev},
        "recommended": ranked[:limit],
        "nearby_references": nearby_ranked[:limit],
        "projectile_analogue_references": analogue_ranked[:limit],
        "heavy_ion_starting_prescriptions": heavy,
        "selection_policy": [
            "exact RIPL-4 applicability match first",
            "native or explicitly adapted records next",
            "regional or global published parameterisations after that",
            "projectile-analogue RIPL records may be screened and fitted, but require experimental validation and retain a scope penalty",
            "coupled-channel records are routed to OPTMAN",
            "unverified legacy starts are never selected automatically",
        ],
        "selection_policy_ru": [
            "сначала точное совпадение области RIPL-4",
            "затем нативные или явно адаптированные записи",
            "после этого региональные или глобальные опубликованные параметризации",
            "записи RIPL для частицы-аналога можно проверять и подгонять, но только с явной экспериментальной валидацией",
            "связанные каналы направляются в OPTMAN",
            "непроверенные стартовые схемы не выбираются автоматически",
        ],
        "note": "Candidate ranking selects calculations to test; it does not declare a potential physically correct without experimental validation.",
        "note_ru": "Ранжирование выбирает кандидатов для проверки, но не объявляет потенциал физически правильным без сравнения с экспериментом.",
    }
