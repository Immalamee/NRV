from __future__ import annotations

import logging
from functools import lru_cache
from app.sessions import SERVER
from app.services.fit_core import FIELDS as FIT_FIELDS
from copy import deepcopy
from hashlib import sha256
from math import isfinite
import re
from secrets import token_urlsafe
from threading import BoundedSemaphore, RLock
from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.nuclear_utils import normalize_isotope_digits, parse_element_reference, parse_nucleus
from app.services import hub_plan_store, research_journal


Action = Literal[
    "data", "potential", "calculate", "fit", "properties", "q_value", "kinematics", "channels", "fusion"
]
Channel = Literal["elastic", "inelastic", "transfer", "alpha", "beta", "ec"]
Radius = Literal["r0", "imag_r0"]
REGISTRY = {
    "data": {
        "inputs": ["projectile", "target", "channel", "energy"],
        "output": "dataset",
        "effect": "read",
        "channels": ["elastic"],
        "sources": ["local", "EXFOR"],
        "next": ["calculate", "fit"],
    },
    "potential": {
        "inputs": ["projectile", "target", "energy"],
        "output": "potential",
        "effect": "read",
        "channels": ["elastic"],
        "sources": ["NRV global OMP catalog", "RIPL-4"],
        "next": ["calculate", "fit"],
    },
    "calculate": {
        "inputs": ["channel", "validated solver inputs"],
        "output": "calculation",
        "effect": "job",
        "channels": ["elastic", "alpha", "beta", "ec"],
        "screens": {"elastic": "optical", "alpha": "alpha_decay", "beta": "beta_decay", "ec": "beta_decay"},
        "solvers": ["nrv_original", "numerov", "fast"],
        "next": ["fit"],
    },
    "fit": {
        "inputs": ["elastic calculation", "compatible dataset"],
        "output": "fit",
        "effect": "job",
        "channels": ["elastic"],
        "screen": "optical",
        "next": [],
    },
    "properties": {"inputs": ["nuclide"], "output": "nuclide card", "effect": "read", "next": []},
    "q_value": {"inputs": ["reactants", "products"], "output": "Q value", "effect": "read", "next": []},
    "kinematics": {
        "inputs": ["reactants", "products", "energy"],
        "output": "kinematics",
        "effect": "read",
        "next": [],
    },
    "channels": {
        "inputs": ["projectile", "target"],
        "output": "reaction channels",
        "effect": "read",
        "next": [],
    },
    "fusion": {"inputs": ["projectile", "target"], "output": "fusion estimate", "effect": "read", "next": []},
}


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    standard: bool = False
    execution_mode: Literal["automatic", "semi_automatic"] | None = None
    preferred_omp: str | None = Field(None, max_length=80)
    raw_projectile: str | None = Field(None, max_length=32)
    raw_target: str | None = Field(None, max_length=32)
    actions: list[Action] = Field(default_factory=list, max_length=9)
    exclude: list[Action] = Field(default_factory=list, max_length=9)
    channel: Channel | None = None
    projectile: str | None = Field(None, max_length=32)
    target: str | None = Field(None, max_length=32)
    products: list[str] = Field(default_factory=list, max_length=4)
    energies: list[float] = Field(default_factory=list, max_length=5)
    frame: Literal["lab", "cm", "per_nucleon"] | None = None
    solver: Literal["nrv_original", "numerov", "fast"] | None = None
    conditional_fit: bool = False
    adaptive_fit: bool = False
    interpret_only: bool = False
    compare_omp: bool = False
    compare_solvers: bool = False
    data_source: Literal["auto", "local", "exfor"] = "auto"
    omp_source: Literal["auto", "ripl", "formula"] = "auto"
    observable: Literal["absolute", "rutherford"] | None = None
    pause_after: Literal["experiment", "global_omp", "baseline", "fit"] | None = None
    amendment: bool = False
    radius: Radius | None = None
    radius_delta: float | None = Field(None, ge=-1, le=1)
    use_workspace_potential: bool = False
    ambiguities: list[str] = Field(default_factory=list, max_length=4)


_LOCK = RLock()
_PLANS = {}
_LATEST = {}
_RETIRED = {}
_TTL = 3600
_MAX_PLANS = 256
_SEARCH_SLOTS = BoundedSemaphore(2)


def _name(value):
    if isinstance(value, dict):
        value = value.get("normalized") or value.get("raw")
    if isinstance(value, str):
        nucleus = parse_nucleus(value)
        if nucleus:
            return nucleus.normalized
    return None


STANDARD_ACTIONS = ["data", "potential", "calculate", "fit"]
STANDARD_CHANNELS = {
    "elastic": r"elastic(?: scattering)?|упругое рассеяние",
    "inelastic": r"inelastic(?: scattering)?|неупругое рассеяние",
    "transfer": r"transfer(?: reaction)?|реакция передачи|передача",
}
_STANDARD_PARTICIPANT = r"[A-Za-zА-Яа-яЁё0-9⁰¹²³⁴⁵⁶⁷⁸⁹α-]+(?:\s+[0-9]{1,3})?"
_STANDARD_ENERGY = r"(\d+(?:[.,]\d+)?)\s*(мэв|mev|гэв|gev|кэв|kev)?(?:\s+(lab|cm|на нуклон|per nucleon))?"


def _standard_proposal(query, previous):
    text = query.strip().rstrip(".!?")
    channel = None
    for name, pattern in STANDARD_CHANNELS.items():
        match = re.search(rf"(?:^|\s)(?:{pattern})(?=$|[\s,:])", text, re.I)
        if match:
            channel = name
            text = (text[: match.start()] + " " + text[match.end() :]).strip(" ,:")
            break
    change = re.fullmatch(
        rf"(?:(?:поставь|сделай|теперь|set|use|at|при)\s+)?(?:энерги[яю]\s+|energy\s+)?{_STANDARD_ENERGY}",
        text,
        re.I,
    )
    role = re.fullmatch(
        rf"(?:(?:замени|поменяй|change|replace)\s+)?(мишень|снаряд|target|projectile)"
        rf"\s*(?:[:=]\s*|(?:на|to|with)\s+|\s+)({_STANDARD_PARTICIPANT})",
        text,
        re.I,
    )
    pair = re.fullmatch(
        rf"(?:(?:давай|теперь|now|instead)\s+)?({_STANDARD_PARTICIPANT})\s*\+\s*({_STANDARD_PARTICIPANT})"
        rf"(?:\s+(?:при|at)\s+{_STANDARD_ENERGY})?",
        text,
        re.I,
    )
    values = {}
    if pair:
        p, t, *energy = pair.groups()
        if not any(_name(value) or parse_element_reference(value) for value in (p, t)):
            return None
        values.update(raw_projectile=p, raw_target=t)
    elif previous and role:
        field = "raw_target" if role[1].lower() in {"мишень", "target"} else "raw_projectile"
        values[field] = role[2]
        energy = (None, None, None)
    elif previous and change:
        energy = change.groups()
    elif previous and channel and not text:
        energy = (None, None, None)
    elif previous and re.fullmatch(r"lab|cm|на нуклон|per nucleon", text, re.I):
        energy = (None, None, text)
    else:
        return None
    value, unit, frame = energy
    if value:
        scale = {"гэв": 1000, "gev": 1000, "кэв": 0.001, "kev": 0.001}.get((unit or "").lower(), 1)
        values["energies"] = [float(value.replace(",", ".")) * scale]
    if frame:
        values["frame"] = {"на нуклон": "per_nucleon", "per nucleon": "per_nucleon"}.get(
            frame.lower(), frame.lower()
        )
    if channel:
        values["channel"] = channel
    return Proposal(standard=True, amendment=bool(previous), **values)


def _draft_participant(raw, role):
    from app.services.input_resolver import resolve_nuclear_token
    from app.services.chart_decay import index

    token = resolve_nuclear_token(raw, role=role)
    if token["ok"]:
        return token["normalized"], None
    choices = [row["normalized"] for row in token.get("candidates", [])]
    if token["status"] == "needs_isotope":
        element = token["element"]
        rows, source = index()
        abundance = sorted(
            (
                (row["abundance"]["value"], a)
                for (z, a), row in rows.items()
                if z == element["z"] and row.get("abundance")
            ),
            reverse=True,
        )
        if abundance and (len(abundance) == 1 or abundance[0][0] > abundance[1][0]):
            fraction, mass = abundance[0]
            name = f"{element['symbol']}-{mass}"
            return name, {
                "raw": raw,
                "proposed": name,
                "abundance": fraction,
                "source": source["name"],
                "url": source["url"],
            }
    return None, {"raw": raw, "choices": choices}


def _condition_reply(query):
    text = normalize_isotope_digits(query).strip().rstrip(".!")
    nucleus = r"(?:[A-Za-z]{1,3}-?\d{1,3}|\d{1,3}-?[A-Za-z]{1,3}|[pndt]|alpha)"
    energy = r"\d+(?:[.,]\d+)?\s*(?:мэв|mev|гэв|gev|кэв|kev)(?:\s*(?:lab|cm|на нуклон|per nucleon))?"
    lead = r"(?:(?:давай|теперь|now|use|instead\s+use)\s+)?"
    pair = re.fullmatch(
        rf"{lead}({nucleus})\s*(?:\+|\s+на\s+|\s+on\s+)\s*({nucleus})(?:\s+(?:при|at)\s+({energy}))?",
        text,
        re.I,
    )
    if pair and all(_name(value) for value in pair.groups()[:2]):
        conditions = _parse("instead " + pair[3], False) if pair[3] else Proposal()
        return conditions.model_copy(
            update={"projectile": _name(pair[1]), "target": _name(pair[2]), "amendment": True}
        )
    role = re.fullmatch(
        rf"(?:(?:замени(?:ть)?|поменяй|change|replace)\s+)?"
        rf"(мишень|снаряд|target|projectile)\s*(?:[:=]\s*|(?:на|to|with)\s+|\s+)({nucleus})",
        text,
        re.I,
    )
    if role and (name := _name(role[2])):
        field = "target" if role[1].lower() in {"мишень", "target"} else "projectile"
        return Proposal(amendment=True, **{field: name})
    if re.fullmatch(rf"{lead}(?:(?:энерги[яю]|energy)\s*[:=]?\s*)?(?:(?:при|at)\s+)?{energy}", text, re.I):
        return _parse("instead " + text, False)
    return None


