from __future__ import annotations

import re
from typing import Any

from app.services.local_llm import LocalLLMError, generate_json, status as llm_status
from app.services.mass_table import nuclide_chart
from app.services.nuclear_utils import (
    Nucleus,
    parse_element_reference,
    parse_energy,
    parse_nucleus,
)

COMMON_ISOTOPES: dict[str, list[int]] = {
    "H": [1, 2, 3], "He": [4, 3], "Li": [7, 6], "Be": [9, 10],
    "B": [11, 10], "C": [12, 13, 14], "N": [14, 15], "O": [16, 18, 17],
    "Ne": [20, 22, 21], "Mg": [24, 26, 25], "Al": [27], "Si": [28, 29, 30],
    "S": [32, 34, 33, 36], "Ar": [40, 36, 38], "Ca": [40, 48, 44],
    "Ti": [48, 46, 47, 49, 50], "Cr": [52, 53, 50, 54],
    "Fe": [56, 54, 57, 58], "Ni": [58, 60, 61, 62, 64],
    "Cu": [63, 65], "Zn": [64, 66, 68, 67, 70], "Zr": [90, 91, 92, 94, 96],
    "Sn": [120, 118, 116, 119, 117, 124], "Xe": [132, 129, 131, 134, 136],
    "Ba": [138, 137, 136, 135, 134], "W": [184, 186, 182, 183],
    "Pt": [195, 194, 196, 198], "Au": [197], "Pb": [208, 206, 207, 204],
    "Bi": [209], "Th": [232], "U": [238, 235, 234], "Pu": [239, 240, 238, 242],
    "Cm": [248, 244, 245, 246],
}

SEPARATORS = re.compile(r"\s*(?:,|;|\+|\bи\b|\band\b)\s*", re.I)
ARROWS = re.compile(r"\s*(?:→|->|=>|⟶|=|\bдает\b|\bобразует\b|\bпревращается\s+в\b)\s*", re.I)


def isotope_candidates(symbol: str, *, limit: int = 12) -> list[dict[str, Any]]:
    symbol = str(symbol or "").strip().capitalize()
    chart = nuclide_chart(z_min=0, z_max=118, include_estimated=True).get("items") or []
    rows = [x for x in chart if str(x.get("symbol")) == symbol]
    preferred = COMMON_ISOTOPES.get(symbol, [])
    order = {a: i for i, a in enumerate(preferred)}
    rows.sort(key=lambda x: (order.get(int(x["a"]), 10_000), bool(x.get("estimated")), int(x["a"])))
    if not rows:
        return [{"symbol": symbol, "a": a, "compact": f"{a}{symbol}", "normalized": f"{symbol}-{a}", "estimated": False} for a in preferred[:limit]]
    return [
        {
            "symbol": symbol,
            "z": int(x["z"]),
            "a": int(x["a"]),
            "n": int(x["n"]),
            "compact": str(x["compact"]),
            "normalized": f"{symbol}-{int(x['a'])}",
            "estimated": bool(x.get("estimated")),
        }
        for x in rows[: max(1, limit)]
    ]


