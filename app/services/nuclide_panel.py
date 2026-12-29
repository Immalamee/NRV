from concurrent.futures import ThreadPoolExecutor, TimeoutError
from math import isfinite
import re
from threading import Lock
from urllib.parse import urlencode

from app.services import nuclear_data_gateway as gateway, nuclide_reference as reference
from app.services.nuclear_utils import ELEMENT_ALIASES, SYMBOL_BY_Z, parse_nucleus


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= 1e308:
        return value
    return None


def _text(value):
    return value[:160] if isinstance(value, str) and value.strip() else None


def _measure(raw, unit=None, *, source=None, quality=None, uncertainty=None, scale=1):
    fields = _mapping(raw)
    value = _number(fields.get("value") if fields else raw)
    unit = unit or _text(fields.get("unit"))
    if value is None or not unit or not isfinite(value * scale):
        return None
    if uncertainty is None:
        uncertainty = fields.get("uncertainty")
    details = _mapping(uncertainty)
    symmetric = _number(details.get("value") if details else uncertainty)
    plus = _number(details.get("plus", details.get("upper", details.get("upperLimit"))))
    minus = _number(details.get("minus", details.get("lower", details.get("lowerLimit"))))
    limit = _text(fields.get("limit") or fields.get("qualifier"))
    if details.get("type") in ("LT", "LE", "GT", "GE", "AP", "lt", "le", "gt", "ge", "ap"):
        limit = details["type"]
    elif details.get("type") == "limit":
        limit = {
            "upper": "le" if details.get("isInclusive") else "lt",
            "lower": "ge" if details.get("isInclusive") else "gt",
        }.get(details.get("limitType"))
    elif details.get("type") == "approximation":
        limit = "ap"
    interval = None
    if details.get("type") == "range":
        if plus is not None and minus is not None:
            interval = dict(
                lower=minus * scale,
                upper=plus * scale,
                left_closed=details.get("lowerInclusive") is True,
                right_closed=details.get("upperInclusive") is True,
            )
        plus = minus = None
    return dict(
        value=value * scale,
        unit=unit,
        source=source,
        quality=quality,
        precision=fields.get("precision") if scale == 1 else None,
        symmetric=abs(symmetric * scale) if symmetric is not None and not limit else None,
        plus=abs(plus * scale) if plus is not None else None,
        minus=abs(minus * scale) if minus is not None else None,
        limit=limit,
        interval=interval,
    )


def _half_life(raw, source):
    if isinstance(raw, str):
        match = re.fullmatch(
            r"\s*(<=|>=|[<>~≤≥≈])?\s*([+-]?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?)\s*([a-zA-Zµμ]+)\s*(?:\(NRV reference\))?\s*",
            raw,
        )
        if not match:
            return None
        limit, value, unit = match.groups()
        raw = dict(value=float(value), unit={"years": "y", "seconds": "s"}.get(unit, unit), limit=limit)
    value = _measure(raw, source=source)
    return value if value and value["value"] >= 0 else None


def _kev(raw, source=None, quality=None):
    unit = _text(_mapping(raw).get("unit"))
    scale = {"ev": 0.001, "kev": 1, "mev": 1000}.get(unit.lower()) if unit else None
    return _measure(raw, "keV", source=source, quality=quality, scale=scale) if scale is not None else None


def _spin(raw):
    return _text(_mapping(raw).get("stringRepresentation") if isinstance(raw, dict) else raw)


def _channel(value):
    mode = (_text(value) or "").strip().lower()
    return {
        "a": "α",
        "alpha": "α",
        "b-": "β⁻",
        "b+": "β⁺",
        "beta-": "β⁻",
        "beta+": "β⁺",
        "2b-": "2β⁻",
        "2b+": "2β⁺",
        "ec": "EC",
        "ec+b+": "β⁺/EC",
        "b++ec": "β⁺/EC",
        "sf": "SF",
        "f": "SF",
        "it": "IT",
    }.get(mode, mode.upper() or None)