def _parse(query, use_llm):
    from app.services import local_llm
    from app.services.input_resolver import resolve_reaction_input

    query = normalize_isotope_digits(query)
    q = query.lower().replace("ё", "е")
    q = re.sub(r"(\d),(\d)", r"\1.\2", q)
    interpret_only = bool(
        re.search(
            r"только разбер|только разб[оа]р|разбери.{0,40}без запуска|\b(?:only interpret|interpret only|only parse|parse only)\b",
            q,
        )
    )
    pause = re.search(r"(?:останов\w*|пауз\w*|pause|stop)\s+(?:после|after)\s+([^.;]+)", q)
    pause_after = next(
        (
            stage
            for stage, pattern in {
                "experiment": r"эксперимент|данн|experiment|data",
                "baseline": r"базов|расчет|baseline|calculation|сравнен|comparison",
                "global_omp": r"омп|потенциал|omp|potential",
                "fit": r"фит|подгон|fit",
            }.items()
            if pause and re.search(pattern, pause[1])
        ),
        None,
    )
    compare_solvers = bool(
        re.search(
            r"(?:сравн\w*|compare)\s+(?:(?:два |two )?(?:решател\w*|solvers?)|(?:fast|быстр\w*)[^.;]{0,22}(?:numerov|нумеров))",
            q,
        )
    )
    use_workspace = bool(
        re.search(r"(?:текущ\w*|выбранн\w*)\s+(?:потенциал|омп)|(?:current|selected) (?:potential|omp)", q)
    )
    compare_omp = bool(re.search(r"(?:сравн\w*|compare)[^.;]{0,34}(?:омп|omp|потенциал|potentials?)", q))
    if re.match(r"\s*(?:что такое|объясни|как (?:считать|рассчитать)|what is|explain|how (?:to|do))\b", q):
        return None
    triggers = {
        "data": r"(?:найд\w*|поищ\w*|поиск|подбер\w*|search|find|fetch|look up)[^.;]{0,32}?(?:эксперимент|данн|data|exfor)|\bexfor\b",
        "potential": (
            r"(?:найд\w*|покаж\w*|подб\w*|выбер\w*|поиск|сравн\w*|compare|show|find|select"
            r"|choose|pick|подходящ\w*"
            r"|глобальн\w*\s+систематик\w*)[^.;]{0,34}?(?:потенциал|омп|potential|omp)"
        ),
        "calculate": (
            r"\b(?:рассчита\w*|рассчитыва\w*|посчита\w*|вычисл\w*|запуст\w*|смоделиру\w*|calculate|compute|simulate|run)\b"
            r"|\b(?:сделай\w*|провед\w*|намут\w*|построй\w*)\s+(?:(?:мне|пожалуйста)\s+){0,2}"
            r"(?:(?:расчет|моделирование)\b|(?:не\s*)?упруг\w*\s+рассеяни\w*|с\s+(?:фит\w*|подгон\w*))"
            r"|теоретическ\w*\s+углов\w*\s+распредел|theoretical angular distribution"
        ),
        "fit": r"\b(?:(?:от|про)?фит\w*|подгон\w*|подогн\w*|fit(?:ting)?)\b",
        "q_value": r"\bq[- ]?value\b|q[- ]?значен",
        "kinematics": r"кинематик|kinematic",
        "channels": r"(?:найд\w*|покаж\w*|find|list)[^.;]{0,22}?(?:канал|channels)",
        "fusion": r"слияни|\bfusion\b",
        "properties": r"(?:покаж\w*|найд\w*|show|find)[^.;]{0,22}?(?:свойств|properties)",
    }
    excluded = [
        action
        for action, pattern in {
            "fit": (
                r"без\s+(?:фит\w*|подгонк\w*)|не\s+(?:(?:от|про)?фит\w*|подгон\w*)|(?:фит\w*"
                r"|подгон\w*)\s+не\s+(?:нуж\w*|надо)|\b(?:no|without)\s+fit(?:ting)?\b"
                r"|\b(?:do not|don.t) fit\b|\bfit(?:ting)? (?:is )?not (?:needed"
                r"|required)\b"
            ),
            "calculate": (
                r"не\s+(?:надо\s+)?(?:считай|рассчитыва\w*|рассчита\w*|запуска\w*|запуст\w*"
                r"|моделиру\w*)|без\s+(?:расчета|моделирования)|\b(?:do not|don.t) (?:run"
                r"|calculate|compute|simulate)\b"
            ),
            "potential": r"без\s+подбора\s+(?:омп|потенциала)|не\s+(?:подбирай|ищи)\s+(?:омп|потенциал)|\b(?:do not|don.t) (?:select|find) (?:a )?(?:potential|omp)",
            "data": r"без\s+поиска\s+(?:данных|эксперимента)|не\s+(?:ищи|подбирай)\s+(?:данные|эксперимент)|\b(?:do not|don.t) (?:search|find) (?:experimental )?data",
        }.items()
        if re.search(pattern, q)
    ]
    hits = []
    for action, pattern in triggers.items():
        for match in re.finditer(pattern, q):
            if action == "calculate" and re.match(
                r"\s+(?:q[- ]?(?:value|значен)|кинематик|kinematic|канал|channels|(?:оценку\s+)?слияни|fusion)",
                q[match.end() :],
            ):
                continue
            hits.append((match.start(), action))
            break
    actions = [action for _, action in sorted(hits) if action not in excluded]
    if not actions and re.match(r"\s*(?:только (?:локальн\w* )?данные|(?:local )?data only)\b", q):
        actions.append("data")
    if re.search(r"полный цикл|full (?:cycle|pipeline|workflow)", q):
        actions = list(dict.fromkeys([*actions, "data", "potential", "calculate", "fit"]))
    if compare_solvers:
        if "potential" not in actions and not use_workspace:
            actions.append("potential")
        if "calculate" not in actions:
            actions.append("calculate")
    if pause_after and not set(actions) & {"calculate", "fit"} and "calculate" not in excluded:
        actions.extend(action for action in ("potential", "calculate") if action not in actions)
    if pause_after == "fit" and "fit" not in actions:
        actions.append("fit")
    channel = next(
        (
            kind
            for kind, pattern in {
                "inelastic": r"\bне\s*упруг|\binelastic\b",
                "transfer": r"передач|\btransfer\b",
                "elastic": r"упруг|\belastic\b",
                "alpha": r"альфа[- ]распад|alpha decay|α[- ]распад",
                "ec": r"электронн\w*\s+захват|electron capture|\bec\b",
                "beta": r"бета[- ]распад|beta decay|β|\bbeta[+-]",
            }.items()
            if re.search(pattern, q)
        ),
        None,
    )
    if channel in {"alpha", "beta"} and not actions and re.match(r"\s*(?:альфа|бета|[αβ])[- ]распад", q):
        actions = ["calculate"]
    if actions == ["properties"] and not interpret_only:
        return None
    amendment = bool(
        re.search(
            r"передумал|вместо|увелич|уменьш|радиус|\b(?:instead|increase|decrease|change)\b|^давай\s+энерги",
            q,
        )
    ) or bool(excluded and not actions)
    possible_tool_request = bool(
        channel or re.search(r"потенциал|эксперимент|углов\w*\s+распредел|angular distribution|potential", q)
    )
    if (
        not actions
        and not amendment
        and not interpret_only
        and not pause
        and not (use_llm and possible_tool_request)
    ):
        return None
    energy_matches = re.findall(
        r"(?<![\w.\-])((?:\d+(?:\.\d+)?\s*(?:,\s*|\bи\b\s*|\band\b\s*))*\d+(?:\.\d+)?)\s*(мэв|mev|гэв|gev|кэв|kev)\b",
        q,
    )
    energies = [
        float(value) * {"гэв": 1000, "gev": 1000, "кэв": 0.001, "kev": 0.001}.get(unit, 1)
        for group, unit in energy_matches
        for value in re.findall(r"\d+(?:\.\d+)?", group)
    ]
    radius_delta = None
    radius = None
    if re.search(r"радиус|radius|\br_?0\b", q):
        match = re.search(r"(?:на|by)\s*([+-]?\d+(?:\.\d+)?)\s*(фм|fm)\b", q)
        if match and re.search(r"\br_?0\b", q):
            radius = (
                "imag_r0"
                if re.search(r"мним|imaginary", q)
                else "r0"
                if re.search(r"действительн|\breal\b", q)
                else None
            )
            radius_delta = float(match[1]) * (-1 if re.search(r"уменьш|меньше|decrease", q) else 1)
    reaction = resolve_reaction_input(expression=query, use_llm=False)
    reactants = reaction.get("reactants") or []
    pair_pattern = r"(?<!\w)([A-Za-z]{1,3}(?:-?\d{1,3})?|\d{1,3}[A-Za-z]{1,3})\s*\+\s*([A-Za-z]{1,3}(?:-?\d{1,3})?|\d{1,3}[A-Za-z]{1,3})(?!\w)"
    sides = re.split(r"->|\u2192|=>", query, maxsplit=1)
    inlet = sides[0]
    pairs = [pair for pair in re.findall(pair_pattern, inlet) if all(_name(value) for value in pair)]
    if pairs:
        reactants = list(pairs[0])
    products = [_name(p) for p in reaction.get("products") or [] if _name(p)]
    if len(sides) == 2:
        tail = re.split(r"\s+(?:при|at|with|с энергией)\s+|[.;,]", sides[1].strip(), maxsplit=1, flags=re.I)[
            0
        ]
        explicit_products = [_name(value.strip()) for value in tail.split("+")]
        if explicit_products and all(explicit_products):
            products = explicit_products
    ambiguities = []
    if pause and not pause_after:
        ambiguities.append("Specify the stage to pause after.")
    if re.search(r"(?:режим точности|accuracy mode)\s*[:=]?\s*(?:высок\w*|точн\w*|accurate|high)", q):
        ambiguities.append("Specify a solver and integration settings for the requested accuracy.")
    if pause_after and compare_solvers:
        ambiguities.append("Choose one solver for a workflow that must pause and resume.")
    if len(set(pairs)) > 1:
        ambiguities.append("Separate each reaction into its own clause with a semicolon.")
    if (
        {"calculate", "potential"} <= set(actions)
        and actions.index("calculate") < actions.index("potential")
        and re.search(r"сначала.*(?:потом|затем)|\bfirst\b.*\bthen\b", q)
    ):
        ambiguities.append("Specify the potential for the calculation that must precede OMP selection.")
    range_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:[-\u2013\u2014]|до|\bto\b)\s*(\d+(?:\.\d+)?)\s*(?:мэв|mev)\b", q
    )
    if range_match:
        step = re.search(r"(?:шаг(?:ом)?|step)\s*(\d+(?:\.\d+)?)", q)
        start, end = map(float, range_match.groups())
        delta = float(step[1]) if step else 0
        count = int((end - start) / delta + 1e-9) + 1 if delta and end >= start else 0
        if 1 <= count <= 5:
            energies = [start + i * delta for i in range(count)]
        else:
            energies = []
            ambiguities.append("Specify an energy step for a series of at most five energies.")
    if amendment and re.search(r"радиус|radius|\br_?0\b", q) and (radius is None or radius_delta is None):
        ambiguities.append("Specify real or imaginary r0 and the radius change in fm.")
    # Если в тексте явно названы пучок и мишень, порядок упоминания ядер может быть обратным
    prose = re.search(r"(?:для|for)\s+(.+?)\s+(?:и|and|on|по)\s+(.+?)(?:[.;]|$)", q)
    if prose:
        left = {"протона": "p", "нейтрона": "n", "дейтрона": "d"}.get(prose[1].strip(), prose[1].strip())
        explicit = [_name(left), _name(prose[2].strip())]
        if all(explicit):
            reactants = explicit
    if len(reactants) < 2:
        beam = re.search(
            r"\b(протон|нейтрон|дейтрон)(?:а|ов)?\s+на\s+(?:ядр(?:е|ах)\s+)?"
            r"(\d{1,3}[a-z]{1,3}|[a-z]{1,3}-?\d{1,3})\b",
            query,
            re.I,
        )
        if beam and _name(beam[2]):
            particles = {"протон": "p", "нейтрон": "n", "дейтрон": "d"}
            reactants = [particles[beam[1].lower()], beam[2]]
    projectile = _name(reactants[0]) if reactants else None
    target = _name(reactants[1]) if len(reactants) > 1 else None
    if channel in {"alpha", "beta", "ec"} or "properties" in actions:
        from app.services.hub_assistant import _mentions

        names = _mentions(query)
        if len(names) == 1:
            target = names[0]
            if channel in {"alpha", "beta", "ec"}:
                projectile = None
        elif channel in {"alpha", "beta"}:
            projectile = target = None
    raw = dict(
        actions=actions,
        exclude=excluded,
        channel=channel,
        projectile=projectile,
        target=target,
        products=products,
        energies=energies,
        amendment=amendment,
        radius=radius,
        radius_delta=radius_delta,
        ambiguities=ambiguities,
        interpret_only=interpret_only,
        compare_omp=compare_omp,
        compare_solvers=compare_solvers,
        pause_after=pause_after,
        data_source="local"
        if re.search(
            r"только\s+(?:из\s+)?локальн|\blocal(?: data)? only\b|\bonly local\b|без\s+(?:exfor|эксфор)|\bwithout exfor\b",
            q,
        )
        else "exfor"
        if re.search(r"\bexfor\b", q)
        else "auto",
        omp_source="ripl"
        if re.search(r"только\s+(?:из\s+)?ripl|\b(?:only ripl|ripl[- ]?4 only)\b", q)
        else "formula"
        if re.search(
            r"только\s+расчетн\w* систематик|\b(?:only calculated systematics|calculated systematics only)\b",
            q,
        )
        else "auto",
        observable="rutherford"
        if re.search(r"резерфорд|rutherford|σ\s*/\s*σr", q)
        else "absolute"
        if re.search(
            r"абсолютн\w*\s+(?:дифференциальн\w*\s+)?сечен|absolute (?:differential )?cross section", q
        )
        else None,
        conditional_fit=bool(re.search(r"если|\bif\b", q)) and "fit" in actions,
        adaptive_fit=bool(re.search(r"интеллектуальн|адаптивн|\badaptive\b|\bintelligent\b", q))
        and "fit" in actions,
        use_workspace_potential=use_workspace,
        solver="numerov"
        if re.search(r"нумеров|numerov", q)
        else "fast"
        if re.search(r"быстр\w*\s+решател|\bfast solver\b", q)
        else "nrv_original"
        if re.search(r"opticmod|\bnrv[- ]?1\b", q)
        else None,
        frame="lab"
        if re.search(r"(?:мэв|mev|кэв|kev|гэв|gev)\s*\(?\s*(?:lab\b|лаборатор)", q)
        else "cm"
        if re.search(r"\bcm\b|ц\.м\.|центр.{0,12}масс", q)
        else "per_nucleon"
        if re.search(r"на нуклон|/u\b|per nucleon", q)
        else "lab"
        if re.search(r"\blab\b|лаборатор", q)
        else None,
    )
    # Из ответа модели берём только то, чего не было в исходном запросе
    needs_resolution = not amendment and (
        not actions or (not target and not projectile and channel not in {"alpha", "beta", "ec"})
    )
    if use_llm and needs_resolution and local_llm.status().get("configured_model_installed"):
        try:
            suggested = Proposal.model_validate(
                local_llm.generate_json(
                    prompt=query,
                    schema=Proposal.model_json_schema(),
                    max_retries=0,
                    num_predict=450,
                    timeout=12,
                    system="Extract an NRV plan from the user text. Extract all explicitly requested actions in order. "
                    "Record negations in exclude. Never infer consent, a missing physical value, or an extra action. "
                    "Preserve separate projectile and target. Energies are in MeV. Radius delta requires explicit component, r0 and fm.",
                )
            )
            for key in ("projectile", "target", "channel", "frame", "products"):
                if key in {"projectile", "target"} and channel in {"alpha", "beta"}:
                    continue
                if not raw[key]:
                    raw[key] = getattr(suggested, key)
            raw["exclude"] = list(
                dict.fromkeys([*excluded, *(a for a in suggested.exclude if a not in actions)])
            )
            evidence = {
                "data": r"данн|эксперимент|\bdata\b|exfor",
                "fit": r"фит|подгон|\bfit\b",
                "potential": r"потенциал|омп|potential|\bomp\b|systematic",
            }
            extras = [
                action
                for action in suggested.actions
                if action not in evidence or re.search(evidence[action], q)
            ]
            raw["actions"] = list(dict.fromkeys([*actions, *extras]))
        except (local_llm.LocalLLMError, ValidationError):
            logging.getLogger(__name__).debug("Дополнительные действия плана", exc_info=True)
    raw["actions"] = [action for action in raw["actions"] if action not in raw["exclude"]]
    return (
        Proposal.model_validate(raw)
        if raw["actions"] or raw["amendment"] or interpret_only or pause
        else None
    )


def _lab(energy, frame, p, t):
    if (
        not isinstance(energy, (int, float))
        or not isfinite(energy)
        or energy <= 0
        or frame not in {"lab", "cm", "per_nucleon"}
    ):
        return None
    from app.services.optical_model import _energy_frames

    return _energy_frames(energy, frame, {"ap": p.a, "at": t.a})["energy_lab_mev"]


def _observable_matches(dataset, observable):
    if observable == "absolute":
        return dataset.get("observable") in {"absolute_mb_sr", "differential_cross_section", "dsigma_domega"}
    if observable == "rutherford":
        return dataset.get("observable") == "ratio_to_rutherford"
    return True


