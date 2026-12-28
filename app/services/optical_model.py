from __future__ import annotations

import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import Any, Callable, Literal

import numpy as np
from pydantic import Field, field_validator, model_validator
from scipy.special import eval_legendre, loggamma, spherical_jn, spherical_yn

from app.services.calculator_adapter import CalculatorSelection
from app.services.fit_protocol import (
    assess_parameter_drift,
    assess_physical_result,
    build_physical_fit_policy,
    enforce_physical_constraints,
    parameter_relative_changes,
)
from app.services.fit_quality import (
    compare_fit_quality,
    evaluate_fit_quality,
    solve_curve_fit,
)
from app.services.nuclear_utils import parse_nucleus
from app.services.omp_presets import choose_preset
from app.services.potential_validation import validate_optical_result

HBARC = 197.3269804
AMU_MEV = 931.49410242
E2 = 1.4399764
ZERO_EPS = 1e-12
FIT_POSITIVE_MIN = 2 * ZERO_EPS
# При θ = 0 сечение Резерфорда расходится
COULOMB_MIN_ANGLE_DEG = 0.1


FitEngine = Literal["nrv_ai", "nrv_legacy"]
DEFAULT_FIT_ENGINE: FitEngine = "nrv_legacy"
DEFAULT_FIT_TOLERANCE = 1.0e-3


from app.services import fit_core


class OpticalModelInput(fit_core.FitOptions):
    projectile: str = "n"
    target: str = "Fe-56"
    energy_mev: float = Field(5.0, gt=0)
    energy_frame: str = "lab"
    external_calculator: CalculatorSelection | None = None

    potential_mode: str = "woods_saxon"
    real_form: str = "superposition"
    imaginary_form: str = "superposition"
    v0: float = 48.0
    w0: float = 3.0
    r0: float = 1.25
    a: float = 0.65
    imag_r0: float | None = None
    imag_a: float | None = None
    # В старых проектах обе поверхностные части делили одни и те же r₀ и a
    surface_v0: float = 0.0
    surface_w0: float = 7.0
    surface_r0: float = 1.28
    surface_a: float = 0.55
    surface_real_r0: float | None = None
    surface_real_a: float | None = None
    surface_imag_r0: float | None = None
    surface_imag_a: float | None = None

    # Вводится приведённый радиус r₀, в потенциал входит R = r₀ A^(1/3)
    projectile_radius_r0: float = Field(1.25, gt=0.0, le=3.0)
    target_radius_r0: float = Field(1.22, gt=0.0, le=3.0)

    projectile_spin: float | None = None
    # У действительной и мнимой частей спин-орбитального члена общая геометрия
    spin_orbit_v0: float = 5.5
    spin_orbit_w0: float = 0.0
    spin_orbit_r0: float = 1.1
    spin_orbit_a: float = 0.6
    spin_orbit_real_r0: float | None = None
    spin_orbit_real_a: float | None = None

    coulomb_r0: float | None = Field(None, ge=0.0, le=3.0)
    projectile_coulomb_r0: float | None = Field(None, ge=0.0, le=3.0)
    target_coulomb_r0: float | None = Field(None, ge=0.0, le=3.0)

    spin_orbit_imag_r0: float | None = Field(None, exclude=True)
    spin_orbit_imag_a: float | None = Field(None, exclude=True)

    solver_mode: Literal["nrv_original", "numerov", "fast"] = "nrv_original"
    coulomb_matching: str = "auto"
    spin_orbit_mode: str = "j_split"
    lcut: int = Field(0, ge=0, le=160)
    lmax: int | None = None
    rmax: float = 28.0
    radial_step: float = 0.06
    auto_integration_grid: bool = True
    auto_angle_padding_deg: float = Field(7.5, ge=0.0, le=20.0)
    angles_deg: list[float] | None = None

    experimental_points: list[dict[str, Any]] | None = None
    dataset_series_ids: list[str] = Field(default_factory=list)
    stitch_series: bool = False
    series_locale: Literal["en", "ru"] = "en"
    experimental_angle_frame: Literal["cm", "lab"] = "cm"
    experimental_value_frame: Literal["cm", "lab"] | None = None
    dataset_frame_id: str | None = None
    # Для заряженных частиц по умолчанию берём отношение к резерфордовскому сечению
    experimental_observable: str | None = None
    cross_section_scale: float = Field(1.0, gt=0.0, le=1e8)
    fit_profile_normalization: bool = False
    fit_limit_parameter_drift: bool = Field(
        default_factory=lambda data: (
            data.get("solver_mode") != "nrv_original" or data.get("external_calculator") is not None
        )
    )
    fit_enforce_physical_bounds: bool = True
    fit_protocol: str = "auto"
    fit: bool = False
    fit_engine: FitEngine = DEFAULT_FIT_ENGINE
    legacy_fit_steps: int = Field(50, ge=1, le=100)
    legacy_fit_accuracy: float = Field(DEFAULT_FIT_TOLERANCE, ge=DEFAULT_FIT_TOLERANCE, le=1)
    experimental_energy_mev: float | None = Field(None, gt=0)
    experimental_energy_frame: Literal["lab", "cm", "per_nucleon"] | None = None
    fit_max_nfev: int = Field(40, ge=1, le=50)
    # Ноль означает автоматический выбор числа потоков
    fit_parallel_workers: int = Field(0, ge=0, le=16)
    fit_relative_tolerance: float = Field(DEFAULT_FIT_TOLERANCE, gt=0.0, le=0.1)
    fit_max_relative_change: float = Field(1.0, ge=0.0, le=5.0)
    fit_parameter_limit: int = Field(5, ge=1, le=5)
    fit_angle_min_deg: float | None = Field(None, ge=0, le=180)
    fit_angle_max_deg: float | None = Field(None, ge=0, le=180)
    output_angle_min_deg: float = Field(1.0, ge=0, le=180)
    output_angle_max_deg: float = Field(179.0, ge=0, le=180)
    output_angle_step_deg: float = Field(2.0, gt=0, le=30)
    fit_parameters: list[str] = ["v0", "r0"]
    fit_series: list[dict[str, Any]] = Field(default_factory=list)
    fit_fixed: list[str] = Field(default_factory=list)
    fit_allowed: list[str] = Field(default_factory=list)
    fit_required: list[str] = Field(default_factory=list)
    fit_bounds: dict[str, list[float]] | None = None

    @field_validator("fit_relative_tolerance")
    @classmethod
    def limit_fit_tolerance(cls, value: float) -> float:
        return max(DEFAULT_FIT_TOLERANCE, value)

    @field_validator("energy_frame", mode="before")
    @classmethod
    def validate_energy_frame(cls, value: str) -> str:
        normalized = str(value or "lab").strip().lower().replace("/", "_").replace("-", "_")
        aliases = {
            "laboratory": "lab",
            "e_a": "per_nucleon",
            "ea": "per_nucleon",
            "per_a": "per_nucleon",
            "center_of_mass": "cm",
            "centre_of_mass": "cm",
        }
        normalized = aliases.get(normalized, normalized)
        if normalized not in {"lab", "cm", "per_nucleon"}:
            raise ValueError("energy_frame must be lab, cm, or per_nucleon")
        return normalized

    @field_validator("potential_mode", mode="before")
    @classmethod
    def validate_potential_mode(cls, value: str) -> str:
        normalized = str(value or "woods_saxon").strip().lower()
        if normalized != "woods_saxon":
            raise ValueError("potential_mode must be woods_saxon")
        return normalized

    @field_validator("real_form", "imaginary_form", mode="before")
    @classmethod
    def validate_component_form(cls, value: str) -> str:
        normalized = str(value or "superposition").strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "w_s_volume": "volume",
            "ws_volume": "volume",
            "woods_saxon_volume": "volume",
            "w_s_surface": "surface",
            "ws_surface": "surface",
            "woods_saxon_surface": "surface",
            "volume_surface": "superposition",
            "volume+surface": "superposition",
        }
        normalized = aliases.get(normalized, normalized)
        if normalized not in {"volume", "surface", "superposition"}:
            raise ValueError("component form must be volume, surface, or superposition")
        return normalized

    @field_validator("projectile_spin")
    @classmethod
    def validate_projectile_spin(cls, value: float | None) -> float | None:
        if value is None:
            return None
        value = float(value)
        if not (math.isclose(value, 0.0, abs_tol=1e-9) or math.isclose(value, 0.5, abs_tol=1e-9)):
            raise ValueError("projectile_spin must be 0, 1/2 or null for auto")
        return 0.0 if math.isclose(value, 0.0, abs_tol=1e-9) else 0.5

    @model_validator(mode="after")
    def validate_component_geometry(self) -> "OpticalModelInput":
        if self.external_calculator is not None:
            return self

        def check(depth: float, radius: float | None, diffuseness: float | None, label: str) -> None:
            if abs(float(depth)) <= ZERO_EPS:
                return
            if (
                self.fit_kernel == "smart_fit_rc"
                and label != "Real volume term"
                and self.real_form != "surface"
            ):
                radius = self.r0 if radius == 0 else radius
                diffuseness = self.a if diffuseness == 0 else diffuseness
            if radius is None or float(radius) <= 0:
                raise ValueError(f"{label}: radius must be positive when depth is non-zero")
            if diffuseness is None or float(diffuseness) <= 0:
                raise ValueError(f"{label}: diffuseness must be positive when depth is non-zero")

        real_volume_on = self.real_form in {"volume", "superposition"}
        real_surface_on = self.real_form in {"surface", "superposition"}
        imag_volume_on = self.imaginary_form in {"volume", "superposition"}
        imag_surface_on = self.imaginary_form in {"surface", "superposition"}
        if real_volume_on:
            check(self.v0, self.r0, self.a, "Real volume term")
        if imag_volume_on:
            check(
                self.w0,
                self.imag_r0 if self.imag_r0 is not None else self.r0,
                self.imag_a if self.imag_a is not None else self.a,
                "Imaginary volume term",
            )
        if real_surface_on:
            check(
                self.surface_v0,
                self.surface_real_r0 if self.surface_real_r0 is not None else self.surface_r0,
                self.surface_real_a if self.surface_real_a is not None else self.surface_a,
                "Real surface term",
            )
        if imag_surface_on:
            check(
                self.surface_w0,
                self.surface_imag_r0 if self.surface_imag_r0 is not None else self.surface_r0,
                self.surface_imag_a if self.surface_imag_a is not None else self.surface_a,
                "Imaginary surface term",
            )
        spin_zero = self.projectile_spin is not None and math.isclose(
            float(self.projectile_spin), 0.0, abs_tol=1e-9
        )
        if self.projectile_spin is None:
            projectile = parse_nucleus(self.projectile)
            if projectile is not None:
                normalized = projectile.normalized
                if normalized in {"d", "alpha"}:
                    spin_zero = True
                elif normalized not in {"n", "p", "t", "He-3"}:
                    neutrons = projectile.a - projectile.z
                    spin_zero = (projectile.z % 2 == 0 and neutrons % 2 == 0) or projectile.a % 2 == 0
        if not spin_zero and (
            abs(float(self.spin_orbit_v0)) > ZERO_EPS or abs(float(self.spin_orbit_w0)) > ZERO_EPS
        ):
            shared_r0 = self.spin_orbit_real_r0 if self.spin_orbit_real_r0 is not None else self.spin_orbit_r0
            shared_a = self.spin_orbit_real_a if self.spin_orbit_real_a is not None else self.spin_orbit_a
            check(
                max(abs(float(self.spin_orbit_v0)), abs(float(self.spin_orbit_w0))),
                shared_r0,
                shared_a,
                "Spin-orbit term",
            )
        return self


def parse_system(projectile: str, target: str) -> dict[str, Any]:
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        raise ValueError(
            f"Could not recognize the system {projectile} + {target}. / Не удалось распознать систему {projectile} + {target}"
        )
    mu_amu = p.a * t.a / max(p.a + t.a, 1)
    return {
        "projectile": p.as_dict(),
        "target": t.as_dict(),
        "ap": p.a,
        "at": t.a,
        "zp": p.z,
        "zt": t.z,
        "mu_amu": mu_amu,
        "mu_mev": mu_amu * AMU_MEV,
        "charged": p.z * t.z != 0,
    }


def _resolved_projectile_spin(parameters: dict[str, Any], system: dict[str, Any]) -> tuple[float, str]:
    explicit = parameters.get("projectile_spin")
    if explicit is not None:
        return float(explicit), "explicit"
    projectile = system["projectile"]
    normalized = projectile.get("normalized")
    if normalized in {"n", "p", "t", "He-3"}:
        return 0.5, "auto_known_light_particle"
    if normalized in {"d", "alpha"}:
        return 0.0, "auto_solver_scope"
    z = int(projectile.get("z", 0))
    n = int(projectile.get("n", int(projectile.get("a", 0)) - z))
    if z % 2 == 0 and n % 2 == 0:
        return 0.0, "auto_even_even"
    if int(projectile.get("a", 0)) % 2 == 1:
        return 0.5, "auto_odd_a_approximation"
    return 0.0, "auto_unsupported_spin_disabled"


def _energy_frames(energy_mev: float, energy_frame: str, system: dict[str, Any]) -> dict[str, float | str]:
    ap = max(float(system["ap"]), 1.0)
    at = max(float(system["at"]), 1.0)
    entered = float(energy_mev)
    frame = str(energy_frame or "lab")
    if frame == "cm":
        energy_cm = entered
        energy_lab = energy_cm * (ap + at) / at
    elif frame == "per_nucleon":
        energy_lab = entered * ap
        energy_cm = energy_lab * at / (ap + at)
    else:
        energy_lab = entered
        energy_cm = energy_lab * at / (ap + at)
    return {
        "input_value_mev": entered,
        "input_frame": frame,
        "energy_lab_mev": energy_lab,
        "energy_cm_mev": energy_cm,
        "energy_per_nucleon_mev": energy_lab / ap,
    }


def _geometry(parameters: dict[str, Any], system: dict[str, Any]) -> dict[str, float]:
    ap13 = system["ap"] ** (1.0 / 3.0)
    at13 = system["at"] ** (1.0 / 3.0)
    projectile_r0 = float(parameters.get("projectile_radius_r0", 1.25))
    target_r0 = float(parameters.get("target_radius_r0", 1.22))
    # В старых проектах у пучка и мишени разные r₀, при пересчёте сохраняем радиус касания
    legacy_coulomb = parameters.get("coulomb_r0")
    projectile_coulomb_r0 = parameters.get("projectile_coulomb_r0")
    target_coulomb_r0 = parameters.get("target_coulomb_r0")
    if legacy_coulomb is not None:
        coulomb_r0 = float(legacy_coulomb)
    elif projectile_coulomb_r0 is not None or target_coulomb_r0 is not None:
        cp = float(projectile_coulomb_r0 if projectile_coulomb_r0 is not None else target_coulomb_r0)
        ct = float(target_coulomb_r0 if target_coulomb_r0 is not None else projectile_coulomb_r0)
        coulomb_r0 = (cp * ap13 + ct * at13) / max(ap13 + at13, 1e-12)
    else:
        coulomb_r0 = 1.25
    projectile_radius = projectile_r0 * ap13
    target_radius = target_r0 * at13
    coulomb_radius = coulomb_r0 * (ap13 + at13)
    return {
        "projectile_radius_r0": projectile_r0,
        "target_radius_r0": target_r0,
        "projectile_radius_fm": projectile_radius,
        "target_radius_fm": target_radius,
        "interaction_radius_fm": projectile_radius + target_radius,
        "coulomb_r0": coulomb_r0,
        "coulomb_radius_fm": coulomb_radius,
        "projectile_coulomb_r0": float(projectile_coulomb_r0)
        if projectile_coulomb_r0 is not None
        else coulomb_r0,
        "target_coulomb_r0": float(target_coulomb_r0) if target_coulomb_r0 is not None else coulomb_r0,
        "projectile_coulomb_radius_fm": (
            float(projectile_coulomb_r0) if projectile_coulomb_r0 is not None else coulomb_r0
        )
        * ap13,
        "target_coulomb_radius_fm": (
            float(target_coulomb_r0) if target_coulomb_r0 is not None else coulomb_r0
        )
        * at13,
        "coulomb_contact_radius_fm": coulomb_radius,
    }


def woods_saxon(r: np.ndarray, depth: float, radius: float, diffuseness: float) -> np.ndarray:
    if abs(float(depth)) <= ZERO_EPS:
        return np.zeros_like(r, dtype=float)
    if radius <= 0 or diffuseness <= 0:
        raise ValueError(
            "A non-zero volume term requires positive r0 and a. / Ненулевая объёмная часть требует положительных r0 и a"
        )
    x = np.clip((r - radius) / diffuseness, -100.0, 100.0)
    # В старых файлах глубина притягивающей ямы часто записана со знаком минус
    return -abs(float(depth)) / (1.0 + np.exp(x))