def _levels(rows, default_source):
    result = []
    for record in rows if isinstance(rows, list) else []:
        row = _mapping(record)
        source = "TUNL" if row.get("source") == "TUNL" else default_source
        energy = _kev(row.get("energy"), source)
        if not energy or energy["unit"] != "keV":
            continue
        spin = _spin(row.get("spinParity") or row.get("jpi"))
        half = _half_life(row.get("halflife") or row.get("halfLife"), source) or _half_life(
            dict(value=row.get("halflifeSeconds"), unit="s"), source
        )
        row_id = row.get("id", row.get("levelIndex"))
        key = (
            f"{source}:{row_id}"
            if isinstance(row_id, (str, int))
            else f"{source}:{energy['value']}:{spin}:{half}"
        )
        result.append(
            dict(
                key=key,
                energy=energy,
                spin=spin,
                half=half,
                width=_kev(_mapping(row.get("decayWidths")).get("totalWidth"), source),
                source=source,
                offset=_text(row.get("offsetLabel") or _mapping(row.get("energy")).get("offsetLabel")),
                stable=row.get("isStable") if isinstance(row.get("isStable"), bool) else None,
                state="isomer"
                if row.get("isIsomer") is True or row.get("state") == "isomer"
                else "resonance"
                if row.get("isResonance") is True or row.get("state") == "resonance"
                else None,
            )
        )
    return sorted({row["key"]: row for row in result}.values(), key=lambda row: row["energy"]["value"])


def _tunl_levels(tunl):
    if not tunl.get("available"):
        return []
    return _levels(
        [
            {
                "id": row.get("id", index),
                "energy": {
                    "value": row.get("energy_keV"),
                    "unit": "keV",
                    "uncertainty": row.get("uncertainty_keV"),
                },
                "jpi": row.get("jpi"),
                "isStable": row.get("stable"),
                "isIsomer": row.get("isIsomer"),
                "isResonance": row.get("isResonance"),
            }
            for index, row in enumerate(tunl.get("levels", []))
        ],
        "TUNL",
    )


def _parent_level(parent, levels):
    energy = _kev(parent.get("levelEnergy"), "ENSDF")
    if _mapping(parent.get("levelEnergy")).get("offsetLabel"):
        return None
    if energy:
        return energy
    seconds = _number(_mapping(parent.get("halfLifeSeconds")).get("value"))
    spin = _spin(parent.get("spinParity"))
    if not seconds:
        return None
    matches = [
        r
        for r in levels
        if not r.get("offsetLabel")
        and not _mapping(r.get("energy")).get("offsetLabel")
        and r.get("halflifeSeconds") == seconds
        and (not spin or not _spin(r.get("spinParity")) or spin == _spin(r.get("spinParity")))
    ]
    return _kev(matches[0].get("energy"), "ENSDF") if len(matches) == 1 else None


def _decays(rows, ground, source, levels=()):
    result = []
    ratios = _mapping(ground.get("decayBranchingRatios"))
    for index, record in enumerate(rows if isinstance(rows, list) else []):
        row = _mapping(record)
        mode = _channel(row.get("decayMode") or row.get("mode"))
        if not mode:
            continue
        parent, daughter = _mapping(row.get("parent")), _mapping(row.get("daughter"))
        normalization = _mapping(_mapping(parent.get("normalizations")).get("branchingRatio"))
        state_energy = _parent_level(parent, levels)
        parent_energy = (state_energy or {}).get("value")
        if parent_energy == 0 and mode == "EC" and "EC+B+" in ratios and "EC" not in ratios:
            mode = "β⁺/EC"
        ratio = (
            next(
                (
                    ratio
                    for key, ratio in ratios.items()
                    if _channel(key) == mode and _mapping(ratio).get("unit") == "%"
                ),
                None,
            )
            if parent_energy == 0
            else None
        )
        # В ENSDF нормировка распада дана в долях, а отношение для уровня - в процентах
        branch = _measure(ratio, source=source)
        if branch is None and source == "ENSDF" and normalization.get("unit") == "%":
            branch = _measure(normalization, source=source)
        if branch is None and source == "ENSDF" and normalization.get("unit") in (None, "", "1"):
            branch = _measure(normalization, "%", source=source, scale=100)
        child = parse_nucleus(_text(daughter.get("name") or row.get("daughter")))
        result.append(
            dict(
                key=f"{source}:{row.get('id', index)}",
                channel=mode,
                daughter=child.normalized if child else None,
                branch=branch,
                possible=row.get("possible") is True or row.get("observed") is False,
                parent_energy=state_energy,
                parent_spin=_spin(parent.get("spinParity")),
                parent_half=_half_life(parent.get("halfLife"), source),
                q=_kev(parent.get("qValue"), source),
                source=source,
            )
        )
    return result