def _find_data(projectile, target, energy, frame, channel, *, source="auto", observable=None, audit=None):
    from app.services.kb_store import read_dataset_frames
    from app.services.exfor import ExforClient, ExforError, _infer_reaction_participants
    from app.services.dataset_catalog import quality_score

    p, t = parse_nucleus(projectile), parse_nucleus(target)
    entered = _lab(energy, frame, p, t)
    local = read_dataset_frames(2000)
    warnings = (
        [] if source == "local" else ["Search scope: first 2000 local records and up to 12 EXFOR downloads."]
    )
    remote = {}
    search_failures = []
    if source != "local":
        if _SEARCH_SLOTS.acquire(blocking=False):
            try:
                remote = ExforClient().search_angular_distribution(
                    projectile=projectile,
                    target=target,
                    energy_mev=entered,
                    channel=channel,
                    max_datasets=12,
                    require_confirmed_energy=True,
                )
            except (ExforError, OSError, ValueError) as exc:
                search_failures.append(
                    "exfor_timeout"
                    if "timeout" in str(exc).lower() or isinstance(exc, TimeoutError)
                    else "exfor_unavailable"
                )
                warnings.append("EXFOR unavailable; searched local records.")
            finally:
                _SEARCH_SLOTS.release()
        else:
            search_failures.append("exfor_busy")
            warnings.append("EXFOR search capacity is busy; searched local records.")
    if remote.get("errors") or (remote.get("list_result") or {}).get("errors"):
        warnings.append("EXFOR search incomplete; available records retained.")
    if audit is not None:
        remote_errors = [
            remote.get("errors"),
            (remote.get("list_result") or {}).get("errors"),
            (remote.get("mirror_fallback") or {}).get("error"),
            (remote.get("compiled_fallback") or {}).get("error"),
            *[download.get("errors") for download in remote.get("downloads", [])],
        ]
        if any(remote_errors):
            search_failures.append(
                "exfor_timeout"
                if re.search(r"time.?out|timed out|budget exhausted", str(remote_errors), re.I)
                else "exfor_partial"
            )
        for reason in dict.fromkeys(search_failures):
            audit.append(research_journal.event("search", f"{energy:g}:exfor", "limited", reason))
        for metadata, reason in remote.get("excluded_datasets", ()):
            identity = _infer_reaction_participants(metadata.get("reaction") or "")
            candidate = {
                **metadata,
                "source": "exfor_api",
                "source_id": metadata.get("dataset_id"),
                "projectile": identity.get("projectile"),
                "target": identity.get("target"),
                "energy_mev": metadata.get("actual_energy_mev"),
                "metadata": metadata,
            }
            audit.append(research_journal.dataset_event(candidate, energy, "excluded", reason))

    def exclude(item, reason, **details):
        if audit is not None:
            audit.append(research_journal.dataset_event(item, energy, "excluded", reason, **details))

    rows = []
    for item in [*local, *(remote.get("dataset_frames") or [])]:
        meta = item.get("metadata") or {}
        if source == "exfor" and item.get("source") != "exfor_api":
            continue
        if not _observable_matches(item, observable):
            exclude(item, "observable_incompatible", expected=observable)
            continue
        if (item.get("quality") or {}).get("demo_only"):
            exclude(item, "demo_only")
            continue
        if meta.get("identity_mismatch"):
            exclude(item, "reaction_mismatch")
            continue
        if item.get("energy_confirmed") is False or meta.get("energy_confirmed") is False:
            exclude(item, "energy_unconfirmed")
            continue
        if item.get("source") == "exfor_api":
            source_reaction = str(meta.get("reaction") or meta.get("reaction_code") or "")
            source_identity = _infer_reaction_participants(source_reaction)
            if not source_identity["parsed"] or (
                _name(source_identity.get("projectile")),
                _name(source_identity.get("target")),
            ) != (projectile, target):
                exclude(item, "reaction_mismatch" if source_identity["parsed"] else "reaction_unconfirmed")
                continue
            if channel == "elastic" and not re.search(r"\([^(),]+,\s*EL\s*\)", source_reaction, re.I):
                exclude(item, "channel_mismatch", expected=channel)
                continue
        if (_name(item.get("projectile")), _name(item.get("target")), item.get("reaction_type")) != (
            projectile,
            target,
            channel,
        ):
            exclude(
                item,
                "reaction_mismatch"
                if (_name(item.get("projectile")), _name(item.get("target"))) != (projectile, target)
                else "channel_mismatch",
                expected={"projectile": projectile, "target": target, "channel": channel},
            )
            continue
        lab = _lab(item.get("energy_mev"), item.get("energy_frame"), p, t)
        if lab is None or not item.get("points"):
            exclude(item, "energy_unconfirmed" if lab is None else "no_points")
            continue
        rows.append(
            (
                round(abs(lab - entered), 9),
                -quality_score(item)["score"],
                str(item.get("source_id") or item.get("id") or ""),
                item,
            )
        )
    rows.sort(key=lambda row: row[:3])
    unique = {}
    for distance, quality, key, item in rows:
        series = (
            key,
            item.get("energy_mev"),
            item.get("energy_frame"),
            item.get("observable"),
            item.get("angle_frame"),
        )
        unique.setdefault(series, (distance, quality, item))
    if audit is not None:
        listed = remote.get("candidate_count")
        limited = bool(
            search_failures
            or len(local) >= 2000
            or (source != "local" and isinstance(listed, int) and listed > 12)
        )
        audit.insert(
            0,
            research_journal.event(
                "search",
                f"{energy:g}:catalog",
                "limited" if limited else "available",
                "search_scope",
                source=source,
                requested_energy_lab=entered,
                unit="MeV LAB",
                local_limit=2000,
                download_limit=12 if source != "local" else None,
                remote_listed=listed,
                local_read=len(local),
                remote_frames=len(remote.get("dataset_frames") or []),
                returned=len(unique),
            ),
        )
    return list(unique.values()), warnings


def _potential(projectile, target, energy_lab, *, source="auto", audit=None, preferred=None):
    from app.services.global_omp import evaluate_global_omp, list_global_omp_candidates
    from app.services.ripl4 import RIPL4Error

    from app.services.omp_screening import (
        SCOPE_FIELDS,
        exclusion,
        excluded as exclusion_record,
        scope,
        shortlist,
    )

    catalog = list_global_omp_candidates(projectile, target, energy_lab, limit=100)
    choices, excluded = shortlist(catalog["items"], target, energy_lab, source)
    if preferred and not any(row["id"] == preferred for row in choices):
        explicit = next(
            (row for row in catalog["items"] if row["id"] == preferred and not exclusion(row, source)), None
        )
        if explicit:
            excluded.extend(exclusion_record(row, "screening_limit") for row in choices[7:])
            choices = [*choices[:7], scope(explicit, target, energy_lab)]
            excluded = [row for row in excluded if row["candidate_id"] != preferred]
    metadata = (
        "id",
        "name",
        "source",
        "reference",
        "reference_url",
        "reference_kind",
        "adapter_status",
        *SCOPE_FIELDS,
    )
    prepared = [{key: row.get(key) for key in metadata} for row in choices]
    evidence = {"shortlist": prepared, "exclusions": excluded, "diagnostics": catalog.get("diagnostics", [])}
    if audit is not None:
        for row in excluded:
            audit.append(
                research_journal.event(
                    "omp",
                    f"draft:{energy_lab:g}:{row['candidate_id']}",
                    "excluded",
                    row["reason"],
                    name=row["name"],
                    source=row["source"],
                    scope=row["scope"],
                    reference=row["reference"],
                )
            )
        for row in prepared:
            audit.append(
                research_journal.event(
                    "omp",
                    f"draft:{energy_lab:g}:{row['id']}",
                    "available",
                    row["admission_reason"],
                    name=row["name"],
                    source=row["source"],
                    scope=research_journal.fields(row, SCOPE_FIELDS),
                    reference=row["reference"],
                )
            )

    for row in prepared:
        if preferred and row["id"] != preferred:
            continue
        try:
            result = evaluate_global_omp(row["id"], projectile, target, energy_lab, preview_points=8)
            params = {
                key: value for key, value in (result.get("payload") or {}).items() if key in _POTENTIAL_FIELDS
            }
            if not params:
                raise ValueError("The adapter did not return OMP parameters.")
            _validate_optical(dict(projectile=projectile, target=target, energy_mev=energy_lab, **params))
        except (RIPL4Error, ValueError, OverflowError):
            if audit is not None:
                audit.append(
                    research_journal.event(
                        "omp",
                        f"draft:{energy_lab:g}:{row['id']}",
                        "failed",
                        "omp_evaluation_failed",
                        name=row["name"],
                        source=row["source"],
                        scope=row,
                    )
                )
            continue
        return params, {
            **evidence,
            **row,
            "warnings": result.get("warnings", []),
            "alternatives": [item for item in prepared if item["id"] != row["id"]],
        }
    return None, {**evidence, "failure_reason": "omp_evaluation_failed" if prepared else "no_eligible_omp"}


def _fit_data_issue(selected):
    points = selected.get("points") or []
    observable = selected.get("observable")
    expected_units = {
        "absolute_mb_sr": {"mb/sr"},
        "differential_cross_section": {"mb/sr"},
        "dsigma_domega": {"mb/sr"},
        "ratio_to_rutherford": {"1", "ratio", "dimensionless"},
        "ratio_to_mott": {"1", "ratio", "dimensionless"},
    }
    if observable not in expected_units:
        return "observable_incompatible"
    if selected.get("y_unit") not in expected_units[observable]:
        return "units_incompatible"
    if selected.get("angle_frame") not in {"lab", "cm"} or selected.get("value_frame") not in {
        None,
        "lab",
        "cm",
    }:
        return "frame_incompatible"
    if not 4 <= len(points) <= 5000 or len({point.get("angle_deg") for point in points}) < 4:
        return "unusable_points"
    return None


def _fit_points_compatible(selected):
    return _fit_data_issue(selected) is None


def _dataset_candidate(energy, lab, distance, score, item, selectable):
    identity = (
        item.get("id"),
        item.get("source_id"),
        item.get("energy_mev"),
        item.get("energy_frame"),
        item.get("observable"),
    )
    key = f"{energy}:{sha256(repr(identity).encode()).hexdigest()[:20]}"
    row = {
        name: item.get(name)
        for name in ("id", "source_id", "source", "energy_mev", "energy_frame", "source_url")
    }
    row.update(dataset_key=key, delta_mev_lab=distance, quality=-score)
    if selectable:
        issue = "energy_tolerance" if distance > max(0.1, 0.02 * lab) else _fit_data_issue(item)
        row.update(can_select=issue is None, selection_issue=issue)
    return row


def _fit_input(base, selected):
    if not _fit_points_compatible(selected):
        return None
    points = selected["points"]
    observable = selected.get("observable")
    try:
        return _with_grid(
            {
                **base,
                "energy_mev": selected["energy_mev"],
                "energy_frame": selected["energy_frame"],
                "fit": True,
                "experimental_points": points,
                "experimental_angle_frame": selected["angle_frame"],
                "experimental_value_frame": selected.get("value_frame"),
                "experimental_observable": observable,
                "dataset_frame_id": selected.get("id"),
                "fit_enforce_physical_bounds": True,
                "fit_max_nfev": 16,
            }
        )
    except ValueError:
        return None


def _with_grid(values):
    from app.services.integration_defaults import recommended_integration_parameters

    p, t, energy = (values[key] for key in ("projectile", "target", "energy_mev"))
    overrides = {
        key: value for key, value in values.items() if key not in {"projectile", "target", "energy_mev"}
    }
    grid = recommended_integration_parameters(p, t, energy, **overrides)
    solver = values.get("solver_mode", "nrv_original")
    if grid["lmax"] > (84 if solver == "nrv_original" else 160):
        raise ValueError("Recommended Lmax exceeds the verified range of the selected solver.")
    return _validate_optical(
        {**values, "lmax": grid["lmax"], "rmax": grid["rmax_fm"], "radial_step": grid["radial_step_fm"]}
    ).model_dump(mode="json")


def _validate_optical(values):
    from app.services.optical_model import OpticalModelInput

    model = OpticalModelInput.model_validate(values)
    for key, value in model.model_dump().items():
        if isinstance(value, float) and not isfinite(value):
            raise ValueError(f"{key} must be finite.")
        if key in _POTENTIAL_FIELDS and isinstance(value, (int, float)) and not isinstance(value, bool):
            if abs(value) > 1000:
                raise ValueError(f"{key} exceeds the accepted potential bounds.")
    return model