def _llm_resolve_token(raw: str, role: str) -> dict[str, Any] | None:
    """Use the local model only as a language parser, never as an isotope guesser."""
    if not raw.strip() or not llm_status().get("configured_model_installed"):
        return None
    try:
        parsed = generate_json(
            prompt=(
                f"Recognize this nuclear-reaction participant: {raw!r}. Role: {role}. "
                "Return the element symbol and mass number only when the user explicitly wrote the mass number. "
                "For a neutron, proton, deuteron, triton, alpha particle, or gamma quantum, return particle. "
                "The input may be English, Russian, colloquial, or contain slang."
            ),
            system=(
                "You are only a notation normalizer. Never guess an isotope from natural abundance. "
                "Return JSON fields: element_symbol, mass_number, particle, confidence. "
                "particle may only be n, p, d, t, alpha, gamma, or null."
            ),
            schema={
                "type": "object",
                "properties": {
                    "element_symbol": {"type": ["string", "null"]},
                    "mass_number": {"type": ["integer", "null"]},
                    "particle": {"type": ["string", "null"]},
                    "confidence": {"type": ["number", "null"]},
                },
            },
            max_retries=1,
            num_predict=160,
            timeout=60,
        )
    except (LocalLLMError, Exception):
        return None
    particle = str(parsed.get("particle") or "").strip()
    if particle:
        nucleus = parse_nucleus(particle)
        if nucleus:
            return {
                "ok": True, "status": "resolved", "raw": raw, "role": role,
                "normalized": nucleus.normalized, "nucleus": nucleus.as_dict(),
                "language_model_used": True,
            }
    symbol = str(parsed.get("element_symbol") or "").strip()
    element = parse_element_reference(symbol)
    if not element:
        return None
    # A mass number is accepted only when the original user text contains that
    # same integer. This hard guard prevents the model from selecting Li-7,
    # Fe-56, etc. on behalf of the researcher.
    explicit_numbers = {int(x) for x in re.findall(r"(?<!\d)\d{1,3}(?!\d)", raw)}
    mass = parsed.get("mass_number")
    if isinstance(mass, int) and mass in explicit_numbers:
        nucleus = parse_nucleus(f"{element['symbol']}-{mass}")
        if nucleus:
            return {
                "ok": True, "status": "resolved", "raw": raw, "role": role,
                "normalized": nucleus.normalized, "nucleus": nucleus.as_dict(),
                "language_model_used": True,
            }
    candidates = isotope_candidates(str(element["symbol"]))
    return {
        "ok": False,
        "status": "needs_isotope",
        "raw": raw,
        "role": role,
        "element": element,
        "candidates": candidates,
        "message": f"Select a mass number A for element {element['symbol']}.",
        "message_ru": f"Для элемента {element['symbol']} нужно выбрать массовое число A.",
        "language_model_used": True,
    }


def resolve_nuclear_token(value: str | None, *, role: str = "participant", use_llm: bool = False) -> dict[str, Any]:
    raw = str(value or "").strip()
    if not raw:
        return {"ok": False, "status": "empty", "raw": raw, "role": role}
    nucleus = parse_nucleus(raw)
    if nucleus:
        return {
            "ok": True,
            "status": "resolved",
            "raw": raw,
            "role": role,
            "normalized": nucleus.normalized,
            "nucleus": nucleus.as_dict(),
        }
    element = parse_element_reference(raw)
    if element:
        candidates = isotope_candidates(str(element["symbol"]))
        return {
            "ok": False,
            "status": "needs_isotope",
            "raw": raw,
            "role": role,
            "element": element,
            "candidates": candidates,
            "message": f"Select a mass number A for element {element['symbol']}.",
            "message_ru": f"Для элемента {element['symbol']} нужно выбрать массовое число A.",
        }
    if use_llm:
        model_result = _llm_resolve_token(raw, role)
        if model_result:
            return model_result
    return {
        "ok": False,
        "status": "unrecognized",
        "raw": raw,
        "role": role,
        "message": f"Could not recognize the reaction participant: {raw}",
        "message_ru": f"Не удалось распознать участника реакции: {raw}",
    }


def _split_side(text: str) -> list[str]:
    text = str(text or "").strip()
    if not text:
        return []
    return [x.strip(" ()[]") for x in SEPARATORS.split(text) if x.strip(" ()[]")]


def split_reaction_expression(expression: str) -> tuple[list[str], list[str]]:
    text = str(expression or "").strip()
    parts = ARROWS.split(text, maxsplit=1)
    if len(parts) == 2:
        return _split_side(parts[0]), _split_side(parts[1])
    return _split_side(text), []



def _extract_natural_participants(text: str) -> list[str]:
    """Extract ordered reaction participants from free-form language.

    Repeated isotopes are intentionally preserved.  ``Li-6 on Li-6`` is a
    two-body collision, not a one-item set.  Earlier versions deduplicated the
    mentions and could therefore keep a stale target or dataset from a previous
    workspace state.
    """
    mentions: list[str] = []
    for token in re.findall(r"[A-Za-zА-Яа-яЁё]+(?:[- ]?\d{1,3})?|\d{1,3}[A-Za-zА-Яа-яЁё]+", str(text or "")):
        nucleus = parse_nucleus(token)
        if nucleus:
            mentions.append(nucleus.normalized)
            continue
        element = parse_element_reference(token)
        if element:
            mentions.append(str(element["symbol"]))
    # A natural-language collision request only needs the first ordered pair.
    # Product channels are parsed separately when an arrow/expression is used.
    return mentions[:2]