def _q_values(rows, source):
    if isinstance(rows, dict):
        rows = [dict(_mapping(value), type=mode) for mode, value in rows.items()]
    result = []
    for row in map(_mapping, rows if isinstance(rows, list) else []):
        mode = _channel(row.get("type") or row.get("channel"))
        separation = {
            "N": "Sₙ",
            "SN": "Sₙ",
            "P": "Sₚ",
            "SP": "Sₚ",
            "2N": "S₂ₙ",
            "S2N": "S₂ₙ",
            "2P": "S₂ₚ",
            "S2P": "S₂ₚ",
        }.get(mode)
        if separation and source != "ENSDF" and not str(mode).startswith("S"):
            separation = None
        quality = {
            "theory": "theory",
            "experiment": "experiment",
            "experimental": "experiment",
            "evaluated": "evaluated",
            "systematics": "systematics",
        }.get((_text(row.get("source")) or "").lower())
        if source == "ENSDF" and row.get("source") is None:
            quality = "measurement"
        energy = _kev(row, source, quality)
        dataset = _mapping(row.get("datasetSummary"))
        if mode and energy:
            result.append(
                dict(
                    channel=separation or mode,
                    kind="separation" if separation else "q",
                    energy=energy,
                    date=_text(dataset.get("cutoffDate")),
                )
            )
    order = {"α": 0, "β⁻": 1, "β⁺": 2, "EC": 3}
    return sorted(result, key=lambda row: (order.get(row["channel"], 4), row["channel"]))


def _collection(rows, bundle, field):
    meta = _mapping(_mapping(bundle.get("pagination")).get(field))
    total = meta.get("total")
    total = total if isinstance(total, int) and total >= len(rows) else None
    offset, limit = meta.get("offset", 0), meta.get("limit")
    next_offset = None
    if (
        total is not None
        and isinstance(offset, int)
        and isinstance(limit, int)
        and limit > 0
        and offset + limit < total
    ):
        next_offset = offset + limit
    return dict(rows=rows, total=total, next_offset=next_offset)


def _actions(notation):
    from app.services import alpha_decay, beta_decay

    try:
        alpha_decay.daughter_of(alpha_decay.parse_nuclide(notation))
        alpha = True
    except ValueError:
        alpha = False
    try:
        beta_decay.parse_nuclide(notation)
        beta = True
    except ValueError:
        beta = False
    return dict(alpha=alpha, beta=beta)


def _ground(rows):
    return next(
        (
            row
            for row in map(_mapping, rows if isinstance(rows, list) else [])
            if not (row.get("offsetLabel") or _mapping(row.get("energy")).get("offsetLabel"))
            and (_kev(row.get("energy")) or {}).get("value") == 0
        ),
        {},
    )


def _nubase(summary):
    from app.services.chart_decay import enrich

    return enrich(summary.get("z"), summary.get("a"))


