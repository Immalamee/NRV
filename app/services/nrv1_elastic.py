from __future__ import annotations

import math
from contextvars import ContextVar
from typing import Any

import numpy as np

from app.services import fit_core
from nrv_opticmod import runner
from nrv_opticmod.contracts import ExperimentalDataset, LegacyFit, OriginalRequest
from nrv_opticmod.native_io import geometry_alpha

MODE = "nrv_original"
MIN_ANGLE = 1.0
MAX_ANGLE = 179.0
MAX_INTERVALS = 178
MAX_WINDOWS = 16
screening_cache = ContextVar("nrv1_screening_cache", default=None)


def _angular_windows(angles: np.ndarray, requested_step: float) -> list[dict[str, float]]:
    if angles.size == 0 or not np.all(np.isfinite(angles)):
        raise ValueError("NRV1 requires a finite angular grid.")
    lo, hi = float(min(angles)), float(max(angles))
    if lo < MIN_ANGLE or hi > MAX_ANGLE:
        raise ValueError(
            "NRV1 angular coverage is 1-179° CM. / Углы для NRV1 должны быть в пределах 1-179° в ЦМ."
        )
    # Округляем границы наружу до сотых градуса, иначе крайняя точка может выпасть из интерполяции
    step = round(min(1.0, max(0.01, requested_step)), 2)
    origin = round(max(MIN_ANGLE, math.floor(lo / step + 1e-9) * step), 2)
    intervals = max(1, math.ceil((hi - origin) / step - 1e-9))
    if origin + intervals * step > MAX_ANGLE + 1e-9:
        origin = round(MAX_ANGLE - intervals * step, 2)
    if origin < MIN_ANGLE:
        origin = MIN_ANGLE
        intervals = math.ceil((MAX_ANGLE - MIN_ANGLE) / step)
        step = (MAX_ANGLE - MIN_ANGLE) / intervals
    count = math.ceil(intervals / MAX_INTERVALS)
    if count > MAX_WINDOWS:
        raise ValueError("NRV1 angular grid requires too many native windows. Increase the angular step.")
    return [
        {
            "theta_min_deg": origin + start * step,
            "theta_max_deg": min(MAX_ANGLE, origin + min(intervals, start + MAX_INTERVALS) * step),
            "theta_step_deg": step,
        }
        for start in range(0, intervals, MAX_INTERVALS)
    ]


