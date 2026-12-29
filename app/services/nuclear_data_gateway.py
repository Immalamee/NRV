from __future__ import annotations

import logging
import json
import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib.error
import urllib.parse
import urllib.request
import requests
from typing import Any
from app.config import STORAGE_ROOT
from app.services.nuclear_utils import parse_nucleus

ENSDF_BASE = "https://www.nndc.bnl.gov/ensdf-api"
TUNL_BASE = "https://nucldata.tunl.duke.edu/"

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_S = 60 * 60
_CACHE_DIR = STORAGE_ROOT / "external" / "ensdf"
_CACHE_LOCK = threading.RLock()


def _cached(key: str) -> dict[str, Any] | None:
    with _CACHE_LOCK:
        item = _CACHE.pop(key, None)
        if not item:
            return None
        timestamp, payload = item
        fresh = (
            payload.get("available")
            and not payload.get("errors")
            and payload.get("cache_status") != "stale-cache"
        )
        if time.time() - timestamp > (_CACHE_TTL_S if fresh else 30):
            return None
        _CACHE[key] = item
        return dict(
            payload,
            cache_status="stale-cache" if payload.get("cache_status") == "stale-cache" else "memory-cache",
        )


def _store(key: str, payload: dict[str, Any]) -> dict[str, Any]:
    with _CACHE_LOCK:
        _CACHE.pop(key, None)
        _CACHE[key] = (time.time(), payload)
        if len(_CACHE) > 256:
            _CACHE.pop(next(iter(_CACHE)))
    return payload


def _fetch_json(path: str, *, timeout: float = 4.0) -> Any:
    url = ENSDF_BASE.rstrip("/") + "/" + path.lstrip("/")
    deadline = time.monotonic() + 2 * timeout
    with requests.get(
        url,
        timeout=timeout,
        stream=True,
        headers={
            "Accept": "application/json",
            "User-Agent": "NRV/2.6.1 nuclear-data-adapter",
        },
    ) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            if time.monotonic() > deadline:
                raise TimeoutError("ENSDF response exceeded its deadline")
            body.extend(chunk)
            if len(body) > 3_000_000:
                raise ValueError("ENSDF response exceeds 3 MB")
        data = json.loads(body)
        if (
            not isinstance(data, (dict, list))
            or isinstance(data, dict)
            and any(name in data for name in ("error", "detail"))
        ):
            raise ValueError("Invalid ENSDF response envelope")
        return data


def read_ensdf_snapshot(notation: str) -> dict[str, Any]:
    nucleus = parse_nucleus(notation)
    if not nucleus:
        return {}
    path = _CACHE_DIR / f"{nucleus.a}{nucleus.symbol}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("available"):
            status = "disk-cache" if time.time() - path.stat().st_mtime < _CACHE_TTL_S else "stale-cache"
            return dict(data, cache_status=status)
    except (OSError, ValueError):
        logging.getLogger(__name__).debug("Чтение кэша ядерных данных", exc_info=True)
    return {}