def _nubase_half(nubase):
    text = nubase.get("half_life") or ""
    parts = text.split()
    if len(parts) < 2:
        return None
    value, unit, *remaining = parts
    prefixes = {"ky": 1e3, "My": 1e6, "Gy": 1e9, "Ty": 1e12, "Py": 1e15, "Ey": 1e18, "Zy": 1e21, "Yy": 1e24}
    half = _half_life(value + " " + unit, "NUBASE2020")
    if not half:
        return None
    if unit in prefixes:
        half["value"] *= prefixes[unit]
        half["unit"] = "y"
    if remaining and re.fullmatch(r"\d+(?:\.\d+)?", remaining[0]):
        half["symmetric"] = float(remaining[0]) * prefixes.get(unit, 1)
    return half


def _element_names(symbol, ensdf):
    names = {}
    for name, candidate in ELEMENT_ALIASES.items():
        if candidate == symbol:
            names.setdefault("ru" if re.search("[а-яё]", name) else "en", name.capitalize())
    if _text(ensdf.get("elementName")):
        names["en"] = _text(ensdf["elementName"])
    return names


def compact_card(card, bundle=None):
    bundle = _mapping(bundle if bundle is not None else _mapping(card.get("external")).get("ensdf"))
    summary = _mapping(card.get("summary"))
    raw = _mapping(card.get("raw"))
    derived = _mapping(raw.get("derived"))
    nucleus = _mapping(raw.get("nucleus"))
    mass = _mapping(card.get("mass"))
    ensdf_nuclide = _mapping(bundle.get("nuclide"))
    tunl = _mapping(_mapping(card.get("external")).get("tunl"))
    label = summary.get("label") or card["notation"]
    symbol = SYMBOL_BY_Z.get(summary.get("z"), summary.get("symbol"))
    action_notation = (
        f"{symbol}-{summary['a']}" if symbol and summary.get("z") and summary.get("a") else label
    )
    ground = _ground(bundle.get("levels"))
    from app.services.chart_decay import card_branches

    nubase = _nubase(summary)
    stable = ground.get("isStable")
    if not isinstance(stable, bool):
        stable = {"stable": True, "radioactive": False}.get(
            str(summary.get("stability")).lower(), nubase.get("stable")
        )
    half_source = summary.get("half_life_source") or "NRV_LOCAL"
    half = (
        _half_life(ground.get("halflife"), "ENSDF")
        or _half_life(dict(value=ground.get("halflifeSeconds"), unit="s"), "ENSDF")
        or _half_life(summary.get("half_life"), half_source)
        or _half_life(
            dict(value=summary.get("half_life_seconds", summary.get("half_life")), unit="s"), half_source
        )
        or _nubase_half(nubase)
    )
    ensdf_levels = _levels(bundle.get("levels"), "ENSDF")
    local_levels = (
        [] if ensdf_levels else _tunl_levels(tunl) or _levels(card.get("excited_states"), "NRV_LOCAL")
    )
    local_ground = next(
        (row for row in local_levels if row["energy"]["value"] == 0 and not row["offset"]), {}
    )
    ensdf_spin = _spin(ground.get("spinParity"))
    local_spin = _spin(summary.get("jpi"))
    spin = ensdf_spin or local_spin or local_ground.get("spin") or nubase.get("spin")
    spin_source = (
        "ENSDF"
        if ensdf_spin
        else "NRV_LOCAL"
        if local_spin
        else local_ground.get("source") or ("NUBASE2020" if spin else None)
    )
    if stable is None:
        stable = local_ground.get("stable")
    identity = dict(
        label=label,
        symbol=symbol,
        action_notation=action_notation,
        a=summary.get("a"),
        z=summary.get("z"),
        n=summary.get("n"),
        names=_element_names(symbol, ensdf_nuclide),
        stable=stable,
        half=half,
        spin=spin,
        spin_source=spin_source,
        abundance=(
            _measure(nucleus.get("abundance"), source="NRV_LOCAL")
            or _measure(nubase.get("abundance"), source="NUBASE2020")
        ),
    )
    mass_source = "AME2020" if mass else "NRV_LOCAL"
    quality = ("estimated" if mass.get("estimated") else "evaluated") if mass else None
    mass_rows = dict(
        atomic=_measure(
            summary.get("atomic_mass_u"),
            "u",
            source=mass_source,
            quality=quality,
            uncertainty=mass.get("atomic_mass_unc_u"),
        ),
        excess=_measure(
            summary.get("mass_excess_kev"),
            "keV",
            source=mass_source,
            quality=quality,
            uncertainty=mass.get("mass_excess_unc_kev"),
        ),
        binding=_measure(summary.get("binding_energy_mev"), "MeV", source=mass_source, quality=quality),
        per_nucleon=_measure(
            summary.get("binding_energy_per_a_mev"), "MeV", source=mass_source, quality=quality
        ),
    )
    if not mass_rows["binding"]:
        mass_rows["binding"] = _measure(
            derived.get("binding_energy_mev_estimate"), "MeV", source="NRV_MODEL", quality="model"
        )
        mass_rows["per_nucleon"] = _measure(
            derived.get("binding_energy_per_nucleon_mev_estimate"), "MeV", source="NRV_MODEL", quality="model"
        )
    charge = raw.get("charge_radius_fm", derived.get("charge_radius_fm", nucleus.get("charge_radius_fm")))
    geometry = dict(
        charge=_measure(charge, "fm", source="NRV_LOCAL"),
        radius=_measure(derived.get("radius_fm_estimate"), "fm", source="NRV_MODEL", quality="model"),
    )
    deformation = _mapping(card.get("deformation"))
    for order in (2, 3, 4, 6):
        coefficient = deformation.get(f"beta{order}", deformation.get(f"beta_{order}"))
        geometry[f"beta{order}"] = _measure(coefficient, "1", source="NRV_LOCAL")
    levels = (
        _collection(ensdf_levels, bundle, "levels")
        if ensdf_levels
        else dict(rows=local_levels[:80], total=len(local_levels) if local_levels else None, next_offset=None)
    )
    decays = _decays(bundle.get("decays"), ground, "ENSDF", bundle.get("levels") or []) or _decays(
        card.get("decays"), {}, "NRV_LOCAL"
    )
    ground_channels = {
        row["channel"]
        for row in decays
        if (row["parent_energy"] or {}).get("value") == 0 and not (row["channel"] == "SF" and row["daughter"])
    }
    combined = any(m.get("mode") == "B+" and not m.get("secondary") for m in nubase.get("decay_modes", []))
    for mode in nubase.get("decay_modes", []):
        channel = _channel(mode.get("mode"))
        if combined and channel == "β⁺":
            channel = "β⁺/EC"
        if not channel or channel in ground_channels or mode.get("secondary"):
            continue
        decays.append(
            dict(
                key=f"NUBASE2020:{channel}",
                channel=channel,
                daughter=None,
                branch=_nubase_ratio(mode),
                possible=mode.get("possible", False),
                estimated=mode.get("estimated"),
                parent_energy=None,
                q=None,
                source="NUBASE2020",
            )
        )
        ground_channels.add(channel)
    q_values = _q_values(bundle.get("q_values"), "ENSDF") or _q_values(card.get("q_values"), "NRV_LOCAL")
    dataset = _mapping(ground.get("datasetSummary"))
    release = _mapping(bundle.get("release"))
    local_sources = [
        entry["id"]
        for entry in card.get("source_audit", [])
        if entry.get("id") == "AME2020" or entry.get("id") == "TUNL" and entry.get("status") == "local-import"
    ]
    if nubase and nubase.get("decay_diagnostic") != "missing_record":
        local_sources.append("NUBASE2020")
    return dict(
        identity=identity,
        mass=mass_rows,
        geometry=geometry,
        actions=_actions(action_notation),
        levels=levels,
        decays=dict(_collection(bundle.get("decays") or [], bundle, "decays"), rows=decays),
        decay_branches=card_branches(nubase, z=summary.get("z"), a=summary.get("a")),
        q_values=_collection(q_values, bundle, "q_values"),
        local_sources=local_sources,
        tunl_version=_text(tunl.get("version")) if tunl.get("available") else None,
        external=dict(
            available=bool(bundle.get("available")),
            status=bundle.get("cache_status"),
            errors=bool(bundle.get("errors")),
            unavailable=bundle.get("unavailable", []),
            date=_text(dataset.get("cutoffDate")),
            **({"fetched_at_unix": bundle["fetched_at_unix"]} if bundle.get("fetched_at_unix") else {}),
            version=_text(release.get("dataGeneratedAt") or release.get("version") or release.get("release")),
        ),
    )


_POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="nrv-card")
_PENDING = {}
_LOCK = Lock()


def _background(key, fn, *, timeout=4.5):
    with _LOCK:
        for old_key, pending in list(_PENDING.items()):
            if pending.done():
                del _PENDING[old_key]
        pending = _PENDING.get(key)
        if pending is None:
            if len(_PENDING) >= 3:
                raise TimeoutError("Nuclide source is busy")
            pending = _PENDING[key] = _POOL.submit(fn)
    return pending.result(timeout=timeout)


def panel_card(notation, *, live=False, retry=False):
    from app.services.hub_assistant import nuclear_card

    nucleus = parse_nucleus(notation)
    if not nucleus:
        raise ValueError("Unknown nuclide")
    card = nuclear_card(nucleus.normalized, live=False)
    bundle = {}
    if live:

        def refresh():
            return gateway.ensdf_bundle(nucleus.normalized, timeout=2.5, force=retry, retry_transient=True)

        try:
            bundle = _background(("summary", nucleus.normalized), refresh, timeout=12)
        except (OSError, ValueError, TimeoutError):
            bundle = dict(gateway.read_ensdf_snapshot(nucleus.normalized), errors=True)
            if bundle.get("available"):
                bundle["cache_status"] = "stale-cache"
        if bundle.get("errors") and isinstance(bundle["errors"], list):
            endpoints = [_mapping(entry).get("endpoint") or "" for entry in bundle["errors"]]
            bundle = dict(
                bundle,
                unavailable=[
                    field
                    for field, path in [
                        ("levels", "/levels"),
                        ("decays", "/decays"),
                        ("q_values", "/qvalues"),
                    ]
                    if any(endpoint.startswith(path) for endpoint in endpoints)
                ],
            )
    view = compact_card(card, bundle)
    if not view["identity"].get("spin"):
        old = next(iter(reference.records(nucleus.z, nucleus.a).get("spin_t", [])), {})
        if old.get("jpi"):
            view["identity"].update(spin=old["jpi"], spin_source="NRV")
    if live and not view["levels"]["rows"]:
        view["levels"] = reference_levels(nucleus, 0)
    supplement_decays(view, bundle, nucleus.z, nucleus.a, include_states=live)
    return view


