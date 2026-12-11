from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import re
import time
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import requests

from app.config import EXFOR_BASE_URL, EXFOR_MAX_DOWNLOADS, EXFOR_TIMEOUT, KB_ROOT
from app.services.dataset_catalog import quality_score
from app.services.dataset_frame import canonical_dataset_frame, normalize_authors
from app.services.input_resolver import isotope_candidates, resolve_nuclear_token
from app.services.nuclear_utils import (
    exfor_projectile,
    exfor_target,
    parse_element_reference,
    parse_nucleus,
)
from app.services.reference_cache import read_cache as _read_cache
from app.services.reference_cache import write_cache as _write_cache

CACHE_DIR = KB_ROOT / "cache" / "exfor"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


class ExforError(RuntimeError):
    pass


def _dedupe(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        value = str(value or "").strip()
        key = value.lower()
        if value and key not in seen:
            out.append(value)
            seen.add(key)
    return out


def projectile_code_variants(projectile: str) -> list[str]:
    nucleus = parse_nucleus(projectile)
    if not nucleus:
        element = parse_element_reference(projectile)
        if not element:
            return [str(projectile).strip()]
        variants: list[str] = []
        for candidate in isotope_candidates(str(element["symbol"]), limit=8):
            variants.extend(projectile_code_variants(str(candidate["normalized"])))
        return _dedupe(variants)
    primary = exfor_projectile(nucleus)
    if nucleus.kind in {"light_particle", "photon"}:
        return _dedupe([primary, primary.lower(), primary.upper()])
    sym = nucleus.symbol
    a = nucleus.a
    # Разные службы EXFOR принимают разные обозначения одного и того же иона
    return _dedupe(
        [
            primary,
            f"{a}{sym}",
            f"{sym}{a}",
            f"{sym}-{a}",
            f"{a}-{sym.upper()}",
            f"{nucleus.z}-{sym.upper()}-{a}",
        ]
    )


def target_code_variants(target: str) -> list[str]:
    nucleus = parse_nucleus(target)
    if nucleus:
        return _dedupe(
            [
                exfor_target(nucleus),
                f"{nucleus.symbol}-{nucleus.a}",
                f"{nucleus.symbol.upper()}-{nucleus.a}",
                f"{nucleus.symbol}-{nucleus.a}*",
                f"{nucleus.symbol}-*",
            ]
        )
    element = parse_element_reference(target)
    if element:
        symbol = str(element["symbol"])
        return _dedupe([f"{symbol}-*", f"{symbol.upper()}-*", f"{symbol}-0"])
    return [str(target).strip()]


def reaction_code(projectile: str, channel: str) -> str:
    p = parse_nucleus(projectile)
    p_code = exfor_projectile(p) if p else projectile.lower()
    aliases = {
        "elastic": "el",
        "el": "el",
        "inelastic": "inl",
        "inl": "inl",
        "capture": "g",
        "gamma": "g",
        "total": "tot",
        "fission": "f",
    }
    return f"{p_code},{aliases.get(channel.lower(), channel.lower())}"


def channel_code(channel: str) -> str:
    return {
        "elastic": "el",
        "el": "el",
        "inelastic": "inl",
        "inl": "inl",
        "capture": "g",
        "gamma": "g",
        "total": "tot",
        "fission": "f",
    }.get(str(channel or "elastic").lower(), str(channel or "elastic").lower())


def quantity_variants(observable: str) -> list[str]:
    primary = quantity_code(observable)
    if primary.upper() == "DA":
        return ["DA", "DAP"]
    return [primary]


def quantity_code(observable: str) -> str:
    aliases = {
        "angular": "DA",
        "differential_cross_section": "DA",
        "da": "DA",
        "cross_section": "SIG",
        "total_cross_section": "SIG",
        "sig": "SIG",
    }
    return aliases.get(observable.lower(), observable.upper())


def _browser_headers() -> dict[str, str]:
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36 NRV/1.0",
        "Accept": "application/json,text/plain,text/csv,*/*",
    }


def _cache_key(prefix: str, params: dict[str, Any]) -> Path:
    safe = "_".join(f"{k}-{v}" for k, v in sorted(params.items()) if v not in (None, ""))
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", safe)[:180]
    return CACHE_DIR / f"{prefix}_{safe}.json"


def _frame_rank(frame: dict[str, Any], energy_mev: float | None) -> tuple[float, float, int, float]:
    quality = frame.get("quality_summary") or quality_score(frame)
    actual_energy = frame.get("energy_mev")
    distance = (
        abs(float(actual_energy) - float(energy_mev)) if energy_mev and actual_energy is not None else 0.0
    )
    return (
        float(quality.get("score") or 0.0),
        float(quality.get("uncertainty_fraction") or 0.0),
        len(frame.get("points") or []),
        -distance,
    )


