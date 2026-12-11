from __future__ import annotations

from typing import Any

import numpy as np

from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
from app.services.fit_protocol import build_physical_fit_policy

PARAMETER_LABELS = {
    "v0": "real volume depth",
    "r0": "real volume radius",
    "a": "real volume diffuseness",
    "surface_v0": "real surface depth",
    "surface_real_r0": "real surface radius",
    "surface_real_a": "real surface diffuseness",
    "w0": "imaginary volume depth",
    "imag_r0": "imaginary volume radius",
    "imag_a": "imaginary volume diffuseness",
    "surface_w0": "imaginary surface depth",
    "surface_imag_r0": "imaginary surface radius",
    "surface_imag_a": "imaginary surface diffuseness",
    "spin_orbit_v0": "real spin-orbit depth",
    "spin_orbit_w0": "imaginary spin-orbit depth",
    "spin_orbit_real_r0": "spin-orbit radius",
    "spin_orbit_real_a": "spin-orbit diffuseness",
    "projectile_radius_r0": "projectile geometry radius",
    "target_radius_r0": "target geometry radius",
}


def active_fit_parameters(payload: dict[str, Any]) -> list[str]:
    real_form = str(payload.get("real_form") or "superposition")
    imag_form = str(payload.get("imaginary_form") or "superposition")
    params: list[str] = []
    if real_form in {"volume", "superposition"} and abs(float(payload.get("v0") or 0.0)) > 1e-12:
        params += ["v0", "r0", "a"]
    if real_form in {"surface", "superposition"} and abs(float(payload.get("surface_v0") or 0.0)) > 1e-12:
        params += ["surface_v0", "surface_real_r0", "surface_real_a"]
    if imag_form in {"volume", "superposition"} and abs(float(payload.get("w0") or 0.0)) > 1e-12:
        params += ["w0", "imag_r0", "imag_a"]
    if imag_form in {"surface", "superposition"} and abs(float(payload.get("surface_w0") or 0.0)) > 1e-12:
        params += ["surface_w0", "surface_imag_r0", "surface_imag_a"]
    if (
        max(abs(float(payload.get("spin_orbit_v0") or 0.0)), abs(float(payload.get("spin_orbit_w0") or 0.0)))
        > 1e-12
    ):
        params += ["spin_orbit_v0", "spin_orbit_w0", "spin_orbit_real_r0", "spin_orbit_real_a"]
    params += ["projectile_radius_r0", "target_radius_r0"]
    return [item for item in params if item in OpticalModelInput.model_fields]


def _series(result: dict[str, Any]) -> np.ndarray:
    series = result.get("series") or {}
    return np.asarray(
        series.get("calculated_before_at_experiment") or series.get("calculated_before") or [], dtype=float
    )