def reference_levels(n, offset):
    raw = reference.records(n.z, n.a).get("levels", [])
    rows = []
    for r in raw[offset : offset + 20]:
        if not r.get("e"):
            continue
        seconds = float(r.get("t", -1))
        energy = r["e"]
        uncertainty = reference.last_digits(energy, r.get("de"))
        rows.append(
            dict(
                key=f"NRV:{r['id']}",
                source="NRV",
                spin=r.get("spin"),
                stable=seconds == 2e17,
                energy=_measure(float(energy), "keV", uncertainty=uncertainty),
                offset=r.get("se") or None,
                half=_measure(seconds, "s") if 0 < seconds < 2e17 else None,
                state="resonance" if 0 < seconds < 1e-18 else None,
            )
        )
    return dict(rows=rows, total=len(raw), next_offset=offset + 20 if offset + 20 < len(raw) else None)


def panel_levels(notation, offset, local=False):
    nucleus = parse_nucleus(notation)
    if not nucleus:
        raise ValueError("Unknown nuclide")
    if local:
        return reference_levels(nucleus, offset)
    query = urlencode(
        {"nuclide": f"{nucleus.a}{nucleus.symbol}", "document-type": "adopted", "offset": offset, "limit": 20}
    )
    data = _background(
        ("levels", nucleus.normalized, offset), lambda: gateway._fetch_json(f"/levels?{query}", timeout=2.0)
    )
    if not isinstance(data, (dict, list)):
        raise ValueError("Invalid levels payload")
    records = gateway._records(data)
    meta = _mapping(_mapping(data).get("meta"))
    if meta.get("offset", offset) != offset or (
        not records and isinstance(meta.get("total"), int) and offset < meta["total"]
    ):
        raise ValueError("Invalid levels page")
    pagination = dict(total=meta.get("total"), offset=offset, limit=20)
    return _collection(_levels(records, "ENSDF"), {"pagination": {"levels": pagination}}, "levels")