def _append_energy_steps(result, proposal, energy, workspace, dataset_id, attached_dataset, cached_search):
    p, t = result["projectile"], result["target"]
    steps, issues, warnings = result["steps"], result["issues"], result["warnings"]
    actions, channel = result["actions"], result["channel"]
    selectable_data = len(set(proposal.energies)) == 1 and ("fit" in actions or proposal.standard)
    chosen_dataset = dataset_id if proposal.standard or cached_search is not None else None
    step_start = len(steps)
    lab = _lab(energy, result["frame"], parse_nucleus(p), parse_nucleus(t))
    if lab is None or lab > 1000:
        issues.append("Energy is outside the accepted plan range (0-1000 MeV LAB).")
        return
    potential = workspace if proposal.use_workspace_potential else None
    audit = result.get("research_log", {}).get("records")
    omp_options = {"source": proposal.omp_source} if proposal.omp_source != "auto" else {}
    if audit is not None:
        omp_options["audit"] = audit
    if proposal.preferred_omp:
        omp_options["preferred"] = proposal.preferred_omp
    if "potential" in actions:
        potential, provenance = _potential(p, t, lab, **omp_options)
        steps.append({"action": "potential", "energy": energy, "output": provenance})
        if not potential:
            (issues if proposal.compare_omp or {"calculate", "fit"} & set(actions) else warnings).append(
                f"No compatible in-scope OMP at {energy:g} MeV."
            )
    datasets = []
    if "data" in actions:
        search_options = {"source": proposal.data_source, "observable": proposal.observable}
        if cached_search is None:
            options = search_options if proposal.data_source != "auto" or proposal.observable else {}
            if audit is not None:
                options = {**options, "audit": audit}
            datasets, notes = _find_data(p, t, energy, result["frame"], channel, **options)
        else:
            datasets, notes, saved_audit = cached_search
            if audit is not None:
                audit.extend(saved_audit)
        warnings.extend(notes)
        if audit is not None:
            tolerance = max(0.1, 0.02 * lab)
            for dist, _, item in datasets:
                reason = "energy_tolerance" if dist > tolerance else _fit_data_issue(item)
                audit.append(
                    research_journal.dataset_event(
                        item,
                        energy,
                        "excluded" if reason else "available",
                        reason or "compatible_dataset",
                        actual=dist,
                        expected=tolerance,
                        unit="MeV LAB",
                        points=len(item.get("points") or []),
                    )
                )
        if proposal.execution_mode == "semi_automatic" and actions == ["data"]:
            datasets = sorted(
                datasets, key=lambda row: row[0] > max(0.1, 0.02 * lab) or not _fit_points_compatible(row[2])
            )
        catalog = [
            (_dataset_candidate(energy, lab, dist, score, item, selectable_data), item)
            for dist, score, item in datasets
        ]
        visible_keys = {row["dataset_key"] for row, _ in catalog[:6]}
        visible_keys.update([row["dataset_key"] for row, _ in catalog if row.get("can_select")][:6])
        candidates = [row for row, _ in catalog if row["dataset_key"] in visible_keys]
        result["datasets"].update(
            {row["dataset_key"]: item for row, item in catalog if row["dataset_key"] in visible_keys}
        )
        choice = (
            next((row for row in candidates if row["id"] == chosen_dataset), None) if chosen_dataset else None
        )
        recommended = (
            next((row for row in candidates if row.get("can_select")), None)
            if proposal.execution_mode == "semi_automatic" and actions == ["data"]
            else next(iter(candidates), None)
        )
        steps.append(
            {
                "action": "data",
                "energy": energy,
                "output": {"selected": choice or recommended, "candidates": candidates},
            }
        )
        if not candidates and not any(
            note.startswith(("EXFOR unavailable", "EXFOR search capacity", "EXFOR search incomplete"))
            for note in notes
        ):
            warnings.append(f"No confirmed experiment for the exact reaction at {energy:g} MeV.")
    elif dataset_id and "fit" in actions:
        from app.services.kb_store import read_dataset_frames

        known = [attached_dataset] if attached_dataset else []
        for item in [*known, *read_dataset_frames(2000)]:
            if item.get("id") != dataset_id or (
                _name(item.get("projectile")),
                _name(item.get("target")),
                item.get("reaction_type"),
            ) != (p, t, channel):
                continue
            if not _observable_matches(item, proposal.observable) or (
                proposal.data_source == "exfor" and item.get("source") != "exfor_api"
            ):
                continue
            entered = _lab(
                item.get("energy_mev"), item.get("energy_frame"), parse_nucleus(p), parse_nucleus(t)
            )
            if entered is not None:
                datasets.append((abs(entered - lab), 0, item))
            break
    steps[step_start:] = sorted(steps[step_start:], key=lambda step: actions.index(step["action"]))
    if not any(a in actions for a in ("potential", "calculate", "fit")):
        return
    if not potential:
        if "calculate" in actions or "fit" in actions:
            issues.append("Choose the current potential explicitly or request OMP selection.")
        return
    params = {key: value for key, value in potential.items() if key in _POTENTIAL_FIELDS}
    if proposal.radius and proposal.radius_delta is not None:
        before = params.get(proposal.radius, params.get("r0"))
        if before is None or not 0.6 <= before + proposal.radius_delta <= 2.0:
            issues.append("The proposed radius is outside the supported bounds.")
            return
        params[proposal.radius] = before + proposal.radius_delta
        warnings.append(f"{proposal.radius}: {before:g} / {params[proposal.radius]:g} fm")
    try:
        base = _with_grid(
            dict(
                projectile=p,
                target=t,
                energy_mev=energy,
                energy_frame=result["frame"],
                solver_mode=proposal.solver or "nrv_original",
                **params,
            )
        )
    except ValueError as exc:
        issues.append(str(exc))
        return
    adaptive = (
        {
            "omp": True,
            "energy_lab": lab,
            "source": proposal.omp_source,
            "radius_change": (proposal.radius, proposal.radius_delta) if proposal.radius else None,
            "shortlist": provenance.get("shortlist"),
        }
        if "potential" in actions
        else None
    )
    if "calculate" in actions or proposal.compare_omp:
        for distance, _, selected in datasets:
            if chosen_dataset and selected.get("id") != chosen_dataset:
                continue
            if distance > 1e-9:
                warnings.append(
                    "The selected experiment is at a different energy and is listed separately from the baseline."
                )
                break
            comparison = _fit_input(base, selected)
            if comparison:
                for key in (
                    "experimental_points",
                    "experimental_angle_frame",
                    "experimental_value_frame",
                    "experimental_observable",
                    "dataset_frame_id",
                ):
                    base[key] = comparison[key]
                break
        steps.append(
            {
                "action": "calculate" if "calculate" in actions else "omp_screen",
                "energy": energy,
                "input": base,
                "adaptive": adaptive,
                "compare_solvers": proposal.compare_solvers,
                "output": {
                    "preferred_omp": provenance.get("name") or provenance.get("id"),
                    "id": provenance.get("id"),
                    "screen_count": len(provenance["shortlist"]) if "shortlist" in provenance else 8,
                }
                if adaptive
                else None,
            }
        )
    if "fit" in actions:
        distance, fit = None, None
        for dataset_index, (delta, _, selected) in enumerate(datasets):
            if chosen_dataset and selected.get("id") != chosen_dataset:
                continue
            if delta > max(0.1, 0.02 * lab):
                break
            fit_base = base
            if "potential" in actions and delta > 1e-9:
                fit_options = omp_options
                if proposal.execution_mode == "semi_automatic" and provenance.get("id"):
                    fit_options = {**omp_options, "preferred": provenance["id"]}
                fit_potential, fit_source = _potential(
                    p,
                    t,
                    _lab(
                        selected["energy_mev"], selected["energy_frame"], parse_nucleus(p), parse_nucleus(t)
                    ),
                    **fit_options,
                )
                if not fit_potential:
                    if audit is not None:
                        audit.append(
                            research_journal.dataset_event(
                                selected, energy, "excluded", "fit_omp_unavailable"
                            )
                        )
                    continue
                if proposal.radius:
                    initial = fit_potential.get(proposal.radius, fit_potential.get("r0"))
                    if initial is None or not 0.6 <= initial + proposal.radius_delta <= 2.0:
                        continue
                    fit_potential[proposal.radius] = initial + proposal.radius_delta
                fit_base = {**base, **fit_potential}
            else:
                fit_source = None
            fit = _fit_input(fit_base, selected)
            if fit:
                distance = delta
                break
            if audit is not None and _fit_points_compatible(selected):
                audit.append(
                    research_journal.dataset_event(selected, energy, "excluded", "fit_grid_unavailable")
                )
        if fit is None or distance is None or distance > max(0.1, 0.02 * lab):
            note = f"No compatible fit dataset within 2% of {lab:g} MeV LAB (minimum tolerance 0.1 MeV)."
            (
                warnings if proposal.conditional_fit or {"calculate", "potential"} & set(actions) else issues
            ).append(note)
            if cached_search is not None and dataset_id:
                issues.append("The selected dataset cannot be used for fitting under these conditions.")
            result["skipped_steps"].append({"action": "fit", "energy": energy, "reason": "no_fit_data"})
            if audit is not None:
                audit.append(
                    research_journal.event("fit", f"{energy:g}:fit", "insufficient_evidence", "no_fit_data")
                )
        else:
            fit_step = {
                "action": "fit",
                "energy": energy,
                "input": fit,
                "output": fit_source,
                "compare_solvers": proposal.compare_solvers,
                "conditional": proposal.conditional_fit,
            }
            if adaptive:
                fit_step["adaptive"] = {
                    **adaptive,
                    "energy_lab": _lab(
                        fit["energy_mev"], fit["energy_frame"], parse_nucleus(p), parse_nucleus(t)
                    ),
                    "shortlist": (fit_source or provenance).get("shortlist"),
                }
            elif proposal.adaptive_fit:
                fit_step["adaptive"] = {"omp": False}
            if "data" in actions or selected is attached_dataset:
                candidate = _dataset_candidate(
                    energy, lab, distance, datasets[dataset_index][1], selected, selectable_data
                )
                dataset_key = candidate["dataset_key"]
                result["datasets"][dataset_key] = selected
                fit_step["dataset_key"] = dataset_key
            if distance > 1e-9:
                warnings.append(
                    f"Fit uses experiment energy {fit['energy_mev']:g} MeV ({fit['energy_frame']}); requested baseline stays at {energy:g} MeV."
                )
            if selectable_data and "data" in actions:
                data_step = next(row for row in steps[step_start:] if row["action"] == "data")
                if not any(row["dataset_key"] == dataset_key for row in candidates):
                    candidates.append(candidate)
                data_step["output"]["selected"] = candidate
            if audit is not None and "data" in actions:
                audit.append(
                    research_journal.dataset_event(
                        selected,
                        energy,
                        "selected",
                        "user_dataset_selection" if dataset_id else "first_compatible_dataset",
                        dataset_key=dataset_key,
                        actual=distance,
                        expected=max(0.1, 0.02 * lab),
                        unit="MeV LAB",
                    )
                )
            steps.append(fit_step)
    if proposal.pause_after:
        jobs = [step for step in steps[step_start:] if "input" in step]
        checkpoint = (
            next((step for step in jobs if step["action"] == "fit"), None)
            if proposal.pause_after == "fit"
            else next(iter(jobs), None)
        )
        if checkpoint is None:
            issues.append("The requested pause stage is unavailable for this plan.")
        else:
            checkpoint["pause_after"] = proposal.pause_after
            checkpoint["adaptive"] = checkpoint.get("adaptive") or {"omp": False}


def _build(proposal, workspace, dataset_id=None, attached_dataset=None, *, cached_search=None):
    p = _name(proposal.projectile)
    t = _name(proposal.target)
    actions = list(dict.fromkeys(proposal.actions))
    channel = proposal.channel or (
        "elastic"
        if set(actions) & {"data", "potential", "fit"}
        and set(actions) <= {"data", "potential", "calculate", "fit"}
        else None
    )
    automatic_potential = (
        channel == "elastic"
        and "calculate" in actions
        and "potential" not in actions
        and "potential" not in proposal.exclude
        and not proposal.use_workspace_potential
        and not proposal.interpret_only
    )
    if automatic_potential:
        actions.insert(actions.index("calculate"), "potential")
    result = {
        "actions": actions,
        "projectile": p,
        "target": t,
        "channel": channel,
        "frame": proposal.frame or "lab",
        "energies": proposal.energies,
        "issues": list(proposal.ambiguities),
        "warnings": [],
        "steps": [],
        "datasets": {},
    }
    issues, warnings, steps = result["issues"], result["warnings"], result["steps"]
    if automatic_potential:
        warnings.append(
            "Automatic OMP selection is proposed as a prerequisite for the requested calculation."
        )
    result["frame_proposed"] = proposal.frame is None and bool(proposal.energies)
    result["products"] = proposal.products
    result["skipped_steps"] = []
    if proposal.standard:
        result["research_log"] = {"version": research_journal.VERSION, "records": []}
    result["options"] = {
        "data_source": proposal.data_source,
        "omp_source": proposal.omp_source,
        "observable": proposal.observable,
        "solver": "compare" if proposal.compare_solvers else proposal.solver,
        "pause_after": proposal.pause_after,
        "interpret_only": proposal.interpret_only,
    }
    if proposal.interpret_only:
        result["products"] = proposal.products
        result["options"]["radius"] = proposal.radius
        result["options"]["radius_delta"] = proposal.radius_delta
        if (
            set(actions) & {"data", "potential", "calculate", "fit"}
            and channel in {None, "elastic"}
            and not (p and t and proposal.energies)
        ):
            issues.append("Specify projectile, target and energy with units.")
        return result
    if channel == "elastic" and proposal.channel is None:
        warnings.append("Elastic scattering is proposed for this plan.")
    if proposal.amendment and proposal.radius is None and not proposal.energies:
        issues.append(
            "Specify the plan and the exact change; for radius specify real or imaginary r0 and the change in fm."
        )
    if channel in {"inelastic", "transfer"} and set(actions) & {"calculate", "data", "potential", "fit"}:
        issues.append(
            "This reaction channel has no registered calculation adapter. Specify the final state and exit channel for the draft."
        )
        return result
    if (
        "calculate" in actions
        and not channel
        and any(a in actions for a in ("q_value", "kinematics", "fusion", "channels"))
    ):
        actions.remove("calculate")
    if channel in {"alpha", "beta", "ec"} and "calculate" in actions:
        if not t:
            issues.append("Specify the decaying nuclide.")
        else:
            if channel == "alpha":
                from app.services.alpha_decay import parse_nuclide, daughter_of

                daughter_of(parse_nuclide(t))
            else:
                from app.services.beta_decay import parse_nuclide

                parse_nuclide(t)
            steps.append({"action": channel, "input": {"notation": t}})
    elif "calculate" in actions and not channel:
        issues.append("Specify the reaction channel.")
    if "properties" in actions:
        if t:
            from app.services.hub_assistant import nuclear_card

            card = nuclear_card(t, live=False)
            steps.append({"action": "properties", "output": card["summary"]})
        else:
            issues.append("Specify the nuclide.")
    if any(a in actions for a in ("q_value", "kinematics", "channels", "fusion")):
        for a in actions:
            if a in {"q_value", "kinematics", "channels", "fusion"}:
                if not p or not t or (a in {"q_value", "kinematics"} and not proposal.products):
                    issues.append(f"Specify reactants and, where applicable, products for {a}.")
                else:
                    energy = (
                        _lab(proposal.energies[0], result["frame"], parse_nucleus(p), parse_nucleus(t))
                        if proposal.energies
                        else None
                    )
                    try:
                        output = _execute_step(
                            a, {"projectile": p, "target": t, "products": proposal.products, "energy": energy}
                        )
                        steps.append({"action": a, "output": output})
                    except (ValueError, RuntimeError) as exc:
                        steps.append({"action": a, "output": {"error": str(exc)}})
    if not (
        any(a in actions for a in ("data", "potential", "fit"))
        or ("calculate" in actions and channel == "elastic")
    ):
        return result
    if channel != "elastic":
        issues.append("Experimental search, OMP and fit are enabled for the elastic adapter.")
        return result
    if (
        proposal.pause_after
        and proposal.exclude
        and ("calculate" in proposal.exclude or (proposal.pause_after == "fit" and "fit" in proposal.exclude))
    ):
        issues.append("The requested pause conflicts with the excluded calculation step.")
        return result
    if proposal.omp_source != "auto" and "potential" not in actions:
        issues.append("Request OMP selection to apply the requested potential source.")
        return result
    if not p or not t or not proposal.energies:
        issues.append("Specify projectile, target and energy with units.")
        return result
    if proposal.frame is None:
        warnings.append("LAB is proposed for the entered energy.")
    for energy in dict.fromkeys(proposal.energies):
        _append_energy_steps(result, proposal, energy, workspace, dataset_id, attached_dataset, cached_search)
    return result


_POTENTIAL_FIELDS = frozenset(
    (
        "potential_mode real_form imaginary_form v0 w0 r0 a imag_r0 imag_a surface_v0 "
        "surface_w0 surface_r0 surface_a surface_real_r0 surface_real_a surface_imag_r0 "
        "surface_imag_a projectile_radius_r0 target_radius_r0 projectile_spin "
        "spin_orbit_v0 spin_orbit_w0 spin_orbit_r0 spin_orbit_a spin_orbit_real_r0 "
        "spin_orbit_real_a spin_orbit_mode coulomb_r0 projectile_coulomb_r0 "
        "target_coulomb_r0"
    ).split()
)


def _public(record):
    result = deepcopy(
        {key: value for key, value in record["result"].items() if key not in {"datasets", "research_log"}}
    )
    for step in result["steps"]:
        if step.get("adaptive"):
            step["adaptive"] = True
        else:
            step.pop("adaptive", None)
        if "input" in step:
            step["input"].pop("experimental_points", None)
    return dict(
        result,
        id=record["id"],
        revision=record["revision"],
        job_id=record.get("job_id"),
        uses_workspace=record["proposal"].use_workspace_potential,
        revises=record.get("revises"),
        can_edit_reaction=not record.get("multiple")
        and (result.get("standard") or result.get("channel") in {"elastic", "inelastic", "transfer"}),
        ready=not result["issues"]
        and any(
            "input" in step or (result.get("review_stage") == "data" and step["action"] == "data")
            for step in result["steps"]
        ),
    )


def _prune():
    now = monotonic()
    for key, value in list(_RETIRED.items()):
        if value < now:
            del _RETIRED[key]
    for plan_id, record in list(_PLANS.items()):
        if record["expires"] < now:
            del _PLANS[plan_id]
            if _LATEST.get(record["scope"]) == plan_id:
                del _LATEST[record["scope"]]