def analyse_parameter_sensitivity(
    *,
    projectile: str,
    target: str,
    energy_mev: float,
    energy_frame: str,
    dataset: dict[str, Any],
    payload: dict[str, Any],
    solver_mode: str = "numerov",
    max_parameters: int = 8,
    relative_step: float = 0.02,
) -> dict[str, Any]:
    points = list(dataset.get("points") or [])
    # Если сначала проредить сетку, в диапазоне подбора могут остаться одни передние углы
    fit_min = float(payload.get("fit_angle_min_deg", payload.get("output_angle_min_deg", 0.0)) or 0.0)
    fit_max = float(payload.get("fit_angle_max_deg", payload.get("output_angle_max_deg", 180.0)) or 180.0)
    if fit_max < fit_min:
        fit_min, fit_max = fit_max, fit_min
    points = [
        point
        for point in points
        if fit_min <= float(point.get("angle_deg", point.get("angle", -1e9))) <= fit_max
    ]
    if len(points) > 18:
        indexes = np.linspace(0, len(points) - 1, 18, dtype=int)
        points = [points[int(i)] for i in indexes]
    fields = {k: v for k, v in payload.items() if k in OpticalModelInput.model_fields}
    fields.update(
        projectile=projectile,
        target=target,
        energy_mev=energy_mev,
        energy_frame=energy_frame,
        solver_mode=solver_mode,
        experimental_points=points,
        experimental_observable=dataset.get("observable"),
        experimental_angle_frame=dataset.get("angle_frame") or "cm",
        experimental_value_frame=dataset.get("value_frame") or None,
        cross_section_scale=float(payload.get("cross_section_scale") or 1.0),
        fit=False,
    )
    base_input = OpticalModelInput(**fields)
    baseline = calculate_elastic_scattering(base_input)
    base = np.maximum(_series(baseline), 1e-300)
    experimental = np.asarray((baseline.get("series") or {}).get("experimental") or [], dtype=float)
    uncertainty = np.asarray(
        (baseline.get("series") or {}).get("experimental_uncertainty") or [], dtype=float
    )
    if len(uncertainty) != len(experimental):
        uncertainty = np.maximum(0.08 * np.abs(experimental), 1e-6)
    residual_weight = (
        1.0 + np.minimum(np.abs((base - experimental) / np.maximum(uncertainty, 1e-12)), 10.0)
        if len(experimental) == len(base)
        else np.ones_like(base)
    )

    candidates = active_fit_parameters(payload)
    priority = [
        "v0",
        "r0",
        "w0",
        "imag_r0",
        "a",
        "surface_w0",
        "surface_imag_r0",
        "imag_a",
        "surface_imag_a",
        "spin_orbit_v0",
        "spin_orbit_w0",
    ]
    candidates.sort(key=lambda name: priority.index(name) if name in priority else 99)
    candidates = candidates[:max_parameters]
    vectors: dict[str, np.ndarray] = {}
    rows: list[dict[str, Any]] = []
    for name in candidates:
        raw = payload.get(name, getattr(base_input, name, None))
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        delta = max(abs(value) * relative_step, 1e-4)
        try:
            trial = calculate_elastic_scattering(base_input.model_copy(update={name: value + delta}))
            pred = np.maximum(_series(trial), 1e-300)
            if len(pred) != len(base):
                continue
            vector = (np.log(pred) - np.log(base)) / (delta / max(abs(value), 1e-6))
            vector = np.nan_to_num(vector, nan=0.0, posinf=0.0, neginf=0.0)
            vectors[name] = vector
            score = float(np.sqrt(np.mean((vector * residual_weight) ** 2)))
            rows.append(
                {
                    "parameter": name,
                    "label": PARAMETER_LABELS.get(name, name),
                    "score": score,
                    "relative_step": delta / max(abs(value), 1e-6),
                    "base_value": value,
                    "native_calls": trial["solver_meta"].get("native_calls", []),
                }
            )
        except InterruptedError:
            raise
        except Exception as exc:
            rows.append(
                {
                    "parameter": name,
                    "label": PARAMETER_LABELS.get(name, name),
                    "score": 0.0,
                    "error": str(exc),
                }
            )
    rows.sort(key=lambda row: float(row.get("score") or 0.0), reverse=True)
    correlations: dict[str, dict[str, float]] = {}
    for a, va in vectors.items():
        correlations[a] = {}
        for b, vb in vectors.items():
            if np.std(va) < 1e-14 or np.std(vb) < 1e-14:
                corr = 1.0 if a == b else 0.0
            else:
                corr = float(np.corrcoef(va, vb)[0, 1])
            correlations[a][b] = corr
    return {
        "parameters": rows,
        "correlations": correlations,
        "sampled_points": len(points),
        "solver_mode": solver_mode,
        "relative_step": relative_step,
        "baseline_native_calls": baseline["solver_meta"].get("native_calls", []),
    }


def _depth_parameters(active: list[str]) -> list[str]:
    priority = ["v0", "w0", "surface_w0", "surface_v0", "spin_orbit_v0", "spin_orbit_w0"]
    return [name for name in priority if name in active]


def _first(active: list[str], names: list[str]) -> str | None:
    return next((name for name in names if name in active), None)