def surface_form(r: np.ndarray, depth: float, radius: float, diffuseness: float) -> np.ndarray:
    if abs(float(depth)) <= ZERO_EPS:
        return np.zeros_like(r, dtype=float)
    if radius <= 0 or diffuseness <= 0:
        raise ValueError(
            "A non-zero surface term requires positive r0 and a. / Ненулевая поверхностная часть требует положительных r0 и a"
        )
    x = np.clip((r - radius) / diffuseness, -100.0, 100.0)
    ex = np.exp(x)
    return -4.0 * abs(float(depth)) * ex / (1.0 + ex) ** 2


def spin_orbit_profile(r: np.ndarray, depth: float, radius: float, diffuseness: float) -> np.ndarray:
    if abs(float(depth)) <= ZERO_EPS:
        return np.zeros_like(r, dtype=float)
    if radius <= 0 or diffuseness <= 0:
        raise ValueError(
            "A non-zero spin-orbit term requires positive r0 and a. / Ненулевая спин-орбитальная часть требует положительных r0 и a"
        )
    x = np.clip((r - radius) / diffuseness, -100.0, 100.0)
    ex = np.exp(x)
    derivative = -ex / (diffuseness * (1.0 + ex) ** 2)
    return depth * derivative / np.maximum(r, 1e-5)


def coulomb_potential(r: np.ndarray, zp: int, zt: int, radius: float) -> np.ndarray:
    if zp == 0 or zt == 0:
        return np.zeros_like(r, dtype=float)
    outside = E2 * zp * zt / np.maximum(r, 1e-5)
    if radius <= ZERO_EPS:
        return outside
    inside = E2 * zp * zt * (3.0 - (r / radius) ** 2) / (2.0 * radius)
    return np.where(r <= radius, inside, outside)


def build_potential(
    inp: OpticalModelInput, system: dict[str, Any], overrides: dict[str, float] | None = None
) -> dict[str, Any]:
    parameters = {**inp.model_dump(), **(overrides or {})}
    geometry = _geometry(parameters, system)
    step = min(max(float(parameters["radial_step"]), 0.0025), 0.2)
    requested_rmax = min(max(float(parameters["rmax"]), 12.0), 80.0)
    rmax = requested_rmax
    r = np.arange(step, rmax + step * 0.1, step)

    radius_scale = system["ap"] ** (1.0 / 3.0) + system["at"] ** (1.0 / 3.0)
    radius = float(parameters["r0"]) * radius_scale
    imag_r0 = parameters.get("imag_r0") if parameters.get("imag_r0") is not None else parameters["r0"]
    imag_radius = float(imag_r0) * radius_scale
    imag_diffuseness = float(
        parameters.get("imag_a") if parameters.get("imag_a") is not None else parameters["a"]
    )

    surface_real_r0 = (
        parameters.get("surface_real_r0")
        if parameters.get("surface_real_r0") is not None
        else parameters["surface_r0"]
    )
    surface_real_a = (
        parameters.get("surface_real_a")
        if parameters.get("surface_real_a") is not None
        else parameters["surface_a"]
    )
    surface_imag_r0 = (
        parameters.get("surface_imag_r0")
        if parameters.get("surface_imag_r0") is not None
        else parameters["surface_r0"]
    )
    surface_imag_a = (
        parameters.get("surface_imag_a")
        if parameters.get("surface_imag_a") is not None
        else parameters["surface_a"]
    )
    surface_real_radius = float(surface_real_r0) * radius_scale
    surface_imag_radius = float(surface_imag_r0) * radius_scale

    so_r0 = (
        parameters.get("spin_orbit_real_r0")
        if parameters.get("spin_orbit_real_r0") is not None
        else parameters["spin_orbit_r0"]
    )
    so_a = (
        parameters.get("spin_orbit_real_a")
        if parameters.get("spin_orbit_real_a") is not None
        else parameters["spin_orbit_a"]
    )
    so_radius = float(so_r0) * radius_scale
    projectile_spin, spin_source = _resolved_projectile_spin(parameters, system)
    spin_enabled = (
        parameters.get("spin_orbit_mode") != "off"
        and math.isclose(projectile_spin, 0.5, abs_tol=1e-9)
        and (
            abs(float(parameters["spin_orbit_v0"])) > ZERO_EPS
            or abs(float(parameters.get("spin_orbit_w0", 0.0))) > ZERO_EPS
        )
    )

    real_form = str(parameters.get("real_form", "superposition"))
    imaginary_form = str(parameters.get("imaginary_form", "superposition"))
    real_volume_on = real_form in {"volume", "superposition"}
    real_surface_on = real_form in {"surface", "superposition"}
    imag_volume_on = imaginary_form in {"volume", "superposition"}
    imag_surface_on = imaginary_form in {"surface", "superposition"}

    volume_real = (
        woods_saxon(r, float(parameters["v0"]), radius, float(parameters["a"]))
        if real_volume_on
        else np.zeros_like(r)
    )
    volume_imag = (
        woods_saxon(r, float(parameters["w0"]), imag_radius, imag_diffuseness)
        if imag_volume_on
        else np.zeros_like(r)
    )
    surface_real = (
        surface_form(r, float(parameters["surface_v0"]), surface_real_radius, float(surface_real_a))
        if real_surface_on
        else np.zeros_like(r)
    )
    surface_imag = (
        surface_form(r, float(parameters["surface_w0"]), surface_imag_radius, float(surface_imag_a))
        if imag_surface_on
        else np.zeros_like(r)
    )
    so_real = (
        spin_orbit_profile(r, float(parameters["spin_orbit_v0"]), so_radius, float(so_a))
        if spin_enabled
        else np.zeros_like(r)
    )
    so_imag = (
        spin_orbit_profile(r, float(parameters.get("spin_orbit_w0", 0.0)), so_radius, float(so_a))
        if spin_enabled
        else np.zeros_like(r)
    )
    coulomb = coulomb_potential(r, system["zp"], system["zt"], geometry["coulomb_contact_radius_fm"])
    central = volume_real + surface_real + coulomb + 1j * (volume_imag + surface_imag)
    spin_orbit = so_real.astype(np.complex128) + 1j * so_imag.astype(np.complex128)

    return {
        "r": r,
        "central": central,
        "spin_orbit": spin_orbit,
        "volume_real": volume_real,
        "volume_imag": volume_imag,
        "surface_real": surface_real,
        "surface_imag": surface_imag,
        "so_real": so_real,
        "so_imag": so_imag,
        "coulomb": coulomb,
        "radius_fm": radius,
        "interaction_radius_fm": geometry["interaction_radius_fm"],
        "coulomb_radius_fm": geometry["coulomb_contact_radius_fm"],
        "geometry": geometry,
        "projectile_spin": projectile_spin,
        "projectile_spin_source": spin_source,
        "real_form": real_form,
        "imaginary_form": imaginary_form,
        "components_active": {
            "volume_real": real_volume_on and abs(float(parameters["v0"])) > ZERO_EPS,
            "volume_imag": imag_volume_on and abs(float(parameters["w0"])) > ZERO_EPS,
            "surface_real": real_surface_on and abs(float(parameters["surface_v0"])) > ZERO_EPS,
            "surface_imag": imag_surface_on and abs(float(parameters["surface_w0"])) > ZERO_EPS,
            "spin_orbit_real": spin_enabled and abs(float(parameters["spin_orbit_v0"])) > ZERO_EPS,
            "spin_orbit_imag": spin_enabled and abs(float(parameters.get("spin_orbit_w0", 0.0))) > ZERO_EPS,
            "coulomb": bool(system["charged"]),
        },
    }


def _coulomb_eta(system: dict[str, Any], k: float) -> float:
    return E2 * system["zp"] * system["zt"] * system["mu_mev"] / (HBARC**2 * max(k, 1e-12))


def _matching_functions(
    l: int, k: float, radius: float, eta: float, mode: str
) -> tuple[complex, complex, complex, complex, str]:
    x = max(k * radius, 1e-8)
    use_coulomb = mode == "asymptotic" or (mode == "auto" and abs(eta) > 1e-12)
    if use_coulomb:
        sigma_l = float(np.imag(loggamma(l + 1 + 1j * eta)))
        phase = x - eta * math.log(max(2.0 * x, 1e-12)) - l * math.pi / 2 + sigma_l
        dphase = k * (1.0 - eta / x)
        f, g = math.sin(phase), math.cos(phase)
        fp, gp = math.cos(phase) * dphase, -math.sin(phase) * dphase
        return complex(f), complex(g), complex(fp), complex(gp), "coulomb_asymptotic"
    jl, nl = spherical_jn(l, x), spherical_yn(l, x)
    jlp, nlp = spherical_jn(l, x, derivative=True), spherical_yn(l, x, derivative=True)
    return (
        complex(x * jl),
        complex(-x * nl),
        complex(k * (jl + x * jlp)),
        complex(-k * (nl + x * nlp)),
        "free_bessel",
    )


def _solve_s_l(
    energy: float, system: dict[str, Any], r: np.ndarray, potential: np.ndarray, l: int, matching: str
) -> tuple[complex, str]:
    mu = system["mu_mev"]
    k = math.sqrt(2.0 * mu * energy) / HBARC
    coeff = 2.0 * mu / HBARC**2
    h = float(r[1] - r[0])
    q = l * (l + 1) / np.maximum(r * r, 1e-12) + coeff * potential - k * k
    u = np.zeros(len(r), dtype=np.complex128)
    u[0] = complex(r[0] ** (l + 1))
    u[1] = complex(r[1] ** (l + 1))
    h2 = h * h
    for i in range(1, len(r) - 1):
        # В рекуррентной формуле принято u″ = q(r)u, знак q здесь существенен
        denom = 1.0 - h2 * q[i + 1] / 12.0
        if abs(denom) < 1e-14:
            denom = complex(1e-14)
        u[i + 1] = (
            2.0 * u[i] * (1.0 + 5.0 * h2 * q[i] / 12.0) - u[i - 1] * (1.0 - h2 * q[i - 1] / 12.0)
        ) / denom
        if abs(u[i + 1]) > 1e120:
            u[: i + 2] /= 1e100
    idx = -3
    derivative = (u[idx + 1] - u[idx - 1]) / (2.0 * h)
    logarithmic = derivative / (u[idx] if abs(u[idx]) > 1e-300 else 1e-300)
    eta = _coulomb_eta(system, k)
    f, g, fp, gp, used = _matching_functions(l, k, float(r[idx]), eta, matching)
    denom = logarithmic * g - gp
    if abs(denom) < 1e-14:
        return 1.0 + 0j, used
    k_matrix = (fp - logarithmic * f) / denom
    s_l = (1.0 + 1j * k_matrix) / (1.0 - 1j * k_matrix)
    if not np.isfinite(s_l.real) or not np.isfinite(s_l.imag):
        s_l = 1.0 + 0j
    return s_l, used


def _solve_s_batch(
    energy: float,
    system: dict[str, Any],
    r: np.ndarray,
    potentials: np.ndarray,
    l_values: np.ndarray,
    matching: str,
) -> tuple[np.ndarray, list[str]]:
    """По радиусу идём последовательно, на каждом шаге обновляем все парциальные волны сразу"""
    l_array = np.asarray(l_values, dtype=int).reshape(-1)
    if l_array.size == 0:
        return np.asarray([], dtype=np.complex128), []
    potential_matrix = np.asarray(potentials, dtype=np.complex128)
    if potential_matrix.ndim == 1:
        potential_matrix = np.broadcast_to(potential_matrix, (l_array.size, potential_matrix.size))
    if potential_matrix.shape != (l_array.size, len(r)):
        raise ValueError(f"Expected potential matrix {(l_array.size, len(r))}, got {potential_matrix.shape}")

    mu = float(system["mu_mev"])
    k = math.sqrt(2.0 * mu * float(energy)) / HBARC
    coeff = 2.0 * mu / HBARC**2
    h = float(r[1] - r[0])
    h2 = h * h
    centrifugal = l_array.astype(float) * (l_array.astype(float) + 1.0)
    q = (
        centrifugal[:, None] / np.maximum(np.asarray(r, dtype=float)[None, :] ** 2, 1e-12)
        + coeff * potential_matrix
        - k * k
    )
    u = np.zeros((l_array.size, len(r)), dtype=np.complex128)
    powers = l_array.astype(float) + 1.0
    u[:, 0] = np.exp(powers * math.log(max(float(r[0]), 1e-300)))
    u[:, 1] = np.exp(powers * math.log(max(float(r[1]), 1e-300)))
    for i in range(1, len(r) - 1):
        denom = 1.0 - h2 * q[:, i + 1] / 12.0
        tiny = np.abs(denom) < 1e-14
        if np.any(tiny):
            denom = denom.copy()
            denom[tiny] = 1e-14 + 0j
        u[:, i + 1] = (
            2.0 * u[:, i] * (1.0 + 5.0 * h2 * q[:, i] / 12.0) - u[:, i - 1] * (1.0 - h2 * q[:, i - 1] / 12.0)
        ) / denom
        huge = np.abs(u[:, i + 1]) > 1e120
        if np.any(huge):
            u[huge, : i + 2] /= 1e100

    idx = -3
    derivative = (u[:, idx + 1] - u[:, idx - 1]) / (2.0 * h)
    denominator_u = u[:, idx].copy()
    denominator_u[np.abs(denominator_u) <= 1e-300] = 1e-300 + 0j
    logarithmic = derivative / denominator_u
    eta = _coulomb_eta(system, k)
    values = np.empty(l_array.size, dtype=np.complex128)
    modes: list[str] = []
    radius = float(r[idx])
    for row, l_value in enumerate(l_array.tolist()):
        f, g, fp, gp, used = _matching_functions(int(l_value), k, radius, eta, matching)
        modes.append(used)
        denom = logarithmic[row] * g - gp
        if abs(denom) < 1e-14:
            values[row] = 1.0 + 0j
            continue
        k_matrix = (fp - logarithmic[row] * f) / denom
        value = (1.0 + 1j * k_matrix) / (1.0 - 1j * k_matrix)
        values[row] = value if np.isfinite(value.real) and np.isfinite(value.imag) else 1.0 + 0j
    return values, modes


def _lmax(inp: OpticalModelInput, system: dict[str, Any], radius: float) -> int:
    if inp.lmax is not None:
        return max(2, min(int(inp.lmax), 160))
    energy_cm = float(_energy_frames(inp.energy_mev, inp.energy_frame, system)["energy_cm_mev"])
    k = math.sqrt(2.0 * system["mu_mev"] * energy_cm) / HBARC
    return max(8, min(120, int(math.ceil(k * radius + 18))))


def _spin_lambda(l: int, branch: str) -> float:
    if l == 0:
        return 0.0
    return 0.5 * l if branch == "plus" else -0.5 * (l + 1)