def _load_plan(scope, plan_id):
    if not plan_id:
        return None
    cached = _PLANS.get(plan_id)
    if cached:
        return cached if cached["scope"] == scope else None
    snapshot = hub_plan_store.read(_scope_key(scope), plan_id)
    if not snapshot or snapshot.get("id") != plan_id:
        return None
    try:
        proposal = Proposal.model_validate(snapshot["proposal"])
    except (KeyError, ValidationError):
        return None
    snapshot.update(scope=scope, proposal=proposal, expires=monotonic() + _TTL)
    if len(_PLANS) < _MAX_PLANS:
        _PLANS[plan_id] = snapshot
    return snapshot


def _latest(scope):
    if scope not in _LATEST and scope not in _RETIRED:
        pointer = hub_plan_store.read(_scope_key(scope), "latest") or {}
        if pointer.get("closed"):
            _RETIRED[scope] = monotonic() + _TTL
        elif record := _load_plan(scope, pointer.get("id")):
            if not record.get("discarded"):
                _LATEST[scope] = record["id"]
    return _LATEST.get(scope)


def _save_plan(record, *, latest=False):
    snapshot = {key: value for key, value in record.items() if key not in {"scope", "expires", "proposal"}}
    snapshot["proposal"] = record["proposal"].model_dump(mode="json")
    owner = _scope_key(record["scope"])
    hub_plan_store.write(owner, record["id"], snapshot)
    if latest:
        hub_plan_store.write(owner, "latest", {"id": record["id"]})


def _cached_dataset_search(result, candidates, records):
    transient = {"no_fit_data", "fit_grid_unavailable", "fit_omp_unavailable"}
    return (
        [
            (row["delta_mev_lab"], -row["quality"], result["datasets"][row["dataset_key"]])
            for row in candidates
            if row["dataset_key"] in result["datasets"] and "delta_mev_lab" in row and "quality" in row
        ],
        [note for note in result["warnings"] if note.startswith(("EXFOR ", "Search scope:"))],
        [
            row
            for row in records
            if row["stage"] in {"search", "experiment"}
            and row["state"] != "selected"
            and row["reason"] not in transient
        ],
    )


def _baseline_review_ready(scope, record):
    if not record.get("job_id") or record["result"].get("review_stage") != "baseline":
        return False
    status = standard_job(scope, record["id"], record["revision"], record["job_id"], summary=True)
    return status["status"] == "completed"


def _standard_participants(proposal):
    suggestions = {}
    if proposal.standard:
        for role in ("projectile", "target"):
            name, suggestion = _draft_participant(
                getattr(proposal, f"raw_{role}") or getattr(proposal, role), role
            )
            setattr(proposal, role, name)
            if suggestion:
                suggestions[role] = suggestion
        proposal.amendment = False
        proposal.actions = (
            STANDARD_ACTIONS.copy() if proposal.channel == "elastic" and proposal.execution_mode else []
        )
        proposal.conditional_fit = True
        proposal.adaptive_fit = True
        if not proposal.execution_mode:
            proposal.ambiguities.append("Choose an execution mode.")
        elif proposal.channel is None:
            proposal.ambiguities.append("Choose a reaction channel.")
        elif proposal.channel != "elastic":
            proposal.ambiguities.append("This reaction channel has no registered calculation adapter.")
        if not proposal.projectile or not proposal.target or not proposal.energies:
            proposal.ambiguities.append("Specify projectile, target and energy with units.")
    return suggestions


def _merge_branches(result, branches, workspace, dataset_id, attached):
    if branches:
        all_results = [result, *[_build(branch, workspace, dataset_id, attached) for branch in branches[1:]]]
        result = {
            "actions": list(dict.fromkeys(action for item in all_results for action in item["actions"])),
            "projectile": None,
            "target": None,
            "energies": [],
            "frame": "lab",
            "branches": [
                {
                    key: item.get(key)
                    for key in (
                        "projectile",
                        "target",
                        "products",
                        "energies",
                        "channel",
                        "frame",
                        "frame_proposed",
                        "options",
                    )
                }
                for item in all_results
            ],
            "skipped_steps": [
                {**step, "branch": branch}
                for branch, item in enumerate(all_results, 1)
                for step in item["skipped_steps"]
            ],
            "issues": [issue for item in all_results for issue in item["issues"]],
            "warnings": [warning for item in all_results for warning in item["warnings"]],
            "datasets": {
                f"{branch}:{key}": value
                for branch, item in enumerate(all_results, 1)
                for key, value in item.get("datasets", {}).items()
            },
            "steps": [
                {**step, "branch": branch, "system": [item["projectile"], item["target"]]}
                for branch, item in enumerate(all_results, 1)
                for step in item["steps"]
            ],
        }
        for step in result["steps"]:
            if step["action"] == "data":
                output = step["output"]
                prefix = str(step["branch"]) + ":"
                output["candidates"] = [
                    {**row, "dataset_key": prefix + row["dataset_key"]} for row in output["candidates"]
                ]
                if output.get("selected"):
                    output["selected"] = {
                        **output["selected"],
                        "dataset_key": prefix + output["selected"]["dataset_key"],
                    }
            if step.get("dataset_key"):
                step["dataset_key"] = f"{step['branch']}:{step['dataset_key']}"
    return result


def _apply_fit_preferences(result, fit_preferences):
    for step in result["steps"]:
        if step["action"] != "fit":
            continue
        values = step["input"]
        for field in ("fit_engine", "legacy_fit_steps", "legacy_fit_accuracy", *FIT_FIELDS):
            if field in fit_preferences:
                values[field] = fit_preferences[field]
        try:
            step["input"] = _validate_optical(values).model_dump(mode="json")
            if values["fit_engine"] == "nrv_legacy" and (
                values["solver_mode"] != "nrv_original" or step.get("compare_solvers")
            ):
                result["issues"].append(
                    "NRV Legacy requires NRV1 (OpticMod). Choose NRV-AI for a Fast/Numerov fit."
                )
        except ValueError as exc:
            result["issues"].append(str(exc))
    if sum("input" in step for step in result["steps"]) > 8:
        result["issues"].append("A plan can contain at most eight calculation steps.")


def _select_plan_dataset(previous, dataset_edit):
    plan_id, revision, key = dataset_edit
    if (
        not previous
        or previous["multiple"]
        or previous["id"] != plan_id
        or previous["revision"] != revision
        or previous.get("discarded")
        or previous["result"].get("channel") != "elastic"
    ):
        raise ValueError("The plan has changed. Select a dataset in the current plan.")
    old_result = previous["result"]
    data = next((step["output"] for step in old_result["steps"] if step["action"] == "data"), {})
    candidates = data.get("candidates", [])
    recommended = data.get("selected") or {}
    if (
        "delta_mev_lab" in recommended
        and "quality" in recommended
        and recommended.get("can_select")
        and recommended["dataset_key"] not in {row["dataset_key"] for row in candidates}
    ):
        candidates = [*candidates, recommended]
    selected = next((row for row in candidates if row["dataset_key"] == key and row.get("can_select")), None)
    if not selected:
        raise ValueError("This dataset is outside the fit tolerance or has incompatible data.")
    dataset_id = selected["id"]
    fit_preferences = previous["fit_preferences"]
    stored = old_result.get("research_log", {}).get("records", [])
    cached_search = _cached_dataset_search(old_result, candidates, stored)
    proposal = previous["proposal"].model_copy(
        update={"amendment": True, "ambiguities": [], "preferred_omp": None}
    )
    return proposal, dataset_id, fit_preferences, cached_search


def _edit_review_choice(scope, previous, old_standard, mode_edit, omp_edit, dataset_id, cached_search):
    plan_id, revision, value = mode_edit or omp_edit
    expected = {"mode"} if mode_edit else {"potential", "baseline"}
    if (
        not old_standard
        or previous["id"] != plan_id
        or previous["revision"] != revision
        or previous.get("discarded")
        or previous["result"].get("review_stage") not in expected
        or (previous.get("job_id") and not (omp_edit and _baseline_review_ready(scope, previous)))
    ):
        raise ValueError("The current review stage has changed.")
    if omp_edit:
        options = next(
            (
                step.get("output", {}).get("options", [])
                for step in previous["result"]["steps"]
                if step["action"] == "potential"
            ),
            [],
        )
        if not any(row["id"] == value for row in options):
            raise ValueError("This potential cannot be selected.")
        dataset_id = previous.get("dataset_id")
        if not dataset_id:
            data = next(
                (step["output"] for step in previous["result"]["steps"] if step["action"] == "data"),
                {},
            )
            dataset_id = (
                (data.get("selected") or {}).get("id")
                if any(step["action"] == "fit" for step in previous["result"]["steps"])
                else None
            )
        stored = previous["result"].get("research_log", {}).get("records", [])
        data = next((step["output"] for step in previous["result"]["steps"] if step["action"] == "data"), {})
        cached_search = _cached_dataset_search(previous["result"], data.get("candidates", []), stored)
    changes = {"execution_mode": value} if mode_edit else {"preferred_omp": value}
    proposal = previous["proposal"].model_copy(update={**changes, "amendment": True, "ambiguities": []})
    return proposal, dataset_id, cached_search


def _confirm_plan_data(previous, old_standard, data_confirm):
    plan_id, revision = data_confirm
    if (
        not old_standard
        or previous["id"] != plan_id
        or previous["revision"] != revision
        or previous.get("job_id")
        or previous.get("discarded")
        or previous["result"].get("review_stage") != "data"
        or not _public(previous)["ready"]
    ):
        raise ValueError("The current review stage has changed.")
    dataset_id = previous.get("dataset_id")
    old_result = previous["result"]
    candidates = next(
        (step["output"]["candidates"] for step in old_result["steps"] if step["action"] == "data"), []
    )
    cached_search = _cached_dataset_search(
        old_result, candidates, old_result.get("research_log", {}).get("records", [])
    )
    proposal = previous["proposal"].model_copy(update={"amendment": True, "ambiguities": []})
    return proposal, dataset_id, cached_search


def _edit_plan_reaction(previous, old_standard, reaction_edit):
    plan_id, revision, fields = reaction_edit
    if (
        not previous
        or previous["id"] != plan_id
        or previous["revision"] != revision
        or (previous.get("job_id") and not old_standard)
        or not _public(previous)["can_edit_reaction"]
    ):
        raise ValueError("The plan was changed, started or is no longer available.")
    if old_standard:
        proposal = Proposal(
            standard=True,
            amendment=True,
            raw_projectile=fields["projectile"],
            raw_target=fields["target"],
            execution_mode=previous["proposal"].execution_mode,
            **{k: fields[k] for k in ("channel", "energies", "frame")},
        )
    else:
        projectile, target = _name(fields["projectile"]), _name(fields["target"])
        if not projectile or not target or not fields["channel"] or not fields["energies"]:
            raise ValueError("Enter a valid projectile and target, for example p and Fe-56.")
        proposal = Proposal.model_validate(
            {**fields, "projectile": projectile, "target": target, "amendment": True}
        )
    dataset_id = previous.get("dataset_id")
    return proposal, dataset_id


def _amend_proposal(
    previous,
    proposal,
    continuation,
    old_standard,
    dataset_edit,
    reaction_edit,
    mode_edit,
    omp_edit,
    condition_reply,
):
    old = previous["proposal"].model_dump()
    updates = proposal.model_dump(exclude_defaults=True)
    for field in ("actions", "energies", "exclude"):
        if not updates.get(field):
            updates.pop(field, None)
    if continuation and set(proposal.actions) & {"calculate", "fit"}:
        inherited = [a for a in old["actions"] if a in {"data", "potential"}]
        updates["actions"] = list(dict.fromkeys([*inherited, *proposal.actions]))
    if continuation:
        updates.update(
            pause_after=proposal.pause_after,
            interpret_only=proposal.interpret_only,
            compare_omp=proposal.compare_omp,
            compare_solvers=proposal.compare_solvers,
        )
    updates["ambiguities"] = proposal.ambiguities
    if (
        dataset_edit is not None
        or reaction_edit is not None
        or (
            not omp_edit
            and not mode_edit
            and any(
                key in updates
                for key in (
                    "channel",
                    "energies",
                    "frame",
                    "omp_source",
                    "raw_target",
                    "raw_projectile",
                )
            )
        )
    ):
        updates["preferred_omp"] = None
    edits_conditions = (
        reaction_edit is not None
        or condition_reply is not None
        or bool(proposal.amendment and (proposal.projectile or proposal.target))
    )
    if edits_conditions:
        updates["amendment"] = False
    if reaction_edit is not None:
        updates.update(
            projectile=proposal.projectile,
            target=proposal.target,
            channel=proposal.channel,
            energies=proposal.energies,
            frame=proposal.frame,
        )
        if old_standard:
            updates.update(raw_projectile=proposal.raw_projectile, raw_target=proposal.raw_target)
    reaction_changed = any(
        key in updates and updates[key] != previous["result"].get(key)
        for key in ("projectile", "target", "channel")
    )
    if reaction_changed and edits_conditions:
        updates.update(products=[], use_workspace_potential=proposal.use_workspace_potential)
        requested_actions = updates.get("actions", old["actions"])
        if (
            "fit" in requested_actions
            and "data" not in requested_actions
            and "data" not in old["exclude"]
            and "data" not in proposal.exclude
        ):
            updates["actions"] = ["data", *requested_actions]
        if (
            old["use_workspace_potential"]
            and not proposal.use_workspace_potential
            and "potential" not in old["exclude"]
            and "potential" not in proposal.exclude
        ):
            updates["actions"] = list(dict.fromkeys(["potential", *updates.get("actions", old["actions"])]))
    if proposal.radius and proposal.radius == old["radius"] and old["radius_delta"] is not None:
        updates["radius_delta"] = old["radius_delta"] + proposal.radius_delta
    proposal = Proposal.model_validate({**old, **updates})
    proposal.actions = [a for a in proposal.actions if a not in proposal.exclude]
    return proposal, reaction_changed and edits_conditions


def _with_workspace_conditions(proposal, workspace_context, branches):
    if (
        proposal.use_workspace_potential
        and workspace_context
        and not branches
        and not proposal.interpret_only
    ):
        context_energy = workspace_context.get("energy_mev")
        context_frame = workspace_context.get("energy_frame")
        proposal = proposal.model_copy(
            update={
                "projectile": proposal.projectile or _name(workspace_context.get("projectile")),
                "target": proposal.target or _name(workspace_context.get("target")),
                "energies": proposal.energies
                or (
                    [float(context_energy)]
                    if isinstance(context_energy, (int, float))
                    and isfinite(context_energy)
                    and context_energy > 0
                    else []
                ),
                "frame": proposal.frame
                or (
                    context_frame
                    if isinstance(context_frame, str) and context_frame in {"lab", "cm", "per_nucleon"}
                    else None
                ),
            }
        )
    return proposal