def _request_fields(parameters, system, geometry, spin, lmax):
    if parameters["coulomb_matching"] != "auto":
        raise ValueError("NRV1 supports only the automatic Coulomb matching setting.")
    if parameters["spin_orbit_mode"] not in {"off", "j_split"}:
        raise ValueError("NRV1 does not support approximate spin-orbit matching.")
    alpha = geometry_alpha(system["ap"], system["at"])
    radius_scale = (system["ap"] ** (1 / 3) + system["at"] ** (1 / 3)) / alpha

    def component(
        depth: str, radius: str, diffuseness: str, fallback: tuple[str, str], enabled: bool
    ) -> dict[str, float]:
        r0, a = parameters.get(radius), parameters.get(diffuseness)
        magnitude = abs(float(parameters[depth])) if enabled else 0.0
        r0 = float(parameters[fallback[0]] if r0 is None else r0) * radius_scale
        a = float(parameters[fallback[1]] if a is None else a)
        if magnitude == 0:
            # При нулевой глубине геометрия на результат не влияет, но OpticMod всё равно проверяет эти поля
            r0 = r0 if r0 > 0 else 1.0
            a = a if a > 0 else 1.0
        return {
            "depth_mev": -magnitude,
            "r0_fm": r0,
            "a_fm": a,
        }

    def nucleus(role: str, suffix: str) -> dict[str, Any]:
        return {
            "z": system[f"z{suffix}"],
            "a": system[f"a{suffix}"],
            "radius_r0": parameters[f"{role}_radius_r0"],
        }

    def so_geometry(preferred: str, fallback: str) -> float:
        value = parameters.get(preferred)
        return float(parameters[fallback] if value is None else value)

    so_on = spin == 0.5 and parameters["spin_orbit_mode"] != "off"
    real_form, imaginary_form = parameters["real_form"], parameters["imaginary_form"]
    potential = {
        "real_form": real_form,
        "imaginary_form": imaginary_form,
        "real_volume": component("v0", "r0", "a", ("r0", "a"), real_form != "surface"),
        "real_surface": component(
            "surface_v0",
            "surface_real_r0",
            "surface_real_a",
            ("surface_r0", "surface_a"),
            real_form != "volume",
        ),
        "imaginary_volume": component("w0", "imag_r0", "imag_a", ("r0", "a"), imaginary_form != "surface"),
        "imaginary_surface": component(
            "surface_w0",
            "surface_imag_r0",
            "surface_imag_a",
            ("surface_r0", "surface_a"),
            imaginary_form != "volume",
        ),
        "coulomb_r0_fm": geometry["coulomb_radius_fm"] / alpha,
        "spin2": int(2 * spin),
        "spin_orbit_real_mev": parameters["spin_orbit_v0"] if so_on else 0.0,
        "spin_orbit_imag_mev": parameters["spin_orbit_w0"] if so_on else 0.0,
        "spin_orbit_r0_fm": so_geometry("spin_orbit_real_r0", "spin_orbit_r0") * radius_scale,
        "spin_orbit_a_fm": so_geometry("spin_orbit_real_a", "spin_orbit_a"),
    }
    numerical = {
        "rmax_fm": parameters["rmax"],
        "radial_step_fm": parameters["radial_step"],
        "lmax": lmax,
        "lcut": parameters["lcut"],
    }
    system_input = {
        "projectile": nucleus("projectile", "p"),
        "target": nucleus("target", "t"),
        "energy_mev": parameters["energy_mev"],
        "energy_frame": parameters["energy_frame"],
    }
    return system_input, potential, numerical


def forward_key(parameters, system, potential, angles, lmax):
    """Для ключа достаточно первого окна, остальные отличаются только диапазоном углов"""
    from nrv_opticmod.native_io import serialize

    system_input, terms, numerical = _request_fields(
        parameters, system, potential["geometry"], potential["projectile_spin"], lmax
    )
    window = next(iter(_angular_windows(angles, parameters["output_angle_step_deg"])))
    request = OriginalRequest(
        system=system_input, potential=terms, numerical_settings={**numerical, **window}, fit_mode="forward"
    )
    files, _ = serialize(request)
    return tuple(sorted(files.items()))