def solve_s_matrices(
    inp: OpticalModelInput, system: dict[str, Any], potential: dict[str, Any]
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    r = np.asarray(potential["r"], dtype=float)
    central = np.asarray(potential["central"], dtype=np.complex128)
    so = np.asarray(potential["spin_orbit"], dtype=np.complex128)
    lmax = _lmax(inp, system, potential["interaction_radius_fm"])
    l_values = np.arange(lmax + 1, dtype=int)
    matching_modes: set[str] = set()
    spin_active = inp.spin_orbit_mode != "off" and np.max(np.abs(so)) > 1e-12
    energy_frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
    energy_cm = float(energy_frames["energy_cm_mev"])

    # Кулоновскую фазу считаем на той же сетке, что и полное решение
    reference = coulomb_potential(r, system["zp"], system["zt"], 0.0).astype(np.complex128)
    reference_s, reference_modes = _solve_s_batch(
        energy_cm, system, r, reference, l_values, inp.coulomb_matching
    )
    matching_modes.update(reference_modes)
    reference_s = np.where(np.abs(reference_s) > 1e-14, reference_s, 1.0 + 0j)

    if spin_active and inp.spin_orbit_mode == "j_split":
        plus_lambda = np.where(l_values > 0, 0.5 * l_values, 0.0)
        minus_lambda = np.where(l_values > 0, -0.5 * (l_values + 1), 0.0)
        plus_potential = central[None, :] + plus_lambda[:, None] * so[None, :]
        minus_potential = central[None, :] + minus_lambda[:, None] * so[None, :]
        raw_plus, plus_modes = _solve_s_batch(
            energy_cm, system, r, plus_potential, l_values, inp.coulomb_matching
        )
        raw_minus, minus_modes = _solve_s_batch(
            energy_cm, system, r, minus_potential, l_values, inp.coulomb_matching
        )
        matching_modes.update(plus_modes)
        matching_modes.update(minus_modes)
        plus_s = raw_plus / reference_s
        minus_s = raw_minus / reference_s
        weights = np.maximum(2 * l_values + 1, 1)
        central_s = ((l_values + 1) * plus_s + l_values * minus_s) / weights
    else:
        if spin_active and inp.spin_orbit_mode == "approximate_l":
            effective = central[None, :] + (l_values / max(lmax, 1))[:, None] * so[None, :]
        else:
            effective = central
        raw_values, central_modes = _solve_s_batch(
            energy_cm, system, r, effective, l_values, inp.coulomb_matching
        )
        matching_modes.update(central_modes)
        central_s = raw_values / reference_s
        plus_s = central_s.copy()
        minus_s = central_s.copy()

    excluded = l_values < int(inp.lcut)
    if np.any(excluded):
        central_s = np.asarray(central_s, dtype=np.complex128)
        plus_s = np.asarray(plus_s, dtype=np.complex128)
        minus_s = np.asarray(minus_s, dtype=np.complex128)
        central_s[excluded] = 1.0 + 0j
        plus_s[excluded] = 1.0 + 0j
        minus_s[excluded] = 1.0 + 0j
        matching_modes.add("excluded_by_lcut")

    k = math.sqrt(2.0 * system["mu_mev"] * energy_cm) / HBARC
    return {
        "central": np.asarray(central_s),
        "plus": np.asarray(plus_s),
        "minus": np.asarray(minus_s),
    }, {
        "solver": "partial_wave_numerov_batched_reference_renormalized",
        "lcut": int(inp.lcut),
        "lmax": lmax,
        "k_fm_minus_1": k,
        "eta": _coulomb_eta(system, k),
        "energy_frames": energy_frames,
        "matching": sorted(matching_modes),
        "reference": "point_coulomb" if system["charged"] else "free",
        "spin_orbit": "j_split"
        if spin_active and inp.spin_orbit_mode == "j_split"
        else "approximate_l"
        if spin_active
        else "off",
        "projectile_spin": potential.get("projectile_spin"),
        "projectile_spin_source": potential.get("projectile_spin_source"),
        "batched_partial_waves": int(lmax + 1),
    }


def _safe_coulomb_sin_sq(angles_deg: np.ndarray) -> np.ndarray:
    values = np.asarray(angles_deg, dtype=float)
    safe_angles = np.maximum(np.abs(values), COULOMB_MIN_ANGLE_DEG)
    theta = np.deg2rad(safe_angles)
    return np.sin(theta / 2.0) ** 2


def _rutherford(angles_deg: np.ndarray, eta: float, k: float) -> np.ndarray:
    sin_sq = _safe_coulomb_sin_sq(angles_deg)
    return (eta / (2.0 * max(k, 1e-12) * sin_sq)) ** 2 * 10.0


def _coulomb_phase(l: int, eta: float) -> float:
    return float(np.imag(loggamma(l + 1 + 1j * eta)))


def _coulomb_amplitude(angles_deg: np.ndarray, eta: float, k: float) -> np.ndarray:
    sin_sq = _safe_coulomb_sin_sq(angles_deg)
    sigma0 = _coulomb_phase(0, eta)
    phase = -eta * np.log(sin_sq) + 2.0 * sigma0
    return -(eta / (2.0 * max(k, 1e-12) * sin_sq)) * np.exp(1j * phase)


def differential_cross_section(
    angles_deg: np.ndarray, system: dict[str, Any], s: dict[str, np.ndarray], meta: dict[str, Any]
) -> dict[str, np.ndarray]:
    x = np.cos(np.deg2rad(angles_deg))
    k = meta["k_fm_minus_1"]
    eta = float(meta.get("eta", 0.0))
    nuclear_a = np.zeros(len(angles_deg), dtype=np.complex128)
    nuclear_b = np.zeros(len(angles_deg), dtype=np.complex128)
    spin = meta["spin_orbit"] == "j_split"
    charged = bool(system["charged"])
    for l in range(len(s["central"])):
        p_l = eval_legendre(l, x)
        coulomb_phase = np.exp(2j * _coulomb_phase(l, eta)) if charged else 1.0 + 0j
        if spin:
            nuclear_a += coulomb_phase * ((l + 1) * (s["plus"][l] - 1) + l * (s["minus"][l] - 1)) * p_l
            if l > 0:
                p_prev = eval_legendre(l - 1, x)
                p1 = l * (x * p_l - p_prev) / np.maximum(np.sqrt(1.0 - x * x), 1e-9)
                nuclear_b += coulomb_phase * (s["plus"][l] - s["minus"][l]) * p1
        else:
            nuclear_a += coulomb_phase * (2 * l + 1) * (s["central"][l] - 1) * p_l
    nuclear_a /= 2j * max(k, 1e-12)
    nuclear_b /= 2j * max(k, 1e-12)
    coulomb_a = _coulomb_amplitude(angles_deg, eta, k) if charged else np.zeros_like(nuclear_a)
    total_a = coulomb_a + nuclear_a
    # 1 фм² = 10 мб
    total = (np.abs(total_a) ** 2 + np.abs(nuclear_b) ** 2) * 10.0
    nuclear = (np.abs(nuclear_a) ** 2 + np.abs(nuclear_b) ** 2) * 10.0
    rutherford = np.abs(coulomb_a) ** 2 * 10.0
    return {
        "total": np.maximum(total, 0.0),
        "nuclear": np.maximum(nuclear, 0.0),
        "rutherford": np.maximum(rutherford, 0.0),
        "coulomb_nuclear_interference": (total - nuclear - rutherford),
    }


def fast_cross_section(
    angles_deg: np.ndarray,
    inp: OpticalModelInput,
    system: dict[str, Any],
    overrides: dict[str, float] | None = None,
) -> np.ndarray:
    parameters = {**inp.model_dump(), **(overrides or {})}
    theta = np.deg2rad(angles_deg)
    geometry = _geometry(parameters, system)
    # Коэффициент 1,25 фм сохраняет масштаб прежней параметризации
    scale = (geometry["interaction_radius_fm"] / 1.25) ** 2
    real_form = str(parameters.get("real_form", "superposition"))
    imaginary_form = str(parameters.get("imaginary_form", "superposition"))
    v0 = max(0.0, float(parameters["v0"])) if real_form in {"volume", "superposition"} else 0.0
    v0 += (
        0.55 * abs(float(parameters.get("surface_v0", 0.0)))
        if real_form in {"surface", "superposition"}
        else 0.0
    )
    w0 = max(0.0, float(parameters["w0"])) if imaginary_form in {"volume", "superposition"} else 0.0
    w0 += (
        0.75 * abs(float(parameters.get("surface_w0", 0.0)))
        if imaginary_form in {"surface", "superposition"}
        else 0.0
    )
    energy_cm = float(_energy_frames(inp.energy_mev, inp.energy_frame, system)["energy_cm_mev"])
    forward = (20.0 + v0**1.2) * scale * np.exp(-theta / max(0.25, 0.9 + energy_cm / 120.0))
    oscillation = (1.0 + 0.25 * np.cos((2.0 + system["at"] ** (1 / 3)) * theta)) ** 2
    absorption = np.exp(-0.015 * w0 * theta)
    nuclear = np.maximum(1e-9, forward * oscillation * absorption)
    if system["charged"]:
        k = math.sqrt(2.0 * system["mu_mev"] * energy_cm) / HBARC
        nuclear += _rutherford(angles_deg, _coulomb_eta(system, k), k)
    return nuclear


def _resolved_point_uncertainty(
    point: dict[str, Any], measured_value: float
) -> tuple[float, float, str, bool]:
    """В DatasetFrame поле uncertainty хранит абсолютную ошибку, uncertainty_percent служит для вывода
    Если они расходятся, сначала проверяем единицы исходного столбца EXFOR
    """
    raw_percent = point.get("uncertainty_percent", point.get("error_percent"))
    raw_absolute = point.get("uncertainty", point.get("error"))
    try:
        percent = abs(float(raw_percent)) if raw_percent not in (None, "") else math.nan
    except (TypeError, ValueError):
        percent = math.nan
    try:
        absolute = abs(float(raw_absolute)) if raw_absolute not in (None, "") else math.nan
    except (TypeError, ValueError):
        absolute = math.nan
    source_mode = str(
        point.get("uncertainty_source_mode")
        or point.get("error_source_mode")
        or point.get("uncertainty_kind")
        or ""
    ).lower()
    explicit_percent = any(token in source_mode for token in ("percent", "per-cent", "pct", "%"))
    explicit_relative = any(token in source_mode for token in ("relative", "fraction", "no-dim"))
    mismatch = False
    if explicit_percent and math.isfinite(percent):
        absolute = abs(measured_value) * percent / 100.0
        return max(absolute, 1e-12), percent, "percent", False
    if explicit_relative and math.isfinite(absolute):
        percent = 100.0 * absolute
        absolute = abs(measured_value) * absolute
        return max(absolute, 1e-12), percent, "relative", False
    if math.isfinite(absolute):
        derived = 100.0 * absolute / abs(measured_value) if abs(measured_value) > 1e-300 else math.nan
        if math.isfinite(percent) and math.isfinite(derived):
            mismatch = not math.isclose(percent, derived, rel_tol=0.05, abs_tol=1e-8)
        return max(absolute, 1e-12), derived, "absolute", mismatch
    if math.isfinite(percent):
        absolute = abs(measured_value) * percent / 100.0
        return max(absolute, 1e-12), percent, "percent_only", False
    return math.nan, math.nan, "missing", False


def _uncertainty_consistency_audit(points: list[dict[str, Any]] | None) -> dict[str, Any]:
    mismatches = 0
    absolute = percent = relative = missing = 0
    for point in points or []:
        try:
            value = float(point.get("value", point.get("data")))
        except (TypeError, ValueError):
            continue
        _, _, mode, mismatch = _resolved_point_uncertainty(point, value)
        mismatches += int(mismatch)
        if mode.startswith("absolute"):
            absolute += 1
        elif mode.startswith("percent"):
            percent += 1
        elif mode == "relative":
            relative += 1
        else:
            missing += 1
    return {
        "absolute_points": absolute,
        "percent_points": percent,
        "relative_points": relative,
        "missing_points": missing,
        "inconsistent_dual_fields": mismatches,
        "policy": "explicit EXFOR source mode wins; otherwise canonical absolute uncertainty wins over a conflicting percent field",
    }


def _experimental_arrays(
    points: list[dict[str, Any]] | None,
    default_angles: np.ndarray,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    """Если для точки нет ошибки, при подборе берём 8%
    На графике эту погрешность не показываем, её нет в эксперименте
    """
    if not points:
        return default_angles, None, None, None
    angles, values, errors = [], [], []
    for point in points:
        try:
            angle = float(point.get("angle_deg", point.get("angle")))
            value = float(point.get("value", point.get("data")))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(angle) or not math.isfinite(value):
            continue
        angles.append(angle)
        values.append(value)
        error_value, _percent_value, _source_mode, _mismatch = _resolved_point_uncertainty(point, value)
        errors.append(error_value if math.isfinite(error_value) else math.nan)
    if not angles:
        return default_angles, None, None, None
    order = np.argsort(angles)
    angle_arr = np.asarray(angles, dtype=float)[order]
    value_arr = np.asarray(values, dtype=float)[order]
    reported_raw = np.asarray(errors, dtype=float)[order]
    if np.all(np.isnan(reported_raw)):
        return angle_arr, value_arr, None, None
    reported = np.where(np.isnan(reported_raw), 0.0, reported_raw)
    fit_errors = np.where(
        np.isnan(reported_raw),
        np.maximum(0.08 * np.abs(value_arr), 1e-6),
        reported_raw,
    )
    return angle_arr, value_arr, fit_errors, reported


def _uncertainty_percent_series(points: list[dict[str, Any]] | None) -> list[float] | None:
    if not points:
        return None
    values: list[float] = []
    any_reported = False
    for point in points:
        try:
            measured = abs(float(point.get("value", point.get("data"))))
        except (TypeError, ValueError):
            values.append(0.0)
            continue
        _absolute_value, percent_value, _source_mode, _mismatch = _resolved_point_uncertainty(point, measured)
        if math.isfinite(percent_value):
            any_reported = True
            values.append(percent_value)
        else:
            values.append(0.0)
    return values if any_reported else None


def _serialize_potential(p: dict[str, Any]) -> dict[str, Any]:
    keys = ("volume_real", "volume_imag", "surface_real", "surface_imag", "so_real", "so_imag", "coulomb")
    return {
        "r_fm": p["r"].round(5).tolist(),
        **{key: np.asarray(p[key]).round(7).tolist() for key in keys},
        "real_total": (np.asarray(p["volume_real"]) + np.asarray(p["surface_real"])).round(7).tolist(),
        "imag_total": (np.asarray(p["volume_imag"]) + np.asarray(p["surface_imag"])).round(7).tolist(),
        "central_real_total": np.real(p["central"]).round(7).tolist(),
        "central_imag_total": np.imag(p["central"]).round(7).tolist(),
        "radius_fm": p["radius_fm"],
        "interaction_radius_fm": p["interaction_radius_fm"],
        "coulomb_radius_fm": p["coulomb_radius_fm"],
        "geometry": p["geometry"],
        "projectile_spin": p["projectile_spin"],
        "projectile_spin_source": p["projectile_spin_source"],
        "real_form": p.get("real_form", "superposition"),
        "imaginary_form": p.get("imaginary_form", "superposition"),
        "components_active": p["components_active"],
        "spin_orbit_imaginary_supported": True,
    }


def _integral_cross_sections(s: np.ndarray, k: float) -> dict[str, float]:
    l = np.arange(len(s))
    weight = 2 * l + 1
    elastic = math.pi / k**2 * np.sum(weight * np.abs(s - 1) ** 2) * 10.0
    reaction = math.pi / k**2 * np.sum(weight * np.maximum(0.0, 1.0 - np.abs(s) ** 2)) * 10.0
    return {"sigma_elastic_mb": float(elastic), "sigma_reaction_mb": float(reaction)}


def _s_matrix_diagnostics(s: np.ndarray) -> dict[str, Any]:
    values = np.asarray(s, dtype=np.complex128)
    modulus = np.abs(values)
    excess = np.maximum(modulus - 1.0, 0.0)
    return {
        "partial_waves": int(len(values)),
        "max_modulus": float(np.max(modulus)) if len(modulus) else 0.0,
        "min_modulus": float(np.min(modulus)) if len(modulus) else 0.0,
        "mean_modulus": float(np.mean(modulus)) if len(modulus) else 0.0,
        "above_unity_count": int(np.sum(modulus > 1.0005)),
        "above_1_02_count": int(np.sum(modulus > 1.02)),
        "max_excess_over_unity": float(np.max(excess)) if len(excess) else 0.0,
    }


def calculate_once(
    inp: OpticalModelInput,
    overrides: dict[str, float] | None = None,
    angles: np.ndarray | None = None,
    *,
    native_result=None,
) -> dict[str, Any]:
    if inp.solver_mode != "nrv_original" and fit_core.metrics() is not None:
        fit_core.launch(lambda: None)
    system = parse_system(inp.projectile, inp.target)
    angle_values = (
        angles
        if angles is not None
        else np.asarray(inp.angles_deg or np.linspace(2.0, 178.0, 89), dtype=float)
    )
    if inp.solver_mode == "nrv_original":
        from app.services.nrv1_elastic import forward

        parameters = {**inp.model_dump(), **(overrides or {})}
        potential = build_potential(inp, system, overrides)
        native = (
            native_result
            if native_result is not None
            else forward(
                parameters,
                system,
                potential["geometry"],
                potential["projectile_spin"],
                angle_values,
                int(inp.lmax) if inp.lmax is not None else _lmax(inp, system, float(inp.rmax)),
            )
        )
        frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
        meta = native["meta"]
        if meta.get("fit_mode") == "legacy" and potential["projectile_spin"] == 0:
            from app.services.nrv1_elastic import legacy_wave_request

            meta["partial_wave_request"] = legacy_wave_request(
                parameters, system, potential["geometry"], meta
            )
        effective = meta["effective_input"]
        frames.update(
            energy_cm_mev=effective["energy_cm_mev"],
            energy_lab_mev=effective["energy_lab_mev"],
            energy_per_nucleon_mev=effective["energy_lab_mev"] / system["ap"],
        )
        k = math.sqrt(2.0 * system["mu_mev"] * float(frames["energy_cm_mev"])) / HBARC
        eta = _coulomb_eta(system, k)
        native["meta"].update(
            energy_frames=frames,
            k_fm_minus_1=k,
            eta=eta,
            rutherford_source="analytic Coulomb denominator using effective NRV1 energy",
        )
        return {
            "angles": angle_values,
            "total": native["curves"]["total_mb_sr"],
            "nuclear": None,
            "coulomb_nuclear_interference": None,
            "rutherford": _rutherford(angle_values, eta, k)
            if system["charged"]
            else np.zeros_like(angle_values),
            "native_curves": native["curves"],
            "system": system,
            "solver_meta": native["meta"],
            "potential": potential,
            "integral_cross_sections": native["integrals"],
        }
    if inp.solver_mode == "fast":
        total = fast_cross_section(angle_values, inp, system, overrides)
        frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
        energy_cm = float(frames["energy_cm_mev"])
        k = math.sqrt(2.0 * system["mu_mev"] * energy_cm) / HBARC
        rutherford = (
            _rutherford(angle_values, _coulomb_eta(system, k), k)
            if system["charged"]
            else np.zeros_like(total)
        )
        nuclear = np.maximum(total - rutherford, 0.0)
        return {
            "angles": angle_values,
            "total": total,
            "nuclear": nuclear,
            "rutherford": rutherford,
            "coulomb_nuclear_interference": np.zeros_like(total),
            "system": system,
            "solver_meta": {
                "solver": "fast_surrogate",
                "energy_frames": frames,
                "k_fm_minus_1": k,
                "eta": _coulomb_eta(system, k),
            },
            "potential": build_potential(inp, system, overrides),
            "integral_cross_sections": {},
        }
    potential = build_potential(inp, system, overrides)
    s, meta = solve_s_matrices(inp, system, potential)
    meta["s_matrix_diagnostics"] = _s_matrix_diagnostics(s["central"])
    series = differential_cross_section(angle_values, system, s, meta)
    return {
        "angles": angle_values,
        **series,
        "system": system,
        "solver_meta": meta,
        "potential": potential,
        "integral_cross_sections": _integral_cross_sections(s["central"], meta["k_fm_minus_1"]),
    }


def _observable_kind(inp: OpticalModelInput, system: dict[str, Any]) -> str:
    value = str(inp.experimental_observable or "auto").strip().lower().replace("-", "_").replace(" ", "_")
    if "mott" in value or value.endswith("_mot"):
        return "ratio_to_mott"
    if "rutherford" in value or "ruth" in value or value in {"da_ruth", "rth", "ratio_to_rutherford"}:
        return "ratio_to_rutherford"
    if (
        any(token in value for token in ("dimensionless", "unknown_ratio", "angular_distribution_ratio"))
        or value == "ratio"
    ):
        # NO-DIM указывает только на отсутствие размерности, для выбора знаменателя нужен модификатор реакции
        return "unknown_dimensionless"
    if value in {"auto", "", "none"}:
        return "absolute_mb_sr"
    return "absolute_mb_sr"


def _observable_values(run: dict[str, Any], inp: OpticalModelInput) -> np.ndarray:
    total = np.asarray(run["total"], dtype=float)
    kind = _observable_kind(inp, run["system"])
    if kind in {"ratio_to_rutherford", "ratio_to_mott"}:
        return total / np.maximum(_observable_denominator(run, kind), 1e-300)
    return total


def _observable_denominator(run: dict[str, Any], kind: str) -> np.ndarray:
    denominator = np.asarray(run.get("rutherford"), dtype=float)
    # Для одинаковых ядер со спином 0 используем симметризованную кулоновскую амплитуду
    if (
        kind == "ratio_to_mott"
        and run["system"].get("zp") == run["system"].get("zt")
        and run["system"].get("ap") == run["system"].get("at")
    ):
        angles = np.asarray(run.get("angles"), dtype=float)
        meta = run.get("solver_meta") or {}
        eta = float(meta.get("eta") or 0.0)
        k = float(meta.get("k_fm_minus_1") or 0.0)
        direct = _coulomb_amplitude(angles, eta, k)
        exchange = _coulomb_amplitude(180.0 - angles, eta, k)
        denominator = np.abs(direct + exchange) ** 2 * 10.0
    return denominator


def _curve_diagnostics(angles: np.ndarray, values: np.ndarray) -> dict[str, Any]:
    a = np.asarray(angles, dtype=float)
    y = np.asarray(values, dtype=float)
    finite = np.isfinite(a) & np.isfinite(y)
    positive = finite & (y > 0)
    jump_indices: list[int] = []
    max_adjacent_ratio = 1.0
    for index in range(1, len(y)):
        if not (positive[index - 1] and positive[index]):
            continue
        ratio = max(y[index] / y[index - 1], y[index - 1] / y[index])
        max_adjacent_ratio = max(max_adjacent_ratio, float(ratio))
        if ratio > 1e4:
            jump_indices.append(index)
    gaps: list[int] = []
    valid_angles = a[np.isfinite(a)]
    if len(valid_angles) > 2:
        diffs = np.diff(valid_angles)
        median_gap = float(np.median(diffs[diffs > 0])) if np.any(diffs > 0) else 0.0
        threshold = max(15.0, median_gap * 5.0)
        gaps = [int(i + 1) for i, gap in enumerate(np.diff(a)) if np.isfinite(gap) and gap > threshold]
    warnings: list[str] = []
    if not np.all(finite):
        warnings.append("The curve contains non-finite values; affected segments are not connected.")
    if np.any(finite & (y <= 0)):
        warnings.append("The curve contains non-positive values; they are omitted on a logarithmic axis.")
    if jump_indices:
        warnings.append(
            f"Detected {len(jump_indices)} adjacent change(s) larger than 10^4; the plot is segmented at those positions."
        )
    if gaps:
        warnings.append(f"Detected {len(gaps)} large angular gap(s); points across a gap are not connected.")
    return {
        "finite": bool(np.all(finite)),
        "point_count": int(len(y)),
        "positive_point_count": int(np.sum(positive)),
        "nonpositive_count": int(np.sum(finite & (y <= 0))),
        "nonfinite_count": int(np.sum(~finite)),
        "max_adjacent_ratio": float(max_adjacent_ratio),
        "jump_indices": jump_indices,
        "gap_indices": gaps,
        "warnings": warnings,
    }


def _stabilize_integration_grid(inp: OpticalModelInput) -> tuple[OpticalModelInput, list[dict[str, Any]]]:
    if inp.solver_mode == "nrv_original":
        minimum_step = float(inp.rmax) / 500
        if inp.radial_step >= minimum_step - 1e-12:
            return inp, []
        if not inp.auto_integration_grid:
            raise ValueError("NRV1 manual radial grid exceeds the supported 500 intervals.")
        return inp.model_copy(update={"radial_step": minimum_step}), [
            {
                "field": "radial_step",
                "requested": inp.radial_step,
                "used": minimum_step,
                "reason": "The NRV1 automatic radial mesh is limited to 500 intervals.",
            }
        ]
    if not inp.auto_integration_grid or inp.solver_mode == "fast":
        return inp, []
    system = parse_system(inp.projectile, inp.target)
    geometry = _geometry(inp.model_dump(), system)
    requested_rmax = float(inp.rmax)
    requested_step = float(inp.radial_step)
    minimum_rmax = max(12.0, float(geometry["interaction_radius_fm"]) + 2.0)
    effective_rmax = max(requested_rmax, minimum_rmax)
    minimum_step_for_mesh = effective_rmax / 5000.0
    effective_step = max(requested_step, 0.0025, minimum_step_for_mesh)
    adjustments: list[dict[str, Any]] = []
    if not math.isclose(effective_rmax, requested_rmax, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append(
            {
                "field": "rmax",
                "requested": requested_rmax,
                "used": effective_rmax,
                "reason": "Rmax was kept at least 2 fm beyond the interaction radius.",
            }
        )
    if not math.isclose(effective_step, requested_step, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append(
            {
                "field": "radial_step",
                "requested": requested_step,
                "used": effective_step,
                "reason": "Integration step was increased only to keep the Numerov mesh below 5000 intervals.",
            }
        )
    update: dict[str, Any] = {"rmax": effective_rmax, "radial_step": effective_step}
    frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
    k = math.sqrt(max(2.0 * system["mu_mev"] * float(frames["energy_cm_mev"]), 0.0)) / HBARC
    recommended_lmax = max(8, int(math.ceil(k * effective_rmax + 3.0)))
    if inp.lmax is not None and int(inp.lmax) < max(int(inp.lcut), recommended_lmax):
        update["lmax"] = max(int(inp.lcut), recommended_lmax)
        adjustments.append(
            {
                "field": "lmax",
                "requested": int(inp.lmax),
                "used": update["lmax"],
                "reason": "Lmax was raised to cover k·Rmax and Lcut.",
            }
        )
    return inp.model_copy(update=update), adjustments


def _filter_experimental_points(
    points: list[dict[str, Any]] | None, lo: float, hi: float
) -> list[dict[str, Any]] | None:
    if not points:
        return points
    if lo > hi:
        lo, hi = hi, lo
    selected: list[dict[str, Any]] = []
    for point in points:
        try:
            angle = float(point.get("angle_deg", point.get("angle")))
        except (TypeError, ValueError):
            continue
        if lo <= angle <= hi:
            selected.append(point)
    return selected


def _output_angle_grid(inp: OpticalModelInput, lo: float, hi: float) -> np.ndarray:
    """В сохранённом проекте углы могут выходить за границы выбранного окна"""
    if lo > hi:
        lo, hi = hi, lo
    explicit = np.asarray(inp.angles_deg or [], dtype=float)
    if explicit.size:
        explicit = explicit[np.isfinite(explicit)]
        explicit = explicit[(explicit >= lo - 1e-10) & (explicit <= hi + 1e-10)]
        if explicit.size:
            return np.unique(np.sort(explicit))
    step = max(float(inp.output_angle_step_deg), 1e-9)
    return np.arange(lo, hi + 0.5 * step, step, dtype=float)


def calculate_potential_preview(inp: OpticalModelInput) -> dict[str, Any]:
    """При правке полей нужен только профиль потенциала, без расчёта рассеяния"""
    requested_input = inp.model_dump(exclude={"external_calculator"})
    stable_input, adjustments = _stabilize_integration_grid(inp)
    system = parse_system(stable_input.projectile, stable_input.target)
    potential = build_potential(stable_input, system)
    return {
        "mode": "optical_potential_preview_v1",
        "input": stable_input.model_dump(),
        "requested_input": requested_input,
        "system": system,
        "potential": _serialize_potential(potential),
        "integration_adjustments": adjustments,
    }


def _experimental_angle_extent(points: list[dict[str, Any]] | None) -> tuple[float, float] | None:
    values: list[float] = []
    for point in points or []:
        try:
            value = float(point.get("angle_deg", point.get("angle")))
        except (TypeError, ValueError):
            continue
        if math.isfinite(value):
            values.append(value)
    return (min(values), max(values)) if values else None


def _resolved_output_angle_window(inp: OpticalModelInput) -> tuple[float, float, list[dict[str, Any]]]:
    requested_lo = float(inp.output_angle_min_deg)
    requested_hi = float(inp.output_angle_max_deg)
    if requested_lo > requested_hi:
        requested_lo, requested_hi = requested_hi, requested_lo

    system = parse_system(inp.projectile, inp.target)
    physical_floor = COULOMB_MIN_ANGLE_DEG if system.get("charged") else 0.0
    base_lo = max(requested_lo, physical_floor)
    base_hi = min(requested_hi, 180.0)
    adjustments: list[dict[str, Any]] = []
    if not math.isclose(base_lo, requested_lo, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append(
            {
                "field": "output_angle_min_deg",
                "requested": requested_lo,
                "used": base_lo,
                "reason": (
                    f"Charged-particle Coulomb scattering is singular at zero degrees; "
                    f"the shared fast/Numerov floor is {COULOMB_MIN_ANGLE_DEG:g} degrees."
                ),
            }
        )
    if not math.isclose(base_hi, requested_hi, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append(
            {
                "field": "output_angle_max_deg",
                "requested": requested_hi,
                "used": base_hi,
                "reason": "The physical center-of-mass angular range ends at 180 degrees.",
            }
        )
    if not inp.auto_integration_grid:
        return base_lo, base_hi, adjustments

    extent = _experimental_angle_extent(inp.experimental_points)
    if extent is None:
        return base_lo, base_hi, adjustments
    padding = float(inp.auto_angle_padding_deg)
    used_lo = max(base_lo, float(extent[0]) - padding)
    used_hi = min(base_hi, float(extent[1]) + padding)
    if used_lo > used_hi:
        used_lo, used_hi = base_lo, base_hi
    if not math.isclose(used_lo, base_lo, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append(
            {
                "field": "output_angle_min_deg",
                "requested": base_lo,
                "used": used_lo,
                "reason": f"Automatic angular grid extends {padding:g} degrees before the first experimental point.",
            }
        )
    if not math.isclose(used_hi, base_hi, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append(
            {
                "field": "output_angle_max_deg",
                "requested": base_hi,
                "used": used_hi,
                "reason": f"Automatic angular grid extends {padding:g} degrees after the last experimental point.",
            }
        )
    return used_lo, used_hi, adjustments


def _sample_on_angles(source_angles: np.ndarray, values: np.ndarray, target_angles: np.ndarray) -> np.ndarray:
    """Углы измерений уже включены в общую сетку, поэтому в штатном случае интерполяция не нужна"""
    source = np.asarray(source_angles, dtype=float)
    data = np.asarray(values)
    lookup = {round(float(angle), 10): index for index, angle in enumerate(source)}
    indices: list[int] = []
    for angle in np.asarray(target_angles, dtype=float):
        key = round(float(angle), 10)
        if key not in lookup:
            # Обычно оба набора углов уже входят в расчётную сетку
            indices.append(int(np.argmin(np.abs(source - float(angle)))))
        else:
            indices.append(lookup[key])
    return data[np.asarray(indices, dtype=int)]


def _scale_alignment_audit(
    experimental: np.ndarray | None, predicted: np.ndarray | None, *, unit: str
) -> dict[str, Any]:
    if experimental is None or predicted is None:
        return {"available": False, "comparison_unit": unit, "hidden_normalization_used": False}
    exp = np.asarray(experimental, dtype=float)
    theory = np.asarray(predicted, dtype=float)
    mask = np.isfinite(exp) & np.isfinite(theory) & (exp > 0) & (theory > 0)
    if not np.any(mask):
        return {"available": False, "comparison_unit": unit, "hidden_normalization_used": False}
    logs = np.log10(theory[mask] / exp[mask])
    median_signed = float(np.median(logs))
    median_abs = float(np.median(np.abs(logs)))
    return {
        "available": True,
        "comparison_unit": unit,
        "point_count": int(np.sum(mask)),
        "median_signed_log10_theory_over_experiment": median_signed,
        "median_abs_log10_theory_over_experiment": median_abs,
        "median_theory_over_experiment": float(10.0**median_signed) if abs(median_signed) < 300 else None,
        "orders_of_magnitude_mismatch": bool(median_abs >= 2.0),
        "hidden_normalization_used": False,
    }


def _external_calculator_request(inp, selection, profile, system=None):
    from app.services.calculator_adapter import LIGHT_PROJECTILES, CalculatorRequest

    system = system or parse_system(inp.projectile, inp.target)
    projectile_za = (system["zp"], system["ap"])
    supported = profile.input["capabilities"]["projectiles"]
    kind = next((name for name, za in LIGHT_PROJECTILES.items() if za == projectile_za), "ion")
    if kind not in supported and "ion" in supported and projectile_za[0] > 0:
        kind = "ion"
    return CalculatorRequest.model_validate(
        {
            **selection.model_dump(exclude_none=True),
            "reaction": "elastic_scattering",
            "projectile": {"kind": kind, "z": projectile_za[0], "a": projectile_za[1]},
            "target": {"z": system["zt"], "a": system["at"]},
            "energy_lab_mev": _energy_frames(inp.energy_mev, inp.energy_frame, system)["energy_lab_mev"],
        }
    )


def _calculate_external_elastic(
    inp: OpticalModelInput,
    selection: CalculatorSelection,
    cancel: Callable[[], bool] | None,
    profile=None,
    *,
    prepared=None,
) -> dict[str, Any]:
    from app.services.calculator_adapter import (
        CalculatorRegistry,
        _run,
        prepare_single_input,
    )

    if inp.fit:
        raise ValueError("This calculator supports forward elastic scattering only")
    if profile is None:
        profile = CalculatorRegistry().get(selection.calculator_id, selection.profile_revision)
    actual, native_input = prepared or prepare_single_input(
        profile, _external_calculator_request(inp, selection, profile)
    )
    result = _run(profile, actual, native_input, cancel)
    angle, value = result["angle"], result["value"]
    calculation = {
        "input": {
            **inp.model_dump(
                include={"projectile", "target", "energy_mev", "energy_frame", "dataset_frame_id"}
            ),
            "external_calculator": {
                key: result["input"][key]
                for key in CalculatorSelection.model_fields
                if key in result["input"]
            },
        },
        "external_result": result,
        "series": {
            "angles": [point["angle"] for point in result["points"]],
            "calculated": [point["value"] for point in result["points"]],
            "angle_label": f"θ ({angle['frame']}), {angle['unit']}",
            "value_label": ("σ/σᵣ" if value["quantity"] == "rutherford_ratio" else f"dσ/dΩ, {value['unit']}"),
        },
    }
    if prepared is None and inp.dataset_frame_id:
        from app.services.profile_optical_workflow import (
            attach_external_experiment,
            read_external_experiment,
        )

        dataset = read_external_experiment(inp.dataset_frame_id)
        attach_external_experiment(
            calculation, dataset, profile, parse_system(inp.projectile, inp.target), actual["energy_lab_mev"]
        )
    return calculation


@fit_core.session
def calculate_elastic_scattering(
    inp: OpticalModelInput, *, cancel: Callable[[], bool] | None = None
) -> dict[str, Any]:
    dataset = None
    if inp.fit_kernel == "smart_fit_rc":
        from app.services.opticmod_fit import calculate

        calculation = _ElasticCalculation(inp)
        calculation._prepare_input()
        return calculate(calculation, cancel)
    if inp.dataset_series_ids or inp.stitch_series:
        from app.services.dataset_catalog import working_dataset

        dataset = working_dataset(
            inp.dataset_series_ids,
            projectile=inp.projectile,
            target=inp.target,
            energy_mev=inp.energy_mev,
            energy_frame=inp.energy_frame,
            locale=inp.series_locale,
            stitch_series=inp.stitch_series,
        )
        if inp.external_calculator is not None:
            from app.services.profile_optical_workflow import calculate_profile_series

            return calculate_profile_series(inp, dataset, cancel)
        points = dataset["points"]
        angles = [point["angle_deg"] for point in points]
        lo, hi = min(angles), max(angles)
        inp = inp.model_copy(
            update={
                "experimental_points": points,
                "dataset_frame_id": None,
                "experimental_observable": dataset["observable"],
                "experimental_angle_frame": dataset["angle_frame"],
                "experimental_value_frame": dataset["value_frame"],
                "experimental_energy_mev": inp.energy_mev,
                "experimental_energy_frame": dataset["energy_frame"],
                "angles_deg": None,
                "output_angle_min_deg": min(inp.output_angle_min_deg, lo),
                "output_angle_max_deg": max(inp.output_angle_max_deg, hi),
                "fit_angle_min_deg": lo,
                "fit_angle_max_deg": hi,
            }
        )
    if inp.fit and inp.fit_strategy and inp.experimental_points:
        inp = inp.model_copy(
            update={"experimental_points": fit_core.checked_points(inp.experimental_points, inp.model_dump())}
        )
    result = _calculate_elastic_scattering(inp, cancel=cancel)
    if dataset is not None:
        result["experimental_series"] = dataset["metadata"]["series"]
        result["experimental_measurements"] = dataset["points"]
    return result


def _calculate_elastic_scattering(
    inp: OpticalModelInput, *, cancel: Callable[[], bool] | None = None
) -> dict[str, Any]:
    if inp.external_calculator is not None:
        if inp.fit and inp.dataset_frame_id:
            from app.services.profile_optical_workflow import (
                calculate_profile_series,
                read_external_experiment,
            )

            return calculate_profile_series(inp, read_external_experiment(inp.dataset_frame_id), cancel)
        return _calculate_external_elastic(inp, inp.external_calculator, cancel)
    return _ElasticCalculation(inp).run()


class _ElasticCalculation:
    def __init__(self, inp: OpticalModelInput):
        self.inp = inp

    def run(self) -> dict[str, Any]:
        self._prepare_input()
        self._prepare_angles()
        self._initial_curve()
        self._compare_measurements()
        self._build_result()
        if not self.inp.fit:
            return self.result
        if self.experimental is None or len(self.experimental) < 4:
            self.result["fit"] = {
                "success": False,
                "accepted": False,
                "selected_parameters": [],
                "selected_count": 0,
                "message": f"Only {0 if self.experimental is None else len(self.experimental)} experimental point(s) are inside the selected fitting-angle range; at least 4 are required.",
                "angle_range_deg": [min(self.fit_lo, self.fit_hi), max(self.fit_lo, self.fit_hi)],
            }
            return self.result
        if self.native_fit is not None:
            return self._native_result()
        if self.comparison_ready:
            return self._fit()
        self.result["fit"] = {
            "success": False,
            "accepted": False,
            "message": self.observable_audit["warning"],
            "observable_audit": self.observable_audit,
        }
        return self.result

    def _prepare_input(self):
        self.legacy = self.inp.fit and self.inp.fit_engine == "nrv_legacy"
        if self.legacy and self.inp.solver_mode != "nrv_original":
            raise ValueError("NRV Legacy requires the NRV1 (OpticMod) solver. Choose NRV1 or select NRV-AI.")
        if self.legacy and (self.inp.cross_section_scale != 1.0 or self.inp.fit_profile_normalization):
            raise ValueError("NRV Legacy does not support an adjustable cross-section scale.")
        if self.inp.fit_profile_normalization:
            self.inp = self.inp.model_copy(update={"fit_profile_normalization": False})
        self.requested_input = self.inp.model_dump(exclude={"external_calculator"})
        if self.inp.experimental_points:
            self.inp = self.inp.model_copy(
                update={
                    "experimental_points": [
                        {**row, "_nrv_source_index": index}
                        for index, row in enumerate(self.inp.experimental_points)
                    ],
                }
            )
        self.coordinate_audit = None
        value_frame = self.inp.experimental_value_frame or self.inp.experimental_angle_frame
        if self.inp.experimental_points and (
            self.inp.experimental_angle_frame == "lab" or value_frame == "lab"
        ):
            from app.services.coordinate_systems import canonicalize_angular_points

            observable = _observable_kind(self.inp, {})
            points, self.coordinate_audit = canonicalize_angular_points(
                self.inp.experimental_points,
                projectile=self.inp.projectile,
                target=self.inp.target,
                angle_frame=self.inp.experimental_angle_frame,
                value_frame=value_frame,
                observable="unknown_ratio" if observable == "unknown_dimensionless" else observable,
            )
            if len(points) != len(self.inp.experimental_points) or self.coordinate_audit["ambiguous_points"]:
                raise ValueError("The experimental LAB points cannot be uniquely converted to CM.")
            self.inp = self.inp.model_copy(
                update={
                    "experimental_points": points,
                    "experimental_angle_frame": "cm",
                    "experimental_value_frame": "cm",
                }
            )
        self.inp, radial_adjustments = _stabilize_integration_grid(self.inp)
        self.output_lo, self.output_hi, angle_adjustments = _resolved_output_angle_window(self.inp)
        self.integration_adjustments = [*radial_adjustments, *angle_adjustments]
        if self.inp.solver_mode == "nrv_original":
            from app.services.nrv1_elastic import MAX_ANGLE, MIN_ANGLE

            requested_lo = min(self.inp.output_angle_min_deg, self.inp.output_angle_max_deg)
            requested_hi = max(self.inp.output_angle_min_deg, self.inp.output_angle_max_deg)
            if not self.inp.auto_integration_grid and (requested_lo < MIN_ANGLE or requested_hi > MAX_ANGLE):
                raise ValueError("NRV1 manual angular range must be inside 1-179° CM.")
            fit_requested_lo = (
                requested_lo
                if self.inp.fit_angle_min_deg is None
                else max(requested_lo, self.inp.fit_angle_min_deg)
            )
            fit_requested_hi = (
                requested_hi
                if self.inp.fit_angle_max_deg is None
                else min(requested_hi, self.inp.fit_angle_max_deg)
            )
            extent = _experimental_angle_extent(
                _filter_experimental_points(
                    self.inp.experimental_points,
                    fit_requested_lo,
                    fit_requested_hi,
                )
            )
            if self.inp.fit and extent and (extent[0] < MIN_ANGLE or extent[1] > MAX_ANGLE):
                raise ValueError(
                    "NRV1 cannot fit measured angles outside 1-179° CM. Select a supported fit range."
                )
            original = (self.output_lo, self.output_hi)
            self.output_lo, self.output_hi = max(self.output_lo, MIN_ANGLE), min(self.output_hi, MAX_ANGLE)
            if self.output_lo > self.output_hi:
                raise ValueError("The selected angular window does not intersect the supported NRV1 range.")
            if self.inp.output_angle_step_deg < 0.01 or len(self.inp.angles_deg or []) > 20001:
                raise ValueError(
                    "NRV1 requires an angular step of at least 0.01° and at most 20001 display points."
                )
            if original != (self.output_lo, self.output_hi):
                self.integration_adjustments.append(
                    {
                        "field": "angular_window",
                        "requested": original,
                        "used": [self.output_lo, self.output_hi],
                        "reason": "NRV1 verified angular domain is 1-179° CM.",
                    }
                )
        self.default_angles = _output_angle_grid(self.inp, self.output_lo, self.output_hi)
        if self.inp.solver_mode == "nrv_original":
            self.default_angles = self.default_angles[self.default_angles <= self.output_hi + 1e-9]
            self.default_angles = np.clip(self.default_angles, self.output_lo, self.output_hi)
        if self.inp.dataset_series_ids:
            self.default_angles = np.unique(
                np.append(self.default_angles[self.default_angles < self.output_hi - 1e-9], self.output_hi)
            )

    def _prepare_angles(self):
        # Решаем сразу на углах графика и измерений, чтобы дважды не считать парциальные волны
        self.output_points = _filter_experimental_points(
            self.inp.experimental_points, self.output_lo, self.output_hi
        )
        self.fit_lo = (
            self.output_lo if self.inp.fit_angle_min_deg is None else float(self.inp.fit_angle_min_deg)
        )
        self.fit_hi = (
            self.output_hi if self.inp.fit_angle_max_deg is None else float(self.inp.fit_angle_max_deg)
        )
        self.fit_points = _filter_experimental_points(self.output_points, self.fit_lo, self.fit_hi)
        self.selected_experimental_points = self.fit_points if self.inp.fit else self.output_points
        self.angles, self.experimental, self.errors, self.reported_errors = _experimental_arrays(
            self.selected_experimental_points, self.default_angles
        )
        self.comparison_points = []
        if self.experimental is not None:
            usable = []
            for point in self.selected_experimental_points or []:
                try:
                    angle = float(point.get("angle_deg", point.get("angle")))
                    value = float(point.get("value", point.get("data")))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(angle) and math.isfinite(value):
                    usable.append((angle, point["_nrv_source_index"], point))
            for i, index in enumerate(np.argsort([row[0] for row in usable])):
                angle, source_index, point = usable[index]
                original = self.requested_input["experimental_points"][source_index]
                reported = float(self.reported_errors[i]) if self.reported_errors is not None else None
                weight = (
                    float(self.errors[i])
                    if self.errors is not None
                    else max(0.08 * abs(float(self.experimental[i])), 1e-6)
                )
                self.comparison_points.append(
                    {
                        "point_id": original.get("id")
                        or original.get("point_id")
                        or f"{self.inp.dataset_frame_id or 'points'}:{source_index + 1}",
                        **({"series_id": original["series_id"]} if original.get("series_id") else {}),
                        "angle_deg": angle,
                        "value": float(self.experimental[i]),
                        "reported_uncertainty": reported if reported else None,
                        "original_angle_deg": original.get("angle_deg", original.get("angle")),
                        "original_uncertainty": original.get("uncertainty", original.get("error")),
                        "original_uncertainty_percent": original.get("uncertainty_percent"),
                        "weight_uncertainty": weight,
                        "weight_source": "reported" if reported else "fallback_8_percent",
                    }
                )
        self.series_ids = (
            [point["series_id"] for point in self.comparison_points]
            if (self.comparison_points and all(point.get("series_id") for point in self.comparison_points))
            else None
        )
        if (
            self.inp.dataset_series_ids
            and self.inp.fit
            and len(self.comparison_points) != len(self.inp.experimental_points)
        ):
            raise ValueError("The solver's angular range does not cover all selected measurements.")
        self.uncertainty_percent_values = _uncertainty_percent_series(self.selected_experimental_points)
        self.display_angles = np.asarray(self.default_angles, dtype=float)
        self.calculation_angles = np.unique(
            np.concatenate((self.display_angles, np.asarray(self.angles, dtype=float)))
        )

    def _initial_curve(self):
        self.native_fit = None
        if self.legacy and self.experimental is not None and len(self.experimental) >= 4:
            from app.services.nrv1_elastic import legacy_curve, legacy_fit
            from nrv_opticmod.contracts import ExperimentalDataset

            observable = _observable_kind(self.inp, {})
            if observable not in {"absolute_mb_sr", "ratio_to_rutherford"}:
                raise ValueError(
                    "NRV Legacy requires absolute cross sections or an explicit Rutherford ratio."
                )
            if (
                len(self.angles) != len(self.fit_points)
                or self.reported_errors is None
                or np.any(self.reported_errors <= 0)
                or np.any(self.experimental <= 0)
            ):
                raise ValueError(
                    "NRV Legacy requires positive cross sections and reported uncertainties for every selected point."
                )
            system = parse_system(self.inp.projectile, self.inp.target)
            energy = _energy_frames(
                self.inp.experimental_energy_mev or self.inp.energy_mev,
                self.inp.experimental_energy_frame or self.inp.energy_frame,
                system,
            )
            experiment = ExperimentalDataset(
                energy_mev=energy["energy_lab_mev"],
                energy_frame="lab",
                angle_frame="cm",
                observable=observable,
                points=[
                    {"angle_deg": angle, "value": value, "error_percent": float(error / value * 100)}
                    for angle, value, error in zip(
                        self.angles, self.experimental, self.reported_errors, strict=True
                    )
                ],
            )
            potential = build_potential(self.inp, system)
            lmax = (
                int(self.inp.lmax)
                if self.inp.lmax is not None
                else _lmax(self.inp, system, float(self.inp.rmax))
            )
            legacy_parameters = {
                **self.inp.model_dump(),
                "spin_orbit_imag_r0": self.inp.spin_orbit_imag_r0,
                "spin_orbit_imag_a": self.inp.spin_orbit_imag_a,
            }
            self.native_fit = legacy_fit(
                legacy_parameters,
                system,
                potential["geometry"],
                potential["projectile_spin"],
                self.calculation_angles,
                lmax,
                experiment,
            )
            self.initial = calculate_once(
                self.inp,
                angles=self.calculation_angles,
                native_result=legacy_curve(self.native_fit[0], self.calculation_angles, fitted=False),
            )
        else:
            self.initial = calculate_once(self.inp, angles=self.calculation_angles)

    def _compare_measurements(self):
        self.normalization = float(self.inp.cross_section_scale)
        calculated_all = _observable_values(self.initial, self.inp)
        calculated = _sample_on_angles(self.calculation_angles, calculated_all, self.angles)
        calculated_display = _sample_on_angles(self.calculation_angles, calculated_all, self.display_angles)
        self.calculated_normalized = calculated * self.normalization
        self.calculated_display_normalized = calculated_display * self.normalization
        self.observable_kind = _observable_kind(self.inp, self.initial["system"])
        self.comparison_ready = self.observable_kind != "unknown_dimensionless"
        if (
            self.inp.solver_mode == "nrv_original"
            and self.observable_kind.startswith("ratio_to_")
            and not self.initial["system"]["charged"]
        ):
            raise ValueError("An elastic Coulomb ratio requires two charged collision partners.")
        if self.inp.solver_mode == "nrv_original" and self.observable_kind == "ratio_to_mott":
            system = self.initial["system"]
            if (system["zp"], system["ap"]) != (system["zt"], system["at"]) or self.initial["potential"][
                "projectile_spin"
            ] != 0:
                raise ValueError(
                    "NRV1 Mott comparison currently requires identical charged spin-zero partners."
                )
        self.observable_audit = {
            "declared_observable": self.inp.experimental_observable or "auto",
            "interpreted_kind": self.observable_kind,
            "comparison_ready": self.comparison_ready,
            "comparison_unit": (
                "ratio"
                if self.observable_kind.startswith("ratio_to_")
                else "mb/sr"
                if self.observable_kind == "absolute_mb_sr"
                else "unknown dimensionless"
            ),
            "native_solver_unit": "mb/sr",
            "cross_section_scale": self.normalization,
            "hidden_normalization_used": False,
            "coulomb_zero_angle_floor_deg": COULOMB_MIN_ANGLE_DEG,
            "theory_transform": (
                "total differential cross section divided by Mott denominator"
                if self.observable_kind == "ratio_to_mott"
                else "total differential cross section divided by Rutherford denominator"
                if self.observable_kind == "ratio_to_rutherford"
                else "absolute differential cross section in mb/sr"
                if self.observable_kind == "absolute_mb_sr"
                else "disabled until the EXFOR modifier is identified as RTH, MOT, or absolute"
            ),
            "warning": (
                (
                    "The dataset is dimensionless but has no explicit RTH/MOT modifier. NRV will "
                    "display it but will not fit or calculate chi-square against an assumed "
                    "Rutherford denominator."
                )
                if not self.comparison_ready
                else None
            ),
        }
        self.profiled_normalization = self.normalization
        self.normalization_profile: dict[str, Any] = {
            "enabled": bool(
                self.inp.fit and self.inp.fit_profile_normalization and self.experimental is not None
            ),
            "input_scale": self.normalization,
            "profiled_initial_scale": self.normalization,
            "method": "weighted least-squares nuisance scale",
        }
        if self.normalization_profile["enabled"]:
            sigma_for_scale = self._measurement_errors()
            weights = 1.0 / np.maximum(np.asarray(sigma_for_scale, dtype=float), 1e-12) ** 2
            denominator = float(np.sum(weights * calculated * calculated))
            if denominator > 1e-30:
                candidate_scale = float(np.sum(weights * calculated * self.experimental) / denominator)
                if math.isfinite(candidate_scale) and candidate_scale > 0:
                    self.profiled_normalization = min(1e8, max(1e-8, candidate_scale))
            self.normalization_profile["profiled_initial_scale"] = self.profiled_normalization
            self.normalization_profile["scale_ratio_to_input"] = self.profiled_normalization / max(
                self.normalization, 1e-30
            )

        self.allowed_parameter_change = (
            float(self.inp.fit_max_relative_change)
            if self.inp.fit_limit_parameter_drift and float(self.inp.fit_max_relative_change) > 0
            else None
        )
        self.quality_before = (
            evaluate_fit_quality(
                self.angles,
                self.experimental,
                self.calculated_normalized,
                self.errors,
                fitted_parameter_count=0,
                max_allowed_parameter_change=self.allowed_parameter_change,
                series_ids=self.series_ids,
            )
            if self.comparison_ready
            else {
                "available": False,
                "accepted": False,
                "reason": self.observable_audit["warning"],
                "chi2_per_point": None,
            }
        )
        self.experimental_absolute = None
        self.experimental_absolute_uncertainty = None
        if self.experimental is not None and self.observable_kind in {"ratio_to_rutherford", "ratio_to_mott"}:
            denominator_all = _observable_denominator(self.initial, self.observable_kind)
            denominator_at_experiment = _sample_on_angles(
                self.calculation_angles, denominator_all, self.angles
            )
            self.experimental_absolute = self.experimental * denominator_at_experiment
            if self.errors is not None:
                self.experimental_absolute_uncertainty = self.errors * denominator_at_experiment

    def _measurement_errors(self) -> np.ndarray:
        if self.errors is not None:
            return self.errors
        # Без нижней границы точка с нулевым сечением получила бы бесконечный вес
        return np.maximum(0.08 * np.abs(self.experimental), 1e-6)

    def _chi2(self, pred: np.ndarray) -> float | None:
        if self.experimental is None or not self.comparison_ready:
            return None
        sigma = self._measurement_errors()
        residuals = np.nan_to_num((pred - self.experimental) / sigma, nan=1e100, posinf=1e100, neginf=-1e100)
        residuals = np.clip(residuals, -1e100, 1e100)
        return float(np.mean(np.square(residuals)))

    def _build_result(self):
        def display_component(name: str) -> list[float] | None:
            value = self.initial.get(name)
            return (
                None
                if value is None
                else _sample_on_angles(self.calculation_angles, np.asarray(value), self.display_angles)
                .round(8)
                .tolist()
            )

        self.result: dict[str, Any] = {
            "mode": "optical_model_transparent_v2_5",
            "input": self.inp.model_dump(),
            "requested_input": self.requested_input,
            "integration_adjustments": self.integration_adjustments,
            "system": self.initial["system"],
            "preset_suggestion": choose_preset(self.inp.projectile, self.inp.target, self.inp.energy_mev),
            "solver_meta": self.initial["solver_meta"],
            "integral_cross_sections": self.initial["integral_cross_sections"],
            "potential": _serialize_potential(self.initial["potential"]),
            "series": {
                "angles_deg": self.display_angles.round(6).tolist(),
                "experimental_angles_deg": self.angles.round(6).tolist()
                if self.experimental is not None
                else None,
                "observable": self.observable_kind,
                "calculated_before": self.calculated_display_normalized.round(8).tolist(),
                "calculated_before_at_experiment": self.calculated_normalized.tolist()
                if self.experimental is not None
                else None,
                "total_mb_sr": _sample_on_angles(
                    self.calculation_angles, np.asarray(self.initial["total"]), self.display_angles
                )
                .round(8)
                .tolist(),
                "nuclear_mb_sr": display_component("nuclear"),
                "rutherford_mb_sr": _sample_on_angles(
                    self.calculation_angles, np.asarray(self.initial["rutherford"]), self.display_angles
                )
                .round(8)
                .tolist(),
                "coulomb_nuclear_interference_mb_sr": display_component("coulomb_nuclear_interference"),
                "nuclear": display_component("nuclear"),
                "rutherford": _sample_on_angles(
                    self.calculation_angles, np.asarray(self.initial["rutherford"]), self.display_angles
                )
                .round(8)
                .tolist(),
                "experimental": self.experimental.tolist() if self.experimental is not None else None,
                "experimental_uncertainty": self.reported_errors.tolist()
                if self.reported_errors is not None
                else None,
                "experimental_uncertainty_percent": self.uncertainty_percent_values,
                "fit_uncertainty": self.errors.round(8).tolist() if self.errors is not None else None,
                "experimental_absolute_mb_sr": self.experimental_absolute.round(8).tolist()
                if self.experimental_absolute is not None
                else None,
                "experimental_absolute_uncertainty_mb_sr": self.experimental_absolute_uncertainty.round(
                    8
                ).tolist()
                if self.experimental_absolute_uncertainty is not None
                else None,
            },
            "metrics": {
                "chi2_before": self._chi2(self.calculated_normalized),
                "normalization_before": self.normalization,
                "observable": self.observable_kind,
                "points_count": int(len(self.angles)),
                "display_points_count": int(len(self.display_angles)),
            },
            "quality_before": self.quality_before,
            "observable_audit": self.observable_audit,
            "model_card": {
                "implemented": [
                    "arbitrary projectile/target parsing",
                    "independent volume, surface, or superposition forms for real and imaginary central potentials",
                    "finite-size Coulomb potential with separate projectile and target radii",
                    "four-parameter spin-orbit term (Vso, Wso, shared rso and aso) with spin 0 or 1/2 selection",
                    "laboratory, centre-of-mass, and per-nucleon energy frames",
                    "partial-wave Numerov solver",
                    "differential and integral cross sections",
                    "weighted fitting with a maximum of five parameters",
                    "optional researcher-controlled parameter-drift trust region",
                    "solver-specific geometry and user bounds",
                    "global and point-wise fit quality checks",
                    "strict zero-depth semantics: zero disables a component exactly",
                ],
                "limitations": [
                    "Coulomb matching uses a point-Coulomb reference renormalisation with asymptotic boundary functions",
                    "breakup and coupled-channel effects are outside this built-in solver",
                    "spin-orbit uses a shared radius and diffuseness for its real and imaginary depths",
                    "projectile spins other than 0 and 1/2 require an external executable module",
                ],
            },
            "data_card": {
                "comparison_points": self.comparison_points,
                "dataset_frame_id": self.inp.dataset_frame_id,
                "coordinate_conversion": self.coordinate_audit,
                "experimental_points_used": self.experimental is not None,
                "uncertainties_used": self.reported_errors is not None,
                "uncertainty_convention": "percentage residuals: ((theory-experiment)/experiment)/(error_percent/100)",
                "reported_uncertainty_percent": self.uncertainty_percent_values,
                "uncertainty_consistency_audit": _uncertainty_consistency_audit(
                    self.selected_experimental_points
                ),
                "reported_uncertainty_points": int(np.sum(np.asarray(self.reported_errors) > 0))
                if self.reported_errors is not None
                else 0,
                "fit_fallback_uncertainty": "8% only for rows without a reported uncertainty"
                if self.errors is not None
                and self.reported_errors is not None
                and np.any(np.asarray(self.reported_errors) <= 0)
                else None,
                "available_points": len(self.inp.experimental_points or []),
                "points_in_output_range": len(self.output_points or []),
                "points_in_fit_range": len(self.fit_points or []),
                "output_angle_range_deg": [self.output_lo, self.output_hi],
                "effective_series_angle_range_deg": [
                    float(np.min(self.display_angles)),
                    float(np.max(self.display_angles)),
                ]
                if len(self.display_angles)
                else None,
                "experimental_angle_range_deg": [float(np.min(self.angles)), float(np.max(self.angles))]
                if self.experimental is not None and len(self.angles)
                else None,
                "fit_angle_range_deg": [min(self.fit_lo, self.fit_hi), max(self.fit_lo, self.fit_hi)],
                "auto_angle_padding_deg": float(self.inp.auto_angle_padding_deg)
                if self.inp.auto_integration_grid
                else 0.0,
            },
            "curve_diagnostics": _curve_diagnostics(self.display_angles, self.calculated_display_normalized),
            "unit_alignment_audit": _scale_alignment_audit(
                self.experimental,
                self.calculated_normalized if self.comparison_ready else None,
                unit=self.observable_audit["comparison_unit"],
            ),
        }
        if self.inp.fit:
            self.result["fit_engine"] = self.inp.fit_engine
        if self.inp.solver_mode == "nrv_original":
            self.result["backend_id"] = "nrv_original"
            self.result["model_card"]["implemented"] = [
                "Original OpticMod forward calculation",
                "OpticMod native fitting with DEV post-fit assessment"
                if self.legacy
                else "DEV constrained fitting and quality assessment",
                "Analytic radial potential preview in the DEV convention",
            ]
            self.result["model_card"]["limitations"] = [
                "Native angular coverage is restricted to 1-179 degrees CM.",
                "Native integrals and decomposition into nuclear and interference terms are unavailable.",
                "The radial potential plot is a reconstruction, not an OpticMod output.",
            ]
            for key, values in self.initial["native_curves"].items():
                if key != "total_mb_sr":
                    self.result["series"][key] = _sample_on_angles(
                        self.calculation_angles, values, self.display_angles
                    ).tolist()
        self.result["validation_before"] = validate_optical_result(self.result)

    def _native_result(self):
        from app.services.nrv1_elastic import legacy_curve

        native, starting_parameters, fitted_parameters = self.native_fit
        nonpositive = [name for name, value in fitted_parameters.items() if not value > ZERO_EPS]
        if nonpositive:
            self.result["fit"] = {
                "fit_engine": self.inp.fit_engine,
                "success": False,
                "accepted": False,
                "selected_parameters": list(fitted_parameters),
                "selected_count": len(fitted_parameters),
                "message": f"Fitted parameters must be strictly positive: {', '.join(nonpositive)}.",
            }
            return self.result
        after = calculate_once(
            self.inp,
            overrides=fitted_parameters,
            angles=self.calculation_angles,
            native_result=legacy_curve(native, self.calculation_angles, fitted=True),
        )
        after_values = _observable_values(after, self.inp)
        predicted = _sample_on_angles(self.calculation_angles, after_values, self.angles)
        predicted_display = _sample_on_angles(self.calculation_angles, after_values, self.display_angles)
        changes = parameter_relative_changes(starting_parameters, fitted_parameters)
        drift = assess_parameter_drift(
            changes, limit_enabled=self.inp.fit_limit_parameter_drift, limit=self.inp.fit_max_relative_change
        )
        quality_after = evaluate_fit_quality(
            self.angles,
            self.experimental,
            predicted,
            self.errors,
            fitted_parameter_count=len(fitted_parameters),
            parameter_changes=changes,
            max_allowed_parameter_change=self.allowed_parameter_change,
            series_ids=self.series_ids,
        )
        comparison = compare_fit_quality(
            self.quality_before, quality_after, max_allowed_parameter_change=self.allowed_parameter_change
        )
        self.result["quality_after"] = quality_after
        self.result["series"]["calculated_after"] = predicted_display.round(8).tolist()
        self.result["series"]["calculated_after_at_experiment"] = predicted.tolist()
        self.result["curve_diagnostics_after"] = _curve_diagnostics(self.display_angles, predicted_display)
        self.result["metrics"].update(
            chi2_after=self._chi2(predicted),
            normalization_after=1.0,
            chi2_improvement=self._chi2(self.calculated_normalized) - self._chi2(predicted),
        )
        self.result["unit_alignment_audit_after"] = _scale_alignment_audit(
            self.experimental, predicted, unit=self.observable_audit["comparison_unit"]
        )
        self.result["potential_after"] = _serialize_potential(after["potential"])
        self.result["solver_meta_after"] = after["solver_meta"]
        if "polarization" in after.get("native_curves", {}):
            self.result["series"]["polarization_after"] = _sample_on_angles(
                self.calculation_angles, after["native_curves"]["polarization"], self.display_angles
            ).tolist()
        self.result["integral_cross_sections_after"] = after["integral_cross_sections"]
        final_parameters = {**self.result["input"], **fitted_parameters}
        self.result["validation_after"] = validate_optical_result(
            {
                **self.result,
                "input": final_parameters,
                "potential": self.result["potential_after"],
                "solver_meta": self.result["solver_meta_after"],
                "integral_cross_sections": self.result["integral_cross_sections_after"],
                "curve_diagnostics": self.result["curve_diagnostics_after"],
            }
        )
        policy = build_physical_fit_policy(
            self.inp.projectile,
            self.inp.target,
            self.inp.energy_mev,
            protocol_hint="nrv1" if self.inp.solver_mode == "nrv_original" else self.inp.fit_protocol,
        )
        physical = assess_physical_result(
            policy=policy, parameters=final_parameters, validation=self.result["validation_after"]
        )
        physical["enforced"] = self.inp.fit_enforce_physical_bounds
        rejections = []
        if drift["limit_exceeded"]:
            rejections.append("the enabled parameter-drift limit was exceeded")
        if not self.result["validation_after"].get("ok", False):
            rejections.append("the fitted calculation did not pass numerical validation")
        if self.inp.fit_enforce_physical_bounds and not physical["ok"]:
            rejections.append("the fitted parameters violate the selected physical protocol")
        if any(
            name in fitted_parameters and not bounds[0] <= fitted_parameters[name] <= bounds[1]
            for name, bounds in (self.inp.fit_bounds or {}).items()
        ):
            rejections.append("the fitted parameters violate explicit parameter bounds")
        if rejections:
            comparison["accepted"] = False
            comparison["reason"] = ". ".join(filter(None, [comparison.get("reason"), *rejections]))
        self.result["fit_comparison"] = comparison
        self.result["fit"] = {
            "fit_engine": self.inp.fit_engine,
            "success": True,
            "accepted": bool(comparison.get("accepted")),
            "selected_parameters": list(fitted_parameters),
            "selected_physical_parameters": list(fitted_parameters),
            "selected_count": len(fitted_parameters),
            "parameters": fitted_parameters,
            "starting_parameters": starting_parameters,
            "quality_decision": comparison,
            "message": comparison.get("reason"),
            "physical_assessment": physical,
            "parameter_relative_changes": changes,
            "parameter_drift_assessment": drift,
            "statistical_diagnostics": {
                "available": False,
                "reason": "OpticMod does not report a Jacobian or covariance.",
            },
            "maximum_steps": self.inp.legacy_fit_steps,
            "native_accuracy": self.inp.legacy_fit_accuracy,
            "native_summary_before": native["native_fit_summary"],
            "native_summary_after": native["native_fit_final"],
            "native_trials": after["solver_meta"]["native_calls"],
        }
        self.result["data_card"]["fit_fallback_uncertainty"] = None
        return self.result

    def _select_parameters(self):
        geometry = self.initial["potential"]["geometry"]
        self.physical_policy = build_physical_fit_policy(
            self.inp.projectile,
            self.inp.target,
            self.inp.energy_mev,
            protocol_hint="nrv1" if self.inp.solver_mode == "nrv_original" else self.inp.fit_protocol,
        )
        self.fit_catalog = {
            "v0": (abs(self.inp.v0), 0.0, 300.0),
            "w0": (abs(self.inp.w0), 0.0, 200.0),
            "r0": (self.inp.r0, 0.05, 2.2),
            "a": (self.inp.a, 0.01, 1.8),
            "imag_r0": (self.inp.imag_r0 if self.inp.imag_r0 is not None else self.inp.r0, 0.05, 2.2),
            "imag_a": (self.inp.imag_a if self.inp.imag_a is not None else self.inp.a, 0.01, 1.8),
            "surface_v0": (abs(self.inp.surface_v0), 0.0, 150.0),
            "surface_w0": (abs(self.inp.surface_w0), 0.0, 150.0),
            "surface_r0": (self.inp.surface_r0, 0.05, 2.2),
            "surface_a": (self.inp.surface_a, 0.01, 1.8),
            "surface_real_r0": (
                self.inp.surface_real_r0 if self.inp.surface_real_r0 is not None else self.inp.surface_r0,
                0.05,
                2.2,
            ),
            "surface_real_a": (
                self.inp.surface_real_a if self.inp.surface_real_a is not None else self.inp.surface_a,
                0.01,
                1.8,
            ),
            "surface_imag_r0": (
                self.inp.surface_imag_r0 if self.inp.surface_imag_r0 is not None else self.inp.surface_r0,
                0.05,
                2.2,
            ),
            "surface_imag_a": (
                self.inp.surface_imag_a if self.inp.surface_imag_a is not None else self.inp.surface_a,
                0.01,
                1.8,
            ),
            "spin_orbit_v0": (self.inp.spin_orbit_v0, -50.0, 50.0),
            "spin_orbit_w0": (self.inp.spin_orbit_w0, -50.0, 50.0),
            "spin_orbit_r0": (self.inp.spin_orbit_r0, 0.05, 2.2),
            "spin_orbit_a": (self.inp.spin_orbit_a, 0.01, 1.8),
            "spin_orbit_real_r0": (
                self.inp.spin_orbit_real_r0
                if self.inp.spin_orbit_real_r0 is not None
                else self.inp.spin_orbit_r0,
                0.05,
                2.2,
            ),
            "spin_orbit_real_a": (
                self.inp.spin_orbit_real_a
                if self.inp.spin_orbit_real_a is not None
                else self.inp.spin_orbit_a,
                0.01,
                1.8,
            ),
            "coulomb_r0": (geometry["coulomb_r0"], 0.0, 3.0),
            "projectile_coulomb_r0": (geometry["projectile_coulomb_r0"], 0.0, 3.0),
            "target_coulomb_r0": (geometry["target_coulomb_r0"], 0.0, 3.0),
            "projectile_radius_r0": (self.inp.projectile_radius_r0, 0.6, 2.0),
            "target_radius_r0": (self.inp.target_radius_r0, 0.6, 2.0),
            "normalization": (self.profiled_normalization, 1e-8, 1e8),
        }
        self.native_policy = self.physical_policy.id == "nrv1"
        self.smart = self.inp.fit_strategy == "smart"
        requested: list[str] = []
        self.ignored_parameters: dict[str, str] = {}
        for name in self.inp.fit_parameters:
            if name in self.fit_catalog and name not in requested:
                if self.smart and (
                    name == "normalization"
                    or name.startswith("spin_orbit")
                    and self.inp.spin_orbit_mode == "off"
                ):
                    self.ignored_parameters[name] = "Fixed by the selected model"
                    continue
                if not self.smart and len(requested) >= self.inp.fit_parameter_limit:
                    self.ignored_parameters[name] = f"fit parameter limit is {self.inp.fit_parameter_limit}"
                    continue
                requested.append(name)

        if not self.smart and self.inp.fit_profile_normalization and "normalization" not in requested:
            requested.append("normalization")
        requested_set = set(requested)
        real_volume_on = self.inp.real_form in {"volume", "superposition"}
        real_surface_on = self.inp.real_form in {"surface", "superposition"}
        imag_volume_on = self.inp.imaginary_form in {"volume", "superposition"}
        imag_surface_on = self.inp.imaginary_form in {"surface", "superposition"}
        self.geometry_dependencies = {
            "r0": (self.inp.v0, "v0", "real volume term is disabled by zero depth"),
            "a": (self.inp.v0, "v0", "real volume term is disabled by zero depth"),
            "imag_r0": (self.inp.w0, "w0", "imaginary volume term is disabled by zero depth"),
            "imag_a": (self.inp.w0, "w0", "imaginary volume term is disabled by zero depth"),
            "surface_real_r0": (
                self.inp.surface_v0,
                "surface_v0",
                "real surface term is disabled by zero depth",
            ),
            "surface_real_a": (
                self.inp.surface_v0,
                "surface_v0",
                "real surface term is disabled by zero depth",
            ),
            "surface_imag_r0": (
                self.inp.surface_w0,
                "surface_w0",
                "imaginary surface term is disabled by zero depth",
            ),
            "surface_imag_a": (
                self.inp.surface_w0,
                "surface_w0",
                "imaginary surface term is disabled by zero depth",
            ),
            "spin_orbit_r0": (
                max(abs(self.inp.spin_orbit_v0), abs(self.inp.spin_orbit_w0)),
                "spin_orbit_v0",
                "spin-orbit term is disabled by zero real and imaginary depths",
            ),
            "spin_orbit_a": (
                max(abs(self.inp.spin_orbit_v0), abs(self.inp.spin_orbit_w0)),
                "spin_orbit_v0",
                "spin-orbit term is disabled by zero real and imaginary depths",
            ),
            "spin_orbit_real_r0": (
                max(abs(self.inp.spin_orbit_v0), abs(self.inp.spin_orbit_w0)),
                "spin_orbit_v0",
                "spin-orbit term is disabled by zero real and imaginary depths",
            ),
            "spin_orbit_real_a": (
                max(abs(self.inp.spin_orbit_v0), abs(self.inp.spin_orbit_w0)),
                "spin_orbit_v0",
                "spin-orbit term is disabled by zero real and imaginary depths",
            ),
        }
        self.allowed: list[str] = []
        for name in requested:
            if name in self.physical_policy.fixed_parameters:
                self.ignored_parameters[name] = "fixed by the selected physical protocol"
                continue
            if self.inp.solver_mode == "fast" and name not in {
                "v0",
                "w0",
                "surface_v0",
                "surface_w0",
                "normalization",
            }:
                self.ignored_parameters[name] = (
                    "the fast screening solver does not depend on this parameter; use Numerov for fitting"
                )
                continue
            if name in {"v0", "r0", "a"} and not real_volume_on:
                self.ignored_parameters[name] = "real potential form does not include a volume term"
                continue
            if (
                name in {"surface_v0", "surface_r0", "surface_a", "surface_real_r0", "surface_real_a"}
                and not real_surface_on
            ):
                self.ignored_parameters[name] = "real potential form does not include a surface term"
                continue
            if name in {"w0", "imag_r0", "imag_a"} and not imag_volume_on:
                self.ignored_parameters[name] = "imaginary potential form does not include a volume term"
                continue
            if name in {"surface_w0", "surface_imag_r0", "surface_imag_a"} and not imag_surface_on:
                self.ignored_parameters[name] = "imaginary potential form does not include a surface term"
                continue
            dependency = self.geometry_dependencies.get(name)
            if dependency and abs(float(dependency[0])) <= ZERO_EPS and dependency[1] not in requested_set:
                self.ignored_parameters[name] = dependency[2]
                continue
            if name.startswith("spin_orbit") and not math.isclose(
                float(self.initial["potential"]["projectile_spin"]), 0.5, abs_tol=1e-9
            ):
                self.ignored_parameters[name] = "spin-orbit is inactive for projectile spin 0"
                continue
            if (
                name in {"coulomb_r0", "projectile_coulomb_r0", "target_coulomb_r0"}
                and not self.initial["system"]["charged"]
            ):
                self.ignored_parameters[name] = "Coulomb potential is zero for a neutral system"
                continue
            if (
                not self.native_policy
                and not self.smart
                and abs(float(self.fit_catalog[name][0])) <= ZERO_EPS
                and name not in (self.inp.fit_bounds or {})
                and name != "normalization"
            ):
                self.ignored_parameters[name] = (
                    "a zero inactive parameter is not auto-activated without explicit bounds"
                )
                continue
            interval = (self.inp.fit_bounds or {}).get(name)
            if self.native_policy and interval and len(interval) == 2 and interval[0] == interval[1]:
                if interval[0] != self.fit_catalog[name][0]:
                    raise ValueError(f"Fixed value differs from starting value for {name}")
                self.ignored_parameters[name] = "Fixed by explicit bounds"
                continue
            self.allowed.append(name)

    def _fit(self):
        self._select_parameters()
        if not self.allowed:
            self.result["fit"] = {
                "success": False,
                "accepted": False,
                "selected_parameters": [],
                "selected_count": 0,
                "ignored_parameters": self.ignored_parameters,
                "message": "No active parameters remain for fitting.",
            }
            return self.result

        self.initial_values = {name: float(self.fit_catalog[name][0]) for name in self.fit_catalog}
        broad_bounds = {
            name: (max(FIT_POSITIVE_MIN, float(lo)), float(hi))
            for name, (_, lo, hi) in self.fit_catalog.items()
        }
        if self.native_policy:
            broad_bounds.update(self.physical_policy.bounds)
        elif self.inp.fit_enforce_physical_bounds:
            for name, physical_bound in self.physical_policy.bounds.items():
                if name in broad_bounds:
                    lo = max(broad_bounds[name][0], float(physical_bound[0]))
                    hi = min(broad_bounds[name][1], float(physical_bound[1]))
                    if lo < hi:
                        broad_bounds[name] = (lo, hi)
        self.bounds: dict[str, tuple[float, float]] = {}
        for name, base in self.initial_values.items():
            lo_broad, hi_broad = broad_bounds[name]
            if name == "normalization":
                self.bounds[name] = (lo_broad, hi_broad)
                continue
            relative_limit = float(self.inp.fit_max_relative_change)
            if not self.inp.fit_limit_parameter_drift or relative_limit <= ZERO_EPS:
                # Даже без ограничения на отклонение от старта остаются физические границы параметров
                self.bounds[name] = (lo_broad, hi_broad)
                continue
            delta = abs(base) * relative_limit
            if delta <= ZERO_EPS:
                self.bounds[name] = (lo_broad, hi_broad)
            else:
                self.bounds[name] = (max(lo_broad, base - delta), min(hi_broad, base + delta))
        for name, pair in (self.inp.fit_bounds or {}).items():
            if name not in self.bounds or not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            lo, hi = float(pair[0]), float(pair[1])
            if self.native_policy and (not math.isfinite(lo) or not math.isfinite(hi) or lo > hi):
                raise ValueError(f"Invalid parameter bounds for {name}")
            if lo < hi:
                lo_broad, hi_broad = self.bounds[name] if self.native_policy else broad_bounds[name]
                self.bounds[name] = (max(lo_broad, lo), min(hi_broad, hi))
                if (
                    self.native_policy
                    and name in self.allowed
                    and self.bounds[name][0] >= self.bounds[name][1]
                ):
                    raise ValueError(f"Empty fitting interval for {name}")
        if self.smart:
            for name in self.allowed.copy():
                lo, hi = self.bounds[name]
                if (
                    not self.native_policy
                    and self.initial_values[name] == 0
                    and name not in (self.inp.fit_bounds or {})
                    and name.endswith(("v0", "w0"))
                ):
                    lo = 0.0
                    self.bounds[name] = (lo, hi)
                pair = (self.inp.fit_bounds or {}).get(name)
                if (pair and pair[0] == pair[1]) or not lo <= self.initial_values[name] <= hi:
                    self.ignored_parameters[name] = "Fixed or outside the active interval"
                    self.allowed.remove(name)
            if not self.allowed:
                fit_core.begin_verification()
                self.result["fit"] = dict(
                    accepted=False,
                    success=False,
                    ignored_parameters=self.ignored_parameters,
                    message="No movable parameters",
                )
                return self.result
        self.x0 = np.asarray([self.initial_values[name] for name in self.allowed], dtype=float)
        self.lower = np.asarray([self.bounds[name][0] for name in self.allowed], dtype=float)
        self.upper = np.asarray([self.bounds[name][1] for name in self.allowed], dtype=float)
        if np.any(self.lower >= self.upper):
            invalid = [name for name in self.allowed if self.bounds[name][0] >= self.bounds[name][1]]
            raise ValueError(f"No valid positive fitting interval for: {', '.join(invalid)}.")
        # После округления начальная точка может оказаться за границей интервала
        if not self.smart:
            self.x0 = np.minimum(np.maximum(self.x0, self.lower + 1e-12), self.upper - 1e-12)
        self.sigma = np.maximum(np.abs(self._measurement_errors()), 1e-12)
        self.relative_sigma = np.clip(self.sigma / np.maximum(np.abs(self.experimental), 1e-12), 0.01, 5.0)
        self.dynamic_range = float(
            np.max(np.maximum(self.experimental, 1e-300)) / np.min(np.maximum(self.experimental, 1e-300))
        )

        if not self._optimize():
            return self.result
        self._evaluate_fit()
        return self.result

    def _constrain(self, raw_values: dict[str, float]):
        values = dict(raw_values)
        norm = float(values.pop("normalization", self.normalization))
        if not self.inp.fit_enforce_physical_bounds:
            return values, norm, []
        full = {**self.inp.model_dump(), **values}
        constrained, adjustments = enforce_physical_constraints(full, self.physical_policy)
        projected = {name: float(constrained[name]) for name in values if constrained.get(name) is not None}
        return projected, norm, adjustments

    def _predicted_for(self, x: np.ndarray) -> np.ndarray:

        key = tuple(round(float(value), 12) for value in np.asarray(x, dtype=float))
        with self._prediction_lock:
            cached = self._prediction_cache.get(key) if fit_core.cache_enabled() else None
            if cached is not None:
                self.cache_hit_count += 1
                return cached.copy()
        values, norm, _adjustments = self._constrain(dict(zip(self.allowed, x)))
        trial_angles = self.calculation_angles if self.inp.solver_mode == "nrv_original" else self.angles
        trial = calculate_once(self.inp, overrides=values, angles=trial_angles)
        predicted = _sample_on_angles(trial_angles, _observable_values(trial, self.inp), self.angles) * norm
        if (
            self.inp.solver_mode == "nrv_original"
            and trial["solver_meta"]["binary_sha256"] != self.initial["solver_meta"]["binary_sha256"]
        ):
            raise RuntimeError("OpticMod changed during the fit.")
        with self._prediction_lock:
            self._prediction_cache[key] = np.asarray(predicted, dtype=float).copy()
            self.model_evaluation_count += 1
            self.native_fit_calls.extend(trial["solver_meta"].get("native_calls", []))
        return np.asarray(predicted, dtype=float)

    def _residual(self, x: np.ndarray) -> np.ndarray:
        fit_core.count("residuals")
        predicted = self._predicted_for(x)
        linear = (predicted - self.experimental) / self.sigma
        logarithmic = (
            np.log(np.maximum(predicted, 1e-300)) - np.log(np.maximum(self.experimental, 1e-300))
        ) / np.maximum(np.log1p(self.relative_sigma), 0.02)
        linear = np.clip(np.nan_to_num(linear, nan=1e6, posinf=1e6, neginf=-1e6), -1e6, 1e6)
        logarithmic = np.clip(np.nan_to_num(logarithmic, nan=1e6, posinf=1e6, neginf=-1e6), -1e6, 1e6)
        linear_weight = 0.35 if self.dynamic_range > 30.0 else 0.70
        return np.concatenate((linear_weight * linear, logarithmic))

    def _parallel_jacobian(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        base = self._residual(x)
        jobs: list[tuple[int, np.ndarray, float]] = []
        for index in range(len(x)):
            span = max(float(self.upper[index] - self.lower[index]), 1e-9)
            step = max(1e-6, 1e-4 * max(abs(float(x[index])), 1.0), 1e-5 * span)
            if self.inp.solver_mode == "nrv_original":
                step = max(
                    step,
                    0.002
                    if any(part in self.allowed[index] for part in ("r0", "radius", "_a"))
                    or self.allowed[index] == "a"
                    else 0.01,
                )
            direction = 1.0 if x[index] + step <= self.upper[index] else -1.0
            shifted = x.copy()
            shifted[index] = np.clip(
                x[index] + direction * step, self.lower[index] + 1e-12, self.upper[index] - 1e-12
            )
            delta = float(shifted[index] - x[index])
            if abs(delta) <= 1e-15:
                jobs.append((index, shifted, 1.0))
            else:
                jobs.append((index, shifted, delta))
        if self.fit_workers > 1 and len(jobs) > 1:
            with ThreadPoolExecutor(max_workers=self.fit_workers, thread_name_prefix="nrv-fit-jac") as pool:
                futures = [pool.submit(copy_context().run, self._residual, job[1]) for job in jobs]
                shifted_residuals = [future.result() for future in futures]
        else:
            shifted_residuals = [self._residual(job[1]) for job in jobs]
        columns = []
        for job, shifted_residual in zip(jobs, shifted_residuals):
            delta = job[2]
            columns.append((shifted_residual - base) / delta if abs(delta) > 1e-15 else np.zeros_like(base))
        return np.column_stack(columns)

    def _choose_seed(self, evaluation_budget: int):
        # Пробные сдвиги параметров тоже расходуют лимит вычислений
        seeds: list[np.ndarray] = [self.x0.copy()]
        if self.smart:
            self.fit_workers = 1
            self._prediction_cache[tuple(round(float(v), 12) for v in self.x0)] = (
                self.calculated_normalized.copy()
            )
        if not self.smart and evaluation_budget >= 8:
            for index in range(len(self.x0)):
                span = max(float(self.upper[index] - self.lower[index]), 0.0)
                if span <= 1e-14:
                    continue
                step = min(0.35 * max(abs(float(self.x0[index])), 0.1), 0.25 * span)
                for direction in (-1.0, 1.0):
                    seed = self.x0.copy()
                    seed[index] = np.clip(
                        seed[index] + direction * step, self.lower[index] + 1e-12, self.upper[index] - 1e-12
                    )
                    if not any(np.allclose(seed, existing, rtol=0.0, atol=1e-12) for existing in seeds):
                        seeds.append(seed)
                if len(seeds) >= max(3, min(evaluation_budget // 3, 2 * len(self.x0) + 1)):
                    break

        def evaluate_seed(seed: np.ndarray) -> float:
            try:
                return float(np.mean(np.square(self._residual(seed))))
            except InterruptedError:
                raise
            except Exception:
                return math.inf

        if self.fit_workers > 1 and len(seeds) > 1:
            with ThreadPoolExecutor(max_workers=self.fit_workers, thread_name_prefix="nrv-fit-seed") as pool:
                futures = [pool.submit(copy_context().run, evaluate_seed, seed) for seed in seeds]
                seed_scores = [future.result() for future in futures]
        else:
            seed_scores = [evaluate_seed(seed) for seed in seeds]
        seed_trials = [
            {"values": [float(v) for v in seed], "objective": score}
            for seed, score in zip(seeds, seed_scores)
        ]
        best_index = int(np.argmin(np.asarray(seed_scores, dtype=float))) if seed_scores else 0
        best_seed = seeds[best_index].copy()
        best_seed_score = seed_scores[best_index] if seed_scores else math.inf

        return best_seed, best_seed_score, seed_trials

    def _optimize(self) -> bool:
        configured_workers = int(self.inp.fit_parallel_workers or int(os.getenv("NRV_FIT_WORKERS", "0") or 0))
        cpu_count = max(1, int(os.cpu_count() or 1))
        self.fit_workers = configured_workers if configured_workers > 0 else min(8, max(1, cpu_count - 1))
        self.fit_workers = max(1, min(self.fit_workers, max(1, len(self.allowed)), 16))
        self.native_fit_calls: list[dict[str, Any]] = []
        self._prediction_cache: dict[tuple[float, ...], np.ndarray] = {}
        self._prediction_lock = threading.Lock()
        self.model_evaluation_count = 0
        self.cache_hit_count = 0

        self.tolerance = max(DEFAULT_FIT_TOLERANCE, float(self.inp.fit_relative_tolerance))
        evaluation_budget = min(50, max(1, int(self.inp.fit_max_nfev)))

        best_seed, best_seed_score, seed_trials = self._choose_seed(evaluation_budget)
        remaining_budget = max(2, evaluation_budget - len(seed_trials))
        if self.smart:
            from app.services.fit_core.smart import optimize

            requires = {
                name: dep[1] for name, dep in self.geometry_dependencies.items() if dep[1] in self.allowed
            }
            system = parse_system(self.inp.projectile, self.inp.target)

            def effective(x):
                from app.services.nrv1_elastic import forward_key

                values, _, _ = self._constrain(dict(zip(self.allowed, x)))
                potential = build_potential(self.inp, system, values)
                lmax = (
                    int(self.inp.lmax)
                    if self.inp.lmax is not None
                    else _lmax(self.inp, system, float(self.inp.rmax))
                )
                return forward_key(
                    self.inp.model_dump() | values, system, potential, self.calculation_angles, lmax
                )

            def physical(x):
                values, _, _ = self._constrain(dict(zip(self.allowed, x)))
                return all(abs(values[name] - float(v)) < 1e-9 for name, v in zip(self.allowed, x))

            def chi(x):
                return float(np.sum(((self._predicted_for(x) - self.experimental) / self.sigma) ** 2))

            steps = [0.002 if name == "a" or name.endswith(("_a", "r0")) else 0.01 for name in self.allowed]
            self.fit = optimize(
                self._residual,
                self.allowed,
                self.x0,
                (self.lower, self.upper),
                steps,
                evaluation_budget,
                self.tolerance,
                limit=self.inp.fit_parameter_limit,
                requires=requires,
                check=physical,
                chi=chi,
                record=True,
                effective=effective if self.inp.solver_mode == "nrv_original" else None,
            )
            fit_core.begin_verification()
        else:
            # TRF проверяет длину шага относительно текущей точки, поэтому отсчитываем сдвиг от стартового потенциала
            origin = best_seed.copy() if self.native_policy else np.zeros_like(best_seed)
            self.fit = solve_curve_fit(
                lambda dx: self._residual(origin + dx),
                jac=lambda dx: self._parallel_jacobian(origin + dx),
                x0=best_seed - origin,
                bounds=(self.lower - origin, self.upper - origin),
                max_nfev=remaining_budget,
                ftol=self.tolerance,
                xtol=self.tolerance,
                gtol=self.tolerance,
            )
            self.fit.x = self.fit.x + origin
        self.fit_search = {
            "objective": "hybrid uncertainty-weighted linear and logarithmic residual",
            "dynamic_range": self.dynamic_range,
            "evaluation_budget": evaluation_budget,
            "seed_evaluations": len(seed_trials),
            "optimizer_budget": remaining_budget,
            "initial_objective": seed_trials[0]["objective"] if seed_trials else None,
            "best_seed_objective": best_seed_score,
            "seed_trials": seed_trials,
            "parallel_workers": self.fit_workers,
            "cpu_count": cpu_count,
            "model_evaluations": self.model_evaluation_count,
            "cache_hits": self.cache_hit_count,
            "jacobian": "parallel bounded finite differences",
        }
        if self.smart:
            self.fit_search.update(
                groups=self.fit.trace, skipped=self.fit.skipped, jacobian="bounded group differences"
            )
            active_indices = [
                i
                for i, k in enumerate(self.allowed)
                if any(t["accepted"] and k in t["group"] for t in self.fit.trace)
            ]
            self.allowed = [self.allowed[i] for i in active_indices]
            self.fit.x = self.fit.x[active_indices]
            self.lower, self.upper = self.lower[active_indices], self.upper[active_indices]
            if not self.allowed:
                self.result["fit"] = dict(
                    accepted=False,
                    success=False,
                    message=self.fit.message,
                    search=self.fit_search,
                    parameters={},
                    selected_parameters=[],
                    ignored_parameters=self.ignored_parameters,
                )
                return False
        return True

    def _covariance(self):
        statistical_diagnostics: dict[str, Any] = {
            "available": False,
            "reason": "Jacobian covariance could not be estimated",
        }
        try:
            if self.fit.jac is None:
                raise ValueError("No Jacobian at the verified optimum")
            jac = np.asarray(self.fit.jac, dtype=float)
            rank = int(np.linalg.matrix_rank(jac))
            dof = max(1, int(len(self.fit.fun) - len(self.allowed)))
            residual_variance = float(2.0 * self.fit.cost / dof)
            normal = jac.T @ jac
            covariance = np.linalg.pinv(normal, rcond=1e-12) * residual_variance
            variances = np.maximum(np.diag(covariance), 0.0)
            standard_errors = np.sqrt(variances)
            denom = np.outer(standard_errors, standard_errors)
            correlation = np.divide(covariance, denom, out=np.zeros_like(covariance), where=denom > 0)
            condition = float(np.linalg.cond(normal)) if normal.size else math.inf
            confidence = {
                name: [
                    float(self.fit.x[i] - 1.96 * standard_errors[i]),
                    float(self.fit.x[i] + 1.96 * standard_errors[i]),
                ]
                for i, name in enumerate(self.allowed)
            }
            bound_hits = {
                name: bool(
                    abs(self.fit.x[i] - self.lower[i]) <= 1e-6 * max(1.0, abs(self.lower[i]))
                    or abs(self.fit.x[i] - self.upper[i]) <= 1e-6 * max(1.0, abs(self.upper[i]))
                )
                for i, name in enumerate(self.allowed)
            }
            statistical_diagnostics = {
                "available": True,
                "linearised": True,
                "degrees_of_freedom": dof,
                "jacobian_rank": rank,
                "parameter_count": len(self.allowed),
                "rank_deficient": rank < len(self.allowed),
                "normal_matrix_condition": condition,
                "ill_conditioned": not math.isfinite(condition) or condition > 1e10,
                "residual_variance": residual_variance,
                "covariance": covariance.tolist(),
                "correlation": correlation.tolist(),
                "standard_errors": {name: float(standard_errors[i]) for i, name in enumerate(self.allowed)},
                "confidence_95": confidence,
                "bound_hits": bound_hits,
                "parameter_order": self.allowed,
            }
        except Exception as exc:
            statistical_diagnostics = {"available": False, "reason": str(exc)}
        return statistical_diagnostics

    def _evaluate_fit(self):
        fitted_all = dict(zip(self.allowed, [float(x) for x in self.fit.x]))
        fitted_potential, norm_after, final_constraint_adjustments = self._constrain(fitted_all)
        after = calculate_once(self.inp, overrides=fitted_potential, angles=self.calculation_angles)
        if (
            self.inp.solver_mode == "nrv_original"
            and after["solver_meta"]["binary_sha256"] != self.initial["solver_meta"]["binary_sha256"]
        ):
            raise RuntimeError("OpticMod changed during the fit.")
        predicted_after_all = _observable_values(after, self.inp) * norm_after
        predicted_after = _sample_on_angles(self.calculation_angles, predicted_after_all, self.angles)
        predicted_after_display = _sample_on_angles(
            self.calculation_angles, predicted_after_all, self.display_angles
        )
        relative_changes = parameter_relative_changes(self.initial_values, fitted_potential)
        statistical_diagnostics = self._covariance()
        quality_after = evaluate_fit_quality(
            self.angles,
            self.experimental,
            predicted_after,
            self.errors,
            fitted_parameter_count=len(self.allowed),
            parameter_changes=relative_changes,
            max_allowed_parameter_change=self.allowed_parameter_change,
            series_ids=self.series_ids,
        )
        comparison = compare_fit_quality(
            self.quality_before,
            quality_after,
            max_allowed_parameter_change=self.allowed_parameter_change,
        )
        self.result["series"]["calculated_after"] = predicted_after_display.round(8).tolist()
        self.result["curve_diagnostics_after"] = _curve_diagnostics(
            self.display_angles, predicted_after_display
        )
        self.result["metrics"]["chi2_after"] = self._chi2(predicted_after)
        self.result["metrics"]["normalization_after"] = float(norm_after)
        self.result["metrics"]["chi2_improvement"] = (
            self.result["metrics"]["chi2_before"] - self.result["metrics"]["chi2_after"]
            if self.result["metrics"]["chi2_before"] is not None
            else None
        )
        self.result["quality_after"] = quality_after
        self.result["unit_alignment_audit_after"] = _scale_alignment_audit(
            self.experimental, predicted_after, unit=self.observable_audit["comparison_unit"]
        )
        drift_assessment = assess_parameter_drift(
            relative_changes,
            limit_enabled=bool(self.inp.fit_limit_parameter_drift),
            limit=float(self.inp.fit_max_relative_change),
        )
        if drift_assessment.get("limit_exceeded"):
            comparison = {
                **comparison,
                "accepted": False,
                "reason": ((comparison.get("reason") + "; ") if comparison.get("reason") else "")
                + "the enabled parameter-drift limit was exceeded",
            }
        self.result["fit_comparison"] = comparison
        optimizer_usable = bool(
            np.all(np.isfinite(self.fit.x))
            and np.isfinite(float(self.fit.cost))
            and np.all(np.isfinite(predicted_after))
        )

        self.result["fit"] = {
            # При исчерпании лимита SciPy возвращает success=False даже для пригодного решения
            "fit_engine": self.inp.fit_engine,
            "success": optimizer_usable,
            "optimizer_converged": bool(self.fit.success),
            "accepted": bool(optimizer_usable and comparison.get("accepted")),
            "selected_parameters": self.allowed,
            "selected_physical_parameters": [name for name in self.allowed if name != "normalization"],
            "nuisance_parameters": [name for name in self.allowed if name == "normalization"],
            "selected_count": len([name for name in self.allowed if name != "normalization"]),
            "total_parameter_count": len(self.allowed),
            "ignored_parameters": self.ignored_parameters,
            "angle_range_deg": [float(np.min(self.angles)), float(np.max(self.angles))]
            if len(self.angles)
            else None,
            "message": str(self.fit.message),
            "nfev": int(self.fit.nfev),
            "total_evaluations": int(self.model_evaluation_count),
            "parallel_workers": int(self.fit_workers),
            "prediction_cache_hits": int(self.cache_hit_count),
            "search": self.fit_search,
            "maximum_steps": min(50, int(self.inp.fit_max_nfev)),
            "stop_relative": self.tolerance,
            "parameter_drift_limit_enabled": bool(self.inp.fit_limit_parameter_drift),
            "maximum_relative_change": float(self.inp.fit_max_relative_change),
            "bounds": {
                name: [float(self.bounds[name][0]), float(self.bounds[name][1])] for name in self.allowed
            },
            "parameters": (
                {**fitted_potential, "normalization": float(norm_after)}
                if self.inp.fit_profile_normalization
                else dict(fitted_potential)
            ),
            "normalization_diagnostics": {
                **self.normalization_profile,
                "fitted_scale": float(norm_after),
                "scale_ratio_to_input": float(norm_after) / max(self.normalization, 1e-30),
                "large_scale_correction": not (
                    0.2 <= float(norm_after) / max(self.normalization, 1e-30) <= 5.0
                ),
                "interpretation": "A large nuisance scale suggests an observable-unit or dataset-normalisation mismatch; shape parameters remain fitted independently.",
            },
            "parameter_relative_changes": relative_changes,
            "parameter_drift_assessment": drift_assessment,
            "physical_policy": self.physical_policy.as_dict(),
            "constraint_adjustments": final_constraint_adjustments,
            "quality_decision": comparison,
            "statistical_diagnostics": statistical_diagnostics,
        }
        if self.inp.solver_mode == "nrv_original":
            self.result["fit"]["native_trials"] = self.native_fit_calls
        self.result["potential_after"] = _serialize_potential(after["potential"])
        self.result["solver_meta_after"] = after["solver_meta"]
        if "polarization" in after.get("native_curves", {}):
            self.result["series"]["polarization_after"] = _sample_on_angles(
                self.calculation_angles, after["native_curves"]["polarization"], self.display_angles
            ).tolist()
        self.result["integral_cross_sections_after"] = after["integral_cross_sections"]
        validation_view = dict(self.result)
        validation_view["input"] = {**self.result.get("input", {}), **fitted_potential}
        validation_view["potential"] = self.result["potential_after"]
        validation_view["solver_meta"] = self.result["solver_meta_after"]
        validation_view["integral_cross_sections"] = self.result["integral_cross_sections_after"]
        validation_view["curve_diagnostics"] = self.result.get("curve_diagnostics_after") or {}
        self.result["validation_after"] = validate_optical_result(validation_view)
        physical_parameters = {**self.result.get("input", {}), **fitted_potential}
        physical_assessment = assess_physical_result(
            policy=self.physical_policy,
            parameters=physical_parameters,
            validation=self.result["validation_after"],
        )
        physical_assessment["enforced"] = bool(self.inp.fit_enforce_physical_bounds)
        self.result["fit"]["physical_assessment"] = physical_assessment
        if self.inp.fit_enforce_physical_bounds and not physical_assessment.get("ok", True):
            self.result["fit_comparison"] = {
                **(self.result.get("fit_comparison") or {}),
                "accepted": False,
                "reason": (
                    ((self.result.get("fit_comparison") or {}).get("reason") + "; ")
                    if (self.result.get("fit_comparison") or {}).get("reason")
                    else ""
                )
                + "the fitted parameters violate the selected physical protocol",
            }
            self.result["fit"]["accepted"] = False
            self.result["fit"]["quality_decision"] = self.result["fit_comparison"]