def _records(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for key in ("items", "records", "results", "data", "levels", "decays", "qvalues"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            nested = _records(value)
            if nested:
                return nested
    return []


def _single(payload: Any) -> dict[str, Any]:
    records = _records(payload)
    if records and isinstance(records[0], dict):
        return records[0]
    if isinstance(payload, dict) and any(
        isinstance(payload.get(k), list) for k in ("items", "records", "results", "data")
    ):
        return {}
    if isinstance(payload, dict):
        for key in ("data", "nuclide", "result"):
            value = payload.get(key)
            if isinstance(value, dict):
                return value
        return payload
    return {}


def ensdf_bundle(
    notation: str, *, timeout: float = 4.0, force: bool = False, retry_transient: bool = False
) -> dict[str, Any]:
    """При недоступности ENSDF возвращаем причину сбоя вместе с локальными данными для карточки"""
    nucleus = parse_nucleus(str(notation or "").strip())
    if not nucleus:
        raise ValueError(f"Unknown nuclide: {notation}")
    name = f"{nucleus.a}{nucleus.symbol}"
    key = f"ensdf:{name.lower()}"
    if not force:
        hit = _cached(key)
        if hit is not None and (
            not retry_transient
            or (hit.get("available") and not hit.get("errors") and hit.get("cache_status") != "stale-cache")
        ):
            return hit
        cached = read_ensdf_snapshot(notation)
        if (
            cached.get("cache_status") == "disk-cache"
            and not cached.get("errors")
            and (not retry_transient or "decays" in cached.get("pagination", {}))
        ):
            return _store(key, cached)
    encoded = urllib.parse.quote(name, safe="-")
    started = time.time()
    bundle: dict[str, Any] = {
        "source": "ENSDF",
        "base_url": ENSDF_BASE,
        "notation": name,
        "available": False,
        "fetched_at_unix": None,
        "nuclide": {},
        "levels": [],
        "decays": [],
        "q_values": [],
        "errors": [],
    }
    calls = (
        ("levels", f"/levels?nuclide={encoded}&document-type=adopted&limit=80"),
        ("q_values", f"/qvalues?nuclide={encoded}&document-type=adopted&limit=80"),
        ("release", "/meta/release"),
    )
    deadline = time.monotonic() + 10 if retry_transient else None

    def run_call(field: str, path: str) -> tuple[str, str, Any, Exception | None]:
        for attempt in range(2 if retry_transient else 1):
            try:
                remaining = deadline - time.monotonic() if deadline is not None else 2 * timeout
                if remaining <= 0:
                    raise TimeoutError("ENSDF response exceeded its deadline")
                return field, path, _fetch_json(path, timeout=min(timeout, remaining / 2)), None
            except Exception as exc:
                status = (
                    exc.response.status_code
                    if isinstance(exc, requests.HTTPError) and exc.response is not None
                    else None
                )
                transient = isinstance(exc, (requests.Timeout, requests.ConnectionError, TimeoutError))
                if not retry_transient or attempt or not (transient or status in {429, 500, 502, 503, 504}):
                    return field, path, None, exc

    with ThreadPoolExecutor(max_workers=4) as pool:
        identity = pool.submit(run_call, "nuclide", f"/nuclides?name={encoded}&limit=1")
        futures = [identity] + [pool.submit(run_call, field, path) for field, path in calls]
        _, _, data, error = identity.result()
        nuclide_id = _single(data).get("id")
        if (
            isinstance(nuclide_id, int)
            and not isinstance(nuclide_id, bool)
            and nuclide_id >= 0
            or isinstance(nuclide_id, str)
            and nuclide_id.isascii()
            and nuclide_id.isdecimal()
        ):
            futures.append(
                pool.submit(run_call, "decays", f"/decays?parent-nuclide-id={nuclide_id}&limit=80")
            )
        elif error is not None or nuclide_id is not None:
            bundle["errors"].append({"endpoint": "/decays", "error": "ENSDF nuclide ID unavailable"})
        for future in as_completed(futures):
            field, path, data, error = future.result()
            if error is None:
                bundle[field] = _single(data) if field in {"nuclide", "release"} else _records(data)
                if isinstance(data, dict) and isinstance(data.get("meta"), dict):
                    bundle.setdefault("pagination", {})[field] = data["meta"]
            elif isinstance(error, urllib.error.HTTPError):
                bundle["errors"].append({"endpoint": path, "status": error.code, "error": str(error)})
            else:
                bundle["errors"].append({"endpoint": path, "error": str(error)})
    bundle["fetched_at_unix"] = round(time.time(), 3)
    bundle["latency_ms"] = round((time.time() - started) * 1000.0, 1)
    bundle["available"] = bool(
        bundle["nuclide"] or bundle["levels"] or bundle["decays"] or bundle["q_values"]
    )
    bundle["cache_status"] = "remote"
    cache_path = _CACHE_DIR / f"{name}.json"
    with _CACHE_LOCK:
        if bundle["available"]:
            bundle["sha256"] = hashlib.sha256(
                json.dumps(
                    {k: bundle[k] for k in ("nuclide", "levels", "decays", "q_values")}, sort_keys=True
                ).encode()
            ).hexdigest()
            if not bundle["errors"] or not cache_path.is_file():
                _CACHE_DIR.mkdir(parents=True, exist_ok=True)
                tmp = cache_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
                tmp.replace(cache_path)
        elif cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                cached.update(cache_status="stale-cache", errors=bundle["errors"])
                bundle = cached
            except (OSError, ValueError):
                logging.getLogger(__name__).debug("Чтение сохранённых данных", exc_info=True)
    return _store(key, bundle)


def source_registry() -> list[dict[str, Any]]:
    return [
        {
            "id": "AME2020",
            "name": "Atomic Mass Evaluation 2020",
            "kind": "versioned_local_table",
            "enabled": True,
            "base_url": "https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt",
        },
        {
            "id": "EXFOR",
            "name": "Experimental Nuclear Reaction Data",
            "kind": "web_api_and_official_tables",
            "enabled": True,
            "base_url": "https://nds.iaea.org/exfor",
            "fallback": "https://github.com/IAEA-NDS/exfortables_py",
        },
        {
            "id": "ENSDF",
            "name": "Evaluated Nuclear Structure Data File",
            "kind": "rest_api",
            "base_url": ENSDF_BASE,
            "enabled": True,
            "role_ru": "уровни, спины/чётности, периоды полураспада, распады и Q-values",
            "role": "levels, spins/parities, half-lives, decays, and Q-values",
        },
        {
            "id": "TUNL",
            "name": "TUNL Nuclear Data Project",
            "kind": "versioned_local_import",
            "base_url": TUNL_BASE,
            "enabled": True,
            "scope": "light nuclei A=2-20",
            "bundled_coverage": "C-12 first three levels, 2017KE05; other evaluations require import",
            "role_ru": "версионированный локальный импорт оценок лёгких ядер; встроены первые три уровня C-12",
            "role": "versioned local light-nucleus evaluations; first three C-12 levels bundled",
        },
        {
            "id": "NUCLEAR_DATA_MCP",
            "name": "Nuclear Data Services MCP",
            "kind": "optional_connector",
            "enabled": False,
            "role_ru": "опциональный слой для будущего подключения локального MCP-сервера",
            "role": "optional future connector for a local MCP server",
        },
    ]


def _pick(obj: Any, *keys: str) -> Any:
    if not isinstance(obj, dict):
        return None
    for key in keys:
        if key in obj and obj[key] not in (None, "", [], {}):
            value = obj[key]
            if isinstance(value, dict):
                for inner in ("value", "display", "text", "canonical", "label"):
                    if inner in value and value[inner] not in (None, ""):
                        return value[inner]
            return value
    for value in obj.values():
        if isinstance(value, dict):
            found = _pick(value, *keys)
            if found not in (None, "", [], {}):
                return found
    return None


def merge_ensdf_into_hub_payload(payload: dict[str, Any], bundle: dict[str, Any]) -> dict[str, Any]:
    payload = dict(payload)
    payload["external"] = dict(payload.get("external") or {})
    payload["external"]["ensdf"] = bundle
    if not bundle.get("available"):
        return payload

    summary = dict(payload.get("summary") or {})
    nuclide = bundle.get("nuclide") if isinstance(bundle.get("nuclide"), dict) else {}
    ground = next(
        (
            row
            for row in bundle.get("levels", [])
            if isinstance(row, dict) and (row.get("energy") or {}).get("value") == 0
        ),
        {},
    )
    if ground:
        spin = (ground.get("spinParity") or {}).get("stringRepresentation")
        half = ground.get("halflife") or {}
        if spin:
            summary["jpi"] = spin
        if half.get("value") is not None:
            summary["half_life"] = f"{half['value']:g} {half.get('unit', '')}"
            summary["half_life_source"] = "ENSDF"
            summary["half_life_seconds"] = ground.get("halflifeSeconds")
        if "isStable" in ground:
            summary["stability"] = "stable" if ground["isStable"] else "radioactive"
    fallback_map = {
        "jpi": ("spin_parity", "jpi", "spinParity"),
        "half_life": ("half_life", "halfLife", "half_life_text"),
        "mass_excess_kev": ("mass_excess_kev", "massExcessKev", "mass_excess"),
        "binding_energy_mev": ("binding_energy_mev", "bindingEnergyMeV", "binding_energy"),
        "binding_energy_per_a_mev": ("binding_energy_per_a_mev", "bindingEnergyPerA", "be_per_a"),
        "stability": ("stability", "is_stable", "stable"),
    }
    for field, keys in fallback_map.items():
        if summary.get(field) in (None, "", [], {}):
            value = _pick(nuclide, *keys)
            if value not in (None, "", [], {}):
                summary[field] = value
    payload["summary"] = summary
    if not payload.get("excited_states") and bundle.get("levels"):
        payload["excited_states"] = bundle["levels"]
    if not payload.get("decays") and bundle.get("decays"):
        payload["decays"] = bundle["decays"]
    if not payload.get("q_values") and bundle.get("q_values"):
        payload["q_values"] = bundle["q_values"]

    audit = [dict(item) for item in payload.get("source_audit") or []]
    for item in audit:
        if item.get("id") == "ENSDF":
            item["status"] = bundle.get("cache_status", "remote")
            item["version"] = bundle.get("release")
            item["sha256"] = bundle.get("sha256")
            item["base_url"] = ENSDF_BASE
            item["latency_ms"] = bundle.get("latency_ms")
            break
    payload["source_audit"] = audit
    return payload