def forward(
    parameters: dict[str, Any],
    system: dict[str, Any],
    geometry: dict[str, Any],
    spin: float,
    angles: np.ndarray,
    lmax: int,
) -> dict[str, Any]:
    system_input, potential, numerical = _request_fields(parameters, system, geometry, spin, lmax)
    xs: list[float] = []
    native_angles: list[float] = []
    keys = ("total_mb_sr", "near_mb_sr", "far_mb_sr", "polarization")
    values: dict[str, list[float]] = {key: [] for key in keys}
    calls = []
    for window in _angular_windows(angles, parameters["output_angle_step_deg"]):
        request = OriginalRequest(
            system=system_input,
            potential=potential,
            numerical_settings={**numerical, **window},
            fit_mode="forward",
        )
        cache = screening_cache.get()
        key = None
        if cache is not None:
            from nrv_opticmod.native_io import serialize

            files, _ = serialize(request)
            key = tuple(sorted(files.items()))
        result = fit_core.predict(cache, key, lambda: runner.run(request))
        curve = result["angular_distribution"]
        if calls:
            first = calls[0]
            if (
                result["binary_sha256"] != first["binary_sha256"]
                or result["s_matrices"] != first["s_matrices"]
            ):
                raise runner.OriginalBackendError(
                    "NRV1 angular windows returned different S matrices or binary versions."
                )
            if abs(xs[-1] - window["theta_min_deg"]) > 1e-8 or any(
                not math.isclose(values[key][-1], curve[key][0], rel_tol=1e-4, abs_tol=1e-8) for key in keys
            ):
                raise runner.OriginalBackendError("NRV1 angular windows disagree at their common angle.")
        start = int(bool(xs))
        native_angles.extend(curve["angles_deg"][start:])
        # Из-за округления в PE32 крайние углы могут чуть расходиться с исходной сеткой
        xs.extend(
            window["theta_min_deg"] + i * window["theta_step_deg"]
            for i in range(start, len(curve["angles_deg"]))
        )
        for key in keys:
            values[key].extend(curve[key][start:])
        calls.append(result)
    if min(angles) < xs[0] - 1e-6 or max(angles) > xs[-1] + 1e-6:
        raise runner.OriginalBackendError("The native NRV1 grid does not cover the requested angles.")
    head = calls[0]
    return {
        "curves": {key: np.interp(angles, xs, ys) for key, ys in values.items()},
        "meta": {
            "solver": "OpticMod.exe",
            "backend_id": MODE,
            "adapter_version": "1.0.0",
            "binary_sha256": head["binary_sha256"],
            "lmax": head["s_matrices"]["lmax"],
            "angle_frame": "cm",
            "native_units": "mb/sr",
            "native_angles_deg": native_angles,
            "interpolation": "linear on validated CM grid",
            "fit_mode": "forward",
            "s_matrices": head["s_matrices"],
            "native_fit_summary": head["native_fit_summary"],
            "native_calls": [
                {
                    key: call[key]
                    for key in (
                        "call_id",
                        "parent_job_id",
                        "effective_input_sha256",
                        "process_exit_code",
                        "timing",
                    )
                }
                for call in calls
            ],
            "native_requested_input": head["requested_input"],
            "effective_input": head["effective_input"],
            "warnings": head["warnings"],
        },
        "integrals": head["integrals"],
    }


FIT_CODES = {
    "v0": 1,
    "r0": 2,
    "a": 3,
    "surface_v0": 4,
    "surface_real_r0": 5,
    "surface_real_a": 6,
    "w0": 7,
    "imag_r0": 8,
    "imag_a": 9,
    "surface_w0": 10,
    "surface_imag_r0": 11,
    "surface_imag_a": 12,
    "spin_orbit_v0": 13,
    "spin_orbit_w0": 14,
    "spin_orbit_real_r0": 15,
    "spin_orbit_real_a": 16,
    "coulomb_r0": 17,
}
_RADIUS_CODES = {2, 5, 8, 11, 15, 17}
_CENTRAL_DEPTH_CODES = {1, 4, 7, 10}