def _llm_normalize(expression: str) -> dict[str, Any] | None:
    if not expression.strip() or not llm_status().get("configured_model_installed"):
        return None
    try:
        return generate_json(
            prompt=(
                "Parse this nuclear-reaction expression and return JSON only. Do not select an isotope when "
                "the user wrote only an element name without a mass number; preserve that element name. "
                "Accept English, Russian, colloquial language, slang, and profanity. "
                f"Text: {expression}"
            ),
            system=(
                "You are the NRV language normalizer. Fields: reactants (array of strings), products (array of strings), "
                "projectile, target, energy_mev, channel, intent, normalized_expression. "
                "Allowed particle labels are n, p, d, t, alpha, gamma and isotope labels such as Fe-56. "
                "Do not perform physics calculations and never invent mass numbers."
            ),
            schema={
                "type": "object",
                "properties": {
                    "reactants": {"type": "array", "items": {"type": "string"}},
                    "products": {"type": "array", "items": {"type": "string"}},
                    "projectile": {"type": ["string", "null"]},
                    "target": {"type": ["string", "null"]},
                    "energy_mev": {"type": ["number", "null"]},
                    "channel": {"type": ["string", "null"]},
                    "intent": {"type": ["string", "null"]},
                    "normalized_expression": {"type": ["string", "null"]},
                },
                "required": ["reactants", "products"],
            },
            max_retries=1,
            num_predict=360,
            timeout=90,
        )
    except (LocalLLMError, Exception):
        return None


def resolve_reaction_input(
    *,
    reactants: list[str] | None = None,
    products: list[str] | None = None,
    expression: str | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    left = [str(x).strip() for x in (reactants or []) if str(x).strip()]
    right = [str(x).strip() for x in (products or []) if str(x).strip()]
    llm = None
    if expression:
        parsed_left, parsed_right = split_reaction_expression(expression)
        if parsed_left:
            left = parsed_left
        if parsed_right:
            right = parsed_right
        # A sentence without reaction punctuation is initially one unrecognized
        # token.  Recover participant mentions before asking the LLM.
        if not right and (not left or any(resolve_nuclear_token(token)["status"] == "unrecognized" for token in left)):
            natural_mentions = _extract_natural_participants(expression)
            if natural_mentions:
                left = natural_mentions
        if use_llm and (not left or any(resolve_nuclear_token(x)["status"] == "unrecognized" for x in left + right)):
            llm = _llm_normalize(expression)
            if llm:
                left = [str(x).strip() for x in llm.get("reactants") or left if str(x).strip()]
                right = [str(x).strip() for x in llm.get("products") or right if str(x).strip()]

    resolved_left = [resolve_nuclear_token(x, role="reactant") for x in left]
    resolved_right = [resolve_nuclear_token(x, role="product") for x in right]
    issues = [x for x in resolved_left + resolved_right if not x.get("ok")]
    normalized_left = [str(x["normalized"]) for x in resolved_left if x.get("ok")]
    normalized_right = [str(x["normalized"]) for x in resolved_right if x.get("ok")]
    energies = parse_energy(expression or "")
    return {
        "ok": bool(normalized_left) and not issues and (bool(normalized_right) or not right),
        "reactants": normalized_left,
        "products": normalized_right,
        "resolved_reactants": resolved_left,
        "resolved_products": resolved_right,
        "issues": issues,
        "needs_isotope_selection": [x for x in issues if x.get("status") == "needs_isotope"],
        "unrecognized": [x for x in issues if x.get("status") == "unrecognized"],
        "energy_mev": energies[0]["mev"] if energies else (llm or {}).get("energy_mev"),
        "projectile": normalized_left[0] if len(normalized_left) >= 1 else None,
        "target": normalized_left[1] if len(normalized_left) >= 2 else None,
        "participant_mentions": left,
        "llm_analysis": llm,
        "input_expression": expression,
    }