def prepare(
    scope,
    query,
    use_llm,
    workspace=None,
    dataset_id=None,
    workspace_context=None,
    fit_preferences=None,
    *,
    reaction_edit=None,
    dataset_edit=None,
    mode_edit=None,
    omp_edit=None,
    data_confirm=None,
):
    clauses = [part.strip() for part in re.split(r"[;\n]+", query) if part.strip()]
    branches = [_parse(part, False) for part in clauses] if 1 < len(clauses) <= 4 else []
    branches = (
        branches
        if branches
        and all(
            item
            and item.target
            and (item.projectile or item.channel in {"alpha", "beta", "ec"})
            and not item.amendment
            for item in branches
        )
        else []
    )
    condition_reply = (
        _condition_reply(query) if not branches and reaction_edit is None and dataset_edit is None else None
    )
    with _LOCK:
        active = _load_plan(scope, _latest(scope))
        active_standard = bool(active and active["proposal"].standard)
    short = _standard_proposal(query, active_standard) if not branches and reaction_edit is None else None
    proposal = branches[0] if branches else short or condition_reply or _parse(query, use_llm)
    cached_search = None
    with _LOCK:
        _prune()
        if scope in _RETIRED:
            raise ValueError("Conversation is closed.")
        previous = _load_plan(scope, _latest(scope))
        old_standard = previous and previous["proposal"].standard
        short = _standard_proposal(query, old_standard) if not branches and reaction_edit is None else None
        if short is not None:
            proposal = short
            condition_reply = None
        elif old_standard and condition_reply:
            fields = {
                f"raw_{role}": getattr(condition_reply, role)
                for role in ("projectile", "target")
                if getattr(condition_reply, role)
            }
            proposal = condition_reply.model_copy(update={"standard": True, **fields})
            condition_reply = None
        if dataset_edit is not None:
            proposal, dataset_id, fit_preferences, cached_search = _select_plan_dataset(
                previous, dataset_edit
            )
        if mode_edit is not None or omp_edit is not None:
            proposal, dataset_id, cached_search = _edit_review_choice(
                scope, previous, old_standard, mode_edit, omp_edit, dataset_id, cached_search
            )
        if data_confirm is not None:
            proposal, dataset_id, cached_search = _confirm_plan_data(previous, old_standard, data_confirm)
        if reaction_edit is not None:
            proposal, dataset_id = _edit_plan_reaction(previous, old_standard, reaction_edit)
        elif condition_reply and (
            not previous or not (_public(previous)["can_edit_reaction"] or previous.get("multiple"))
        ):
            return None
        attached = (
            next(
                (
                    frame
                    for frame in previous["result"].get("datasets", {}).values()
                    if frame.get("id") == dataset_id
                ),
                None,
            )
            if previous and dataset_id
            else None
        )
        if proposal is None:
            nucleus = _name(query.strip().rstrip(".!?"))
            prior = previous["proposal"] if previous else None
            if (
                nucleus
                and prior
                and not prior.target
                and prior.channel in {"alpha", "beta"}
                and "calculate" in prior.actions
            ):
                proposal = prior.model_copy(update={"target": nucleus})
            else:
                return None
        old_revision = previous["revision"] if previous else 0
        continuation = (
            not proposal.channel
            and not proposal.projectile
            and not proposal.target
            and bool(proposal.actions)
            and set(proposal.actions) <= {"calculate", "fit", "data", "potential"}
        )
        if previous and (proposal.amendment or continuation) and previous.get("multiple"):
            proposal.ambiguities.append(
                "The previous plan contains several reactions. Specify a reaction and the requested actions."
            )
        revision_of_previous = (
            (proposal.amendment or continuation) and previous and not previous.get("multiple")
        )
        if revision_of_previous:
            proposal, reset_dataset = _amend_proposal(
                previous,
                proposal,
                continuation,
                old_standard,
                dataset_edit,
                reaction_edit,
                mode_edit,
                omp_edit,
                condition_reply,
            )
            if reset_dataset:
                dataset_id = attached = None
            workspace = previous["workspace"] if workspace is None else workspace
            fit_preferences = {**previous.get("fit_preferences", {}), **(fit_preferences or {})}
        proposal = _with_workspace_conditions(proposal, workspace_context, branches)
    suggestions = _standard_participants(proposal)
    if sum(len(item.energies) for item in (branches or [proposal]) if "data" in item.actions) > 3:
        proposal.ambiguities.append("Split the request into plans with at most three experimental searches.")
        result = {
            "actions": proposal.actions,
            "projectile": proposal.projectile,
            "target": proposal.target,
            "energies": proposal.energies,
            "frame": proposal.frame or "lab",
            "issues": proposal.ambiguities,
            "warnings": [],
            "steps": [],
        }
        branches = []
    else:
        data_only = (
            proposal.standard
            and proposal.execution_mode == "semi_automatic"
            and proposal.channel == "elastic"
            and not data_confirm
            and not omp_edit
        )
        planned = proposal.model_copy(update={"actions": ["data"]}) if data_only else proposal
        result = (
            _build(planned, workspace, dataset_id, attached, cached_search=cached_search)
            if cached_search is not None
            else _build(planned, workspace, dataset_id, attached)
        )
    if proposal.standard:
        review_stage = (
            "mode"
            if not proposal.execution_mode
            else "potential"
            if omp_edit or data_confirm
            else "data"
            if proposal.execution_mode == "semi_automatic" and proposal.channel == "elastic"
            else None
        )
        result.update(
            standard=True,
            participant_suggestions=suggestions,
            execution_mode=proposal.execution_mode,
            review_stage=review_stage,
        )
        if proposal.execution_mode == "semi_automatic":
            for step in result["steps"]:
                if step["action"] == "potential" and step.get("output", {}).get("id"):
                    output = step["output"]
                    output["options"] = output.get("shortlist") or [
                        {"id": output["id"], "name": output["name"]},
                        *output.get("alternatives", []),
                    ]
                    output["parameters"] = {
                        key: value
                        for key, value in next(
                            (
                                row["input"]
                                for row in result["steps"]
                                if row["action"] == "calculate" and row["energy"] == step["energy"]
                            ),
                            {},
                        ).items()
                        if key in {"v0", "w0", "r0", "a", "surface_w0"}
                    }
    result = _merge_branches(result, branches, workspace, dataset_id, attached)
    fit_preferences = {"fit_engine": "nrv_ai"} if proposal.standard else (fit_preferences or {})
    _apply_fit_preferences(result, fit_preferences)
    with _LOCK:
        _prune()
        if scope in _RETIRED or _latest(scope) != (previous["id"] if previous else None):
            raise ValueError("Conversation or plan changed while preparing.")
        if dataset_edit is not None and result["issues"]:
            raise ValueError(result["issues"][0])
        if omp_edit and (
            result["issues"] or (dataset_id and not any(step["action"] == "fit" for step in result["steps"]))
        ):
            raise ValueError("This potential could not be prepared for the selected conditions.")
        if reaction_edit is not None and previous.get("job_id") and not old_standard:
            raise ValueError("The plan was started while its changes were being prepared.")
        if previous and previous["revision"] != old_revision:
            raise ValueError("Plan changed while preparing.")
        if len(_PLANS) >= _MAX_PLANS:
            raise ValueError("Plan storage is busy. Try again later.")
        record = {
            "id": token_urlsafe(18),
            "scope": scope,
            "revision": old_revision + 1,
            "result": result,
            "proposal": proposal,
            "workspace": workspace,
            "multiple": bool(branches),
            "fit_preferences": fit_preferences,
            "dataset_id": dataset_id,
            "revises": previous["id"] if revision_of_previous else None,
            "expires": monotonic() + _TTL,
        }
        _save_plan(record, latest=True)
        _PLANS[record["id"]] = record
        _LATEST[scope] = record["id"]
        return _public(record)


def close(scope):
    with _LOCK:
        _prune()
        if scope not in _RETIRED and len(_RETIRED) >= 1024:
            raise ValueError("Conversation storage is busy.")
        _RETIRED[scope] = monotonic() + _TTL
        hub_plan_store.write(_scope_key(scope), "latest", {"closed": True})
        _LATEST.pop(scope, None)


def plan_dataset(scope, plan_id, key):
    with _LOCK:
        _prune()
        _latest(scope)
        record = _load_plan(scope, plan_id)
        if not record or record["scope"] != scope or scope in _RETIRED:
            return None
        return record["result"].get("datasets", {}).get(key)


def saved_plan_dataset(scope, plan_id, revision, job_id, key):
    from app.services.job_queue import get_job

    if not re.fullmatch(r"JOB-HUB-(?:STANDARD-)?[a-f0-9]{24}", job_id):
        return None
    with _LOCK:
        _latest(scope)
        if scope in _RETIRED:
            return None
    job = get_job(job_id) or {}
    payload = job.get("payload") or {}
    if (payload.get("owner"), payload.get("plan_id"), payload.get("revision")) != (
        _scope_key(scope),
        plan_id,
        revision,
    ):
        return None
    return payload.get("datasets", {}).get(key)


def discard(scope, plan_id, revision):
    with _LOCK:
        _latest(scope)
        record = _load_plan(scope, plan_id)
        if not record or scope in _RETIRED or record["revision"] != revision or record.get("job_id"):
            raise ValueError("Plan is unavailable or already started.")
        record["discarded"] = True
        _save_plan(record)
        if _LATEST.get(scope) == plan_id:
            del _LATEST[scope]
            hub_plan_store.write(_scope_key(scope), "latest", {})


def confirm(scope, plan_id, revision, *, stage=None):
    from app.services.job_queue import submit

    if stage == "data":
        return prepare(scope, "", False, data_confirm=(plan_id, revision))
    with _LOCK:
        _prune()
        _latest(scope)
        record = _load_plan(scope, plan_id)
        if not record or record["scope"] != scope:
            raise ValueError("Unknown or expired plan.")
        if (
            scope in _RETIRED
            or record.get("discarded")
            or record["revision"] != revision
            or (not record.get("job_id") and _LATEST.get(scope) != plan_id)
        ):
            raise ValueError("Plan was changed or closed.")
        if not _public(record)["ready"]:
            raise ValueError("Plan requires clarification or has no calculation.")
        semi = record["result"].get("execution_mode") == "semi_automatic"
        if semi:
            if (
                stage == "potential"
                and record.get("job_id")
                and record["result"]["review_stage"] in {"baseline", "complete"}
            ):
                return _public(record)
            if stage != "potential" or record["result"]["review_stage"] != "potential":
                raise ValueError("Confirm the active review stage before continuing.")
        elif stage is not None:
            raise ValueError("This plan runs automatically after confirmation.")
        if not record.get("job_id"):
            work = [dict(step) for step in record["result"]["steps"] if "input" in step]
            for step in work:
                if not step.get("pause_after"):
                    continue
                branch = (step.get("branch"), step.get("energy"))
                fit = next(
                    (
                        row
                        for row in work
                        if row["action"] == "fit" and (row.get("branch"), row.get("energy")) == branch
                    ),
                    None,
                )
                data = next(
                    (
                        row
                        for row in record["result"]["steps"]
                        if row["action"] == "data" and (row.get("branch"), row.get("energy")) == branch
                    ),
                    None,
                )
                dataset_key = (fit or {}).get("dataset_key") or (
                    (data or {}).get("output", {}).get("selected") or {}
                ).get("dataset_key")
                step["workspace_dataset"] = record["result"].get("datasets", {}).get(dataset_key)
            for step in work:
                if step["action"] in {"calculate", "fit", "omp_screen"}:
                    _validate_optical(step["input"])
            key = sha256(f"{scope}:{plan_id}:{revision}".encode()).hexdigest()[:24]
            payload = {
                "steps": work,
                "owner": _scope_key(scope),
                "plan_id": plan_id,
                "revision": revision,
                "datasets": record["result"].get("datasets", {}),
            }
            if record["proposal"].standard:
                for step in work:
                    step["standard"] = True
                payload.update(standard=True, research_log=record["result"].get("research_log"))
            if semi:
                for step in work:
                    ref = step.get("output") or {}
                    candidate = ref.get("id")
                    if not candidate:
                        candidate = next(
                            (
                                row["output"]["id"]
                                for row in record["result"]["steps"]
                                if row["action"] == "potential" and row["energy"] == step["energy"]
                            ),
                            None,
                        )
                    if candidate and step.get("adaptive"):
                        step["resume_controls"] = {"candidate_id": candidate, "candidate_limit": 1}
                remaining = [step for step in work if step["action"] == "fit"]
                payload["steps"] = [step for step in work if step["action"] == "calculate"]
                payload["remaining_steps"] = remaining
                payload["checkpoint"] = "baseline" if remaining else None
            record["job_id"] = submit("hub_plan", payload, "NRV chat plan", idempotency_key=key)["id"]
            if semi:
                record["result"]["review_stage"] = "baseline" if remaining else "complete"
            _save_plan(record)
        return _public(record)


def continue_standard(scope, plan_id, revision, job_id):
    from app.services.job_queue import submit

    with _LOCK:
        _prune()
        latest = _latest(scope)
        if scope in _RETIRED or (latest and latest != plan_id):
            raise ValueError("Plan was changed or closed.")
        job = standard_job(scope, plan_id, revision, job_id)
        payload = job.get("payload") or {}
        previous = (job.get("result") or {}).get("steps") or []
        if (
            job.get("status") != "completed"
            or not payload.get("remaining_steps")
            or payload.get("checkpoint") != "baseline"
        ):
            raise ValueError("The baseline must be ready before starting the fit.")
        if any(row["status"] != "completed" for row in previous):
            raise ValueError("The baseline failed. Revise its conditions before starting the fit.")
        key = sha256(f"{scope}:{plan_id}:{revision}:{job_id}:fit".encode()).hexdigest()[:24]
        fit = {
            **payload,
            "steps": payload["remaining_steps"],
            "prior_results": previous,
            "remaining_steps": [],
            "checkpoint": None,
        }
        started = submit("hub_plan", fit, "NRV chat plan", idempotency_key=key)
        if latest:
            record = _load_plan(scope, latest)
            record["job_id"] = started["id"]
            record["result"]["review_stage"] = "complete"
            _save_plan(record)
        return {"job_id": started["id"], "review_stage": "complete"}


def _scope_key(scope):
    return sha256(f"{scope[0]}:{scope[1]}".encode()).hexdigest()


_RESUME_CONTROLS = frozenset(
    {
        "source_mode",
        "candidate_id",
        "solver_mode",
        "candidate_limit",
        "fit_engine",
        "legacy_fit_steps",
        "legacy_fit_accuracy",
        *FIT_FIELDS,
        "fit_max_steps",
        "fit_stop_relative",
        "max_parameter_change",
        "fit_parameter_sets",
        "limit_parameter_drift",
        "agent_parameter_control",
    }
)