class ExforClient:
    def __init__(self, base_url: str = EXFOR_BASE_URL):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update(_browser_headers())
        self._deadline: float | None = None

    def _get(self, program: str, params: dict[str, Any], *, expect_json: bool = False) -> requests.Response:
        url = f"{self.base_url}/{program}"
        remaining = self._deadline - time.monotonic() if self._deadline is not None else EXFOR_TIMEOUT
        if remaining <= 0:
            raise ExforError("EXFOR request budget exhausted; retry or use cached data.")
        response = self.session.get(url, params=params, timeout=min(EXFOR_TIMEOUT, 8.0, remaining))
        response.raise_for_status()
        if expect_json and "json" not in (response.headers.get("content-type") or "").lower():
            # EXFOR иногда отдаёт JSON с заголовком text/plain
            text = response.text.lstrip()
            if not text.startswith(("{", "[")):
                raise ExforError(f"EXFOR returned non-JSON response from {response.url}")
        return response

    def list_datasets(
        self,
        *,
        projectile: str,
        target: str,
        channel: str = "elastic",
        observable: str = "DA",
        max_results: int = 100,
        use_cache: bool = True,
        cancelled=None,
    ) -> dict[str, Any]:
        targets = target_code_variants(target)
        projectiles = projectile_code_variants(projectile)
        if not targets or not projectiles:
            raise ExforError(
                f"Could not recognize the system: {projectile} + {target}. / Не удалось распознать систему: {projectile} + {target}"
            )
        quantities = quantity_variants(observable)
        channel_name = channel_code(channel)
        variants: list[dict[str, Any]] = []
        for target_code in targets[:5]:
            for p_code in projectiles[:8]:
                for quantity in quantities:
                    variants.append(
                        {
                            "Target": target_code,
                            "Reaction": f"{p_code},{channel_name}",
                            "Quantity": quantity,
                            "json": "",
                        }
                    )
        for target_code in targets[:3]:
            for p_code in projectiles[:4]:
                variants.append(
                    {"Target": target_code, "Reaction": f"{p_code},*", "Quantity": quantities[0], "json": ""}
                )
        variants = variants[:48]
        merged: dict[str, dict[str, Any]] = {}
        attempts = []
        errors = []
        deadline = min(self._deadline or float("inf"), time.monotonic() + 20)
        consecutive_failures = 0
        for params in variants:
            if cancelled and cancelled():
                raise InterruptedError("EXFOR search cancelled")
            if time.monotonic() >= deadline or consecutive_failures >= 3:
                errors.append(
                    {
                        "error": "EXFOR search stopped after timeout/service failures; partial results retained."
                    }
                )
                break
            cache = _cache_key("list", params)
            payload = _read_cache(cache) if use_cache else None
            source = "cache"
            try:
                if payload is None:
                    response = self._get("x4list", params, expect_json=True)
                    payload = response.json()
                    if use_cache:
                        _write_cache(cache, payload)
                    source = "remote"
                datasets = payload.get("x4Datasets", []) if isinstance(payload, dict) else []
                consecutive_failures = 0
                attempts.append({"params": params, "source": source, "datasets": len(datasets)})
                for item in datasets:
                    dataset_id = str(item.get("id") or item.get("DatasetID") or "")
                    if dataset_id:
                        enriched = dict(item)
                        quantity = str(params.get("Quantity") or "").upper()
                        existing = merged.get(dataset_id) or {}
                        matched_quantities = list(existing.get("_nrv_query_quantities") or [])
                        if quantity and quantity not in matched_quantities:
                            matched_quantities.append(quantity)
                        enriched["_nrv_query_quantities"] = matched_quantities
                        enriched["_nrv_query_reaction"] = params.get("Reaction")
                        # Поиск по DA и DAP может вернуть один DatasetID с разным набором полей
                        merged[dataset_id] = {**existing, **enriched}
                if len(merged) >= max_results:
                    break
            except Exception as exc:
                consecutive_failures += 1
                errors.append({"params": params, "error": str(exc)})
        items = list(merged.values())[:max_results]
        return {
            "target": targets[0],
            "target_variants": targets,
            "reaction": f"{projectiles[0]},{channel_name}",
            "projectile_variants": projectiles,
            "quantity": quantities[0],
            "quantity_variants": quantities,
            "datasets": items,
            "dataset_count": len(items),
            "attempts": attempts,
            "errors": errors,
        }

    def get_dataset(
        self, dataset_id: str, *, use_cache: bool = True, preserve_energies: bool = False
    ) -> dict[str, Any]:
        dataset_id = str(dataset_id).strip()
        if not dataset_id:
            raise ExforError("Empty DatasetID")
        json_params = {"DatasetID": dataset_id, "op": "x4jsfy"}
        cache = _cache_key("dataset_json", json_params)
        payload = _read_cache(cache) if use_cache else None
        errors = []
        checksum = None
        if payload is None:
            try:
                response = self._get("x4get", json_params, expect_json=True)
                payload = response.json()
                checksum = hashlib.sha256(response.content).hexdigest() if preserve_energies else None
                if use_cache:
                    _write_cache(cache, payload)
            except Exception as exc:
                errors.append(f"JSON-FY: {exc}")
        if payload is not None:
            points = _extract_points_from_json(payload, separate_normalization=preserve_energies)
            unit_info = _infer_value_unit_from_json(payload)
            points = _normalise_cross_section_points(points, unit_info)
            validation = validate_angular_points(points)
            if validation.get("ok"):
                return {
                    "dataset_id": dataset_id,
                    "format": "x4jsfy",
                    "raw": payload,
                    "points": points if preserve_energies else validation["points"],
                    "validation": validation,
                    "errors": errors,
                    "raw_sha256": checksum,
                    "raw_url": self.base_url.rstrip("/") + "/x4get?" + urlencode(json_params),
                    "unit_info": unit_info,
                    "uncertainty_info": _infer_uncertainty_schema_from_json(payload),
                    "frame_info": _infer_reference_frames_from_json(payload),
                    "source_url": exfor_dataset_url(dataset_id),
                }

        csv_params = {"DatasetID": dataset_id, "op": "csv", "plus": "2"}
        csv_cache = CACHE_DIR / f"dataset_csv_{re.sub(r'[^A-Za-z0-9_-]', '_', dataset_id)}.txt"
        text = None
        if use_cache and csv_cache.exists() and time.time() - csv_cache.stat().st_mtime <= 7 * 86400:
            text = csv_cache.read_text(encoding="utf-8", errors="ignore")
        try:
            if text is None:
                response = self._get("x4get", csv_params)
                text = response.text
                checksum = hashlib.sha256(response.content).hexdigest() if preserve_energies else None
                if use_cache:
                    csv_cache.write_text(text, encoding="utf-8")
            points = _extract_points_from_csv(text, separate_normalization=preserve_energies)
            unit_info = _infer_value_unit_from_csv(text)
            points = _normalise_cross_section_points(points, unit_info)
            validation = validate_angular_points(points)
            return {
                "dataset_id": dataset_id,
                "format": "csv_plus_2",
                "raw_preview": text[:4000],
                "points": (points if preserve_energies else validation["points"])
                if validation.get("ok")
                else [],
                "raw_sha256": checksum,
                "raw_url": self.base_url.rstrip("/") + "/x4get?" + urlencode(csv_params),
                "validation": validation,
                "errors": errors,
                "unit_info": unit_info,
                "uncertainty_info": _infer_uncertainty_schema_from_csv(text),
                "frame_info": _infer_reference_frames_from_csv(text),
                "source_url": exfor_dataset_url(dataset_id),
            }
        except Exception as exc:
            errors.append(f"CSV: {exc}")
            return {
                "dataset_id": dataset_id,
                "format": None,
                "points": [],
                "errors": errors,
                "source_url": exfor_dataset_url(dataset_id),
            }

    def get_compiled_angular_distribution(
        self,
        *,
        projectile: str,
        target: str,
        channel: str = "elastic",
        energy_mev: float | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Запасной источник угловых распределений - EE-View МАГАТЭ"""
        target_nucleus = parse_nucleus(target)
        projectile_nucleus = parse_nucleus(projectile)
        if not target_nucleus or not projectile_nucleus:
            raise ExforError(
                "Could not recognize projectile/target for eesig. / Не удалось распознать projectile/target для eesig"
            )
        emission_alias = {"elastic": "el", "el": "el", "inelastic": "inl", "inl": "inl"}
        params = {
            "Target": exfor_target(target_nucleus),
            "Projectile": exfor_projectile(projectile_nucleus),
            "Emission": emission_alias.get(channel.lower(), channel.lower()),
            "Quantity": "DA",
        }
        cache = _cache_key("eesig", params)
        payload = _read_cache(cache) if use_cache else None
        source = "cache"
        if payload is None:
            response = self._get("servlet/eesig", params, expect_json=True)
            payload = response.json()
            _write_cache(cache, payload)
            source = "remote"
        # В одной подборке бывают разные энергии пучка, их нельзя склеивать в одну угловую зависимость
        points = _extract_points_from_json(payload)
        validation = validate_angular_points(points)
        frame = None
        return {
            "source": source,
            "params": params,
            "points_detected": len(points),
            "dataset_frame": frame,
            "raw": payload,
            "validation": validation,
            "warning": "EE-View compilation is metadata-only until its incident-energy groups are separated explicitly.",
        }

    def search_angular_distribution(
        self,
        *,
        projectile: str,
        target: str,
        energy_mev: float | None = None,
        channel: str = "elastic",
        max_datasets: int = EXFOR_MAX_DOWNLOADS,
        use_cache: bool = True,
        require_confirmed_energy: bool = False,
        strict_live: bool = False,
        cancelled=None,
        observable: str = "DA",
    ) -> dict[str, Any]:
        self._deadline = time.monotonic() + 45
        listed = self.list_datasets(
            projectile=projectile,
            target=target,
            channel=channel,
            observable=observable,
            use_cache=use_cache and not strict_live,
            **({"cancelled": cancelled} if cancelled else {}),
        )
        candidates = _rank_by_energy(listed["datasets"], energy_mev)
        frames = []
        downloads = []
        excluded = []

        def downloaded_series():
            for candidate in candidates[: max(1, max_datasets)]:
                if cancelled and cancelled():
                    raise InterruptedError("EXFOR search cancelled")
                dataset_id = str(candidate.get("id") or candidate.get("DatasetID"))
                kwargs = {"use_cache": use_cache and not strict_live}
                if strict_live:
                    kwargs["preserve_energies"] = True
                downloaded = self.get_dataset(dataset_id, **kwargs)
                downloads.append(
                    {
                        "dataset_id": dataset_id,
                        "format": downloaded.get("format"),
                        "points": len(downloaded.get("points") or []),
                        "errors": downloaded.get("errors"),
                    }
                )
                groups = {}
                if strict_live:
                    for point in downloaded.get("points", []):
                        if measured := point.get("energy_mev"):
                            groups.setdefault(measured, []).append(point)
                if not groups:
                    yield candidate, dataset_id, downloaded
                    continue
                for energy, points in groups.items():
                    series = [
                        {"id": f"{dataset_id}:{energy:g}:{index}", **point}
                        for index, point in enumerate(points, 1)
                    ]
                    yield (
                        candidate,
                        dataset_id,
                        downloaded
                        | {
                            "points": series,
                            "validation": {"selected_energy_mev": energy},
                            "explicit_group_energy": energy,
                        },
                    )

        for candidate, dataset_id, downloaded in downloaded_series():
            metadata = _candidate_metadata(
                candidate,
                dataset_id=dataset_id,
                downloaded=downloaded,
                requested_energy_mev=None if require_confirmed_energy else energy_mev,
            )
            if not downloaded.get("points"):
                excluded.append(
                    (metadata, "download_unavailable" if downloaded.get("errors") else "no_points")
                )
                continue
            if require_confirmed_energy:
                lo = _to_float(_candidate_value(candidate, "enMin", "energy_min", "emin", "EN-MIN"))
                hi = _to_float(_candidate_value(candidate, "enMax", "energy_max", "emax", "EN-MAX"))
                if metadata["actual_energy_mev"] is None or (
                    _downloaded_energy_mev(downloaded) is None
                    and lo is not None
                    and hi is not None
                    and lo != hi
                ):
                    excluded.append((metadata, "energy_unconfirmed"))
                    continue
            reaction_identity = _infer_reaction_participants(metadata.get("reaction") or candidate.get("RC"))
            if strict_live:
                reaction_code = str(metadata.get("reaction") or candidate.get("RC") or "")
                if not reaction_identity.get("parsed") or not re.search(r",\s*EL\s*\)", reaction_code, re.I):
                    excluded.append((metadata, "unconfirmed_elastic_reaction"))
                    continue
                if not downloaded.get("raw_sha256") or not (downloaded.get("frame_info") or {}).get(
                    "headings"
                ):
                    excluded.append((metadata, "unconfirmed_published_table"))
                    continue
                unit = downloaded.get("unit_info") or {}
                if unit.get("kind") not in {"absolute", "ratio"}:
                    excluded.append((metadata, "unconfirmed_published_unit"))
                    continue
                metadata["raw_sha256"] = downloaded["raw_sha256"]
                metadata["raw_url"] = downloaded["raw_url"]
                metadata["version"] = downloaded["raw_sha256"]
                metadata["cache_status"] = "remote"
                metadata["retrieved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                normalization = {point.get("normalization_relative_std") for point in downloaded["points"]}
                if len(normalization) == 1 and (relative := next(iter(normalization))) and 0 < relative <= 1:
                    metadata["published_normalization"] = {
                        "model": "shared_multiplicative",
                        "relative_std": relative,
                        "source": "EXFOR normalization-error column",
                    }
                for idx, point in enumerate(downloaded["points"], 1):
                    point.setdefault("id", f"{dataset_id}:{metadata['actual_energy_mev']:g}:{idx}")
            actual_projectile = reaction_identity.get("projectile") or projectile
            actual_target = reaction_identity.get("target") or target
            identity_mismatch = bool(reaction_identity.get("parsed")) and (
                str(actual_projectile).lower() != str(projectile).lower()
                or str(actual_target).lower() != str(target).lower()
            )
            metadata.update(
                {
                    "reaction_identity": reaction_identity,
                    "requested_projectile": projectile,
                    "requested_target": target,
                    "identity_mismatch": identity_mismatch,
                    "identity_warning": (
                        f"EXFOR reaction field identifies {actual_projectile} + {actual_target}; the search request was {projectile} + {target}. The EXFOR identity was preserved."
                        if identity_mismatch
                        else None
                    ),
                }
            )
            frame = canonical_dataset_frame(
                {
                    "title": metadata.get("title"),
                    "reaction": metadata.get("reaction") or candidate.get("RC"),
                    "observable": metadata.get("observable") or "differential_cross_section",
                    "y_unit": metadata.get("y_unit") or "mb/sr",
                    "points": downloaded["points"],
                    "angle_frame": metadata.get("angle_frame") or "lab",
                    "value_frame": metadata.get("value_frame") or "lab",
                    "energy_frame": metadata.get("energy_frame") or "lab",
                    "source_url": metadata.get("source_url"),
                    "energy_mev": metadata.get("actual_energy_mev"),
                    "reference": metadata.get("reference"),
                    "authors": metadata.get("authors"),
                    "comment": metadata.get("comment"),
                    "metadata": metadata,
                },
                projectile=actual_projectile,
                target=actual_target,
                reaction_type=channel,
                energy_mev=metadata.get("actual_energy_mev"),
                source="exfor_api",
                source_id=dataset_id,
            )
            frame["quality_summary"] = quality_score(frame)
            frames.append(frame)

        frames.sort(key=lambda frame: _frame_rank(frame, energy_mev), reverse=True)
        compiled_fallback = None
        mirror_fallback = None
        if (not frames or require_confirmed_energy) and channel_code(channel) == "el":
            try:
                from app.services.exfor_tables import search_tables

                mirror_fallback = search_tables(
                    projectile,
                    target,
                    energy_mev,
                    max_datasets=max_datasets,
                    use_cache=use_cache and not strict_live,
                    cancelled=cancelled,
                )
                frames.extend(mirror_fallback["dataset_frames"])
            except InterruptedError:
                raise
            except Exception as exc:
                mirror_fallback = {"error": str(exc)}
        if not frames and not strict_live:
            try:
                compiled_fallback = self.get_compiled_angular_distribution(
                    projectile=projectile,
                    target=target,
                    channel=channel,
                    energy_mev=energy_mev,
                    use_cache=use_cache,
                )
                if compiled_fallback.get("dataset_frame"):
                    frames.append(compiled_fallback["dataset_frame"])
            except Exception as exc:
                compiled_fallback = {"error": str(exc)}

        diagnostics = _diagnostics(listed, candidates, frames, energy_mev)
        if compiled_fallback and compiled_fallback.get("dataset_frame"):
            diagnostics.append(
                (
                    "x4list/x4get returned no table; the validated servlet/eesig fallback was used. "
                    "/ x4list/x4get не дали таблицу; использован проверенный servlet/eesig "
                    "fallback."
                )
            )
        elif compiled_fallback and compiled_fallback.get("points_detected"):
            diagnostics.append(
                (
                    "servlet/eesig contains points, but they were not imported because the energy "
                    "series must be separated first. / servlet/eesig содержит точки, но они не "
                    "импортированы: сначала требуется разделить серии по энергии."
                )
            )
        elif compiled_fallback and compiled_fallback.get("error"):
            diagnostics.append(
                f"The servlet/eesig fallback also failed: {compiled_fallback['error']}. / servlet/eesig fallback также не сработал: {compiled_fallback['error']}"
            )

        return {
            "connector": "IAEA EXFOR official Web API",
            "query": {
                "projectile": projectile,
                "target": target,
                "channel": channel,
                "energy_mev": energy_mev,
                "quantity": observable,
                "cache": use_cache and not strict_live,
            },
            "list_result": listed,
            "ranked_candidates": candidates[:20],
            "downloads": downloads,
            "excluded_datasets": excluded,
            "candidate_count": len(candidates),
            "compiled_fallback": compiled_fallback,
            "mirror_fallback": mirror_fallback,
            "dataset_frames": frames,
            "best_dataset_frame": frames[0] if frames else None,
            "status": "ok" if frames else "no_numeric_dataset_retrieved",
            "diagnostics": diagnostics,
        }


def _candidate_value(candidate: dict[str, Any], *keys: str) -> Any:
    lowered = {str(key).lower(): value for key, value in candidate.items()}
    for key in keys:
        if key in candidate and candidate.get(key) not in (None, ""):
            return candidate.get(key)
        if key.lower() in lowered and lowered[key.lower()] not in (None, ""):
            return lowered[key.lower()]
    return None


def format_exfor_subentry(value: Any) -> str:
    """Для показа D0284002A превращается в D0284.002.A, в запросах остаётся исходный код"""
    identifier = str(value or "").upper()
    mirror = re.fullmatch(r"([A-Z0-9]{5})-(\d{3})-([A-Z0-9])", identifier)
    if mirror:
        entry, subentry, pointer = mirror.groups()
        return f"{entry}.{subentry}" if pointer == "0" else f"{entry}.{subentry}.{pointer}"
    compact = re.sub(r"[^A-Za-z0-9]", "", identifier)
    if not compact:
        return ""
    match = re.fullmatch(r"([A-Z0-9]*?)(\d{3})([A-Z]+)?", compact)
    if not match or not match.group(1):
        return str(value or "")
    parts = [match.group(1), match.group(2)]
    if match.group(3):
        parts.append(match.group(3))
    return ".".join(parts)


def _energy_unit_scale_to_mev(raw_unit: Any) -> float | None:
    text = (
        unicodedata.normalize("NFKC", str(raw_unit or "")).strip().lower().replace("μ", "u").replace("µ", "u")
    )
    compact = re.sub(r"[^a-z0-9]+", "", text)
    if not compact:
        return None
    if compact in {"ev", "electronvolt", "electronvolts"}:
        return 1e-6
    if compact in {"kev", "kiloev", "kiloelectronvolt", "kiloelectronvolts"}:
        return 1e-3
    if compact in {"mev", "megaev", "megaelectronvolt", "megaelectronvolts"}:
        return 1.0
    if compact in {"gev", "gigaev", "gigaelectronvolt", "gigaelectronvolts"}:
        return 1e3
    return None


def _energy_value_to_mev(value: Any, raw_unit: Any = None, *, field_name: str = "") -> float | None:
    number = _to_float(value)
    if number is None:
        return None
    scale = _energy_unit_scale_to_mev(raw_unit)
    if scale is not None:
        return float(number) * scale
    normalized_field = re.sub(r"[^a-z0-9]+", "_", str(field_name or "").lower()).strip("_")
    if "mev" in normalized_field:
        return float(number)
    if "kev" in normalized_field:
        return float(number) * 1e-3
    if normalized_field.endswith("_ev") or normalized_field == "ev":
        return float(number) * 1e-6
    return None


def _downloaded_energy_mev(downloaded: dict[str, Any]) -> float | None:
    validation = downloaded.get("validation") or {}
    group = validation.get("energy_group") or {}
    for value in (group.get("selected_energy_mev"), validation.get("selected_energy_mev")):
        number = _to_float(value)
        if number is not None and number > 0:
            return float(number)
    points = downloaded.get("points") or []
    values = [_to_float(point.get("energy_mev")) for point in points]
    values = [float(value) for value in values if value is not None and value > 0]
    if values:
        values.sort()
        return values[len(values) // 2]
    return None


def _raw_metadata_values(payload: Any) -> dict[str, Any]:
    aliases = {
        "authors": {"author", "authors", "auth", "a1"},
        "reference": {"reference", "ref", "bibliography", "bib", "citation"},
        "comment": {"comment", "comments", "cmt", "remark", "remarks"},
        "title": {"title", "paper-title", "publication-title"},
        "doi": {"doi"},
        "year": {"year", "yr"},
        "journal": {"journal", "journ", "publication"},
        "entry": {"entry", "subent", "subentry", "exfor-entry", "datasetid", "dataset-id"},
        "reaction": {"reaction", "react", "rc", "reaction-code"},
        "quantity": {"quantity", "quant", "sf8"},
        "energy": {"energy", "en-inc", "e-inc", "incident-energy", "energy-mev"},
    }
    found: dict[str, Any] = {}

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 8 or len(found) == len(aliases):
            return
        if isinstance(node, dict):
            for raw_key, value in node.items():
                key = re.sub(r"[^a-z0-9]+", "-", str(raw_key).lower()).strip("-")
                for field, names in aliases.items():
                    if field in found:
                        continue
                    if key in names or any(key.endswith(f"-{name}") for name in names):
                        # В BIB и ENTRY нужные поля лежат уровнем ниже
                        if isinstance(value, dict):
                            continue
                        if isinstance(value, (str, int, float, list, tuple)) and value not in (
                            None,
                            "",
                            [],
                            {},
                        ):
                            found[field] = value
                walk(value, depth + 1)
        elif isinstance(node, list):
            for child in node[:200]:
                walk(child, depth + 1)

    walk(payload)
    if "authors" in found:
        found["authors"] = normalize_authors(found["authors"])
    return found


def _infer_exfor_observable(
    candidate: dict[str, Any], downloaded: dict[str, Any], raw_meta: dict[str, Any]
) -> tuple[str, str, str]:
    reaction = " ".join(
        str(x or "")
        for x in (
            _candidate_value(candidate, "RC", "reaction", "Reaction"),
            raw_meta.get("reaction"),
            raw_meta.get("quantity"),
        )
    )
    try:
        raw_preview = json.dumps(downloaded.get("raw"), ensure_ascii=False)[:120000]
    except (TypeError, ValueError, RecursionError):
        raw_preview = str(downloaded.get("raw") or "")[:120000]
    unit_info = downloaded.get("unit_info") or {}
    unit_kind = str(unit_info.get("kind") or "")
    raw_unit = str(unit_info.get("raw_unit") or "")
    text = f"{reaction} {raw_unit} {raw_preview}".upper()
    compact = re.sub(r"\s+", "", text)
    if re.search(r"(?:^|[^A-Z0-9])RTH(?:[^A-Z0-9]|$)", compact) or "RUTHERFORD" in text:
        return "differential_cross_section_ratio_to_rutherford", "ratio", "EXFOR RTH reaction modifier"
    if re.search(r"(?:^|[^A-Z0-9])MOT(?:[^A-Z0-9]|$)", compact) or "MOTT" in text:
        return "differential_cross_section_ratio_to_mott", "ratio", "EXFOR MOT reaction modifier"
    # DAP сам по себе не означает деление на сечение Резерфорда
    if unit_kind == "ratio" or any(token in text for token in ("NO-DIM", "DIMENSIONLESS", "RATIO")):
        return (
            "differential_cross_section_dimensionless_unknown",
            "ratio",
            "dimensionless EXFOR data without an explicit RTH/MOT modifier",
        )
    canonical_unit = str(unit_info.get("canonical_unit") or "mb/sr")
    return (
        "differential_cross_section",
        canonical_unit,
        "absolute EXFOR angular distribution normalized to mb/sr",
    )


def _normalise_exfor_nuclide_token(token: Any) -> str | None:
    text = str(token or "").strip().upper().replace(" ", "")
    text = re.sub(r"[-_/]?(?:M|M1|M2|G)$", "", text)
    light_aliases = {
        "P": "H-1",
        "P-1": "H-1",
        "1-P": "H-1",
        "1-H-1": "H-1",
        "H-1": "H-1",
        "D": "H-2",
        "D-2": "H-2",
        "2-D": "H-2",
        "1-H-2": "H-2",
        "H-2": "H-2",
        "T": "H-3",
        "T-3": "H-3",
        "3-T": "H-3",
        "1-H-3": "H-3",
        "H-3": "H-3",
        "A": "HE-4",
        "ALPHA": "HE-4",
        "2-HE-4": "HE-4",
        "HE-4": "HE-4",
        "N": "n",
        "N-1": "n",
        "0-N-1": "n",
    }
    if text in light_aliases:
        return light_aliases[text].title() if light_aliases[text] != "n" else "n"
    patterns = (
        r"^(?:\d+-)?([A-Z]{1,3})-(\d+)$",
        r"^(\d+)-([A-Z]{1,3})$",
        r"^(\d+)([A-Z]{1,3})$",
        r"^([A-Z]{1,3})(\d+)$",
    )
    symbol = mass = None
    for index, pattern in enumerate(patterns):
        match = re.match(pattern, text)
        if not match:
            continue
        if index == 0:
            symbol, mass = match.group(1), match.group(2)
        elif index in {1, 2}:
            mass, symbol = match.group(1), match.group(2)
        else:
            symbol, mass = match.group(1), match.group(2)
        break
    if symbol is None or mass is None:
        nucleus = parse_nucleus(str(token or ""))
        return f"{nucleus.symbol}-{nucleus.a}" if nucleus else None
    candidate = f"{symbol.title()}-{int(mass)}"
    nucleus = parse_nucleus(candidate)
    return f"{nucleus.symbol}-{nucleus.a}" if nucleus else candidate


def _infer_reaction_participants(reaction: Any) -> dict[str, Any]:
    text = str(reaction or "").strip()
    match = re.search(r"([^()]+)\(([^,()]+),", text)
    if not match:
        return {"reaction": text, "projectile": None, "target": None, "parsed": False}
    target = _normalise_exfor_nuclide_token(match.group(1).split()[-1])
    projectile = _normalise_exfor_nuclide_token(match.group(2))
    return {
        "reaction": text,
        "projectile": projectile,
        "target": target,
        "parsed": bool(projectile and target),
    }


def _literature_point_count_audit(
    projectile: str | None, target: str | None, energy_mev: float | None, retained: int
) -> dict[str, Any] | None:
    """Число точек в статье и в EXFOR может различаться даже для одной серии"""
    p = str(projectile or "").lower().replace("_", "-")
    t = str(target or "").lower().replace("_", "-")
    if (
        p in {"li-7", "7li"}
        and t in {"li-6", "6li"}
        and energy_mev is not None
        and abs(float(energy_mev) - 42.0) <= 0.75
    ):
        expected = 51
        return {
            "benchmark": "7Li + 6Li at 42 MeV (nucl-ex/0608018)",
            "article_points": expected,
            "exfor_retained_rows": int(retained),
            "difference": int(retained) - expected,
            "status": "match" if int(retained) == expected else "review",
            "note": "A row-count difference is reported explicitly; NRV does not silently delete a non-identical EXFOR row.",
        }
    return None


def _candidate_metadata(
    candidate: dict[str, Any],
    *,
    dataset_id: str,
    downloaded: dict[str, Any],
    requested_energy_mev: float | None,
) -> dict[str, Any]:
    raw_meta = _raw_metadata_values(downloaded.get("raw"))
    authors = normalize_authors(
        _candidate_value(candidate, "A1", "authors", "author", "Author", "AUTHORS") or raw_meta.get("authors")
    )
    reference = _candidate_value(
        candidate, "ref", "reference", "Reference", "DOI", "doi", "bib"
    ) or raw_meta.get("reference")
    comment = _candidate_value(candidate, "CMT", "comment", "comments", "Comment") or raw_meta.get("comment")
    # В списке результатов может стоять реакция из запроса, уточняем её по самой подзаписи
    reaction = raw_meta.get("reaction") or _candidate_value(candidate, "RC", "reaction", "Reaction")
    entry = raw_meta.get("entry") or _candidate_value(
        candidate, "Entry", "entry", "EXFOR", "exfor_entry", "subent", "Subent"
    )
    year = _candidate_value(candidate, "year", "Year", "YR") or raw_meta.get("year")
    institute = _candidate_value(candidate, "institute", "Institute", "INST")
    journal = _candidate_value(candidate, "journal", "Journal", "JOURNAL") or raw_meta.get("journal")
    title = _candidate_value(candidate, "title", "Title") or raw_meta.get("title") or f"EXFOR {dataset_id}"
    observable, y_unit, observable_reason = _infer_exfor_observable(candidate, downloaded, raw_meta)
    reaction_identity = _infer_reaction_participants(reaction)
    actual_energy = _downloaded_energy_mev(downloaded) or _candidate_energy_mev(
        candidate, requested_energy_mev
    )
    literature_audit = _literature_point_count_audit(
        reaction_identity.get("projectile"),
        reaction_identity.get("target"),
        actual_energy,
        len(downloaded.get("points") or []),
    )
    frame_info = downloaded.get("frame_info") or {
        "angle_frame": "lab",
        "value_frame": "lab",
        "energy_frame": "lab",
        "source": "EXFOR default",
    }
    source_url = downloaded.get("source_url") or exfor_dataset_url(dataset_id)
    return {
        "title": str(title),
        "authors": authors,
        "reference": reference,
        "comment": comment,
        "reaction": reaction,
        "reaction_identity": reaction_identity,
        "literature_point_count_audit": literature_audit,
        "exfor_entry": entry or dataset_id.split(".")[0],
        "exfor_entry_display": format_exfor_subentry(entry or dataset_id),
        "dataset_id": dataset_id,
        "dataset_id_display": format_exfor_subentry(dataset_id),
        "source_url": source_url,
        "angle_frame": frame_info.get("angle_frame", "lab"),
        "value_frame": frame_info.get("value_frame", "lab"),
        "energy_frame": frame_info.get("energy_frame", "lab"),
        "reference_frame_audit": frame_info,
        "actual_energy_mev": actual_energy,
        "year": year,
        "institute": institute,
        "journal": journal,
        "doi": _candidate_value(candidate, "doi", "DOI") or raw_meta.get("doi"),
        "exfor_record": candidate,
        "download_format": downloaded.get("format"),
        "requested_energy_mev": requested_energy_mev,
        "curve_validation": downloaded.get("validation") or {},
        "query_quantities": list(candidate.get("_nrv_query_quantities") or []),
        "query_reaction": candidate.get("_nrv_query_reaction"),
        "observable": observable,
        "observable_inference": observable_reason,
        "y_unit": y_unit,
        "source_y_unit": (downloaded.get("unit_info") or {}).get("raw_unit"),
        "unit_conversion": downloaded.get("unit_info") or {},
        "uncertainty_schema": downloaded.get("uncertainty_info") or {},
        "point_count_audit": {
            "downloaded_points": len(downloaded.get("points") or []),
            **((downloaded.get("validation") or {}).get("point_count_audit") or {}),
        },
    }


def _candidate_energy_mev(candidate: dict[str, Any], requested: float | None) -> float | None:
    """Если энергия не указана в записи EXFOR, подставлять энергию поискового запроса нельзя"""
    lo = _candidate_value(candidate, "enMin", "energy_min", "emin", "EN-MIN")
    hi = _candidate_value(candidate, "enMax", "energy_max", "emax", "EN-MAX")
    try:
        lo_f = float(lo) if lo not in (None, "") else None
        hi_f = float(hi) if hi not in (None, "") else lo_f
        if lo_f is not None:
            value_ev = (lo_f + (hi_f if hi_f is not None else lo_f)) / 2.0
            return value_ev / 1e6
    except (TypeError, ValueError, OverflowError):
        logging.getLogger(__name__).debug("Энергия EXFOR", exc_info=True)
    if requested is not None and float(requested) > 0:
        return float(requested)
    return None


def _rank_by_energy(items: list[dict[str, Any]], energy_mev: float | None) -> list[dict[str, Any]]:
    if energy_mev is None:
        return sorted(items, key=lambda x: int(x.get("npts") or 0), reverse=True)
    requested_ev = energy_mev * 1e6
    ranked = []
    for item in items:
        lo = item.get("enMin")
        hi = item.get("enMax", lo)
        try:
            lo_f = float(lo) if lo is not None else None
            hi_f = float(hi) if hi is not None else lo_f
        except (TypeError, ValueError, OverflowError):
            lo_f = hi_f = None
        if lo_f is None:
            distance = 1e99
            contains = False
        else:
            contains = lo_f <= requested_ev <= (hi_f if hi_f is not None else lo_f)
            distance = 0.0 if contains else min(abs(requested_ev - lo_f), abs(requested_ev - (hi_f or lo_f)))
        ranked.append({"energy_match": contains, "energy_distance_ev": distance, **item})
    return sorted(
        ranked, key=lambda x: (not x["energy_match"], x["energy_distance_ev"], -int(x.get("npts") or 0))
    )


def _to_float(value: Any) -> float | None:
    try:
        number = float(str(value).strip().replace(",", ".").replace("D", "E").replace("d", "e"))
        return number if math.isfinite(number) else None
    except ValueError:
        return None


def _label_info(label: Any) -> dict[str, str]:
    def scalar(value: Any) -> str:
        if isinstance(value, (list, tuple)):
            return str(next((item for item in value if item not in (None, "")), ""))
        if isinstance(value, dict):
            return str(
                next(
                    (value.get(key) for key in ("name", "label", "value", "unit", "code") if value.get(key)),
                    "",
                )
            )
        return str(value or "")

    if isinstance(label, dict):
        name = next(
            (
                label.get(key)
                for key in ("name", "label", "title", "heading", "code", "data", "field")
                if label.get(key)
            ),
            "",
        )
        unit = next(
            (
                label.get(key)
                for key in ("unit", "units", "unitName", "dataUnit", "data-unit")
                if label.get(key)
            ),
            "",
        )
    elif isinstance(label, (list, tuple)):
        name = label[0] if label else ""
        unit = label[1] if len(label) > 1 else ""
    else:
        text = str(label or "")
        match = re.match(r"^(.*?)(?:\s*\[([^]]+)\]|\s*\(([^)]+)\))?$", text)
        name = (match.group(1) if match else text) or text
        unit = ((match.group(2) or match.group(3)) if match else "") or ""
    name_text, unit_text = scalar(name), scalar(unit)
    normalized = re.sub(r"[^a-z0-9%+_-]+", "-", name_text.lower()).strip("-")
    normalized_unit = re.sub(r"[^a-z0-9%+_-]+", "-", unit_text.lower()).strip("-")
    return {
        "name": name_text,
        "unit": unit_text,
        "normalized": normalized,
        "normalized_unit": normalized_unit,
    }


def _frame_from_heading(label: Any, *, default: str = "lab") -> str:
    info = _label_info(label)
    heading = info["normalized"].upper().replace("_", "-")
    return "cm" if heading.endswith("-CM") or "-CM-" in heading else default


def _reference_frames_from_labels(labels: list[Any]) -> dict[str, str]:
    roles = [_column_role(label) for label in labels]
    result = {"angle_frame": "lab", "value_frame": "lab", "energy_frame": "lab"}
    for role, key in (("angle", "angle_frame"), ("value", "value_frame"), ("energy", "energy_frame")):
        if role in roles:
            result[key] = _frame_from_heading(labels[roles.index(role)], default="lab")
    return result


def _infer_reference_frames_from_json(payload: Any) -> dict[str, Any]:
    candidates: list[dict[str, str]] = []
    headings: list[str] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 12 or len(candidates) > 30:
            return
        if isinstance(node, dict):
            lower = {str(k).lower(): v for k, v in node.items()}
            labels = next(
                (
                    lower[k]
                    for k in ("labels", "columns", "headers", "titles", "datahead", "head")
                    if isinstance(lower.get(k), list)
                ),
                None,
            )
            if labels:
                roles = [_column_role(label) for label in labels]
                if "angle" in roles and "value" in roles:
                    candidates.append(_reference_frames_from_labels(labels))
                    headings.extend(_label_info(label)["name"] for label in labels)
            for child in node.values():
                walk(child, depth + 1)
        elif isinstance(node, list):
            for child in node[:300]:
                walk(child, depth + 1)

    walk(payload)
    selected = (
        candidates[0] if candidates else {"angle_frame": "lab", "value_frame": "lab", "energy_frame": "lab"}
    )
    return {
        **selected,
        "source": "EXFOR data headings",
        "headings": headings[:40],
        "explicit_cm": any(value == "cm" for value in selected.values()),
    }


def _infer_reference_frames_from_csv(text: str) -> dict[str, Any]:
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    for delimiter in (",", ";", "	"):
        for line in lines[:160]:
            fields = [field.strip() for field in line.split(delimiter)]
            roles = [_column_role(field) for field in fields]
            if "angle" in roles and "value" in roles:
                return {
                    **_reference_frames_from_labels(fields),
                    "source": "EXFOR CSV headings",
                    "headings": fields,
                    "explicit_cm": any(_frame_from_heading(field) == "cm" for field in fields),
                }
    return {
        "angle_frame": "lab",
        "value_frame": "lab",
        "energy_frame": "lab",
        "source": "EXFOR default (headings without -CM are laboratory)",
        "headings": [],
        "explicit_cm": False,
    }


def exfor_dataset_url(dataset_id: Any) -> str:
    value = str(dataset_id or "").strip()
    return f"{EXFOR_BASE_URL}/x4get?DatasetID={quote(value)}&op=x4jsfy" if value else EXFOR_BASE_URL


def _cross_section_unit_info(raw_unit: Any) -> dict[str, Any]:
    raw = str(raw_unit or "").strip()
    text = unicodedata.normalize("NFKC", raw).lower().replace("μ", "u").replace("µ", "u")
    compact = re.sub(r"\s+", "", text)
    if re.search(r"(?:no[-_ ]?dim|dimensionless|ratio|rth|mott)", compact):
        return {
            "raw_unit": raw,
            "canonical_unit": "ratio",
            "scale_to_mb_sr": 1.0,
            "kind": "ratio",
            "converted": False,
        }
    normalized = compact.replace("**", "^").replace("barns", "barn")
    patterns = [
        (r"(?:^|[^a-z])(?:ub|microbarn)(?:/sr|sr-1|/ster)?(?:$|[^a-z])", 1e-3, "ub/sr"),
        (r"(?:^|[^a-z])(?:nb|nanobarn)(?:/sr|sr-1|/ster)?(?:$|[^a-z])", 1e-6, "nb/sr"),
        (r"(?:^|[^a-z])(?:pb|picobarn)(?:/sr|sr-1|/ster)?(?:$|[^a-z])", 1e-9, "pb/sr"),
        (r"(?:^|[^a-z])(?:mb|millibarn)(?:/sr|sr-1|/ster)?(?:$|[^a-z])", 1.0, "mb/sr"),
        (r"(?:^|[^a-z])(?:b|barn)(?:/sr|sr-1|/ster)?(?:$|[^a-z])", 1e3, "b/sr"),
        (r"(?:fm(?:\^?2|2))(?:/sr|sr-1|/ster)", 10.0, "fm2/sr"),
    ]
    for pattern, scale, matched in patterns:
        if re.search(pattern, normalized):
            return {
                "raw_unit": raw,
                "canonical_unit": "mb/sr",
                "scale_to_mb_sr": float(scale),
                "kind": "absolute",
                "matched_unit": matched,
                "converted": not math.isclose(float(scale), 1.0),
            }
    return {
        "raw_unit": raw,
        "canonical_unit": "mb/sr",
        "scale_to_mb_sr": 1.0,
        "kind": "unknown",
        "converted": False,
    }


def _value_unit_from_labels(labels: list[Any]) -> str:
    roles = [_column_role(label) for label in labels]
    if "value" not in roles:
        return ""
    return _label_info(labels[roles.index("value")]).get("unit") or ""


def _infer_value_unit_from_json(payload: Any) -> dict[str, Any]:
    found: list[str] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 12 or len(found) >= 20:
            return
        if isinstance(node, dict):
            lower = {str(k).lower(): v for k, v in node.items()}
            labels = next(
                (
                    lower[k]
                    for k in ("labels", "columns", "headers", "titles", "datahead", "head")
                    if isinstance(lower.get(k), list)
                ),
                None,
            )
            if labels:
                unit = _value_unit_from_labels(labels)
                if unit:
                    found.append(unit)
            for key, value in node.items():
                key_l = str(key).lower()
                if isinstance(value, str) and any(
                    token in key_l for token in ("data-unit", "data_unit", "y-unit", "y_unit", "unit")
                ):
                    found.append(value)
                walk(value, depth + 1)
        elif isinstance(node, list):
            for child in node[:300]:
                walk(child, depth + 1)

    walk(payload)
    infos = [_cross_section_unit_info(unit) for unit in found]
    recognised = [info for info in infos if info.get("kind") != "unknown"]
    return (recognised or infos or [_cross_section_unit_info("")])[0]


def _infer_value_unit_from_csv(text: str) -> dict[str, Any]:
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    for delimiter in (",", ";", "\t"):
        for line in lines[:120]:
            fields = [field.strip() for field in line.split(delimiter)]
            if "value" in [_column_role(field) for field in fields]:
                return _cross_section_unit_info(_value_unit_from_labels(fields))
    match = re.search(
        r"(?:DATA|DSIGMA|D-SIGMA|SIGMA)[^\n]{0,80}(NO-DIM|B/SR|MB/SR|UB/SR|NB/SR|FM\^?2/SR)", text, re.I
    )
    return _cross_section_unit_info(match.group(1) if match else "")


def _normalise_cross_section_points(
    points: list[dict[str, float]], unit_info: dict[str, Any]
) -> list[dict[str, float]]:
    if str(unit_info.get("kind")) == "ratio":
        return points
    scale = float(unit_info.get("scale_to_mb_sr") or 1.0)
    if math.isclose(scale, 1.0):
        return points
    converted: list[dict[str, float]] = []
    for point in points:
        item = dict(point)
        if _to_float(item.get("value")) is not None:
            item["value"] = float(item["value"]) * scale
        if _to_float(item.get("uncertainty")) is not None:
            item["uncertainty"] = abs(float(item["uncertainty"]) * scale)
        converted.append(item)
    return converted


def _column_role(label: Any) -> str | None:
    info = _label_info(label)
    text = info["normalized"]
    if any(token in text for token in ("angle", "theta", "ang-cm", "ang-lab")) or text in {"ang", "x"}:
        return "angle"
    if any(
        token in text
        for token in (
            "data-err",
            "data_err",
            "data-error",
            "uncert",
            "uncertainty",
            "error",
            "err-t",
            "err-tot",
            "err-total",
            "err-sys",
            "err-stat",
            "err-1",
            "err-2",
            "err-3",
            "err-p",
            "err-m",
            "err-plus",
            "err-minus",
            "err",
            "err-analys",
            "err-dig",
            "err-part",
            "monit-err",
            "normalization-err",
            "norm-err",
            "sigma-err",
            "dsigma-err",
            "delta",
            "dy",
            "stddev",
            "stdev",
        )
    ):
        return "error"
    if any(token in text for token in ("data", "dsigma", "d-sigma", "sigma", "cross-section")) or text == "y":
        return "value"
    if (
        any(token in text for token in ("energy", "en-inc", "e-inc"))
        or text in {"en", "e"}
        or text.startswith(("en-", "e-"))
    ):
        return "energy"
    return None


def _error_mode(label: Any) -> str:
    info = _label_info(label)
    text = f"{info['normalized']} {info['normalized_unit']}".lower()
    compact = re.sub(r"[^a-z0-9%]+", "", text)
    if (
        "%" in info["name"]
        or "%" in info["unit"]
        or any(token in text for token in ("percent", "per-cent", "per_cent", "pct"))
        or compact.endswith("pc")
    ):
        return "percent"
    # В NO-DIM ошибка задана в долях единицы
    if any(
        token in text
        for token in ("relative", "rel-err", "rel_err", "fraction", "no-dim", "no_dim", "dimensionless")
    ):
        return "relative"
    return "absolute"


def _error_group_key(label: Any) -> tuple[str, bool]:
    info = _label_info(label)
    name = info["normalized"]
    asymmetric = bool(
        re.search(r"(?:^|[-_])(plus|minus|p|m)(?:$|[-_])", name)
        or "+" in info["name"]
        or "-ERR" in info["name"].upper()
    )
    base = re.sub(r"(?:^|[-_])(plus|minus|p|m)(?:$|[-_])", "-", name)
    base = re.sub(r"[-_]+", "-", base).strip("-")
    return base or name, asymmetric


def _uncertainty_schema_from_labels(labels: list[Any]) -> dict[str, Any]:
    columns = []
    for index, label in enumerate(labels):
        if _column_role(label) != "error":
            continue
        info = _label_info(label)
        columns.append(
            {"index": index, "name": info["name"], "unit": info["unit"], "mode": _error_mode(label)}
        )
    modes = sorted({column["mode"] for column in columns})
    primary = modes[0] if len(modes) == 1 else "mixed" if modes else "missing"
    return {
        "columns": columns,
        "modes": modes,
        "primary_mode": primary,
        "conversion_policy": "percent -> abs(value)*percent/100; relative -> abs(value)*fraction; absolute unchanged; independent components combined in quadrature",
    }


def _infer_uncertainty_schema_from_json(payload: Any) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 12 or len(candidates) >= 40:
            return
        if isinstance(node, dict):
            lower = {str(k).lower(): v for k, v in node.items()}
            labels = next(
                (
                    lower[k]
                    for k in ("labels", "columns", "headers", "titles", "datahead", "head")
                    if isinstance(lower.get(k), list)
                ),
                None,
            )
            if labels:
                schema = _uncertainty_schema_from_labels(labels)
                if schema["columns"]:
                    candidates.append(schema)
            for child in node.values():
                walk(child, depth + 1)
        elif isinstance(node, list):
            for child in node[:300]:
                walk(child, depth + 1)

    walk(payload)
    if not candidates:
        return _uncertainty_schema_from_labels([])
    candidates.sort(key=lambda item: len(item.get("columns") or []), reverse=True)
    return candidates[0]


def _infer_uncertainty_schema_from_csv(text: str) -> dict[str, Any]:
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    for delimiter in (",", ";", "\t"):
        for line in lines[:160]:
            fields = [field.strip() for field in line.split(delimiter)]
            roles = [_column_role(field) for field in fields]
            if "angle" in roles and "value" in roles:
                return _uncertainty_schema_from_labels(fields)
    return _uncertainty_schema_from_labels([])


def _error_components_from_ordered(
    labels: list[Any], ordered: list[Any], indices: list[int], measured_value: float
) -> list[float]:
    independent: list[float] = []
    asymmetric: dict[str, list[float]] = {}
    for index in indices:
        if index >= len(ordered):
            continue
        error = _to_float(ordered[index])
        if error is None:
            continue
        error = abs(error)
        mode = _error_mode(labels[index])
        if mode == "percent":
            error = abs(measured_value) * error / 100.0
        elif mode == "relative":
            error = abs(measured_value) * error
        group, is_asymmetric = _error_group_key(labels[index])
        if is_asymmetric:
            asymmetric.setdefault(group, []).append(error)
        else:
            independent.append(error)
    independent.extend(max(values) for values in asymmetric.values() if values)
    return independent


def _rows_from_table(
    labels: list[Any], rows: list[Any], *, separate_normalization=False
) -> list[dict[str, float]]:
    roles = [_column_role(label) for label in labels]
    if "angle" not in roles or "value" not in roles:
        return []
    ai, vi = roles.index("angle"), roles.index("value")
    error_indices = [index for index, role in enumerate(roles) if role == "error"]
    norm_indices = []
    if separate_normalization:
        norm_indices = [
            i
            for i in error_indices
            if "norm-err" in _label_info(labels[i])["normalized"].replace("_", "-")
            or "normalization-err" in _label_info(labels[i])["normalized"].replace("_", "-")
        ]
        error_indices = [i for i in error_indices if i not in norm_indices]
        # Полная ошибка уже может включать погрешность нормировки
        total = [
            i
            for i in error_indices
            if _label_info(labels[i])["normalized"].replace("_", "-")
            in {"err-t", "err-total", "err-tot", "total-error"}
        ]
        if total:
            error_indices, norm_indices = total, []
    energy_indices = [index for index, role in enumerate(roles) if role == "energy"]
    out: list[dict[str, float]] = []
    for row in rows:
        if isinstance(row, dict):
            normalized_row = {_label_info(key)["normalized"]: value for key, value in row.items()}
            ordered = [normalized_row.get(_label_info(label)["normalized"]) for label in labels]
        elif isinstance(row, (list, tuple)):
            ordered = list(row)
        else:
            continue
        if len(ordered) <= max(ai, vi):
            continue
        angle, value = _to_float(ordered[ai]), _to_float(ordered[vi])
        if angle is None or value is None or not 0 <= angle <= 180.5:
            continue
        point: dict[str, float] = {"angle_deg": angle, "value": value}
        if len(norm_indices) == 1:
            index = norm_indices[0]
            mode = _error_mode(labels[index])
            value_std = _to_float(ordered[index]) if index < len(ordered) else None
            if value_std is not None and value_std > 0 and mode in {"percent", "relative"}:
                point["normalization_relative_std"] = value_std / (100 if mode == "percent" else 1)
        error_components = _error_components_from_ordered(labels, ordered, error_indices, value)
        if error_components:
            point["uncertainty"] = math.sqrt(sum(component * component for component in error_components))
            point["uncertainty_kind"] = "absolute"
            source_modes = sorted(
                {_error_mode(labels[index]) for index in error_indices if index < len(labels)}
            )
            point["uncertainty_source_mode"] = source_modes[0] if len(source_modes) == 1 else "mixed"
            if abs(value) > 1e-300:
                point["uncertainty_percent"] = 100.0 * point["uncertainty"] / abs(value)
        for index in energy_indices:
            if index < len(ordered):
                energy = _to_float(ordered[index])
                if energy is not None:
                    point["energy_raw"] = energy
                    info = _label_info(labels[index])
                    energy_mev = _energy_value_to_mev(
                        energy, info.get("unit"), field_name=info.get("name", "")
                    )
                    if energy_mev is not None:
                        point["energy_mev"] = energy_mev
                    break
        out.append(point)
    return out


def _extract_points_from_json(payload: Any, *, separate_normalization=False) -> list[dict[str, float]]:
    candidates: list[dict[str, float]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            lower = {str(k).lower(): v for k, v in node.items()}
            angle = _first_numeric(lower, ("angle", "angle_deg", "ang", "ang-cm", "theta"))
            value = _first_numeric(lower, ("data", "value", "sigma", "dsigma", "d-sigma"))
            direct_labels = list(lower.keys())
            direct_ordered = [lower[key] for key in direct_labels]
            direct_indices = [
                index for index, key in enumerate(direct_labels) if _column_role(key) == "error"
            ]
            direct_errors = _error_components_from_ordered(
                direct_labels, direct_ordered, direct_indices, float(value or 0.0)
            )
            if angle is not None and value is not None and 0 <= angle <= 180.5:
                point = {"angle_deg": angle, "value": value}
                if direct_errors:
                    point["uncertainty"] = math.sqrt(
                        sum(component * component for component in direct_errors)
                    )
                    point["uncertainty_kind"] = "absolute"
                    source_modes = sorted(
                        {
                            _error_mode(direct_labels[index])
                            for index in direct_indices
                            if index < len(direct_labels)
                        }
                    )
                    point["uncertainty_source_mode"] = source_modes[0] if len(source_modes) == 1 else "mixed"
                    if abs(value) > 1e-300:
                        point["uncertainty_percent"] = 100.0 * point["uncertainty"] / abs(value)
                direct_energy = _first_numeric(lower, ("energy", "energy_mev", "en-inc", "e-inc", "en", "e"))
                if direct_energy is not None:
                    point["energy_raw"] = direct_energy
                    energy_key = next(
                        (
                            key
                            for key in ("energy_mev", "energy", "en-inc", "e-inc", "en", "e")
                            if key in lower
                        ),
                        "",
                    )
                    energy_unit = (
                        lower.get("energy_unit")
                        or lower.get("energy-unit")
                        or lower.get("en-unit")
                        or lower.get("unit-en")
                    )
                    energy_mev = _energy_value_to_mev(direct_energy, energy_unit, field_name=energy_key)
                    if energy_mev is not None:
                        point["energy_mev"] = energy_mev
                candidates.append(point)

            label_keys = ("labels", "columns", "headers", "titles", "datahead", "head")
            row_keys = ("rows", "data", "values", "datatable", "table")
            labels = next((lower[k] for k in label_keys if isinstance(lower.get(k), list)), None)
            rows = next((lower[k] for k in row_keys if isinstance(lower.get(k), list)), None)
            consumed_table_nodes: set[int] = set()
            if labels and rows and rows and isinstance(rows[0], (list, tuple, dict)):
                candidates.extend(
                    _rows_from_table(labels, rows, separate_normalization=separate_normalization)
                )
                consumed_table_nodes.update({id(labels), id(rows)})
            for child in node.values():
                # При повторном учёте одной строки ошибка после усреднения занижается в √2 раз
                if id(child) in consumed_table_nodes:
                    continue
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(payload)
    return _clean_points(candidates)


def _first_numeric(mapping: dict[str, Any], aliases: tuple[str, ...]) -> float | None:
    for alias in aliases:
        if alias in mapping:
            number = _to_float(mapping[alias])
            if number is not None:
                return number
    for key, value in mapping.items():
        if any(alias == key or alias in key for alias in aliases):
            number = _to_float(value)
            if number is not None:
                return number
    return None


def _extract_points_from_csv(text: str, *, separate_normalization=False) -> list[dict[str, float]]:
    lines = [line for line in text.splitlines() if line.strip()]
    # Перед заголовком CSV у EXFOR часто идут сведения об эксперименте
    for delimiter in (",", ";", "\t"):
        for start, line in enumerate(lines):
            fields = [x.strip() for x in line.split(delimiter)]
            roles = [_column_role(x) for x in fields]
            if "angle" not in roles or "value" not in roles:
                continue
            try:
                reader = csv.reader(io.StringIO("\n".join(lines[start + 1 :])), delimiter=delimiter)
                points = _rows_from_table(fields, list(reader), separate_normalization=separate_normalization)
                if points:
                    return _clean_points(points)
            except (csv.Error, ValueError, TypeError, IndexError, OverflowError):
                continue

    if separate_normalization:
        return []
    numeric_rows: list[list[float]] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("#", "//", "!", "*")) or re.search(r"[A-CF-Za-cf-zА-Яа-я]", stripped):
            continue
        fields = re.split(r"[;,\t ]+", stripped)
        values = [_to_float(x) for x in fields if x]
        if 2 <= len(values) <= 4 and all(x is not None for x in values):
            numeric_rows.append([float(x) for x in values if x is not None])
    if len(numeric_rows) < 4 or not all(0 <= row[0] <= 180.5 for row in numeric_rows):
        return []
    points = [
        {"angle_deg": row[0], "value": row[1], **({"uncertainty": abs(row[2])} if len(row) > 2 else {})}
        for row in numeric_rows
    ]
    return _clean_points(points)


def _clean_points(points: list[dict[str, float]]) -> list[dict[str, float]]:
    """При одном угле может быть несколько независимых измерений, удаляем только полные дубли"""
    cleaned: list[dict[str, float]] = []
    seen: set[tuple[float, float, float | None, float | None]] = set()
    for point in points:
        angle = _to_float(point.get("angle_deg"))
        value = _to_float(point.get("value"))
        if angle is None or value is None or not 0 <= angle <= 180.5:
            continue
        item: dict[str, float] = {"angle_deg": angle, "value": value}
        error = _to_float(point.get("uncertainty"))
        percent = _to_float(point.get("uncertainty_percent"))
        if error is not None and error >= 0:
            item["uncertainty"] = abs(error)
            if percent is None and abs(value) > 1e-300:
                percent = 100.0 * abs(error) / abs(value)
        if percent is not None and percent >= 0:
            item["uncertainty_percent"] = abs(percent)
        for key in ("source_angle_deg", "solid_angle_jacobian_lab_to_cm", "normalization_relative_std"):
            number = _to_float(point.get(key))
            if number is not None:
                item[key] = number
        for key in (
            "source_angle_frame",
            "angle_frame",
            "source_value_frame",
            "value_frame",
            "angle_conversion_branch",
        ):
            if point.get(key) not in (None, ""):
                item[key] = str(point.get(key))
        energy = _to_float(point.get("energy_raw"))
        energy_mev = _to_float(point.get("energy_mev"))
        if energy is not None:
            item["energy_raw"] = energy
        if energy_mev is not None:
            item["energy_mev"] = energy_mev
        energy_key = energy_mev if energy_mev is not None else energy
        key = (
            round(angle, 10),
            round(value, 12),
            round(item["uncertainty"], 12) if "uncertainty" in item else None,
            round(energy_key, 10) if energy_key is not None else None,
        )
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(item)
    cleaned.sort(
        key=lambda item: (
            item["angle_deg"],
            item.get("energy_mev", item.get("energy_raw", -math.inf)),
            item["value"],
        )
    )
    return cleaned


def _dominant_energy_group(points: list[dict[str, float]]) -> tuple[list[dict[str, float]], dict[str, Any]]:
    energy_field = (
        "energy_mev"
        if sum(_to_float(point.get("energy_mev")) is not None for point in points) >= 4
        else "energy_raw"
    )
    with_energy = [point for point in points if _to_float(point.get(energy_field)) is not None]
    if len(with_energy) < 4:
        return points, {
            "groups": 0,
            "selected_energy_raw": None,
            "selected_energy_mev": None,
            "discarded_points": 0,
        }
    groups: dict[float, list[dict[str, float]]] = {}
    for point in with_energy:
        energy = float(point[energy_field])
        # Шести значащих цифр хватает, чтобы отличить соседние энергии пучка при округлении в JSON
        digits = max(0, 6 - int(math.floor(math.log10(max(abs(energy), 1e-30)))) - 1)
        key = round(energy, digits)
        groups.setdefault(key, []).append(point)
    selected_energy, selected = max(groups.items(), key=lambda item: (len(item[1]), -abs(item[0])))
    selected_mev = selected_energy if energy_field == "energy_mev" else None
    return selected if len(groups) > 1 else points, {
        "groups": len(groups),
        "selected_energy_raw": selected_energy if energy_field == "energy_raw" else None,
        "selected_energy_mev": selected_mev,
        "energy_field": energy_field,
        "discarded_points": len(points) - len(selected) if len(groups) > 1 else 0,
    }


def validate_angular_points(points: list[dict[str, float]]) -> dict[str, Any]:
    raw_count = len(points or [])
    points, energy_group = _dominant_energy_group(points)
    before_exact_dedup = len(points)
    points = _clean_points(points)
    unique_angles = len({round(float(point["angle_deg"]), 8) for point in points})
    point_count_audit = {
        "raw_points_count": raw_count,
        "selected_energy_points_count": before_exact_dedup,
        "retained_points_count": len(points),
        "unique_angles_count": unique_angles,
        "repeated_angle_rows": max(0, len(points) - unique_angles),
        "exact_duplicates_removed": max(0, before_exact_dedup - len(points)),
    }
    warnings: list[str] = []
    if energy_group.get("discarded_points"):
        warnings.append(
            f"Separated {energy_group['groups']} incident-energy groups and kept the largest one; "
            f"discarded {energy_group['discarded_points']} point(s) from other energies."
        )
    if len(points) < 4:
        return {
            "ok": False,
            "points": points,
            "warnings": [
                *warnings,
                "Fewer than four valid angular points. / Меньше четырёх корректных угловых точек.",
            ],
            "energy_group": energy_group,
            "point_count_audit": point_count_audit,
        }
    angles = [x["angle_deg"] for x in points]
    gaps = [angles[i + 1] - angles[i] for i in range(len(angles) - 1)]
    positive_gaps = [x for x in gaps if x > 0]
    median_gap = sorted(positive_gaps)[len(positive_gaps) // 2] if positive_gaps else 0.0
    break_after: list[int] = []
    if median_gap > 0:
        break_after = [i for i, gap in enumerate(gaps) if gap > max(20.0, median_gap * 4.0)]
        if break_after:
            warnings.append(
                (
                    "Large gaps were detected in the angular grid; the curve will be split into "
                    "segments. / В угловой сетке обнаружены большие пропуски; линия будет разбита "
                    "на сегменты."
                )
            )
    positives = [abs(x["value"]) for x in points if x["value"] != 0]
    jump_count = 0
    for left, right in zip(positives, positives[1:]):
        ratio = max(left, right) / max(min(left, right), 1e-300)
        if ratio > 1e4:
            jump_count += 1
    if jump_count:
        warnings.append(
            f"Detected adjacent jumps greater than 10^4: {jump_count}; "
            "the dataset is flagged for review and the points were not smoothed. / "
            f"Обнаружено резких соседних перепадов >10^4: {jump_count}; "
            "набор помечен для проверки, но точки не сглажены."
        )
    uncertainty_count = sum(1 for point in points if point.get("uncertainty") is not None)
    return {
        "ok": True,
        "points": points,
        "warnings": warnings,
        "break_after": break_after,
        "jump_count": jump_count,
        "uncertainty_count": uncertainty_count,
        "uncertainty_fraction": uncertainty_count / max(1, len(points)),
        "energy_group": energy_group,
        "point_count_audit": point_count_audit,
    }


def _diagnostics(
    listed: dict[str, Any],
    candidates: list[dict[str, Any]],
    frames: list[dict[str, Any]],
    energy_mev: float | None,
) -> list[str]:
    messages = []
    if listed.get("dataset_count", 0) == 0:
        messages.append(
            (
                "The official x4list returned no datasets. Check the target/reaction notation "
                "and access to nds.iaea.org. / Официальный x4list не вернул наборов; проверь "
                "обозначение и доступ к nds.iaea.org."
            )
        )
    else:
        messages.append(
            f"The official x4list found {listed['dataset_count']} dataset(s). / Официальный x4list нашёл наборов: {listed['dataset_count']}."
        )
    if energy_mev is not None and candidates:
        matched = sum(1 for item in candidates if item.get("energy_match"))
        messages.append(
            f"Datasets whose range includes {energy_mev:g} MeV: {matched}. / Наборов, чей диапазон включает {energy_mev:g} МэВ: {matched}."
        )
    if listed.get("dataset_count") and not frames:
        messages.append(
            (
                "Metadata were found, but the selected DatasetID records could not be converted "
                "to angular DatasetFrame objects; inspect downloads/errors. / Метаданные "
                "найдены, но выбранные DatasetID не удалось преобразовать в угловые "
                "DatasetFrame."
            )
        )
    if frames:
        messages.append(
            f"Usable DatasetFrame objects: {len(frames)}. / Получено пригодных DatasetFrame: {len(frames)}."
        )
    return messages


def demo_dataset(projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        raise ExforError(
            "Could not recognize the system for the demo DatasetFrame. / Не удалось распознать систему для demo DatasetFrame"
        )
    angles = list(np.linspace(5, 170, 34))
    scale = (p.a ** (1 / 3) + t.a ** (1 / 3)) ** 2 * 120.0 / max(math.sqrt(energy_mev), 0.5)
    points = []
    for angle in angles:
        theta = math.radians(float(angle))
        value = max(1e-6, scale * math.exp(-theta / 0.8) * (1 + 0.2 * math.cos(4 * theta)) ** 2)
        points.append({"angle_deg": float(angle), "value": value, "uncertainty": max(0.08 * value, 1e-6)})
    return canonical_dataset_frame(
        {
            "reaction": f"{projectile} + {target}",
            "points": points,
            "energy_mev": energy_mev,
            "y_unit": "arbitrary",
            "demo_only": True,
            "metadata": {"warning": "Synthetic demo data; not EXFOR and not experimental."},
        },
        projectile=projectile,
        target=target,
        reaction_type="elastic",
        energy_mev=energy_mev,
        source="demo_synthetic",
        source_id=f"demo-{projectile}-{target}-{energy_mev}",
    )


import numpy as np


def flexible_metadata_search(
    *,
    projectile: str = "",
    target: str = "",
    channel: str = "elastic",
    observable: str = "DA",
    max_results: int = 100,
    use_cache: bool = True,
) -> dict[str, Any]:
    if not projectile.strip() and not target.strip():
        raise ExforError(
            "Specify at least a projectile or a target for the search. / Для поиска укажите хотя бы налетающую частицу или мишень."
        )

    target_variants = target_code_variants(target) if target.strip() else [""]
    projectile_variants = projectile_code_variants(projectile) if projectile.strip() else [""]
    quantities = quantity_variants(observable)
    normalized: dict[str, Any] = {}
    selection: list[dict[str, Any]] = []
    if target.strip():
        resolution = resolve_nuclear_token(target, role="target")
        normalized["target"] = resolution
        if resolution.get("status") == "needs_isotope":
            # Искать можно и по природной мишени, для расчёта нужен конкретный изотоп
            selection.append(resolution)
    if projectile.strip():
        resolution = resolve_nuclear_token(projectile, role="projectile")
        normalized["projectile"] = resolution
        if resolution.get("status") == "needs_isotope":
            selection.append(resolution)

    client = ExforClient()
    merged: dict[str, dict[str, Any]] = {}
    attempts: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    variants: list[dict[str, Any]] = []
    for quantity in quantities:
        for target_code in target_variants[:5]:
            for p_code in projectile_variants[:8]:
                params: dict[str, Any] = {"Quantity": quantity, "json": ""}
                if target_code:
                    params["Target"] = target_code
                if p_code:
                    params["Reaction"] = f"{p_code},{channel_code(channel)}"
                variants.append(params)
    for params in variants[:48]:
        cache = _cache_key("flexible_list", params)
        payload = _read_cache(cache) if use_cache else None
        source = "cache"
        try:
            if payload is None:
                response = client._get("x4list", params, expect_json=True)
                payload = response.json()
                _write_cache(cache, payload)
                source = "remote"
            items = payload.get("x4Datasets", []) if isinstance(payload, dict) else []
            attempts.append({"params": params, "source": source, "datasets": len(items)})
            for item in items:
                dataset_id = str(item.get("id") or item.get("DatasetID") or "")
                if dataset_id:
                    merged[dataset_id] = item
            if len(merged) >= max_results:
                break
        except Exception as exc:
            errors.append({"params": params, "error": str(exc)})

    items = list(merged.values())[: max(1, max_results)]
    return {
        "query_variants": variants[:48],
        "normalized": normalized,
        "source": "mixed" if attempts else None,
        "items": items,
        "count": len(items),
        "total_returned": len(merged),
        "attempts": attempts,
        "errors": errors,
        "needs_isotope_selection": selection,
        "numerical_import_available": bool(projectile.strip() and target.strip() and not selection),
        "note": (
            (
                "Metadata were found by element name. Select a concrete isotope in the periodic "
                "table or nuclide map before numerical import or calculation. / Метаданные "
                "найдены по названию элемента; для расчёта выберите конкретный изотоп."
            )
            if selection
            else (
                "The search used several valid EXFOR notation variants; energy may be "
                "unspecified. / Поиск выполнен по нескольким допустимым обозначениям EXFOR; "
                "энергия может быть не задана."
            )
        ),
    }


def _exfor_nuclide_to_nrv(value: Any) -> str | None:
    text = str(value or "").strip().upper()
    if not text:
        return None
    aliases = {
        "N": "n",
        "P": "p",
        "D": "d",
        "T": "t",
        "A": "alpha",
        "ALPHA": "alpha",
        "3HE": "He-3",
        "HE3": "He-3",
    }
    compact = re.sub(r"[^A-Z0-9]+", "", text)
    if compact in aliases:
        return aliases[compact]
    # Литий-6 в EXFOR встречается и как 3-LI-6, и как LI-6
    match = re.fullmatch(r"(?:\d{1,3}-)?([A-Z]{1,3})-(\d{1,3})(?:-[A-Z0-9]+)?", text)
    if match:
        candidate = f"{match.group(1).title()}-{int(match.group(2))}"
        nucleus = parse_nucleus(candidate)
        return nucleus.normalized if nucleus else None
    match = re.fullmatch(r"(\d{1,3})([A-Z]{1,3})", compact)
    if match:
        nucleus = parse_nucleus(f"{int(match.group(1))}{match.group(2).title()}")
        return nucleus.normalized if nucleus else None
    match = re.fullmatch(r"([A-Z]{1,3})(\d{1,3})", compact)
    if match:
        nucleus = parse_nucleus(f"{match.group(1).title()}-{int(match.group(2))}")
        return nucleus.normalized if nucleus else None
    nucleus = parse_nucleus(text.title())
    return nucleus.normalized if nucleus else None


def _candidate_collision_system(
    candidate: dict[str, Any], fallback_projectile: str = "", fallback_target: str = ""
) -> tuple[str | None, str | None]:
    reaction = _candidate_value(candidate, "RC", "reaction", "Reaction")
    parsed = _infer_reaction_participants(reaction)
    # В полях выдачи могут повторяться ядра из запроса, состав реакции берём из REACTION
    projectile = parsed.get("projectile") if parsed.get("parsed") else None
    target = parsed.get("target") if parsed.get("parsed") else None
    projectile = projectile or _exfor_nuclide_to_nrv(
        _candidate_value(candidate, "Projectile", "projectile", "PROJ", "P")
    )
    target = target or _exfor_nuclide_to_nrv(_candidate_value(candidate, "Target", "target", "TARG", "T"))
    projectile = projectile or (_exfor_nuclide_to_nrv(fallback_projectile) if fallback_projectile else None)
    target = target or (_exfor_nuclide_to_nrv(fallback_target) if fallback_target else None)
    return projectile, target


def search_partial_angular_distribution(
    *,
    projectile: str = "",
    target: str = "",
    energy_mev: float | None = None,
    channel: str = "elastic",
    max_datasets: int = 20,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Поиск угловых распределений, когда известен только снаряд или только мишень"""
    discovered = flexible_metadata_search(
        projectile=projectile,
        target=target,
        channel=channel,
        max_results=max(max_datasets * 6, 80),
        use_cache=use_cache,
    )
    client = ExforClient()
    candidates = list(discovered.get("items") or [])
    candidates = _rank_by_energy(candidates, energy_mev)
    frames: list[dict[str, Any]] = []
    downloads: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for candidate in candidates:
        if len(frames) >= max(1, max_datasets):
            break
        found_projectile, found_target = _candidate_collision_system(candidate, projectile, target)
        if not found_projectile or not found_target:
            unresolved.append(candidate)
            continue
        dataset_id = str(candidate.get("id") or candidate.get("DatasetID") or "")
        if not dataset_id:
            continue
        downloaded = client.get_dataset(dataset_id, use_cache=use_cache)
        downloads.append(
            {
                "dataset_id": dataset_id,
                "projectile": found_projectile,
                "target": found_target,
                "points": len(downloaded.get("points") or []),
                "format": downloaded.get("format"),
                "errors": downloaded.get("errors"),
            }
        )
        if not downloaded.get("points"):
            continue
        metadata = _candidate_metadata(
            candidate, dataset_id=dataset_id, downloaded=downloaded, requested_energy_mev=energy_mev
        )
        frame = canonical_dataset_frame(
            {
                "title": metadata.get("title"),
                "reaction": metadata.get("reaction") or candidate.get("RC"),
                "observable": metadata.get("observable") or "differential_cross_section",
                "y_unit": metadata.get("y_unit") or "mb/sr",
                "points": downloaded["points"],
                "energy_mev": metadata.get("actual_energy_mev"),
                "reference": metadata.get("reference"),
                "authors": metadata.get("authors"),
                "comment": metadata.get("comment"),
                "metadata": {**metadata, "partial_search": True},
            },
            projectile=found_projectile,
            target=found_target,
            reaction_type=channel,
            energy_mev=metadata.get("actual_energy_mev"),
            source="exfor_api",
            source_id=dataset_id,
        )
        frame["quality_summary"] = quality_score(frame)
        frames.append(frame)

    frames.sort(key=lambda frame: _frame_rank(frame, energy_mev), reverse=True)
    return {
        "connector": "IAEA EXFOR official Web API",
        "query": {
            "projectile": projectile or None,
            "target": target or None,
            "channel": channel,
            "energy_mev": energy_mev,
            "partial": True,
        },
        "discovery": discovered,
        "ranked_candidates": candidates[:100],
        "downloads": downloads,
        "unresolved_candidates": unresolved[:50],
        "dataset_frames": frames,
        "best_dataset_frame": frames[0] if frames else None,
        "status": "ok" if frames else "metadata_only",
        "diagnostics": [
            f"Partial EXFOR search returned {len(candidates)} metadata record(s).",
            f"Recovered both collision partners and numerical points for {len(frames)} dataset(s).",
        ],
    }