def build_fit_stages(
    payload: dict[str, Any],
    sensitivity: dict[str, Any] | None = None,
    *,
    projectile: str | None = None,
    target: str | None = None,
    energy_mev: float | None = None,
    protocol_hint: str | None = None,
) -> list[dict[str, Any]]:
    """При изменении геометрии заново подбираем и глубину ямы
    Оставляем под неё место в лимите из пяти свободных параметров
    """
    active = active_fit_parameters(payload)
    depths = _depth_parameters(active)
    local_depths = depths[:2]
    stages: list[dict[str, Any]] = []

    real_radius = _first(active, ["r0", "surface_real_r0", "surface_r0"])
    imag_radius = _first(active, ["imag_r0", "surface_imag_r0", "surface_r0"])
    if real_radius:
        params = [real_radius, *local_depths][:5]
        stages.append(
            {
                "id": "geometry-real",
                "name": "1. Real geometry, then local depth minimum",
                "parameters": params,
                "hierarchy": "geometry",
                "reason": "Correct the angular position of oscillations with the real radius, then re-minimise the active depths.",
            }
        )
    if imag_radius and imag_radius != real_radius:
        params = [imag_radius, *local_depths][:5]
        stages.append(
            {
                "id": "geometry-absorptive",
                "name": "2. Absorptive geometry, then local depth minimum",
                "parameters": params,
                "hierarchy": "geometry",
                "reason": "Adjust the absorption radius within the selected bounds, then re-minimise depths.",
            }
        )

    participant_geometry = [name for name in ["projectile_radius_r0", "target_radius_r0"] if name in active]
    if participant_geometry:
        stages.append(
            {
                "id": "geometry-participants",
                "name": "3. Projectile/target geometry, then local depth minimum",
                "parameters": [*participant_geometry, *local_depths][:5],
                "hierarchy": "geometry",
                "reason": "The agent may vary the same projectile and target radius coefficients exposed in the calculator, before moving to amplitudes.",
            }
        )

    if depths:
        stages.append(
            {
                "id": "amplitude-depths",
                "name": "4. Amplitudes / depths",
                "parameters": depths[:5],
                "hierarchy": "amplitude",
                "reason": "Fit real strength for the overall level and absorptive strength for oscillation damping.",
            }
        )

    real_diff = _first(active, ["a", "surface_real_a", "surface_a"])
    imag_diff = _first(active, ["imag_a", "surface_imag_a", "surface_a"])
    if real_diff:
        stages.append(
            {
                "id": "shape-real",
                "name": "5. Real diffuseness, then local depth minimum",
                "parameters": [real_diff, *local_depths][:5],
                "hierarchy": "shape",
                "reason": "Vary real diffuseness only after geometry and amplitudes have been tested.",
            }
        )
    if imag_diff and imag_diff != real_diff:
        stages.append(
            {
                "id": "shape-absorptive",
                "name": "6. Absorptive diffuseness, then local depth minimum",
                "parameters": [imag_diff, *local_depths][:5],
                "hierarchy": "shape",
                "reason": "Vary absorptive diffuseness last because it strongly changes the surface sensitivity.",
            }
        )

    spin = [
        name
        for name in ["spin_orbit_v0", "spin_orbit_w0", "spin_orbit_real_r0", "spin_orbit_real_a"]
        if name in active
    ]
    if spin:
        stages.append(
            {
                "id": "spin-orbit-last",
                "name": "7. Spin-orbit review",
                "parameters": spin[:5],
                "hierarchy": "spin_orbit",
                "reason": "Spin-orbit parameters are considered only after the central potential has been stabilised.",
            }
        )

    ranking = [
        row["parameter"]
        for row in (sensitivity or {}).get("parameters", [])
        if row.get("score", 0) > 0 and row.get("parameter") in active
    ]
    selected: list[str] = []
    corr = (sensitivity or {}).get("correlations") or {}
    for name in ranking + active:
        if name in selected:
            continue
        if any(abs(float((corr.get(name) or {}).get(other, 0.0))) > 0.97 for other in selected):
            continue
        selected.append(name)
        if len(selected) >= 5:
            break
    if len(selected) >= 2 and not any(stage["parameters"] == selected for stage in stages):
        stages.append(
            {
                "id": "sensitivity-fallback",
                "name": "Sensitivity-guided fallback",
                "parameters": selected,
                "hierarchy": "fallback",
                "reason": "Fallback for a sparse component set; near-collinear sensitivity vectors are omitted.",
            }
        )

    if projectile and target and energy_mev is not None:
        policy = build_physical_fit_policy(projectile, target, float(energy_mev), protocol_hint=protocol_hint)
        for stage in stages:
            stage["physical_policy"] = policy.id
    return stages[:8]
