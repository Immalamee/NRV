"""Правила отбора потенциалов общие для предварительного плана и запуска расчёта"""

from math import isfinite

from app.services.nuclear_utils import parse_nucleus


FORMULAS = ("published_formula", "verified_reference", "experimental_formula")
UNSUPPORTED = {"external_solver_only", "unsupported", "registry_only", "review_required", "missing"}
SCOPE_FIELDS = (
    "applicability_match",
    "energy_range_mev",
    "mass_range",
    "charge_range",
    "requires_experimental_validation",
    "scope_penalty",
    "source_projectile",
    "screening_level",
    "admission_reason",
    "outside",
    "distance",
)


def exclusion(row, source):
    kind = str(row.get("calculation_kind") or "").lower()
    if source == "ripl" and not row["id"].startswith(("ripl:", "ripl-analogue:")):
        return "source_filter"
    if source == "formula" and not kind.startswith(FORMULAS):
        return "source_filter"
    if row.get("hard_incompatible"):
        return "omp_incompatible"
    adapter = str(row.get("adapter_status") or "").lower()
    if adapter in UNSUPPORTED:
        return "omp_adapter_unavailable"
    if row.get("automatic_use_disabled"):
        return "omp_automatic_disabled"
    if not (kind.startswith(FORMULAS) or row.get("source") == "NRV built-in"):
        return "omp_adapter_unavailable"
    return None


def _distance(value, bounds):
    if (
        value is None
        or not isinstance(bounds, (tuple, list))
        or len(bounds) != 2
        or not all(isinstance(bound, (int, float)) and isfinite(bound) for bound in bounds)
    ):
        return None
    return max(0.0, bounds[0] - value, value - bounds[1])


def scope(row, target, energy):
    target_nucleus = parse_nucleus(target)
    match = row.get("applicability_match")
    level = (
        4
        if match == "projectile_analogue" or row["id"].startswith("ripl-analogue:")
        else 3
        if match == "collision_class" or row.get("collision_class_model")
        else 1
        if match == "declared_range"
        else 2
    )
    distances = dict(row.get("distance") or {})
    for key, value, bounds in (
        ("energy_mev", energy, "energy_range_mev"),
        ("target_a", target_nucleus.a if target_nucleus else None, "mass_range"),
        ("target_z", target_nucleus.z if target_nucleus else None, "charge_range"),
    ):
        distance = _distance(value, row.get(bounds))
        if distance is not None:
            distances[key] = distance
    outside = [axis for axis, value in distances.items() if isinstance(value, (int, float)) and value > 0]
    source_projectile = row.get("source_projectile") or (row.get("formula_audit") or {}).get(
        "source_projectile"
    )
    return {
        **row,
        "screening_level": level,
        "source_projectile": source_projectile,
        "distance": distances,
        "outside": outside,
        "requires_experimental_validation": level != 1,
        "scope_penalty": max(float(row.get("scope_penalty") or 0), (0, 15, 25, 35)[level - 1]),
        "admission_reason": ("in_declared_scope", "extrapolation", "collision_class", "projectile_analogue")[
            level - 1
        ],
    }


def shortlist(rows, target, energy, source="auto", limit=8):
    unique = {}
    for row in rows:
        unique.setdefault(row["id"], scope(row, target, energy))

    def order(row):
        distance = row["distance"]
        return (
            row["screening_level"],
            *(
                0
                if row["screening_level"] == 1
                else distance.get(axis)
                if distance.get(axis) is not None
                else float("inf")
                for axis in ("energy_mev", "target_a", "target_z")
            ),
            -float(row.get("score") or 0),
            row["id"],
        )

    admitted, rejected = [], []
    for row in sorted(unique.values(), key=order):
        reason = exclusion(row, source)
        if reason or len(admitted) >= limit:
            rejected.append(excluded(row, reason or "screening_limit"))
        else:
            admitted.append(row)
    return admitted, rejected


def excluded(row, reason):
    return {
        "candidate_id": row["id"],
        "name": row.get("name"),
        "source": row.get("source"),
        "reference": row.get("reference"),
        "reason": reason,
        "scope": {key: row[key] for key in SCOPE_FIELDS if key in row},
    }