def _nubase_ratio(mode):
    raw = mode.get("raw", "")
    match = re.search(r"([<>=~]+)([0-9.eE+-]+)(?:\s+(\d+))?", raw)
    data = dict(value=mode.get("branch_pct"))
    if match:
        sign, value, error = match.groups()
        try:
            data.update(
                value=float(value),
                limit=None if sign == "=" else sign,
                uncertainty=reference.last_digits(value, error),
            )
        except ValueError:
            pass
    return _measure(data, "%", source="NUBASE2020")


def supplement_decays(view, bundle, z, a, *, page=False, include_states=True):
    rows = view["decays"]["rows"]
    levels = bundle.get("levels") or []
    historical = reference.records(z, a).get("decmodes", []) if include_states else []
    for row in rows:
        e = (row["parent_energy"] or {}).get("value")
        row["group"] = (
            "products"
            if row["channel"] == "SF" and row["daughter"]
            else (
                "ground"
                if e == 0 or row["source"] == "NUBASE2020"
                else "excited"
                if e is not None
                else "unknown"
            )
        )
        if row["group"] == "products":
            # The ENSDF normalisation of a fission dataset is not a product yield.
            row["normalization"] = row.pop("branch", None)
            row["branch"] = None
    if not page and any(row["group"] == "products" for row in rows):
        ratios = _mapping(_ground(levels).get("decayBranchingRatios"))
        for row in rows:
            if row["group"] != "ground":
                continue
            ratio = next((v for k, v in ratios.items() if _channel(k) == row["channel"]), None)
            if _mapping(ratio).get("unit") == "%" and row["source"] == "NUBASE2020":
                row.update(
                    branch=_measure(ratio, source="ENSDF"), source="ENSDF", key="adopted:" + row["channel"]
                )
    for level in [] if page else levels:
        e = _kev(level.get("energy"), "ENSDF")
        if not e or e["value"] == 0 or level.get("offsetLabel") or level["energy"].get("offsetLabel"):
            continue
        ratios = level.get("decayBranchingRatios") or {}
        seconds = level.get("halflifeSeconds")
        if not ratios or not (
            level.get("isIsomer")
            or level.get("isResonance")
            or (seconds and (seconds < 1e-18 or seconds >= 1e-9))
            or any(r.get("metastable") == "Y" and float(r["e"]) == e["value"] for r in historical)
        ):
            continue
        for mode, ratio in ratios.items():
            channel = _channel(mode)
            if any(
                r["channel"] == channel and (r["parent_energy"] or {}).get("value") == e["value"]
                for r in rows
            ):
                continue
            rows.append(
                dict(
                    key=f"level:{level.get('id')}:{mode}",
                    source="ENSDF",
                    channel=channel,
                    group="excited",
                    branch=_measure(ratio, source="ENSDF"),
                    parent_energy=e,
                    daughter=None,
                )
            )
    for row in rows:
        if row["group"] == "excited":
            level = next(
                (
                    x
                    for x in levels
                    if (_kev(x.get("energy")) or {}).get("value") == row["parent_energy"]["value"]
                ),
                {},
            )
            row["width"] = _kev(_mapping(level.get("decayWidths")).get("totalWidth"), "ENSDF")
            row["parent_spin"] = _spin(level.get("spinParity")) or row.get("parent_spin")
            row["parent_half"] = _half_life(level.get("halflife"), "ENSDF") or row.get("parent_half")
    if not page:
        for x in historical:
            if x.get("metastable") != "Y" or not float(x.get("p", 0)):
                continue
            matched = [
                r
                for r in rows
                if r["group"] == "excited"
                and r["source"] == "ENSDF"
                and abs(r["parent_energy"]["value"] - float(x["e"]))
                <= (r["parent_energy"].get("symmetric") or 0)
            ]
            if levels and (not matched or any(r["channel"] == _channel(x.get("mode_text")) for r in matched)):
                continue
            t = float(x.get("t", -1))
            rows.append(
                dict(
                    key=f"NRV:{x['id']}",
                    group="excited",
                    source="NRV",
                    channel=_channel(x.get("mode_text") or x["mode"]),
                    parent_energy=matched[0]["parent_energy"] if matched else _measure(float(x["e"]), "keV"),
                    parent_spin=matched[0].get("parent_spin") if matched else None,
                    offset="x" if float(x["e"]) == 0 else None,
                    parent_half=matched[0].get("parent_half")
                    if matched
                    else _measure(t, "s")
                    if t > 0
                    else None,
                    branch=_measure(dict(value=float(x["p"]), limit=x.get("sign")), "%"),
                )
            )
    for row in rows:
        if row["group"] == "excited":
            half = row.get("parent_half") or {}
            if not row.get("width") and half.get("unit") == "s" and 0 < half["value"] < 1e-18:
                row["width"] = _measure(
                    float(f"{4.56237762e-22 / half['value']:.5g}"), "MeV", quality="model"
                )
        if not row.get("daughter") and row["group"] != "unknown":
            dz, da = {
                "β⁻": (1, 0),
                "β⁺/EC": (-1, 0),
                "EC": (-1, 0),
                "β⁺": (-1, 0),
                "α": (-2, -4),
                "IT": (0, 0),
            }.get(row["channel"], (None, None))
            if dz is not None and z + dz in SYMBOL_BY_Z and a + da >= z + dz:
                row["daughter"] = f"{SYMBOL_BY_Z[z + dz]}-{a + da}"


def panel_decays(notation, offset):
    n = parse_nucleus(notation)
    if not n:
        raise ValueError("Invalid nuclide")
    bundle = gateway.read_ensdf_snapshot(n.normalized)
    ident = _mapping(bundle.get("nuclide")).get("id")
    if not str(ident).isdecimal():
        raise ValueError("No parent ID")
    path = f"/decays?parent-nuclide-id={ident}&offset={offset}&limit=80"
    data = _background(("decays", n.normalized, offset), lambda: gateway._fetch_json(path, timeout=4))
    records = gateway._records(data)
    meta = _mapping(_mapping(data).get("meta"))
    if meta.get("offset") != offset or not records:
        raise ValueError("Invalid decay page")
    if any(
        _mapping(_mapping(x).get("parent")).get("nuclideId") not in (None, ident, int(ident), str(ident))
        for x in records
    ):
        raise ValueError("Unexpected parent")
    result = _collection(records, {"pagination": {"decays": meta}}, "decays")
    result["rows"] = _decays(records, _ground(bundle.get("levels")), "ENSDF", bundle.get("levels") or [])
    view = dict(decays=result)
    supplement_decays(view, bundle, n.z, n.a, page=True)
    return result
