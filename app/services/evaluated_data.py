from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from app.config import KB_ROOT
from app.services.dataset_frame import canonical_dataset_frame
from app.services.exfor import (
    ExforClient,
    ExforError,
    _extract_points_from_json,
    channel_code,
    projectile_code_variants,
    target_code_variants,
    validate_angular_points,
)

CACHE_DIR = KB_ROOT / "cache" / "endf"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _cache_path(prefix: str, params: dict[str, Any]) -> Path:
    raw = json.dumps(params, ensure_ascii=False, sort_keys=True, default=str)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:18]
    return CACHE_DIR / f"{prefix}_{digest}.json"


def _read_cache(path: Path, max_age_seconds: int = 7 * 86400) -> Any | None:
    if not path.exists() or time.time() - path.stat().st_mtime > max_age_seconds:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_cache(path: Path, payload: Any) -> None:
    try:
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _dataset_records(payload: Any) -> list[dict[str, Any]]:
    """Find ENDF dataset records without depending on one response wrapper name."""
    found: list[dict[str, Any]] = []
    seen: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            lower = {str(k).lower(): v for k, v in node.items()}
            identifier = (
                lower.get("pensectid")
                or lower.get("sectid")
                or lower.get("datasetid")
                or lower.get("id")
            )
            # Require an ENDF section identifier plus at least one descriptive
            # field. This prevents arbitrary metadata dictionaries becoming rows.
            if identifier is not None and any(
                key in lower
                for key in ("pensectid", "sectid", "library", "lib", "target", "reaction", "quantity")
            ):
                key = str(identifier)
                if key not in seen:
                    found.append(dict(node))
                    seen.add(key)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    return found


def _record_id(record: dict[str, Any]) -> str | None:
    lower = {str(k).lower(): v for k, v in record.items()}
    value = lower.get("pensectid") or lower.get("sectid") or lower.get("datasetid") or lower.get("id")
    return str(value).strip() if value not in (None, "") else None


def _record_library(record: dict[str, Any]) -> str | None:
    lower = {str(k).lower(): v for k, v in record.items()}
    for key in ("library", "lib", "libname", "evaluation", "author"):
        value = lower.get(key)
        if value not in (None, ""):
            return str(value)
    return None