def resume(scope, job_id, workflow_id, interventions=None, stage=None):
    from app.services.job_queue import get_job, submit
    from app.services.workflow_store import WorkflowStateError, load_workflow
    from app.api.schemas import OpticalWorkflowRequest

    with _LOCK:
        _prune()
        job = get_job(job_id)
        if (
            scope in _RETIRED
            or not job
            or job.get("kind") != "hub_plan"
            or job.get("status") != "completed"
            or (job.get("payload") or {}).get("owner") != _scope_key(scope)
        ):
            if SERVER:
                from fastapi import HTTPException

                raise HTTPException(404, "Not found")
            raise ValueError("No paused calculation in this conversation.")
        previous_steps = job["payload"]["steps"]
        for index, row in enumerate(job["result"]["steps"]):
            if row.get("status") != "paused" or row.get("workflow_id") != workflow_id:
                continue
            first = dict(previous_steps[index], workflow_id=workflow_id)
            first.pop("pause_after", None)
            remaining = [
                step
                for step in previous_steps[index + 1 :]
                if (step.get("branch"), step.get("energy")) == (first.get("branch"), first.get("energy"))
            ]
            prior = [
                step
                for step in job["result"]["steps"][:index]
                if step.get("status") == "completed"
                and (step.get("branch"), step.get("energy")) == (first.get("branch"), first.get("energy"))
            ]
            try:
                saved = load_workflow(workflow_id)
            except WorkflowStateError as exc:
                raise ValueError("The saved workflow is unavailable.") from exc
            trace = next((node for node in saved["execution_trace"] if node["id"] == stage), {})
            if stage:
                if not trace:
                    raise ValueError("The requested stage is unavailable at this checkpoint.")
                first["resume_from_stage"] = stage
            if interventions:
                allowed = _RESUME_CONTROLS.intersection(trace.get("editable_fields") or [])
                if not set(interventions) <= allowed:
                    raise ValueError("The requested changes are unavailable at this checkpoint.")
                if (first.get("adaptive") or {}).get("source") in {"ripl", "formula"} and {
                    "source_mode",
                    "candidate_id",
                } & interventions.keys():
                    raise ValueError("Changing a confirmed OMP source requires a new plan.")
                validated = OpticalWorkflowRequest.model_validate({**saved["inputs"], **interventions})
                first["interventions"] = validated.model_dump(include=set(interventions))
                # На следующую энергию переносим настройки подбора, сохраняя подтверждённый набор данных
                controls = {
                    key: value for key, value in first["interventions"].items() if key != "candidate_id"
                }
                remaining = [{**step, "resume_controls": controls} for step in remaining]
            key = sha256(f"{_scope_key(scope)}:{job_id}:{workflow_id}".encode()).hexdigest()[:24]
            while True:
                attempt = get_job(f"JOB-HUB-{key}")
                if not attempt or attempt["status"] not in {"failed", "cancelled"}:
                    break
                key = sha256(f"{key}:retry".encode()).hexdigest()[:24]
            started = submit(
                "hub_plan",
                {"steps": [first, *remaining], "owner": _scope_key(scope), "prior_results": prior},
                "NRV chat continuation",
                idempotency_key=key,
            )
            return {
                "job_id": started["id"],
                "workflow_id": workflow_id,
                "dataset": first.get("workspace_dataset"),
            }
        raise ValueError("No matching paused workflow.")


class StandardResearchFailure(ValueError):
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


class OpticalStepFailure(ValueError):
    def __init__(self, message, output):
        super().__init__(message)
        self.output = output


def execute(payload, ctx):
    results = []
    failed = set()
    paused = set()
    steps = payload["steps"]
    for index, step in enumerate(steps):
        ctx.check()
        action = step["action"]
        key = (step.get("branch", 1), step.get("energy"))
        progress = 100 * index / len(steps)
        ctx.update(progress, "baseline" if action == "calculate" else action, f"NRV · {action}")
        if key in paused:
            results.append({"action": action, "status": "pending"})
            continue
        if action == "fit" and key in failed and not payload.get("standard"):
            results.append({"action": action, "status": "skipped", "error": "Baseline calculation failed."})
            continue
        try:
            if step.get("compare_solvers"):
                output = _run_solver_comparison(step, ctx, progress, 100 / len(steps))
            elif step.get("adaptive"):
                output = _run_adaptive_step(step, ctx, progress, 100 / len(steps))
                if output.get("paused_after"):
                    paused.add(key)
                    results.append(
                        {
                            "action": action,
                            "status": "paused",
                            "workflow_id": output["workflow_id"],
                            "paused_after": output["paused_after"],
                            "result": output.get("calculation"),
                            "trace": output["trace"],
                        }
                    )
                    continue
            else:
                output = _execute_step(action, step["input"])
                if action == "fit" and not output.get("fit"):
                    raise ValueError(
                        "The solver returned no fit result for the confirmed experimental dataset."
                    )
        except InterruptedError:
            raise
        except Exception as exc:
            if action == "calculate":
                failed.add(key)
            row = {"action": action, "status": "failed", "error": str(exc)[:400]}
            if isinstance(exc, OpticalStepFailure):
                row["result"] = exc.output
            results.append(row)
        else:
            results.append({"action": action, "status": "completed", "result": output})
    prior = payload.get("prior_results") or []
    for step, result in zip(steps, results):
        result.update({key: step[key] for key in ("branch", "energy") if key in step})
    output = {
        "steps": [*prior, *results],
        "partial": any(item["status"] in {"failed", "skipped"} for item in results),
    }
    if payload.get("standard"):
        output["variants"] = _variant_index(output["steps"])
        if payload.get("research_log"):
            output["research_log"] = research_journal.completed(
                payload, output["steps"], output["variants"], getattr(ctx, "job_id", None)
            )
    if not prior and all(item["status"] not in {"completed", "paused"} for item in results):
        failure = "; ".join(item.get("error", item["status"]) for item in results)
        if output.get("research_log"):
            raise StandardResearchFailure(failure, output)
        raise ValueError(failure)
    return output


def _variant_reason(reason):
    if not reason:
        return None
    lines = str(reason).splitlines()
    if "validation error" in lines[0].lower():
        problems = []
        for index, line in enumerate(lines[1:], 1):
            if "[type=" not in line:
                continue
            field = lines[index - 1].strip()
            detail = line.strip().split(" [type=", 1)[0].removeprefix("Value error, ")
            problems.append(f"{field}: {detail}")
        if problems:
            return " / ".join(problems)[:260]
    return lines[0][:260]


def _variant_index(steps):
    from app.services.omp_screening import SCOPE_FIELDS

    variants = []
    for step_index, step in enumerate(steps):
        result = step.get("result") or {}
        decision = result.get("physical_fit_decision") or {}
        recommended_attempt = decision.get("attempt_id")
        omp_decision = result.get("physical_omp_decision") or {}
        baseline_id = omp_decision.get("candidate_id") or (result.get("omp_selection") or {}).get(
            "candidate_id"
        )
        finalists = {row["attempt_id"]: row for row in decision.get("finalists", [])}
        for kind, key in (("omp", "omp_trials"), ("fit", "adaptive_fit_trials")):
            for index, trial in enumerate(result.get(key) or []):
                attempt = trial.get("attempt_id")
                selection = trial.get("omp_selection") or {}
                calculation = trial.get("calculation") or {}
                audit = finalists.get(attempt, {}) if kind == "fit" else {}
                recommended = (
                    recommended_attempt is not None and recommended_attempt == attempt
                    if kind == "fit"
                    else trial.get("candidate_id") == baseline_id
                )
                if kind == "fit" and recommended:
                    calculation = result
                input_values = calculation.get("input") or result.get("input") or {}
                comparison = trial.get("comparison") or {}
                quality = (
                    audit.get("quality")
                    or (trial.get("after_quality") if kind == "fit" else trial.get("quality"))
                    or {}
                )
                has_curve = bool(
                    (calculation.get("series") or {}).get(
                        "calculated_after" if kind == "fit" else "calculated_before"
                    )
                )
                status = (
                    "failed"
                    if trial.get("error") and not has_curve
                    else "available"
                    if kind == "omp"
                    else "accepted"
                    if recommended
                    else audit.get("status") or ("not_verified" if comparison.get("accepted") else "rejected")
                )
                variants.append(
                    {
                        "id": f"{step_index}:{kind}:{index}",
                        "step": step_index,
                        "kind": kind,
                        "action": step["action"],
                        "name": selection.get("name") or trial.get("candidate_id"),
                        "candidate_id": trial.get("candidate_id"),
                        "attempt_id": attempt,
                        "source": selection.get("source"),
                        "energy": input_values.get("energy_mev"),
                        "frame": input_values.get("energy_frame"),
                        "observable": (calculation.get("series") or {}).get("observable"),
                        "recommended": recommended,
                        "has_curve": has_curve,
                        "chi2": quality.get("chi2_per_point"),
                        "status": status,
                        "reason": _variant_reason(
                            trial.get("error")
                            or audit.get("error")
                            or (audit.get("comparison") or {}).get("reason")
                            or comparison.get("reason")
                        ),
                        "scope": research_journal.fields(
                            trial.get("applicability") or selection.get("scope") or {}, SCOPE_FIELDS
                        ),
                        "failure_code": trial.get("failure_code"),
                        "reused_calculation_from": trial.get("reused_calculation_from"),
                        "parameters": trial.get("free_parameters") or trial.get("selected_parameters") or [],
                        "selection_reason": omp_decision.get("reason")
                        if kind == "omp" and recommended
                        else None,
                        "selection_usable": omp_decision.get("usable")
                        if kind == "omp" and recommended
                        else None,
                        "starting_only": omp_decision.get("starting_only")
                        if kind == "omp" and recommended
                        else None,
                    }
                )
    curve_ids = {
        (row["step"], row["candidate_id"]): row["id"]
        for row in variants
        if row["kind"] == "omp" and row["has_curve"]
    }
    for row in variants:
        if row["kind"] == "omp" and row["has_curve"]:
            origin = row.get("reused_calculation_from")
            row["curve_id"] = curve_ids.get((row["step"], origin), row["id"]) if origin else row["id"]
    return variants


def standard_job(scope, plan_id, revision, job_id, *, summary=False):
    from app.services.job_queue import STANDARD_JOB_PREFIX, _read_summary, get_job

    if not job_id.startswith(STANDARD_JOB_PREFIX) or not re.fullmatch(
        r"[a-f0-9]{24}", job_id.removeprefix(STANDARD_JOB_PREFIX)
    ):
        raise ValueError("Job is unavailable in this conversation.")
    record = _read_summary(job_id) or get_job(job_id)
    if (
        not record
        or record.get("hub_owner") != _scope_key(scope)
        or record.get("hub_plan_id") != plan_id
        or record.get("hub_revision") != revision
    ):
        raise ValueError("Job is unavailable in this conversation.")
    if not summary and record["status"] in {"completed", "failed"}:
        job = get_job(job_id)
        if job and job.get("result"):
            return job
    return {k: record.get(k) for k in ("id", "status", "stage", "progress", "error", "message")}


def research_context(scope, context):
    from app.services.job_queue import list_jobs

    owner = _scope_key(scope)
    completed = next(
        (job for job in list_jobs(1, standard_owner=owner) if job["status"] == "completed"), None
    )
    evidence = _research_evidence(completed["id"]) if completed else None
    with _LOCK:
        active = _load_plan(scope, _latest(scope))
    if evidence:
        evidence = dict(evidence)
        if active and active["proposal"].standard and active.get("job_id") != completed["id"]:
            evidence["current_study"] = "pending" if active.get("job_id") else "draft"
        reference = context.get("standard_run") or {}
        if (
            isinstance(reference, dict)
            and reference.get("job_id") == completed["id"]
            and reference.get("plan_id") == completed.get("hub_plan_id")
            and reference.get("revision") == completed.get("hub_revision")
        ):
            variant = next(
                (row for row in evidence.get("variants", []) if row["id"] == reference.get("variant_id")),
                None,
            )
            if variant is not None:
                evidence["working_variant"] = variant
        return evidence
    if active and active["proposal"].standard:
        return {"state": "pending" if active.get("job_id") else "draft"}
    return None


@lru_cache(maxsize=0 if SERVER else 32)
def _research_evidence(job_id):
    from app.services.job_queue import get_job

    job = get_job(job_id)
    if not job or not isinstance(job.get("result"), dict):
        return None
    try:
        return _read_research_evidence(job_id, job)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None


def _read_research_evidence(job_id, job):
    result = job["result"]
    steps = {step["action"]: step for step in result["steps"]}
    baseline = steps.get("calculate", {}).get("result") or {}
    fitted = steps.get("fit", {}).get("result") or {}
    physical = fitted.get("physical_fit_decision") or {}
    selection = fitted.get("physical_omp_decision") or baseline.get("physical_omp_decision") or {}
    fit = fitted.get("fit") or {}
    initial = baseline.get("input") or (job["payload"]["steps"][0].get("input") or {})
    fit_input = fitted.get("input") or {}
    dataset_id = fit_input.get("dataset_frame_id") or initial.get("dataset_frame_id")
    dataset = next(
        (row for row in job["payload"].get("datasets", {}).values() if row.get("id") == dataset_id), {}
    )
    explanation = physical.get("explanation") or {}
    measurement = {
        key: dataset.get(key)
        for key in ("source", "source_id", "energy_mev", "energy_frame", "observable", "y_unit")
    }
    measurement["points"] = len(dataset.get("points") or [])
    variants = []
    for row in result.get("variants", []):
        if not row.get("has_curve"):
            continue
        variant = {
            key: row.get(key)
            for key in (
                "id",
                "name",
                "kind",
                "energy",
                "frame",
                "attempt_id",
                "chi2",
                "recommended",
                "status",
            )
        }
        if row["kind"] == "fit":
            index = int(row["id"].rsplit(":", 1)[1])
            trial = result["steps"][row["step"]]["result"]["adaptive_fit_trials"][index]
            variant["parameters"] = ((trial.get("calculation") or {}).get("fit") or {}).get("parameters")
        variants.append(variant)
    return {
        "state": "completed",
        "job_id": job_id,
        "reaction": {
            key: initial.get(key)
            for key in ("projectile", "target", "energy_mev", "energy_frame", "solver_mode")
        },
        "dataset": measurement if dataset else None,
        "baseline_omp": (baseline.get("omp_selection") or {}).get("name"),
        "fit_omp": (fitted.get("omp_selection") or {}).get("name"),
        "omp_reason": selection.get("reason"),
        "fit_status": (
            "fit_pending_review"
            if job["payload"].get("checkpoint") == "baseline"
            else physical.get("status") or steps.get("fit", {}).get("status") or "fit_skipped"
        ),
        "fit_reason": physical.get("reason") or steps.get("fit", {}).get("error"),
        "baseline_chi2_per_point": (
            physical.get("baseline_quality") or baseline.get("quality_before") or {}
        ).get("chi2_per_point"),
        "fit_chi2_per_point": (fitted.get("quality_after") or {}).get("chi2_per_point"),
        "fit_parameters": fit.get("parameters"),
        "starting_parameters": fit.get("starting_parameters"),
        "recommended_attempt": physical.get("attempt_id"),
        "attribution": explanation.get("status"),
        "confirmed_parameters": [row.get("parameter") for row in explanation.get("confirmed") or []],
        "variants": variants,
    }