def legacy_fit(parameters, system, geometry, spin, angles, lmax, experiment: ExperimentalDataset):
    names = parameters["fit_parameters"] or []
    if len(names) > 5:
        raise ValueError("NRV Legacy supports at most five fit parameters.")
    unsupported = set(names) - FIT_CODES.keys()
    if unsupported:
        raise ValueError("NRV Legacy cannot fit: " + ", ".join(sorted(unsupported)))
    codes = {FIT_CODES[name]: name for name in names}
    if len(codes) != len(names) or len(experiment.points) <= len(codes):
        raise ValueError("NRV Legacy requires unique fit parameters and more data points than parameters.")
    if any(code in codes for code in (13, 14, 15, 16)) and parameters["spin_orbit_mode"] == "off":
        raise ValueError("NRV Legacy spin-orbit fitting requires an active spin-orbit term.")
    for actual, alternate in (
        ("spin_orbit_real_r0", "spin_orbit_imag_r0"),
        ("spin_orbit_real_a", "spin_orbit_imag_a"),
    ):
        fallback = "spin_orbit_r0" if actual.endswith("r0") else "spin_orbit_a"
        real = parameters.get(actual)
        imaginary = parameters.get(alternate)
        if (
            spin == 0.5
            and parameters["spin_orbit_mode"] != "off"
            and imaginary is not None
            and imaginary != (parameters[fallback] if real is None else real)
        ):
            raise ValueError("NRV Legacy supports only shared spin-orbit geometry.")
    system_input, potential, numerical = _request_fields(parameters, system, geometry, spin, lmax)
    # Подбор идёт сразу по всему диапазону измерений, даже если на графике видна только его часть
    span = float(np.max(angles) - np.min(angles))
    step = min(
        1.0,
        max(parameters["output_angle_step_deg"], math.ceil((span + 0.02) / (MAX_INTERVALS - 1) * 100) / 100),
    )
    windows = _angular_windows(angles, step)
    if len(windows) != 1:
        raise ValueError("NRV Legacy requires one native fit grid. Increase the angular step.")
    native = runner.run(
        OriginalRequest(
            system=system_input,
            potential=potential,
            numerical_settings={**numerical, **windows[0]},
            experiment=experiment,
            fit_mode="legacy",
            legacy_fit=LegacyFit(
                parameter_codes=sorted(codes),
                max_steps=parameters["legacy_fit_steps"],
                accuracy=parameters["legacy_fit_accuracy"],
            ),
        )
    )
    scale = geometry_alpha(system["ap"], system["at"]) / (system["ap"] ** (1 / 3) + system["at"] ** (1 / 3))

    def decode(summary):
        fitted = {}
        for row in summary["raw_parameters"]:
            code, value = row["code"], row["value"]
            if code in _RADIUS_CODES:
                value *= scale
            elif code in _CENTRAL_DEPTH_CODES:
                if value > 0:
                    raise runner.OriginalBackendError(
                        "NRV Legacy returned a central depth outside the DEV sign convention."
                    )
                value = -value
            fitted[codes[code]] = value
        return fitted

    return native, decode(native["native_fit_summary"]), decode(native["native_fit_final"])


def legacy_wave_request(parameters, system, geometry, meta):
    original = meta["native_requested_input"]
    system_input, potential, _ = _request_fields(
        parameters, system, geometry, 0, original["numerical_settings"]["lmax"]
    )
    return {
        "system": system_input,
        "potential": potential,
        "numerical_settings": original["numerical_settings"],
        "fit_mode": "forward",
    }


def legacy_curve(native, angles, *, fitted):
    suffix = "" if fitted else "_initial"
    curve = native["angular_distribution" + suffix]
    grid = np.asarray(curve["angles_deg"])
    if float(min(angles)) < grid[0] - 1e-5 or float(max(angles)) > grid[-1] + 1e-5:
        raise runner.OriginalBackendError("NRV Legacy native grid does not cover the comparison angles.")
    smatrix = native["s_matrices" + suffix]
    return {
        "curves": {
            key: np.interp(angles, grid, curve[key])
            for key in ("total_mb_sr", "near_mb_sr", "far_mb_sr", "polarization")
        },
        "integrals": native["integrals"],
        "meta": {
            "solver": "OpticMod.exe",
            "backend_id": MODE,
            "adapter_version": "1.0.0",
            "fit_mode": "legacy",
            "binary_sha256": native["binary_sha256"],
            "lmax": smatrix["lmax"],
            "angle_frame": "cm",
            "native_units": "mb/sr",
            "native_angles_deg": grid.tolist(),
            "interpolation": "linear on validated CM grid",
            "s_matrices": smatrix,
            "effective_input": native["effective_input"],
            "native_requested_input": native["requested_input"],
            "native_fit_summary": native["native_fit_final" if fitted else "native_fit_summary"],
            "native_calls": [
                {
                    key: native[key]
                    for key in (
                        "call_id",
                        "parent_job_id",
                        "effective_input_sha256",
                        "process_exit_code",
                        "timing",
                    )
                }
            ],
            "warnings": native["warnings"],
        },
    }
