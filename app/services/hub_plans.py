"""Validated scientific plans. Model output supplies proposals only."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from math import isfinite
import re
from secrets import token_urlsafe
from threading import BoundedSemaphore, RLock
from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.nuclear_utils import normalize_isotope_digits, parse_nucleus


Action = Literal['data', 'potential', 'calculate', 'fit', 'properties', 'q_value', 'kinematics', 'channels', 'fusion']
Channel = Literal['elastic', 'inelastic', 'transfer', 'alpha', 'beta', 'ec']
Radius = Literal['r0', 'imag_r0']
REGISTRY = {
    'data': {'inputs': ['projectile', 'target', 'channel', 'energy'], 'output': 'dataset', 'effect': 'read',
             'channels': ['elastic'], 'sources': ['local', 'EXFOR'], 'next': ['calculate', 'fit']},
    'potential': {'inputs': ['projectile', 'target', 'energy'], 'output': 'potential', 'effect': 'read',
                  'channels': ['elastic'], 'sources': ['NRV global OMP catalog', 'RIPL-4'], 'next': ['calculate', 'fit']},
    'calculate': {'inputs': ['channel', 'validated solver inputs'], 'output': 'calculation', 'effect': 'job',
                  'channels': ['elastic', 'alpha', 'beta', 'ec'],
                  'screens': {'elastic': 'optical', 'alpha': 'alpha_decay', 'beta': 'beta_decay', 'ec': 'beta_decay'},
                  'solvers': ['nrv_original', 'numerov', 'fast'], 'next': ['fit']},
    'fit': {'inputs': ['elastic calculation', 'compatible dataset'], 'output': 'fit', 'effect': 'job',
            'channels': ['elastic'], 'screen': 'optical', 'next': []},
    'properties': {'inputs': ['nuclide'], 'output': 'nuclide card', 'effect': 'read', 'next': []},
    'q_value': {'inputs': ['reactants', 'products'], 'output': 'Q value', 'effect': 'read', 'next': []},
    'kinematics': {'inputs': ['reactants', 'products', 'energy'], 'output': 'kinematics', 'effect': 'read', 'next': []},
    'channels': {'inputs': ['projectile', 'target'], 'output': 'reaction channels', 'effect': 'read', 'next': []},
    'fusion': {'inputs': ['projectile', 'target'], 'output': 'fusion estimate', 'effect': 'read', 'next': []},
}


class Proposal(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    actions: list[Action] = Field(default_factory=list, max_length=9)
    exclude: list[Action] = Field(default_factory=list, max_length=9)
    channel: Channel | None = None
    projectile: str | None = Field(None, max_length=32)
    target: str | None = Field(None, max_length=32)
    products: list[str] = Field(default_factory=list, max_length=4)
    energies: list[float] = Field(default_factory=list, max_length=5)
    frame: Literal['lab', 'cm', 'per_nucleon'] | None = None
    solver: Literal['nrv_original', 'numerov', 'fast'] | None = None
    conditional_fit: bool = False
    adaptive_fit: bool = False
    interpret_only: bool = False
    compare_omp: bool = False
    compare_solvers: bool = False
    data_source: Literal['auto', 'local', 'exfor'] = 'auto'
    omp_source: Literal['auto', 'ripl', 'formula'] = 'auto'
    observable: Literal['absolute', 'rutherford'] | None = None
    pause_after: Literal['experiment', 'global_omp', 'baseline', 'fit'] | None = None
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
        value = value.get('normalized') or value.get('raw')
    if isinstance(value, str):
        nucleus = parse_nucleus(value)
        if nucleus:
            return nucleus.normalized
    return None


def _condition_reply(query):
    text = normalize_isotope_digits(query).strip().rstrip('.!')
    nucleus = r'(?:[A-Za-z]{1,3}-?\d{1,3}|\d{1,3}-?[A-Za-z]{1,3}|[pndt]|alpha)'
    energy = r'\d+(?:[.,]\d+)?\s*(?:мэв|mev|гэв|gev|кэв|kev)(?:\s*(?:lab|cm|на нуклон|per nucleon))?'
    lead = r'(?:(?:давай|теперь|now|use|instead\s+use)\s+)?'
    pair = re.fullmatch(
        rf'{lead}({nucleus})\s*(?:\+|\s+на\s+|\s+on\s+)\s*({nucleus})(?:\s+(?:при|at)\s+({energy}))?',
        text, re.I,
    )
    if pair and all(_name(value) for value in pair.groups()[:2]):
        conditions = _parse('instead ' + pair[3], False) if pair[3] else Proposal()
        return conditions.model_copy(update={'projectile': _name(pair[1]), 'target': _name(pair[2]), 'amendment': True})
    role = re.fullmatch(
        rf'(?:(?:замени(?:ть)?|поменяй|change|replace)\s+)?'
        rf'(мишень|снаряд|target|projectile)\s*(?:[:=]\s*|(?:на|to|with)\s+|\s+)({nucleus})',
        text, re.I,
    )
    if role and (name := _name(role[2])):
        field = 'target' if role[1].lower() in {'мишень', 'target'} else 'projectile'
        return Proposal(amendment=True, **{field: name})
    if re.fullmatch(rf'{lead}(?:(?:энерги[яю]|energy)\s*[:=]?\s*)?(?:(?:при|at)\s+)?{energy}', text, re.I):
        return _parse('instead ' + text, False)
    return None


def _parse(query, use_llm):
    from app.services import local_llm
    from app.services.input_resolver import resolve_reaction_input

    query = normalize_isotope_digits(query)
    q = query.lower().replace('ё', 'е')
    q = re.sub(r'(\d),(\d)', r'\1.\2', q)
    interpret_only = bool(re.search(r'только разбер|только разб[оа]р|разбери.{0,40}без запуска|\b(?:only interpret|interpret only|only parse|parse only)\b', q))
    pause = re.search(r'(?:останов\w*|пауз\w*|pause|stop)\s+(?:после|after)\s+([^.;]+)', q)
    pause_after = next((stage for stage, pattern in {
        'experiment': r'эксперимент|данн|experiment|data',
        'baseline': r'базов|расчет|baseline|calculation|сравнен|comparison',
        'global_omp': r'омп|потенциал|omp|potential',
        'fit': r'фит|подгон|fit',
    }.items() if pause and re.search(pattern, pause[1])), None)
    compare_solvers = bool(re.search(r'(?:сравн\w*|compare)\s+(?:(?:два |two )?(?:решател\w*|solvers?)|(?:fast|быстр\w*)[^.;]{0,22}(?:numerov|нумеров))', q))
    use_workspace = bool(re.search(r'(?:текущ\w*|выбранн\w*)\s+(?:потенциал|омп)|(?:current|selected) (?:potential|omp)', q))
    compare_omp = bool(re.search(r'(?:сравн\w*|compare)[^.;]{0,34}(?:омп|omp|потенциал|potentials?)', q))
    if re.match(r'\s*(?:что такое|объясни|как (?:считать|рассчитать)|what is|explain|how (?:to|do))\b', q):
        return None
    triggers = {
        'data': r'(?:найд\w*|поищ\w*|поиск|подбер\w*|search|find|fetch|look up)[^.;]{0,32}?(?:эксперимент|данн|data|exfor)|\bexfor\b',
        'potential': r'(?:найд\w*|покаж\w*|подб\w*|выбер\w*|поиск|сравн\w*|compare|show|find|select|choose|pick|подходящ\w*|глобальн\w*\s+систематик\w*)[^.;]{0,34}?(?:потенциал|омп|potential|omp)',
        'calculate': (
            r'\b(?:рассчита\w*|рассчитыва\w*|посчита\w*|вычисл\w*|запуст\w*|смоделиру\w*|calculate|compute|simulate|run)\b'
            r'|\b(?:сделай\w*|провед\w*|намут\w*|построй\w*)\s+(?:(?:мне|пожалуйста)\s+){0,2}'
            r'(?:(?:расчет|моделирование)\b|(?:не\s*)?упруг\w*\s+рассеяни\w*|с\s+(?:фит\w*|подгон\w*))'
            r'|теоретическ\w*\s+углов\w*\s+распредел|theoretical angular distribution'
        ),
        'fit': r'\b(?:(?:от|про)?фит\w*|подгон\w*|подогн\w*|fit(?:ting)?)\b',
        'q_value': r'\bq[- ]?value\b|q[- ]?значен',
        'kinematics': r'кинематик|kinematic',
        'channels': r'(?:найд\w*|покаж\w*|find|list)[^.;]{0,22}?(?:канал|channels)',
        'fusion': r'слияни|\bfusion\b',
        'properties': r'(?:покаж\w*|найд\w*|show|find)[^.;]{0,22}?(?:свойств|properties)',
    }
    excluded = [action for action, pattern in {
        'fit': r'без\s+(?:фит\w*|подгонк\w*)|не\s+(?:(?:от|про)?фит\w*|подгон\w*)|(?:фит\w*|подгон\w*)\s+не\s+(?:нуж\w*|надо)|\b(?:no|without)\s+fit(?:ting)?\b|\b(?:do not|don.t) fit\b|\bfit(?:ting)? (?:is )?not (?:needed|required)\b',
        'calculate': r'не\s+(?:надо\s+)?(?:считай|рассчитыва\w*|рассчита\w*|запуска\w*|запуст\w*|моделиру\w*)|без\s+(?:расчета|моделирования)|\b(?:do not|don.t) (?:run|calculate|compute|simulate)\b',
        'potential': r'без\s+подбора\s+(?:омп|потенциала)|не\s+(?:подбирай|ищи)\s+(?:омп|потенциал)|\b(?:do not|don.t) (?:select|find) (?:a )?(?:potential|omp)',
        'data': r'без\s+поиска\s+(?:данных|эксперимента)|не\s+(?:ищи|подбирай)\s+(?:данные|эксперимент)|\b(?:do not|don.t) (?:search|find) (?:experimental )?data',
    }.items() if re.search(pattern, q)]
    hits = []
    for action, pattern in triggers.items():
        for match in re.finditer(pattern, q):
            if action == 'calculate' and re.match(
                    r'\s+(?:q[- ]?(?:value|значен)|кинематик|kinematic|канал|channels|(?:оценку\s+)?слияни|fusion)',
                    q[match.end():]):
                continue
            hits.append((match.start(), action))
            break
    actions = [action for _, action in sorted(hits) if action not in excluded]
    if not actions and re.match(r'\s*(?:только (?:локальн\w* )?данные|(?:local )?data only)\b', q):
        actions.append('data')
    if re.search(r'полный цикл|full (?:cycle|pipeline|workflow)', q):
        actions = list(dict.fromkeys([*actions, 'data', 'potential', 'calculate', 'fit']))
    if compare_solvers:
        if 'potential' not in actions and not use_workspace:
            actions.append('potential')
        if 'calculate' not in actions:
            actions.append('calculate')
    if pause_after and not set(actions) & {'calculate', 'fit'} and 'calculate' not in excluded:
        actions.extend(action for action in ('potential', 'calculate') if action not in actions)
    if pause_after == 'fit' and 'fit' not in actions:
        actions.append('fit')
    channel = next((kind for kind, pattern in {
        'inelastic': r'\bне\s*упруг|\binelastic\b', 'transfer': r'передач|\btransfer\b',
        'elastic': r'упруг|\belastic\b', 'alpha': r'альфа[- ]распад|alpha decay|α[- ]распад',
        'ec': r'электронн\w*\s+захват|electron capture|\bec\b',
        'beta': r'бета[- ]распад|beta decay|β|\bbeta[+-]',
    }.items() if re.search(pattern, q)), None)
    if channel in {'alpha', 'beta'} and not actions and re.match(r'\s*(?:альфа|бета|[αβ])[- ]распад', q):
        actions = ['calculate']
    if actions == ['properties'] and not interpret_only:
        return None
    amendment = bool(re.search(r'передумал|вместо|увелич|уменьш|радиус|\b(?:instead|increase|decrease|change)\b|^давай\s+энерги', q)) or bool(excluded and not actions)
    possible_tool_request = bool(channel or re.search(r'потенциал|эксперимент|углов\w*\s+распредел|angular distribution|potential', q))
    if not actions and not amendment and not interpret_only and not pause and not (use_llm and possible_tool_request):
        return None
    energy_matches = re.findall(r'(?<![\w.\-])((?:\d+(?:\.\d+)?\s*(?:,\s*|\bи\b\s*|\band\b\s*))*\d+(?:\.\d+)?)\s*(мэв|mev|гэв|gev|кэв|kev)\b', q)
    energies = [float(value) * {'гэв': 1000, 'gev': 1000, 'кэв': .001, 'kev': .001}.get(unit, 1)
                for group, unit in energy_matches for value in re.findall(r'\d+(?:\.\d+)?', group)]
    radius_delta = None
    radius = None
    if re.search(r'радиус|radius|\br_?0\b', q):
        match = re.search(r'(?:на|by)\s*([+-]?\d+(?:\.\d+)?)\s*(фм|fm)\b', q)
        if match and re.search(r'\br_?0\b', q):
            radius = 'imag_r0' if re.search(r'мним|imaginary', q) else 'r0' if re.search(r'действительн|\breal\b', q) else None
            radius_delta = float(match[1]) * (-1 if re.search(r'уменьш|меньше|decrease', q) else 1)
    reaction = resolve_reaction_input(expression=query, use_llm=False)
    reactants = reaction.get('reactants') or []
    pair_pattern = r'(?<!\w)([A-Za-z]{1,3}(?:-?\d{1,3})?|\d{1,3}[A-Za-z]{1,3})\s*\+\s*([A-Za-z]{1,3}(?:-?\d{1,3})?|\d{1,3}[A-Za-z]{1,3})(?!\w)'
    sides = re.split(r'->|→|=>', query, maxsplit=1)
    inlet = sides[0]
    pairs = [pair for pair in re.findall(pair_pattern, inlet) if all(_name(value) for value in pair)]
    if pairs:
        reactants = list(pairs[0])
    products = [_name(p) for p in reaction.get('products') or [] if _name(p)]
    if len(sides) == 2:
        tail = re.split(r'\s+(?:при|at|with|с энергией)\s+|[.;,]', sides[1].strip(), maxsplit=1, flags=re.I)[0]
        explicit_products = [_name(value.strip()) for value in tail.split('+')]
        if explicit_products and all(explicit_products):
            products = explicit_products
    ambiguities = []
    if pause and not pause_after:
        ambiguities.append('Specify the stage to pause after.')
    if re.search(r'(?:режим точности|accuracy mode)\s*[:=]?\s*(?:высок\w*|точн\w*|accurate|high)', q):
        ambiguities.append('Specify a solver and integration settings for the requested accuracy.')
    if pause_after and compare_solvers:
        ambiguities.append('Choose one solver for a workflow that must pause and resume.')
    if len(set(pairs)) > 1:
        ambiguities.append('Separate each reaction into its own clause with a semicolon.')
    if {'calculate', 'potential'} <= set(actions) and actions.index('calculate') < actions.index('potential') and re.search(
            r'сначала.*(?:потом|затем)|\bfirst\b.*\bthen\b', q):
        ambiguities.append('Specify the potential for the calculation that must precede OMP selection.')
    range_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:[-–—]|до|\bto\b)\s*(\d+(?:\.\d+)?)\s*(?:мэв|mev)\b', q)
    if range_match:
        step = re.search(r'(?:шаг(?:ом)?|step)\s*(\d+(?:\.\d+)?)', q)
        start, end = map(float, range_match.groups())
        delta = float(step[1]) if step else 0
        count = int((end-start)/delta+1e-9)+1 if delta and end >= start else 0
        if 1 <= count <= 5:
            energies = [start + i * delta for i in range(count)]
        else:
            energies = []
            ambiguities.append('Specify an energy step for a series of at most five energies.')
    if amendment and re.search(r'радиус|radius|\br_?0\b', q) and (radius is None or radius_delta is None):
        ambiguities.append('Specify real or imaginary r0 and the radius change in fm.')
    # The generic resolver also accepts single participants. Prefer explicit
    # prose roles when both spans independently resolve to nuclei.
    prose = re.search(r'(?:для|for)\s+(.+?)\s+(?:и|and|on|по)\s+(.+?)(?:[.;]|$)', q)
    if prose:
        left = {'протона': 'p', 'нейтрона': 'n', 'дейтрона': 'd'}.get(prose[1].strip(), prose[1].strip())
        explicit = [_name(left), _name(prose[2].strip())]
        if all(explicit):
            reactants = explicit
    projectile = _name(reactants[0]) if reactants else None
    target = _name(reactants[1]) if len(reactants) > 1 else None
    if channel in {'alpha', 'beta', 'ec'} or 'properties' in actions:
        from app.services.hub_assistant import _mentions
        names = _mentions(query)
        if len(names) == 1:
            target = names[0]
            if channel in {'alpha', 'beta', 'ec'}:
                projectile = None
        elif channel in {'alpha', 'beta'}:
            projectile = target = None
    raw = dict(actions=actions, exclude=excluded, channel=channel, projectile=projectile, target=target,
               products=products,
               energies=energies, amendment=amendment, radius=radius, radius_delta=radius_delta, ambiguities=ambiguities,
               interpret_only=interpret_only, compare_omp=compare_omp, compare_solvers=compare_solvers,
               pause_after=pause_after,
               data_source='local' if re.search(r'только\s+(?:из\s+)?локальн|\blocal(?: data)? only\b|\bonly local\b|без\s+(?:exfor|эксфор)|\bwithout exfor\b', q) else
                           'exfor' if re.search(r'\bexfor\b', q) else 'auto',
               omp_source='ripl' if re.search(r'только\s+(?:из\s+)?ripl|\b(?:only ripl|ripl[- ]?4 only)\b', q) else
                          'formula' if re.search(r'только\s+расчетн\w* систематик|\b(?:only calculated systematics|calculated systematics only)\b', q) else 'auto',
               observable='rutherford' if re.search(r'резерфорд|rutherford|σ\s*/\s*σr', q) else
                          'absolute' if re.search(r'абсолютн\w*\s+(?:дифференциальн\w*\s+)?сечен|absolute (?:differential )?cross section', q) else None,
               conditional_fit=bool(re.search(r'если|\bif\b', q)) and 'fit' in actions,
               adaptive_fit=bool(re.search(r'интеллектуальн|адаптивн|\badaptive\b|\bintelligent\b', q)) and 'fit' in actions,
               use_workspace_potential=use_workspace,
               solver='numerov' if re.search(r'нумеров|numerov', q) else
               'fast' if re.search(r'быстр\w*\s+решател|\bfast solver\b', q) else
               'nrv_original' if re.search(r'opticmod|\bnrv[- ]?1\b', q) else None,
               frame='lab' if re.search(r'(?:мэв|mev|кэв|kev|гэв|gev)\s*\(?\s*(?:lab\b|лаборатор)', q) else
               'cm' if re.search(r'\bcm\b|ц\.м\.|центр.{0,12}масс', q) else
               'per_nucleon' if re.search(r'на нуклон|/u\b|per nucleon', q) else
               'lab' if re.search(r'\blab\b|лаборатор', q) else None)
    # A complete explicit request already has a deterministic interpretation.
    # The model may fill gaps or propose an intent, never cancel explicit steps.
    needs_resolution = not amendment and (not actions or (not target and not projectile
                                                          and channel not in {'alpha', 'beta', 'ec'}))
    if use_llm and needs_resolution and local_llm.status().get('configured_model_installed'):
        try:
            suggested = Proposal.model_validate(local_llm.generate_json(
                prompt=query, schema=Proposal.model_json_schema(), max_retries=0, num_predict=450, timeout=12,
                system='Extract an NRV plan from the user text. Extract all explicitly requested actions in order. '
                       'Record negations in exclude. Never infer consent, a missing physical value, or an extra action. '
                       'Preserve separate projectile and target. Energies are in MeV. Radius delta requires explicit component, r0 and fm.'))
            # Explicit deterministic information takes precedence over proposals.
            for key in ('projectile', 'target', 'channel', 'frame', 'products'):
                if key in {'projectile', 'target'} and channel in {'alpha', 'beta'}:
                    continue
                if not raw[key]:
                    raw[key] = getattr(suggested, key)
            raw['exclude'] = list(dict.fromkeys([*excluded, *(a for a in suggested.exclude if a not in actions)]))
            evidence = {'data': r'данн|эксперимент|\bdata\b|exfor',
                        'fit': r'фит|подгон|\bfit\b', 'potential': r'потенциал|омп|potential|\bomp\b|systematic'}
            extras = [action for action in suggested.actions if action not in evidence or re.search(evidence[action], q)]
            raw['actions'] = list(dict.fromkeys([*actions, *extras]))
        except (local_llm.LocalLLMError, ValidationError):
            pass
    raw['actions'] = [action for action in raw['actions'] if action not in raw['exclude']]
    return Proposal.model_validate(raw) if raw['actions'] or raw['amendment'] or interpret_only or pause else None


def _lab(energy, frame, p, t):
    if not isinstance(energy, (int, float)) or not isfinite(energy) or energy <= 0 or frame not in {'lab', 'cm', 'per_nucleon'}:
        return None
    from app.services.optical_model import _energy_frames
    return _energy_frames(energy, frame, {'ap': p.a, 'at': t.a})['energy_lab_mev']


def _observable_matches(dataset, observable):
    if observable == 'absolute':
        return dataset.get('observable') in {'absolute_mb_sr', 'differential_cross_section', 'dsigma_domega'}
    if observable == 'rutherford':
        return dataset.get('observable') == 'ratio_to_rutherford'
    return True


def _find_data(projectile, target, energy, frame, channel, *, source='auto', observable=None):
    from app.services.kb_store import read_dataset_frames
    from app.services.exfor import ExforClient, ExforError, _infer_reaction_participants
    from app.services.dataset_catalog import quality_score

    p, t = parse_nucleus(projectile), parse_nucleus(target)
    entered = _lab(energy, frame, p, t)
    local = read_dataset_frames(2000)
    warnings = [] if source == 'local' else ['Search scope: first 2000 local records and up to 12 EXFOR downloads.']
    remote = {}
    if source != 'local':
        if _SEARCH_SLOTS.acquire(blocking=False):
            try:
                remote = ExforClient().search_angular_distribution(projectile=projectile, target=target, energy_mev=entered,
                    channel=channel, max_datasets=12, require_confirmed_energy=True)
            except (ExforError, OSError, ValueError):
                warnings.append('EXFOR unavailable; searched local records.')
            finally:
                _SEARCH_SLOTS.release()
        else:
            warnings.append('EXFOR search capacity is busy; searched local records.')
    rows = []
    for item in [*local, *(remote.get('dataset_frames') or [])]:
        meta = item.get('metadata') or {}
        if (source == 'exfor' and item.get('source') != 'exfor_api') or not _observable_matches(item, observable):
            continue
        if (item.get('quality') or {}).get('demo_only') or meta.get('identity_mismatch'):
            continue
        if item.get('source') == 'exfor_api':
            source_reaction = str(meta.get('reaction') or meta.get('reaction_code') or '')
            source_identity = _infer_reaction_participants(source_reaction)
            if not source_identity['parsed'] or (
                    _name(source_identity.get('projectile')), _name(source_identity.get('target'))) != (projectile, target):
                continue
            if channel == 'elastic' and not re.search(r'\([^(),]+,\s*EL\s*\)', source_reaction, re.I):
                continue
        if (_name(item.get('projectile')), _name(item.get('target')), item.get('reaction_type')) != (projectile, target, channel):
            continue
        lab = _lab(item.get('energy_mev'), item.get('energy_frame'), p, t)
        if lab is None or not item.get('points'):
            continue
        rows.append((round(abs(lab - entered), 9), -quality_score(item)['score'],
                     str(item.get('source_id') or item.get('id') or ''), item))
    rows.sort(key=lambda row: row[:3])
    unique = {}
    for distance, quality, key, item in rows:
        unique.setdefault(key, (distance, quality, item))
    return list(unique.values()), warnings


def _potential(projectile, target, energy_lab, *, source='auto'):
    from app.services.global_omp import evaluate_global_omp, list_global_omp_candidates
    from app.services.ripl4 import RIPL4Error

    choices = list_global_omp_candidates(projectile, target, energy_lab, limit=40)['items']
    if source == 'ripl':
        choices = [row for row in choices if row['id'].startswith('ripl:')]
    elif source == 'formula':
        choices = [row for row in choices if str(row.get('calculation_kind') or '').startswith(
            ('published_formula', 'verified_reference', 'experimental_formula'))]
    evidence = [{key: row.get(key) for key in ('id', 'name', 'source', 'reference', 'adapter_status', 'applicability_match',
                                              'automatic_use_disabled', 'hard_incompatible', 'requires_experimental_validation')}
                for row in choices]
    for row in choices:
        if (row.get('adapter_status') not in {'native', 'adapted'} or row.get('automatic_use_disabled')
                or row.get('hard_incompatible') or row.get('requires_experimental_validation')
                or row.get('applicability_match') != 'declared_range'):
            continue
        try:
            result = evaluate_global_omp(row['id'], projectile, target, energy_lab, preview_points=8)
            params = {key: value for key, value in (result.get('payload') or {}).items() if key in _POTENTIAL_FIELDS}
            if not params:
                continue
            _validate_optical(dict(projectile=projectile, target=target, energy_mev=energy_lab, **params))
        except (RIPL4Error, ValueError):
            continue
        return params, {'id': row['id'], 'name': row['name'], 'reference': row.get('reference'),
                        'adapter': row['adapter_status'], 'warnings': result.get('warnings', []),
                        'alternatives': [item for item in evidence if item['id'] != row['id']]}
    return None, {'candidates': evidence}


def _fit_input(base, selected):
    points = selected.get('points') or []
    observable = selected.get('observable')
    expected_units = {'absolute_mb_sr': {'mb/sr'}, 'differential_cross_section': {'mb/sr'},
                      'dsigma_domega': {'mb/sr'}, 'ratio_to_rutherford': {'1', 'ratio', 'dimensionless'},
                      'ratio_to_mott': {'1', 'ratio', 'dimensionless'}}
    if (selected.get('y_unit') not in expected_units.get(observable, ())
            or selected.get('angle_frame') not in {'lab', 'cm'} or not 4 <= len(points) <= 5000
            or len({point.get('angle_deg') for point in points}) < 4):
        return None
    try:
        return _with_grid({**base, 'energy_mev': selected['energy_mev'],
            'energy_frame': selected['energy_frame'], 'fit': True,
            'experimental_points': points, 'experimental_angle_frame': selected['angle_frame'],
            'experimental_value_frame': selected.get('value_frame'), 'experimental_observable': observable,
            'dataset_frame_id': selected.get('id'), 'fit_enforce_physical_bounds': True, 'fit_max_nfev': 16})
    except ValueError:
        return None


def _with_grid(values):
    from app.services.integration_defaults import recommended_integration_parameters

    p, t, energy = (values[key] for key in ('projectile', 'target', 'energy_mev'))
    overrides = {key: value for key, value in values.items() if key not in {'projectile', 'target', 'energy_mev'}}
    grid = recommended_integration_parameters(p, t, energy, **overrides)
    solver = values.get('solver_mode', 'nrv_original')
    if grid['lmax'] > (84 if solver == 'nrv_original' else 160):
        raise ValueError('Recommended Lmax exceeds the verified range of the selected solver.')
    return _validate_optical({**values, 'lmax': grid['lmax'], 'rmax': grid['rmax_fm'],
                              'radial_step': grid['radial_step_fm']}).model_dump(mode='json')


def _validate_optical(values):
    from app.services.optical_model import OpticalModelInput

    model = OpticalModelInput.model_validate(values)
    for key, value in model.model_dump().items():
        if isinstance(value, float) and not isfinite(value):
            raise ValueError(f'{key} must be finite.')
        if key in _POTENTIAL_FIELDS and isinstance(value, (int, float)) and not isinstance(value, bool):
            if abs(value) > 1000:
                raise ValueError(f'{key} exceeds the accepted potential bounds.')
    return model


def _build(proposal, workspace, dataset_id=None, attached_dataset=None):
    p = _name(proposal.projectile)
    t = _name(proposal.target)
    actions = list(dict.fromkeys(proposal.actions))
    channel = proposal.channel or ('elastic' if set(actions) & {'data', 'potential', 'fit'}
                                   and set(actions) <= {'data', 'potential', 'calculate', 'fit'} else None)
    automatic_potential = (channel == 'elastic' and 'calculate' in actions and 'potential' not in actions
                           and 'potential' not in proposal.exclude and not proposal.use_workspace_potential
                           and not proposal.interpret_only)
    if automatic_potential:
        actions.insert(actions.index('calculate'), 'potential')
    result = {'actions': actions, 'projectile': p, 'target': t, 'channel': channel,
              'frame': proposal.frame or 'lab', 'energies': proposal.energies, 'issues': list(proposal.ambiguities), 'warnings': [], 'steps': [],
              'datasets': {}}
    issues, warnings, steps = result['issues'], result['warnings'], result['steps']
    if automatic_potential:
        warnings.append('Automatic OMP selection is proposed as a prerequisite for the requested calculation.')
    result['frame_proposed'] = proposal.frame is None and bool(proposal.energies)
    result['products'] = proposal.products
    result['skipped_steps'] = []
    result['options'] = {'data_source': proposal.data_source, 'omp_source': proposal.omp_source,
                         'observable': proposal.observable, 'solver': 'compare' if proposal.compare_solvers else proposal.solver,
                         'pause_after': proposal.pause_after, 'interpret_only': proposal.interpret_only}
    if proposal.interpret_only:
        result['products'] = proposal.products
        result['options']['radius'] = proposal.radius
        result['options']['radius_delta'] = proposal.radius_delta
        if set(actions) & {'data', 'potential', 'calculate', 'fit'} and channel in {None, 'elastic'} and not (p and t and proposal.energies):
            issues.append('Specify projectile, target and energy with units.')
        return result
    if channel == 'elastic' and proposal.channel is None:
        warnings.append('Elastic scattering is proposed for this plan.')
    if proposal.amendment and proposal.radius is None and not proposal.energies:
        issues.append('Specify the plan and the exact change; for radius specify real or imaginary r0 and the change in fm.')
    if channel in {'inelastic', 'transfer'} and set(actions) & {'calculate', 'data', 'potential', 'fit'}:
        issues.append('This reaction channel has no registered calculation adapter. Specify the final state and exit channel for the draft.')
        return result
    if 'calculate' in actions and not channel and any(a in actions for a in ('q_value', 'kinematics', 'fusion', 'channels')):
        actions.remove('calculate')
    if channel in {'alpha', 'beta', 'ec'} and 'calculate' in actions:
        if not t:
            issues.append('Specify the decaying nuclide.')
        else:
            if channel == 'alpha':
                from app.services.alpha_decay import parse_nuclide, daughter_of
                daughter_of(parse_nuclide(t))
            else:
                from app.services.beta_decay import parse_nuclide
                parse_nuclide(t)
            steps.append({'action': channel, 'input': {'notation': t}})
    elif 'calculate' in actions and not channel:
        issues.append('Specify the reaction channel.')
    if 'properties' in actions:
        if t:
            from app.services.hub_assistant import nuclear_card
            card = nuclear_card(t, live=False)
            steps.append({'action': 'properties', 'output': card['summary']})
        else:
            issues.append('Specify the nuclide.')
    if any(a in actions for a in ('q_value', 'kinematics', 'channels', 'fusion')):
        for a in actions:
            if a in {'q_value', 'kinematics', 'channels', 'fusion'}:
                if not p or not t or (a in {'q_value', 'kinematics'} and not proposal.products):
                    issues.append(f'Specify reactants and, where applicable, products for {a}.')
                else:
                    energy = _lab(proposal.energies[0], result['frame'], parse_nucleus(p), parse_nucleus(t)) if proposal.energies else None
                    try:
                        output = _execute_step(a, {'projectile': p, 'target': t, 'products': proposal.products, 'energy': energy})
                        steps.append({'action': a, 'output': output})
                    except (ValueError, RuntimeError) as exc:
                        steps.append({'action': a, 'output': {'error': str(exc)}})
    if not (any(a in actions for a in ('data', 'potential', 'fit')) or ('calculate' in actions and channel == 'elastic')):
        return result
    if channel != 'elastic':
        issues.append('Experimental search, OMP and fit are enabled for the elastic adapter.')
        return result
    if proposal.pause_after and proposal.exclude and (
            'calculate' in proposal.exclude or (proposal.pause_after == 'fit' and 'fit' in proposal.exclude)):
        issues.append('The requested pause conflicts with the excluded calculation step.')
        return result
    if proposal.omp_source != 'auto' and 'potential' not in actions:
        issues.append('Request OMP selection to apply the requested potential source.')
        return result
    if not p or not t or not proposal.energies:
        issues.append('Specify projectile, target and energy with units.')
        return result
    if proposal.frame is None:
        warnings.append('LAB is proposed for the entered energy.')
    for energy in dict.fromkeys(proposal.energies):
        step_start = len(steps)
        lab = _lab(energy, result['frame'], parse_nucleus(p), parse_nucleus(t))
        if lab is None or lab > 1000:
            issues.append('Energy is outside the accepted plan range (0–1000 MeV LAB).')
            continue
        potential = workspace if proposal.use_workspace_potential else None
        omp_options = {'source': proposal.omp_source} if proposal.omp_source != 'auto' else {}
        if 'potential' in actions:
            potential, provenance = _potential(p, t, lab, **omp_options)
            steps.append({'action': 'potential', 'energy': energy, 'output': provenance})
            if not potential:
                (issues if proposal.compare_omp or {'calculate', 'fit'} & set(actions) else warnings).append(
                    f'No compatible in-scope OMP at {energy:g} MeV.')
        datasets = []
        if 'data' in actions:
            search_options = {'source': proposal.data_source, 'observable': proposal.observable}
            datasets, notes = _find_data(p, t, energy, result['frame'], channel, **(
                search_options if proposal.data_source != 'auto' or proposal.observable else {}))
            warnings.extend(notes)
            candidates = [{'id': item.get('id'), 'source_id': item.get('source_id'), 'source': item.get('source'),
                           'energy_mev': item.get('energy_mev'), 'energy_frame': item.get('energy_frame'),
                           'delta_mev_lab': dist, 'quality': -score, 'source_url': item.get('source_url'),
                           'dataset_key': str(energy) + ':' + str(i)} for i, (dist, score, item) in enumerate(datasets[:6])]
            result['datasets'].update({row['dataset_key']: item for row, (_, _, item) in zip(candidates, datasets)})
            steps.append({'action': 'data', 'energy': energy, 'output': {'selected': candidates[0] if candidates else None,
                                                                         'candidates': candidates}})
            if not candidates:
                warnings.append(f'No confirmed experiment for the exact reaction at {energy:g} MeV.')
        elif dataset_id and 'fit' in actions:
            from app.services.kb_store import read_dataset_frames
            known = [attached_dataset] if attached_dataset else []
            for item in [*known, *read_dataset_frames(2000)]:
                if item.get('id') != dataset_id or (_name(item.get('projectile')), _name(item.get('target')),
                        item.get('reaction_type')) != (p, t, channel):
                    continue
                if not _observable_matches(item, proposal.observable) or (proposal.data_source == 'exfor' and item.get('source') != 'exfor_api'):
                    continue
                entered = _lab(item.get('energy_mev'), item.get('energy_frame'), parse_nucleus(p), parse_nucleus(t))
                if entered is not None:
                    datasets.append((abs(entered-lab), 0, item))
                break
        steps[step_start:] = sorted(steps[step_start:], key=lambda step: actions.index(step['action']))
        if not any(a in actions for a in ('potential', 'calculate', 'fit')):
            continue
        if not potential:
            if 'calculate' in actions or 'fit' in actions:
                issues.append('Choose the current potential explicitly or request OMP selection.')
            continue
        params = {key: value for key, value in potential.items() if key in _POTENTIAL_FIELDS}
        if proposal.radius and proposal.radius_delta is not None:
            before = params.get(proposal.radius, params.get('r0'))
            if before is None or not .6 <= before + proposal.radius_delta <= 2.0:
                issues.append('The proposed radius is outside the supported bounds.')
                continue
            params[proposal.radius] = before + proposal.radius_delta
            warnings.append(f'{proposal.radius}: {before:g} → {params[proposal.radius]:g} fm')
        try:
            base = _with_grid(dict(projectile=p, target=t, energy_mev=energy, energy_frame=result['frame'],
                                   solver_mode=proposal.solver or 'nrv_original', **params))
        except ValueError as exc:
            issues.append(str(exc))
            continue
        adaptive = {'omp': True, 'energy_lab': lab, 'source': proposal.omp_source,
                    'radius_change': (proposal.radius, proposal.radius_delta) if proposal.radius else None} if 'potential' in actions else None
        if 'calculate' in actions or proposal.compare_omp:
            for distance, _, selected in datasets:
                if distance > 1e-9:
                    warnings.append('The selected experiment is at a different energy and is listed separately from the baseline.')
                    break
                comparison = _fit_input(base, selected)
                if comparison:
                    for key in ('experimental_points', 'experimental_angle_frame', 'experimental_value_frame',
                                'experimental_observable', 'dataset_frame_id'):
                        base[key] = comparison[key]
                    break
            steps.append({'action': 'calculate' if 'calculate' in actions else 'omp_screen',
                          'energy': energy, 'input': base, 'adaptive': adaptive,
                          'compare_solvers': proposal.compare_solvers,
                          'output': {'preferred_omp': provenance.get('name') or provenance.get('id'),
                                     'id': provenance.get('id'), 'screen_count': 8} if adaptive else None})
        if 'fit' in actions:
            distance, fit = None, None
            for dataset_index, (delta, _, selected) in enumerate(datasets):
                if delta > max(.1, .02 * lab):
                    break
                fit_base = base
                if 'potential' in actions and delta > 1e-9:
                    fit_potential, fit_source = _potential(p, t, _lab(selected['energy_mev'], selected['energy_frame'],
                                                                     parse_nucleus(p), parse_nucleus(t)), **omp_options)
                    if not fit_potential:
                        continue
                    if proposal.radius:
                        initial = fit_potential.get(proposal.radius, fit_potential.get('r0'))
                        if initial is None or not .6 <= initial + proposal.radius_delta <= 2.0:
                            continue
                        fit_potential[proposal.radius] = initial + proposal.radius_delta
                    fit_base = {**base, **fit_potential}
                else:
                    fit_source = None
                fit = _fit_input(fit_base, selected)
                if fit:
                    distance = delta
                    break
            if fit is None or distance is None or distance > max(.1, .02 * lab):
                note = f'No compatible fit dataset within 2% of {lab:g} MeV LAB (minimum tolerance 0.1 MeV).'
                (warnings if proposal.conditional_fit or {'calculate', 'potential'} & set(actions) else issues).append(note)
                result['skipped_steps'].append({'action': 'fit', 'energy': energy, 'reason': 'no_fit_data'})
            else:
                fit_step = {'action': 'fit', 'energy': energy, 'input': fit, 'output': fit_source,
                            'compare_solvers': proposal.compare_solvers, 'conditional': proposal.conditional_fit}
                if adaptive:
                    fit_step['adaptive'] = {**adaptive, 'energy_lab': _lab(
                        fit['energy_mev'], fit['energy_frame'], parse_nucleus(p), parse_nucleus(t))}
                elif proposal.adaptive_fit:
                    fit_step['adaptive'] = {'omp': False}
                if 'data' in actions or selected is attached_dataset:
                    dataset_key = f'{energy}:{dataset_index}'
                    result['datasets'][dataset_key] = selected
                    fit_step['dataset_key'] = dataset_key
                if distance > 1e-9:
                    warnings.append(f'Fit uses experiment energy {fit["energy_mev"]:g} MeV ({fit["energy_frame"]}); requested baseline stays at {energy:g} MeV.')
                steps.append(fit_step)
        if proposal.pause_after:
            jobs = [step for step in steps[step_start:] if 'input' in step]
            checkpoint = next((step for step in jobs if step['action'] == 'fit'), None) if proposal.pause_after == 'fit' else next(iter(jobs), None)
            if checkpoint is None:
                issues.append('The requested pause stage is unavailable for this plan.')
            else:
                checkpoint['pause_after'] = proposal.pause_after
                checkpoint['adaptive'] = checkpoint.get('adaptive') or {'omp': False}
    return result


_POTENTIAL_FIELDS = frozenset('potential_mode real_form imaginary_form v0 w0 r0 a imag_r0 imag_a surface_v0 surface_w0 surface_r0 surface_a surface_real_r0 surface_real_a surface_imag_r0 surface_imag_a projectile_radius_r0 target_radius_r0 projectile_spin spin_orbit_v0 spin_orbit_w0 spin_orbit_r0 spin_orbit_a spin_orbit_real_r0 spin_orbit_real_a spin_orbit_mode coulomb_r0 projectile_coulomb_r0 target_coulomb_r0'.split())


def _public(record):
    result = deepcopy({key: value for key, value in record['result'].items() if key != 'datasets'})
    for step in result['steps']:
        if step.get('adaptive'):
            step['adaptive'] = True
        else:
            step.pop('adaptive', None)
        if 'input' in step:
            step['input'].pop('experimental_points', None)
    return dict(result, id=record['id'], revision=record['revision'], job_id=record.get('job_id'),
                uses_workspace=record['proposal'].use_workspace_potential,
                revises=record.get('revises'),
                can_edit_reaction=not record.get('multiple') and result.get('channel') in {'elastic', 'inelastic', 'transfer'},
                ready=not result['issues'] and any('input' in step for step in result['steps']))


def _prune():
    now = monotonic()
    for key, value in list(_RETIRED.items()):
        if value < now:
            del _RETIRED[key]
    for plan_id, record in list(_PLANS.items()):
        if record['expires'] < now:
            del _PLANS[plan_id]
            if _LATEST.get(record['scope']) == plan_id:
                del _LATEST[record['scope']]


def prepare(scope, query, use_llm, workspace=None, dataset_id=None, workspace_context=None, fit_preferences=None,
            *, reaction_edit=None):
    clauses = [part.strip() for part in re.split(r'[;\n]+', query) if part.strip()]
    branches = [_parse(part, False) for part in clauses] if 1 < len(clauses) <= 4 else []
    branches = branches if branches and all(
        item and item.target and (item.projectile or item.channel in {'alpha', 'beta', 'ec'}) and not item.amendment
        for item in branches) else []
    condition_reply = _condition_reply(query) if not branches and reaction_edit is None else None
    proposal = branches[0] if branches else condition_reply or _parse(query, use_llm)
    with _LOCK:
        _prune()
        if scope in _RETIRED:
            raise ValueError('Conversation is closed.')
        previous = _PLANS.get(_LATEST.get(scope))
        if reaction_edit is not None:
            plan_id, revision, fields = reaction_edit
            if (not previous or previous['id'] != plan_id or previous['revision'] != revision
                    or previous.get('job_id') or not _public(previous)['can_edit_reaction']):
                raise ValueError('The plan was changed, started or is no longer available.')
            projectile, target = _name(fields['projectile']), _name(fields['target'])
            if not projectile or not target:
                raise ValueError('Enter a valid projectile and target, for example p and Fe-56.')
            proposal = Proposal.model_validate({**fields, 'projectile': projectile, 'target': target, 'amendment': True})
            dataset_id = previous.get('dataset_id')
        elif condition_reply and (not previous or not (_public(previous)['can_edit_reaction'] or previous.get('multiple'))):
            return None
        attached = next((frame for frame in previous['result'].get('datasets', {}).values()
                         if frame.get('id') == dataset_id), None) if previous and dataset_id else None
        if proposal is None:
            nucleus = _name(query.strip().rstrip('.!?'))
            prior = previous['proposal'] if previous else None
            if nucleus and prior and not prior.target and prior.channel in {'alpha', 'beta'} and 'calculate' in prior.actions:
                proposal = prior.model_copy(update={'target': nucleus})
            else:
                return None
        old_revision = previous['revision'] if previous else 0
        continuation = (not proposal.channel and not proposal.projectile and not proposal.target and bool(proposal.actions)
                        and set(proposal.actions) <= {'calculate', 'fit', 'data', 'potential'})
        if previous and (proposal.amendment or continuation) and previous.get('multiple'):
            proposal.ambiguities.append('The previous plan contains several reactions. Specify a reaction and the requested actions.')
        revision_of_previous = (proposal.amendment or continuation) and previous and not previous.get('multiple')
        if revision_of_previous:
            old = previous['proposal'].model_dump()
            updates = proposal.model_dump(exclude_defaults=True)
            for field in ('actions', 'energies', 'exclude'):
                if not updates.get(field):
                    updates.pop(field, None)
            if continuation and set(proposal.actions) & {'calculate', 'fit'}:
                inherited = [a for a in old['actions'] if a in {'data', 'potential'}]
                updates['actions'] = list(dict.fromkeys([*inherited, *proposal.actions]))
            if continuation:
                updates.update(pause_after=proposal.pause_after, interpret_only=proposal.interpret_only,
                               compare_omp=proposal.compare_omp, compare_solvers=proposal.compare_solvers)
            updates['ambiguities'] = proposal.ambiguities
            edits_conditions = (reaction_edit is not None or condition_reply is not None
                                or bool(proposal.amendment and (proposal.projectile or proposal.target)))
            if edits_conditions:
                updates['amendment'] = False
            if reaction_edit is not None:
                updates.update(projectile=proposal.projectile, target=proposal.target, channel=proposal.channel,
                               energies=proposal.energies, frame=proposal.frame)
            reaction_changed = any(key in updates and updates[key] != previous['result'].get(key)
                                   for key in ('projectile', 'target', 'channel'))
            if reaction_changed and edits_conditions:
                dataset_id = attached = None
                updates.update(products=[], use_workspace_potential=proposal.use_workspace_potential)
                requested_actions = updates.get('actions', old['actions'])
                if ('fit' in requested_actions and 'data' not in requested_actions
                        and 'data' not in old['exclude'] and 'data' not in proposal.exclude):
                    updates['actions'] = ['data', *requested_actions]
                if (old['use_workspace_potential'] and not proposal.use_workspace_potential
                        and 'potential' not in old['exclude'] and 'potential' not in proposal.exclude):
                    updates['actions'] = list(dict.fromkeys(['potential', *updates.get('actions', old['actions'])]))
            if proposal.radius and proposal.radius == old['radius'] and old['radius_delta'] is not None:
                updates['radius_delta'] = old['radius_delta'] + proposal.radius_delta
            proposal = Proposal.model_validate({**old, **updates})
            proposal.actions = [a for a in proposal.actions if a not in proposal.exclude]
            workspace = previous['workspace'] if workspace is None else workspace
            fit_preferences = {**previous.get('fit_preferences', {}), **(fit_preferences or {})}
        if proposal.use_workspace_potential and workspace_context and not branches and not proposal.interpret_only:
            context_energy = workspace_context.get('energy_mev')
            context_frame = workspace_context.get('energy_frame')
            proposal = proposal.model_copy(update={
                'projectile': proposal.projectile or _name(workspace_context.get('projectile')),
                'target': proposal.target or _name(workspace_context.get('target')),
                'energies': proposal.energies or ([float(context_energy)] if isinstance(context_energy, (int, float))
                                                and isfinite(context_energy) and context_energy > 0 else []),
                'frame': proposal.frame or (context_frame if isinstance(context_frame, str) and
                                             context_frame in {'lab', 'cm', 'per_nucleon'} else None),
            })
    if sum(len(item.energies) for item in (branches or [proposal]) if 'data' in item.actions) > 3:
        proposal.ambiguities.append('Split the request into plans with at most three experimental searches.')
        result = {'actions': proposal.actions, 'projectile': proposal.projectile, 'target': proposal.target,
                  'energies': proposal.energies, 'frame': proposal.frame or 'lab', 'issues': proposal.ambiguities,
                  'warnings': [], 'steps': []}
        branches = []
    else:
        result = _build(proposal, workspace, dataset_id, attached)
    if branches:
        all_results = [result, *[_build(branch, workspace, dataset_id, attached) for branch in branches[1:]]]
        result = {'actions': list(dict.fromkeys(action for item in all_results for action in item['actions'])),
                  'projectile': None, 'target': None, 'energies': [], 'frame': 'lab',
                  'branches': [{key: item.get(key) for key in ('projectile', 'target', 'products', 'energies',
                                                              'channel', 'frame', 'frame_proposed', 'options')}
                               for item in all_results],
                  'skipped_steps': [{**step, 'branch': branch} for branch, item in enumerate(all_results, 1)
                                    for step in item['skipped_steps']],
                  'issues': [issue for item in all_results for issue in item['issues']],
                  'warnings': [warning for item in all_results for warning in item['warnings']],
                  'datasets': {f'{branch}:{key}': value for branch, item in enumerate(all_results, 1)
                               for key, value in item.get('datasets', {}).items()},
                  'steps': [{**step, 'branch': branch, 'system': [item['projectile'], item['target']]}
                            for branch, item in enumerate(all_results, 1) for step in item['steps']]}
        for step in result['steps']:
            if step['action'] == 'data':
                for row in step['output']['candidates']:
                    row['dataset_key'] = f'{step["branch"]}:{row["dataset_key"]}'
            if step.get('dataset_key'):
                step['dataset_key'] = f'{step["branch"]}:{step["dataset_key"]}'
    fit_preferences = fit_preferences or {}
    for step in result['steps']:
        if step['action'] != 'fit':
            continue
        values = step['input']
        for field in ('fit_engine', 'legacy_fit_steps', 'legacy_fit_accuracy'):
            if field in fit_preferences:
                values[field] = fit_preferences[field]
        try:
            step['input'] = _validate_optical(values).model_dump(mode='json')
            if values['fit_engine'] == 'nrv_legacy' and (values['solver_mode'] != 'nrv_original' or step.get('compare_solvers')):
                result['issues'].append('NRV Legacy requires NRV1 (OpticMod). Choose NRV-AI for a Fast/Numerov fit.')
        except ValueError as exc:
            result['issues'].append(str(exc))
    if sum('input' in step for step in result['steps']) > 8:
        result['issues'].append('A plan can contain at most eight calculation steps.')
    with _LOCK:
        _prune()
        if scope in _RETIRED or _LATEST.get(scope) != (previous['id'] if previous else None):
            raise ValueError('Conversation or plan changed while preparing.')
        if reaction_edit is not None and previous.get('job_id'):
            raise ValueError('The plan was started while its changes were being prepared.')
        if previous and previous['revision'] != old_revision:
            raise ValueError('Plan changed while preparing.')
        if len(_PLANS) >= _MAX_PLANS:
            raise ValueError('Plan storage is busy. Try again later.')
        record = {'id': token_urlsafe(18), 'scope': scope, 'revision': old_revision + 1,
                  'result': result, 'proposal': proposal, 'workspace': workspace, 'multiple': bool(branches),
                  'fit_preferences': fit_preferences, 'dataset_id': dataset_id,
                  'revises': previous['id'] if revision_of_previous else None,
                  'expires': monotonic() + _TTL}
        _PLANS[record['id']] = record
        _LATEST[scope] = record['id']
        return _public(record)


def close(scope):
    with _LOCK:
        _prune()
        if scope not in _RETIRED and len(_RETIRED) >= 1024:
            raise ValueError('Conversation storage is busy.')
        _RETIRED[scope] = monotonic() + _TTL
        _LATEST.pop(scope, None)


def plan_dataset(scope, plan_id, key):
    with _LOCK:
        _prune()
        record = _PLANS.get(plan_id)
        if not record or record['scope'] != scope or scope in _RETIRED:
            return None
        return record['result'].get('datasets', {}).get(key)


def discard(scope, plan_id, revision):
    with _LOCK:
        record = _PLANS.get(plan_id)
        if not record or record['scope'] != scope or record['revision'] != revision or record.get('job_id'):
            raise ValueError('Plan is unavailable or already started.')
        record['discarded'] = True
        if _LATEST.get(scope) == plan_id:
            del _LATEST[scope]


def confirm(scope, plan_id, revision):
    from app.services.job_queue import submit

    with _LOCK:
        _prune()
        record = _PLANS.get(plan_id)
        if not record or record['scope'] != scope:
            raise ValueError('Unknown or expired plan.')
        if scope in _RETIRED or record.get('discarded') or _LATEST.get(scope) != plan_id or record['revision'] != revision:
            raise ValueError('Plan was changed or closed.')
        if not _public(record)['ready']:
            raise ValueError('Plan requires clarification or has no calculation.')
        if not record.get('job_id'):
            work = [dict(step) for step in record['result']['steps'] if 'input' in step]
            for step in work:
                if not step.get('pause_after'):
                    continue
                branch = (step.get('branch'), step.get('energy'))
                fit = next((row for row in work if row['action'] == 'fit' and
                            (row.get('branch'), row.get('energy')) == branch), None)
                data = next((row for row in record['result']['steps'] if row['action'] == 'data' and
                             (row.get('branch'), row.get('energy')) == branch), None)
                dataset_key = (fit or {}).get('dataset_key') or ((data or {}).get('output', {}).get('selected') or {}).get('dataset_key')
                step['workspace_dataset'] = record['result'].get('datasets', {}).get(dataset_key)
            for step in work:
                if step['action'] in {'calculate', 'fit', 'omp_screen'}:
                    _validate_optical(step['input'])
            key = sha256(f'{scope}:{plan_id}:{revision}'.encode()).hexdigest()[:24]
            record['job_id'] = submit('hub_plan', {'steps': work, 'owner': _scope_key(scope)},
                                      'NRV chat plan', idempotency_key=key)['id']
        return _public(record)


def _scope_key(scope):
    return sha256(f'{scope[0]}:{scope[1]}'.encode()).hexdigest()


_RESUME_CONTROLS = frozenset({
    'source_mode', 'candidate_id', 'solver_mode', 'candidate_limit',
    'fit_engine', 'legacy_fit_steps', 'legacy_fit_accuracy',
    'fit_max_steps', 'fit_stop_relative', 'max_parameter_change', 'fit_parameter_sets',
    'limit_parameter_drift', 'agent_parameter_control',
})


def resume(scope, job_id, workflow_id, interventions=None, stage=None):
    from app.services.job_queue import get_job, submit
    from app.services.workflow_store import WorkflowStateError, load_workflow
    from app.api.routes import OpticalWorkflowRequest

    with _LOCK:
        _prune()
        job = get_job(job_id)
        if (scope in _RETIRED or not job or job.get('kind') != 'hub_plan' or job.get('status') != 'completed'
                or (job.get('payload') or {}).get('owner') != _scope_key(scope)):
            raise ValueError('No paused calculation in this conversation.')
        previous_steps = job['payload']['steps']
        for index, row in enumerate(job['result']['steps']):
            if row.get('status') != 'paused' or row.get('workflow_id') != workflow_id:
                continue
            first = dict(previous_steps[index], workflow_id=workflow_id)
            first.pop('pause_after', None)
            remaining = [step for step in previous_steps[index + 1:]
                         if (step.get('branch'), step.get('energy')) == (first.get('branch'), first.get('energy'))]
            prior = [step for step in job['result']['steps'][:index] if step.get('status') == 'completed' and
                     (step.get('branch'), step.get('energy')) == (first.get('branch'), first.get('energy'))]
            try:
                saved = load_workflow(workflow_id)
            except WorkflowStateError as exc:
                raise ValueError('The saved workflow is unavailable.') from exc
            trace = next((node for node in saved['execution_trace'] if node['id'] == stage), {})
            if stage:
                if not trace:
                    raise ValueError('The requested stage is unavailable at this checkpoint.')
                first['resume_from_stage'] = stage
            if interventions:
                allowed = _RESUME_CONTROLS.intersection(trace.get('editable_fields') or [])
                if not set(interventions) <= allowed:
                    raise ValueError('The requested changes are unavailable at this checkpoint.')
                if (first.get('adaptive') or {}).get('source') in {'ripl', 'formula'} and {'source_mode', 'candidate_id'} & interventions.keys():
                    raise ValueError('Changing a confirmed OMP source requires a new plan.')
                validated = OpticalWorkflowRequest.model_validate({**saved['inputs'], **interventions})
                first['interventions'] = validated.model_dump(include=set(interventions))
                # Subsequent parts of this branch keep the confirmed dataset and
                # inherit only researcher controls that can be carried across energies.
                controls = {key: value for key, value in first['interventions'].items() if key != 'candidate_id'}
                remaining = [{**step, 'resume_controls': controls} for step in remaining]
            key = sha256(f'{_scope_key(scope)}:{job_id}:{workflow_id}'.encode()).hexdigest()[:24]
            while True:
                attempt = get_job(f'JOB-HUB-{key}')
                if not attempt or attempt['status'] not in {'failed', 'cancelled'}:
                    break
                key = sha256(f'{key}:retry'.encode()).hexdigest()[:24]
            started = submit('hub_plan', {'steps': [first, *remaining], 'owner': _scope_key(scope), 'prior_results': prior},
                             'NRV chat continuation', idempotency_key=key)
            return {'job_id': started['id'], 'workflow_id': workflow_id, 'dataset': first.get('workspace_dataset')}
        raise ValueError('No matching paused workflow.')


def execute(payload, ctx):
    results = []
    failed = set()
    paused = set()
    steps = payload['steps']
    for index, step in enumerate(steps):
        ctx.check()
        action = step['action']
        key = (step.get('branch', 1), step.get('energy'))
        progress = 100 * index / len(steps)
        ctx.update(progress, 'baseline' if action == 'calculate' else action, f'NRV · {action}')
        if key in paused:
            results.append({'action': action, 'status': 'pending'})
            continue
        if action == 'fit' and key in failed:
            results.append({'action': action, 'status': 'skipped', 'error': 'Baseline calculation failed.'})
            continue
        try:
            if step.get('compare_solvers'):
                output = _run_solver_comparison(step, ctx, progress, 100 / len(steps))
            elif step.get('adaptive'):
                output = _run_adaptive_step(step, ctx, progress, 100 / len(steps))
                if output.get('paused_after'):
                    paused.add(key)
                    results.append({'action': action, 'status': 'paused', 'workflow_id': output['workflow_id'],
                                    'paused_after': output['paused_after'], 'result': output.get('calculation'),
                                    'trace': output['trace']})
                    continue
            else:
                output = _execute_step(action, step['input'])
                if action == 'fit' and not output.get('fit'):
                    raise ValueError('The solver returned no fit result for the confirmed experimental dataset.')
        except InterruptedError:
            raise
        except Exception as exc:
            if action == 'calculate':
                failed.add(key)
            results.append({'action': action, 'status': 'failed', 'error': str(exc)[:400]})
        else:
            results.append({'action': action, 'status': 'completed', 'result': output})
    prior = payload.get('prior_results') or []
    if not prior and all(item['status'] not in {'completed', 'paused'} for item in results):
        raise ValueError('; '.join(item.get('error', item['status']) for item in results))
    for step, result in zip(steps, results):
        result.update({key: step[key] for key in ('branch', 'energy') if key in step})
    return {'steps': [*prior, *results], 'partial': any(item['status'] in {'failed', 'skipped'} for item in results)}


def _run_adaptive_step(step, ctx, progress, span):
    from app.services.adaptive_optical_workflow import ConfirmedOpticalInputs, run_adaptive_optical_workflow

    values = step['input']
    options = step['adaptive']
    fit = step['action'] == 'fit'
    resumable = bool(step.get('pause_after') or step.get('workflow_id'))
    controls = step.get('resume_controls') or {}
    dataset_id = values.get('dataset_frame_id')
    dataset = None
    if dataset_id and values.get('experimental_points'):
        dataset = {'id': dataset_id, 'points': values['experimental_points'],
                   'angle_frame': values['experimental_angle_frame'],
                   'value_frame': values['experimental_value_frame'],
                   'observable': values['experimental_observable'],
                   'energy_mev': values['energy_mev'], 'energy_frame': values['energy_frame']}

    def update(event):
        ctx.check()
        percentage = progress + span * event['progress'] / 100
        ctx.update(percentage, event['stage'], event['message'])

    arguments = dict(projectile=values['projectile'], target=values['target'], energy_mev=values['energy_mev'],
                     energy_frame=values['energy_frame'], solver_mode=values['solver_mode'],
                     source_mode=options.get('source', 'auto') if options['omp'] else 'manual', candidate_limit=8)
    if fit and not step.get('workflow_id'):
        arguments.update(fit_engine=values.get('fit_engine', 'nrv_ai'),
                         legacy_fit_steps=values.get('legacy_fit_steps'),
                         legacy_fit_accuracy=values.get('legacy_fit_accuracy'))
    arguments.update(controls)
    workflow = run_adaptive_optical_workflow(
        **arguments, dataset_id=dataset_id,
        confirmed=ConfirmedOpticalInputs(dataset, options.get('energy_lab'), options.get('radius_change'), resumable),
        manual_parameters=values, auto_fit=fit, save_state=resumable,
        stop_after_stage=step.get('pause_after'), workflow_id=step.get('workflow_id'), resume=bool(step.get('workflow_id')),
        interventions=step.get('interventions'), resume_from_stage=step.get('resume_from_stage'),
        progress_callback=update, cancel_callback=ctx.cancelled,
    )
    paused = workflow['status'] == 'paused'
    if paused and workflow['paused_after'] != 'fit':
        return {'workflow_id': workflow['workflow_id'], 'paused_after': workflow['paused_after'],
                'calculation': workflow.get('provisional_calculation'), 'trace': _adaptive_trace(workflow)}
    accepted = workflow.get('accepted_fit') or (workflow.get('artifacts', {}).get('fit') or {}).get('accepted')
    calculation = workflow.get('final_calculation') or (accepted or {}).get('calculation') or workflow.get('provisional_calculation')
    if not calculation:
        raise ValueError('The optical workflow could not produce a validated baseline.')

    baseline_trials = workflow.get('screening') or []
    output = dict(calculation)
    if fit:
        fit_trials = workflow.get('fit_trials') or []
        decision = next(node['decision'] for node in workflow['execution_trace'] if node['id'] == 'fit')
        if not output.get('fit') and output.get('physical_fit_decision'):
            output.update(fit_engine=values.get('fit_engine', 'nrv_ai'),
                          fit={'accepted': False, 'quality_decision': {'reason': decision}})
        elif not output.get('fit'):
            rejected = [trial for trial in fit_trials if (trial.get('calculation') or {}).get('fit')]
            if not rejected:
                raise ValueError(decision)
            best = min(rejected, key=lambda trial: (trial.get('after_quality') or {}).get('robust_score', float('inf')))
            output = dict(best['calculation'])
        output['fit'] = {**output['fit'], 'accepted': bool(accepted),
                         'quality_decision': {**(output['fit'].get('quality_decision') or {}), 'reason': decision}}
        output['adaptive_fit_trials'] = fit_trials
        output['adaptive_final_parameters'] = workflow.get('final_parameters') or (
            (accepted or {}).get('fitted_parameters') or (workflow.get('selected') or {}).get('parameters'))
    output['adaptive_trace'] = _adaptive_trace(workflow)
    if options['omp']:
        output['omp_trials'] = baseline_trials
        output['omp_screen'] = [{'name': trial['omp_selection']['name'],
                                 'status': 'failed' if trial.get('error') else 'completed',
                                 'quality': trial.get('quality'),
                                 'selected': trial['candidate_id'] == (workflow.get('final_choice') or
                                     accepted or workflow.get('selected') or {}).get('candidate_id'),
                                 'error': trial.get('error')} for trial in baseline_trials]
    if paused:
        return {'workflow_id': workflow['workflow_id'], 'paused_after': workflow['paused_after'],
                'calculation': output, 'trace': output['adaptive_trace']}
    return output


def _adaptive_trace(workflow):
    fields = ('id', 'title', 'status', 'decision', 'decision_code', 'decision_values', 'output_summary')
    return [{key: node[key] for key in fields if key in node} for node in workflow['execution_trace']]


def _run_solver_comparison(step, ctx, progress, span):
    from app.services.solver_arbitration import arbitrate_solver_runs, arbitration_trace

    runs = {}
    for index, solver in enumerate(('fast', 'numerov')):
        try:
            current = {**step, 'input': _with_grid({**step['input'], 'solver_mode': solver}),
                       'adaptive': step.get('adaptive') or {'omp': False}}
            runs[solver] = {'optical_model': _run_adaptive_step(current, ctx, progress + index * span / 2, span / 2)}
        except InterruptedError:
            raise
        except Exception as exc:
            runs[solver] = {'status': 'failed', 'solver_error': str(exc)}
    decision = arbitrate_solver_runs(runs['fast'], runs['numerov'])
    selected = runs[decision['selected_solver']].get('optical_model')
    if not selected:
        alternate = 'numerov' if decision['selected_solver'] == 'fast' else 'fast'
        selected = runs[alternate].get('optical_model')
        if not selected:
            raise ValueError('Both solvers failed: ' + '; '.join(run['solver_error'] for run in runs.values()))
        decision['selected_solver'] = alternate
    return {**selected, 'adaptive_trace': [*selected['adaptive_trace'], arbitration_trace(decision)],
            'solver_comparison': {'compared': True, 'decision': decision, 'selected_solver': decision['selected_solver'],
                                  'runs': runs}}


def _execute_step(action, values):
    from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
    from app.api import routes, beta_routes

    if action in {'calculate', 'fit'}:
        return calculate_elastic_scattering(OpticalModelInput.model_validate({'fit_engine': 'nrv_ai', **values}))
    if action == 'alpha':
        return routes.alpha_decay_calculate(routes.AlphaDecayRequest(**values))
    if action in {'beta', 'ec'}:
        return beta_routes.calculate(beta_routes.BetaRequest(**values))
    if action == 'q_value':
        return routes.calculate_q_value(routes.QValueRequest(
            reactants=[values['projectile'], values['target']], products=values['products']))
    if action == 'kinematics':
        return routes.calculate_reaction(routes.ReactionCalculationRequest(
            reactants=[values['projectile'], values['target']], products=values['products'],
            beam_energy_mev=values['energy'], use_llm=False, save_run=False))
    if action == 'channels':
        return routes.discover_reactions(routes.ReactionDiscoveryRequest(
            projectile=values['projectile'], target=values['target'], beam_energy_mev=values['energy']))
    if action == 'fusion':
        return routes.calculate_fusion(routes.FusionRequest(projectile=values['projectile'], target=values['target']))
    raise ValueError('Unregistered plan action.')
