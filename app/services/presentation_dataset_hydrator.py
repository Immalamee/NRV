from __future__ import annotations

"""Resolve built-in presentation cases to real, reaction-specific data.

The legacy presentation-case module is intentionally left untouched: it still
owns the list of cases and their descriptive metadata.  This layer replaces a
shared/generic demonstration point template with the best compatible local or
EXFOR angular distribution and records the requested-versus-actual energy.
"""

from copy import deepcopy
import hashlib
import json
import math
import re
from typing import Any, Callable, Iterable


_REAL_SOURCE_TOKENS = (
    "exfor",
    "legacy",
    "nrv",
    "user_csv",
    "user-csv",
    "experiment",
    "evaluated",
)
_DEMO_SOURCE_TOKENS = (
    "presentation_demo",
    "presentation-demo",
    "demo_synthetic",
    "demo-synthetic",
    "synthetic",
    "mock",
    "example",
)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _particle_text(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("normalized", "compact", "solver_normalized", "raw"):
            candidate = value.get(key)
            if isinstance(candidate, dict):
                candidate = _particle_text(candidate)
            if candidate not in (None, ""):
                return str(candidate).strip()
        z = value.get("z")
        a = value.get("a")
        if z is not None and a is not None:
            return f"Z{z}-A{a}"
    return str(value or "").strip()


def _particle_key(value: Any) -> str:
    """Return a comparison key while preserving isotope identity."""
    if isinstance(value, dict):
        z = value.get("z")
        a = value.get("a")
        if z not in (None, "") and a not in (None, ""):
            try:
                return f"z{int(z)}a{int(a)}"
            except (TypeError, ValueError):
                pass
    text = _particle_text(value).lower().strip()
    compact = re.sub(r"[^a-z0-9]+", "", text)
    aliases = {
        "p": "h1", "proton": "h1", "1h": "h1", "h1": "h1",
        "d": "h2", "deuteron": "h2", "2h": "h2", "h2": "h2",
        "t": "h3", "triton": "h3", "3h": "h3", "h3": "h3",
        "a": "he4", "alpha": "he4", "4he": "he4", "he4": "he4",
        "3he": "he3", "he3": "he3",
        "n": "n1", "neutron": "n1", "1n": "n1", "n1": "n1",
    }
    if compact in aliases:
        return aliases[compact]
    # Accept Li-6, 6Li and EXFOR-like 3-LI-6 spellings.
    match = re.search(r"([a-z]{1,3})\s*[-_]?\s*(\d{1,3})$", text)
    if match:
        return f"{match.group(1)}{int(match.group(2))}"
    match = re.search(r"(?:^|[^0-9])(\d{1,3})\s*[-_]?\s*([a-z]{1,3})(?:$|[^a-z])", text)
    if match:
        return f"{match.group(2)}{int(match.group(1))}"
    return compact


def _same_particle(left: Any, right: Any) -> bool:
    lkey = _particle_key(left)
    rkey = _particle_key(right)
    return bool(lkey and rkey and lkey == rkey)


def _points(frame: dict[str, Any] | None) -> list[dict[str, Any]]:
    values = (frame or {}).get("points")
    return [point for point in values if isinstance(point, dict)] if isinstance(values, list) else []


def point_fingerprint(frame: dict[str, Any] | None) -> str:
    """Stable fingerprint used to detect shared point templates and ID clashes."""
    normalized: list[tuple[float, float, float | None]] = []
    for point in _points(frame):
        angle = _finite(point.get("angle_deg", point.get("angle")))
        value = _finite(point.get("value", point.get("data")))
        error = _finite(point.get("uncertainty", point.get("error")))
        if angle is None or value is None:
            continue
        normalized.append((round(angle, 8), round(value, 12), None if error is None else round(abs(error), 12)))
    payload = json.dumps(normalized, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def _source_text(frame: dict[str, Any]) -> str:
    metadata = frame.get("metadata") if isinstance(frame.get("metadata"), dict) else {}
    provenance = frame.get("provenance") if isinstance(frame.get("provenance"), dict) else {}
    return " ".join(
        str(value or "").lower()
        for value in (
            frame.get("source"),
            frame.get("source_id"),
            provenance.get("source"),
            metadata.get("source"),
            metadata.get("connector"),
        )
    )


def _is_demo(frame: dict[str, Any]) -> bool:
    quality = frame.get("quality") if isinstance(frame.get("quality"), dict) else {}
    source = _source_text(frame)
    return bool(quality.get("demo_only") or any(token in source for token in _DEMO_SOURCE_TOKENS))


def _is_real(frame: dict[str, Any]) -> bool:
    if _is_demo(frame) or len(_points(frame)) < 2:
        return False
    quality = frame.get("quality") if isinstance(frame.get("quality"), dict) else {}
    source = _source_text(frame)
    return bool(quality.get("experimental") or any(token in source for token in _REAL_SOURCE_TOKENS))


def _frame_energy(frame: dict[str, Any]) -> float | None:
    metadata = frame.get("metadata") if isinstance(frame.get("metadata"), dict) else {}
    for value in (
        frame.get("energy_mev"),
        metadata.get("actual_energy_mev"),
        metadata.get("energy_mev"),
        metadata.get("requested_energy_mev"),
    ):
        number = _finite(value)
        if number is not None and number > 0:
            return number
    return None


def _uncertainty_fraction(frame: dict[str, Any]) -> float:
    quality = frame.get("quality") if isinstance(frame.get("quality"), dict) else {}
    declared = _finite(quality.get("uncertainty_fraction"))
    if declared is not None:
        return min(1.0, max(0.0, declared))
    points = _points(frame)
    if not points:
        return 0.0
    count = sum(
        1
        for point in points
        if _finite(point.get("uncertainty", point.get("error"))) is not None
        or _finite(point.get("uncertainty_percent", point.get("error_percent"))) is not None
    )
    return count / len(points)


def energy_tolerance(requested_energy_mev: float | None) -> float:
    energy = _finite(requested_energy_mev)
    if energy is None or energy <= 0:
        return math.inf
    # Wide enough for presentation aliases such as 35 MeV -> 30.5/32 MeV,
    # but narrow enough to reject the 240/318 MeV records visible in search.
    return max(5.0, 0.20 * energy)


def _candidate_rank(
    frame: dict[str, Any],
    *,
    projectile: Any,
    target: Any,
    requested_energy_mev: float | None,
) -> tuple[float, float, float, float, int]:
    if not _is_real(frame):
        return (-math.inf, -math.inf, -math.inf, -math.inf, 0)
    if not _same_particle(frame.get("projectile"), projectile):
        return (-math.inf, -math.inf, -math.inf, -math.inf, 0)
    if not _same_particle(frame.get("target"), target):
        return (-math.inf, -math.inf, -math.inf, -math.inf, 0)

    requested = _finite(requested_energy_mev)
    actual = _frame_energy(frame)
    delta = abs(actual - requested) if requested is not None and actual is not None else math.inf
    tolerance = energy_tolerance(requested)
    if requested is not None and (actual is None or delta > tolerance):
        return (-math.inf, -math.inf, -math.inf, -math.inf, 0)

    source = _source_text(frame)
    source_priority = 3.0 if "legacy" in source or "nrv" in source else 2.0 if "exfor" in source else 1.0
    exact_energy = 1.0 if delta <= max(0.15, 0.005 * max(requested or 1.0, 1.0)) else 0.0
    # Energy is the primary sort key. This prevents a huge but remote-energy
    # table from winning merely because it contains more points.
    closeness = 1.0 if requested is None else max(0.0, 1.0 - delta / max(tolerance, 1e-9))
    return (
        exact_energy,
        closeness,
        source_priority,
        _uncertainty_fraction(frame),
        len(_points(frame)),
    )


def select_reference_dataset(
    base_frame: dict[str, Any],
    candidates: Iterable[dict[str, Any]],
) -> dict[str, Any] | None:
    projectile = base_frame.get("projectile")
    target = base_frame.get("target")
    energy = _frame_energy(base_frame)
    ranked: list[tuple[tuple[float, float, float, float, int], dict[str, Any]]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        rank = _candidate_rank(
            candidate,
            projectile=projectile,
            target=target,
            requested_energy_mev=energy,
        )
        if rank[0] == -math.inf:
            continue
        ranked.append((rank, candidate))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return deepcopy(ranked[0][1]) if ranked else None


def _fallback_id(case_id: str, frame: dict[str, Any]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(case_id or "case").lower()).strip("-") or "case"
    identity = "|".join(
        (
            _particle_key(frame.get("projectile")),
            _particle_key(frame.get("target")),
            str(_frame_energy(frame) or ""),
            point_fingerprint(frame),
        )
    )
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:10]
    return f"PCASE-{slug[:36]}-{digest}"


def _decorate_reference(
    case_id: str,
    base_frame: dict[str, Any],
    resolved: dict[str, Any],
    *,
    resolution_source: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    requested_energy = _frame_energy(base_frame)
    actual_energy = _frame_energy(resolved)
    delta = abs(actual_energy - requested_energy) if actual_energy is not None and requested_energy is not None else None
    metadata = dict(resolved.get("metadata") or {})
    provenance = dict(resolved.get("provenance") or {})
    source_id = resolved.get("source_id") or provenance.get("source_id") or metadata.get("entry") or resolved.get("id")
    base_label = base_frame.get("title") or base_frame.get("label") or case_id
    metadata.update(
        {
            "presentation_case_id": case_id,
            "presentation_case_label": base_label,
            "presentation_requested_energy_mev": requested_energy,
            "presentation_actual_energy_mev": actual_energy,
            "presentation_energy_delta_mev": delta,
            "presentation_resolution_source": resolution_source,
            "presentation_point_fingerprint": point_fingerprint(resolved),
            "presentation_shared_template_used": False,
        }
    )
    provenance.update(
        {
            "presentation_case_id": case_id,
            "resolved_from": resolution_source,
            "requested_energy_mev": requested_energy,
            "actual_energy_mev": actual_energy,
        }
    )
    resolved["metadata"] = metadata
    resolved["provenance"] = provenance
    resolved["presentation_case_id"] = case_id
    resolved["points_count"] = len(_points(resolved))
    quality = dict(resolved.get("quality") or {})
    quality.update({"has_points": bool(_points(resolved)), "demo_only": False, "experimental": True})
    resolved["quality"] = quality

    system = f"{_particle_text(resolved.get('projectile'))} + {_particle_text(resolved.get('target'))}".strip()
    source_label = str(source_id or resolution_source).strip()
    energy_label = f"{actual_energy:g} MeV" if actual_energy is not None else "energy not reported"
    resolved["title"] = f"Reference {source_label} · {system} · {energy_label}"

    valid_angles = [
        angle
        for point in _points(resolved)
        if (angle := _finite(point.get("angle_deg", point.get("angle")))) is not None
    ]
    audit = {
        "case_id": case_id,
        "status": "resolved",
        "resolution_source": resolution_source,
        "requested_energy_mev": requested_energy,
        "actual_energy_mev": actual_energy,
        "energy_delta_mev": delta,
        "energy_tolerance_mev": energy_tolerance(requested_energy),
        "source_id": source_id,
        "points_count": len(_points(resolved)),
        "angle_min_deg": min(valid_angles) if valid_angles else None,
        "angle_max_deg": max(valid_angles) if valid_angles else None,
        "point_fingerprint": point_fingerprint(resolved),
        "shared_template_used": False,
        "used_fallback": False,
    }
    return resolved, audit


def _decorate_fallback(case_id: str, base_frame: dict[str, Any], errors: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    frame = deepcopy(base_frame)
    frame["id"] = _fallback_id(case_id, frame)
    frame["source"] = "presentation_demo"
    frame["source_id"] = f"presentation:{case_id}"
    frame["points_count"] = len(_points(frame))
    quality = dict(frame.get("quality") or {})
    quality.update({"demo_only": True, "experimental": False, "has_points": bool(_points(frame))})
    frame["quality"] = quality
    metadata = dict(frame.get("metadata") or {})
    metadata.update(
        {
            "presentation_case_id": case_id,
            "presentation_resolution_source": "built_in_fallback",
            "presentation_point_fingerprint": point_fingerprint(frame),
            "presentation_shared_template_used": True,
            "presentation_resolution_errors": errors,
        }
    )
    frame["metadata"] = metadata
    return frame, {
        "case_id": case_id,
        "status": "fallback",
        "resolution_source": "built_in_fallback",
        "requested_energy_mev": _frame_energy(base_frame),
        "actual_energy_mev": _frame_energy(frame),
        "source_id": frame.get("source_id"),
        "points_count": len(_points(frame)),
        "point_fingerprint": point_fingerprint(frame),
        "shared_template_used": True,
        "used_fallback": True,
        "errors": errors,
    }


def resolve_presentation_dataset(
    case_id: str,
    base_frame: dict[str, Any],
    *,
    local_frames: Iterable[dict[str, Any]] = (),
    allow_remote: bool = True,
    refresh_remote: bool = False,
    client_factory: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Resolve one presentation case and return ``frame`` plus an audit card.

    Resolution order:
      1. existing real local/legacy/EXFOR DatasetFrames;
      2. official EXFOR numerical search for the exact collision system;
      3. uniquely identified built-in fallback, clearly marked as demo-only.
    """
    if not isinstance(base_frame, dict):
        raise TypeError("base_frame must be a dictionary")

    errors: list[str] = []
    local = select_reference_dataset(base_frame, local_frames)
    if local is not None:
        frame, audit = _decorate_reference(case_id, base_frame, local, resolution_source="local_catalog")
        return {"frame": frame, "audit": audit, "remote_search": None}

    remote_search: dict[str, Any] | None = None
    if allow_remote:
        try:
            if client_factory is None:
                from app.services.exfor import ExforClient  # lazy import for patch-test isolation

                client_factory = ExforClient
            client = client_factory()
            remote_search = client.search_angular_distribution(
                projectile=_particle_text(base_frame.get("projectile")),
                target=_particle_text(base_frame.get("target")),
                energy_mev=_frame_energy(base_frame),
                channel=str(base_frame.get("reaction_type") or "elastic"),
                max_datasets=18,
                use_cache=not refresh_remote,
            )
            remote = select_reference_dataset(base_frame, remote_search.get("dataset_frames") or [])
            if remote is not None:
                frame, audit = _decorate_reference(case_id, base_frame, remote, resolution_source="exfor")
                return {"frame": frame, "audit": audit, "remote_search": remote_search}
            errors.append("EXFOR returned no compatible numerical angular distribution inside the presentation energy window")
        except Exception as exc:  # the fallback remains usable offline
            errors.append(f"EXFOR resolution failed: {exc}")

    frame, audit = _decorate_fallback(case_id, base_frame, errors)
    return {"frame": frame, "audit": audit, "remote_search": remote_search}