class EvaluatedDataClient:
    """Official IAEA ENDF API connector for evaluated angular distributions.

    It complements EXFOR experimental points with MF4/MF34 evaluated curves,
    which covers the most useful JANIS comparison workflow without requiring
    JANIS itself as a runtime dependency.
    """

    def __init__(self, transport: ExforClient | None = None):
        self.transport = transport or ExforClient()

    def list_angular_datasets(
        self,
        *,
        projectile: str,
        target: str,
        channel: str = "elastic",
        max_results: int = 50,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        target_variants = target_code_variants(target)[:4]
        projectile_variants = projectile_code_variants(projectile)[:6]
        outgoing = channel_code(channel)
        attempts: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        merged: dict[str, dict[str, Any]] = {}

        for target_code in target_variants:
            for projectile_code in projectile_variants:
                params = {
                    "Target": target_code,
                    "Reaction": f"{projectile_code},{outgoing}",
                    "Quantity": "DA",
                    "json": "",
                }
                path = _cache_path("list", params)
                payload = _read_cache(path) if use_cache else None
                source = "cache"
                try:
                    if payload is None:
                        response = self.transport._get("e4list", params, expect_json=True)
                        payload = response.json()
                        _write_cache(path, payload)
                        source = "remote"
                    records = _dataset_records(payload)
                    attempts.append({"params": params, "source": source, "datasets": len(records)})
                    for record in records:
                        record_id = _record_id(record)
                        if record_id:
                            merged[record_id] = record
                    if len(merged) >= max_results:
                        break
                except Exception as exc:
                    errors.append({"params": params, "error": str(exc)})
            if len(merged) >= max_results:
                break

        return {
            "connector": "IAEA ENDF official Web API",
            "query": {"projectile": projectile, "target": target, "channel": channel, "quantity": "DA"},
            "datasets": list(merged.values())[:max_results],
            "dataset_count": min(len(merged), max_results),
            "attempts": attempts,
            "errors": errors,
        }

    def get_angular_dataset(
        self,
        record: dict[str, Any],
        *,
        projectile: str,
        target: str,
        channel: str,
        energy_mev: float,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        record_id = _record_id(record)
        if not record_id:
            raise ExforError("The ENDF record has no PenSectID/SectID. / В записи ENDF отсутствует PenSectID/SectID")
        # e4get angular calculations use preprocessed section identifiers.
        lower = {str(k).lower(): v for k, v in record.items()}
        parameter = "PenSectID" if lower.get("pensectid") is not None else "SectID"
        params = {parameter: record_id, "json": "", "ei": f"{float(energy_mev) * 1e6:.12g}", "dy": ""}
        path = _cache_path("angular", params)
        payload = _read_cache(path) if use_cache else None
        if payload is None:
            response = self.transport._get("e4get", params, expect_json=True)
            payload = response.json()
            _write_cache(path, payload)
        points = _extract_points_from_json(payload)
        validation = validate_angular_points(points)
        if not validation.get("ok"):
            return {
                "record_id": record_id,
                "library": _record_library(record),
                "points": [],
                "validation": validation,
                "raw": payload,
            }
        frame = canonical_dataset_frame(
            {
                "dataset_id": f"ENDF-{record_id}-{energy_mev:g}",
                "reaction": f"{projectile} + {target} ({channel})",
                "observable": "differential_cross_section",
                "energy_mev": energy_mev,
                "points": validation["points"],
                "y_unit": "mb/sr",
                "quality": {"experimental": False},
                "metadata": {
                    "evaluated": True,
                    "library": _record_library(record),
                    "endf_record": record,
                    "curve_validation": validation,
                    "api_program": "e4get",
                },
            },
            projectile=projectile,
            target=target,
            reaction_type=channel,
            energy_mev=energy_mev,
            source="iaea_endf_api",
            source_id=record_id,
        )
        frame["quality"]["experimental"] = False
        return {"record_id": record_id, "library": _record_library(record), "points": validation["points"], "validation": validation, "frame": frame}

    def search_angular_distribution(
        self,
        *,
        projectile: str,
        target: str,
        energy_mev: float,
        channel: str = "elastic",
        max_datasets: int = 8,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        if energy_mev is None or energy_mev <= 0:
            raise ExforError("Specify a positive energy in MeV for the evaluated angular curve. / Для оценённой угловой кривой укажите положительную энергию в МэВ")
        listed = self.list_angular_datasets(
            projectile=projectile,
            target=target,
            channel=channel,
            max_results=max(20, max_datasets * 4),
            use_cache=use_cache,
        )
        frames: list[dict[str, Any]] = []
        downloads: list[dict[str, Any]] = []
        for record in listed["datasets"][: max(1, max_datasets)]:
            try:
                item = self.get_angular_dataset(
                    record,
                    projectile=projectile,
                    target=target,
                    channel=channel,
                    energy_mev=energy_mev,
                    use_cache=use_cache,
                )
                downloads.append({key: value for key, value in item.items() if key not in {"raw", "points", "frame"}})
                if item.get("frame"):
                    frames.append(item["frame"])
            except Exception as exc:
                downloads.append({"record_id": _record_id(record), "error": str(exc)})
        return {
            "connector": "IAEA ENDF official Web API",
            "query": {"projectile": projectile, "target": target, "channel": channel, "energy_mev": energy_mev},
            "list_result": listed,
            "downloads": downloads,
            "dataset_frames": frames,
            "status": "ok" if frames else "no_numeric_dataset_retrieved",
            "diagnostics": [] if frames else [
                "IAEA ENDF returned no usable MF4/MF34 curve for the selected system and energy; calculated points are not substituted. / IAEA ENDF не вернул пригодную MF4/MF34 кривую; расчётные точки не подставляются."
            ],
        }