def standard_result(job):
    if not job.get("result"):
        return job
    result = job["result"]
    keys = (
        "input",
        "fit",
        "physical_fit_decision",
        "physical_omp_decision",
        "omp_selection",
        "omp_comparison",
    )
    report = []
    for step in result["steps"]:
        calc = step.get("result") or {}
        compact = {k: calc[k] for k in keys if k in calc}
        if "input" in compact:
            compact["input"] = {k: v for k, v in compact["input"].items() if k != "experimental_points"}
        if "physical_fit_decision" in compact:
            explanation = compact["physical_fit_decision"].get("explanation") or {}
            compact["physical_fit_decision"] = {
                k: v
                for k, v in compact["physical_fit_decision"].items()
                if k in {"status", "reason", "baseline_quality"}
            }
            if explanation:
                compact["physical_fit_decision"]["explanation"] = {
                    k: explanation[k] for k in ("status", "confirmed") if k in explanation
                }
        if "physical_omp_decision" in compact and compact["physical_omp_decision"]:
            compact["physical_omp_decision"] = {
                k: v
                for k, v in compact["physical_omp_decision"].items()
                if k in {"source", "candidate_id", "reason", "usable"}
            }
        if "fit" in compact:
            compact["fit"] = {
                k: v
                for k, v in compact["fit"].items()
                if k
                in {"accepted", "success", "parameters", "starting_parameters", "quality_decision", "message"}
            }
        if compact:
            compact["series"] = (
                {"calculated_before": [True]} if (calc.get("series") or {}).get("calculated_before") else {}
            )
        report.append({**{k: v for k, v in step.items() if k != "result"}, "result": compact or None})
    return {
        "id": job["id"],
        "status": job["status"],
        "variants": result.get("variants", []),
        "report": report,
        "partial": result.get("partial", False),
        "checkpoint": (job.get("payload") or {}).get("checkpoint"),
    }


def standard_variant(job, variant_id, *, curve_only=False):
    if job["status"] != "completed":
        raise ValueError("Results are not available yet.")
    row = next(
        (row for row in job["result"]["variants"] if row["id"] == variant_id and row["has_curve"]), None
    )
    if not row:
        raise ValueError("This variant has no saved curve.")
    result = job["result"]["steps"][row["step"]]["result"]
    _, kind, index = variant_id.split(":")
    trial = result["omp_trials" if kind == "omp" else "adaptive_fit_trials"][int(index)]
    calc = result if kind == "fit" and row["recommended"] else trial["calculation"]
    if curve_only:
        keys = (
            "angles_deg",
            "calculated_before",
            "calculated_after",
            "experimental_angles_deg",
            "experimental",
            "experimental_uncertainty",
            "observable",
        )
        conditions = ("projectile", "target", "energy_mev", "energy_frame", "solver_mode", "dataset_frame_id")
        return {
            "series": {key: calc["series"][key] for key in keys if key in calc["series"]},
            "input": {key: calc["input"][key] for key in conditions if key in calc["input"]},
            "parameters": (calc.get("fit") or {}).get("parameters"),
            "starting_parameters": (calc.get("fit") or {}).get("starting_parameters")
            or trial.get("starting_parameters"),
        }
    calc = {k: v for k, v in calc.items() if k not in {"omp_trials", "adaptive_fit_trials"}}
    if kind == "fit" and not row["recommended"]:
        calc["fit"] = {
            **(calc.get("fit") or {}),
            "accepted": row["status"] == "accepted",
            "quality_decision": {"reason": row["reason"]},
        }
        calc["adaptive_final_parameters"] = trial.get("fitted_parameters") or calc["fit"].get("parameters")
    dataset_id = calc["input"].get("dataset_frame_id")
    dataset = next(
        (value for value in job["payload"]["datasets"].values() if value.get("id") == dataset_id), None
    )
    return {"calculation": calc, "dataset": dataset}


def variant_reference(scope, query, context):
    match = re.fullmatch(
        r"\s*(?:покажи|выбери|show|select)\s+(?:(\w+)\s+)?(потенциал|омп|omp|potential|попытку|attempt)(?:\s+(\d+))?\s*[.!]?\s*",
        query,
        re.I,
    )
    if not match:
        return None
    if not context.get("standard_run"):
        return {} if context.get("standard_draft") else None
    ordinal, subject, number = match.groups()
    orders = {
        "первый": 1,
        "первую": 1,
        "второй": 2,
        "вторую": 2,
        "третий": 3,
        "третью": 3,
        "first": 1,
        "second": 2,
        "third": 3,
    }
    rank = int(number) if number else orders.get((ordinal or "").lower())
    ref = context["standard_run"]
    try:
        job = standard_job(scope, ref["plan_id"], ref["revision"], ref["job_id"])
        if job["status"] != "completed" or not rank or rank < 1:
            return {}
        kind = "fit" if subject.lower() in {"попытку", "attempt"} else "omp"
        rows = [
            row
            for row in job["result"]["variants"]
            if row["kind"] == kind and (kind == "fit" or row["action"] != "fit")
        ]
        if rank > len(rows):
            return {}
        variant = rows[rank - 1]
        if not variant["has_curve"]:
            return {"job_id": job["id"], "failure": variant["reason"] or "No saved curve."}
        return {"job_id": job["id"], "variant_id": variant["id"]}
    except (ValueError, KeyError, TypeError):
        return {}


def _run_adaptive_step(step, ctx, progress, span):
    from app.services.adaptive_optical_workflow import ConfirmedOpticalInputs, run_adaptive_optical_workflow

    values = step["input"]
    options = step["adaptive"]
    fit = step["action"] == "fit"
    resumable = bool(step.get("pause_after") or step.get("workflow_id"))
    controls = step.get("resume_controls") or {}
    dataset_id = values.get("dataset_frame_id")
    dataset = None
    if dataset_id and values.get("experimental_points"):
        dataset = {
            "id": dataset_id,
            "points": values["experimental_points"],
            "angle_frame": values["experimental_angle_frame"],
            "value_frame": values["experimental_value_frame"],
            "observable": values["experimental_observable"],
            "energy_mev": values["energy_mev"],
            "energy_frame": values["energy_frame"],
        }

    def update(event):
        ctx.check()
        percentage = progress + span * event["progress"] / 100
        ctx.update(percentage, event["stage"], event["message"])

    arguments = dict(
        projectile=values["projectile"],
        target=values["target"],
        energy_mev=values["energy_mev"],
        energy_frame=values["energy_frame"],
        solver_mode=values["solver_mode"],
        source_mode=options.get("source", "auto") if options["omp"] else "manual",
        candidate_limit=8,
    )
    if (fit or step.get("standard")) and not step.get("workflow_id"):
        if not step.get("standard"):
            arguments.update({k: values[k] for k in FIT_FIELDS if values.get(k) is not None})
        arguments.update(
            fit_engine="nrv_ai" if step.get("standard") else values.get("fit_engine", "nrv_ai"),
            legacy_fit_steps=values.get("legacy_fit_steps"),
            legacy_fit_accuracy=values.get("legacy_fit_accuracy"),
        )
    arguments.update(controls)
    workflow = run_adaptive_optical_workflow(
        **arguments,
        dataset_id=dataset_id,
        confirmed=ConfirmedOpticalInputs(
            dataset,
            options.get("energy_lab"),
            options.get("radius_change"),
            resumable,
            options.get("shortlist"),
        ),
        manual_parameters=values,
        auto_fit=fit,
        save_state=resumable,
        stop_after_stage=step.get("pause_after"),
        workflow_id=step.get("workflow_id"),
        resume=bool(step.get("workflow_id")),
        interventions=step.get("interventions"),
        resume_from_stage=step.get("resume_from_stage"),
        progress_callback=update,
        cancel_callback=ctx.cancelled,
    )
    paused = workflow["status"] == "paused"
    if paused and workflow["paused_after"] != "fit":
        return {
            "workflow_id": workflow["workflow_id"],
            "paused_after": workflow["paused_after"],
            "calculation": workflow.get("provisional_calculation"),
            "trace": _adaptive_trace(workflow),
        }
    artifacts = workflow.get("artifacts") or {}
    omp_stage = artifacts.get("global_omp") or {}
    baseline_trials = workflow.get("screening") or (artifacts.get("baseline") or {}).get("screening", [])
    scope_summary = {}
    if options["omp"]:
        usable_curves = [
            row
            for row in baseline_trials
            if (row.get("calculation") or {}).get("series", {}).get("calculated_before")
        ]
        curve_origins = {row.get("reused_calculation_from") or row["candidate_id"] for row in usable_curves}
        scope_summary = {
            "checked": sum(
                row.get("failure_code") != "omp_catalog_changed" and not row.get("reused_calculation_from")
                for row in baseline_trials
            ),
            "curves": len(curve_origins),
            "records": len(baseline_trials),
            "reason": omp_stage.get("single_reason")
            or (
                "no_eligible_omp" if not baseline_trials else "all_omp_failed" if not usable_curves else None
            ),
            "exclusions": len(omp_stage.get("exclusions") or []),
        }
    accepted = workflow.get("accepted_fit") or (artifacts.get("fit") or {}).get("accepted")
    calculation = (
        workflow.get("final_calculation")
        or (accepted or {}).get("calculation")
        or workflow.get("provisional_calculation")
    )
    if not calculation:
        if step.get("standard"):
            message = (
                "No eligible OMP is available for these conditions."
                if not baseline_trials
                else "All selected OMP calculations failed."
            )
            raise OpticalStepFailure(
                message,
                {
                    "omp_trials": baseline_trials,
                    "omp_comparison": scope_summary,
                    "omp_exclusions": omp_stage.get("exclusions", []),
                    "input": values,
                },
            )
        raise ValueError("The optical workflow could not produce a validated baseline.")

    output = dict(calculation)
    if step.get("standard"):
        output["omp_exclusions"] = omp_stage.get("exclusions", [])
    if fit:
        fit_trials = workflow.get("fit_trials") or []
        decision = next(node["decision"] for node in workflow["execution_trace"] if node["id"] == "fit")
        if not output.get("fit") and output.get("physical_fit_decision"):
            output.update(
                fit_engine=values.get("fit_engine", "nrv_ai"),
                fit={"accepted": False, "quality_decision": {"reason": decision}},
            )
        elif not output.get("fit"):
            rejected = [trial for trial in fit_trials if (trial.get("calculation") or {}).get("fit")]
            if not rejected:
                raise ValueError(decision)
            best = min(
                rejected,
                key=lambda trial: (trial.get("after_quality") or {}).get("robust_score", float("inf")),
            )
            output = dict(best["calculation"])
        output["fit"] = {
            **output["fit"],
            "accepted": bool(accepted),
            "quality_decision": {**(output["fit"].get("quality_decision") or {}), "reason": decision},
        }
        output["adaptive_fit_trials"] = fit_trials
        output["adaptive_final_parameters"] = workflow.get("final_parameters") or (
            (accepted or {}).get("fitted_parameters") or (workflow.get("selected") or {}).get("parameters")
        )
    output["adaptive_trace"] = _adaptive_trace(workflow)
    if options["omp"]:
        output["omp_comparison"] = scope_summary
        output["omp_trials"] = baseline_trials
        output["omp_screen"] = [
            {
                "name": trial["omp_selection"]["name"],
                "status": "failed" if trial.get("error") else "completed",
                "quality": trial.get("quality"),
                "selected": trial["candidate_id"]
                == (workflow.get("final_choice") or accepted or workflow.get("selected") or {}).get(
                    "candidate_id"
                ),
                "error": trial.get("error"),
            }
            for trial in baseline_trials
        ]
    if paused:
        return {
            "workflow_id": workflow["workflow_id"],
            "paused_after": workflow["paused_after"],
            "calculation": output,
            "trace": output["adaptive_trace"],
        }
    return output


def _adaptive_trace(workflow):
    fields = ("id", "title", "status", "decision", "decision_code", "decision_values", "output_summary")
    return [{key: node[key] for key in fields if key in node} for node in workflow["execution_trace"]]


def _run_solver_comparison(step, ctx, progress, span):
    from app.services.solver_arbitration import arbitrate_solver_runs, arbitration_trace

    runs = {}
    for index, solver in enumerate(("fast", "numerov")):
        try:
            current = {
                **step,
                "input": _with_grid({**step["input"], "solver_mode": solver}),
                "adaptive": step.get("adaptive") or {"omp": False},
            }
            runs[solver] = {
                "optical_model": _run_adaptive_step(current, ctx, progress + index * span / 2, span / 2)
            }
        except InterruptedError:
            raise
        except Exception as exc:
            runs[solver] = {"status": "failed", "solver_error": str(exc)}
    decision = arbitrate_solver_runs(runs["fast"], runs["numerov"])
    selected = runs[decision["selected_solver"]].get("optical_model")
    if not selected:
        alternate = "numerov" if decision["selected_solver"] == "fast" else "fast"
        selected = runs[alternate].get("optical_model")
        if not selected:
            raise ValueError(
                "Both solvers failed: " + "; ".join(run["solver_error"] for run in runs.values())
            )
        decision["selected_solver"] = alternate
    return {
        **selected,
        "adaptive_trace": [*selected["adaptive_trace"], arbitration_trace(decision)],
        "solver_comparison": {
            "compared": True,
            "decision": decision,
            "selected_solver": decision["selected_solver"],
            "runs": runs,
        },
    }


def _execute_step(action, values):
    from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
    from app.api import nuclear_data, reactions, schemas, beta_routes

    if action in {"calculate", "fit"}:
        return calculate_elastic_scattering(
            OpticalModelInput.model_validate({"fit_engine": "nrv_ai", **values})
        )
    if action == "alpha":
        return nuclear_data.alpha_decay_calculate(schemas.AlphaDecayRequest(**values))
    if action in {"beta", "ec"}:
        return beta_routes.calculate(beta_routes.BetaRequest(**values))
    if action == "q_value":
        return reactions.calculate_q_value(
            schemas.QValueRequest(
                reactants=[values["projectile"], values["target"]], products=values["products"]
            )
        )
    if action == "kinematics":
        return reactions.calculate_reaction(
            schemas.ReactionCalculationRequest(
                reactants=[values["projectile"], values["target"]],
                products=values["products"],
                beam_energy_mev=values["energy"],
                use_llm=False,
                save_run=False,
            )
        )
    if action == "channels":
        return reactions.discover_reactions(
            schemas.ReactionDiscoveryRequest(
                projectile=values["projectile"], target=values["target"], beam_energy_mev=values["energy"]
            )
        )
    if action == "fusion":
        return reactions.calculate_fusion(
            schemas.FusionRequest(projectile=values["projectile"], target=values["target"])
        )
    raise ValueError("Unregistered plan action.")
