from __future__ import annotations

import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import Any, Callable, Literal

import numpy as np
from pydantic import BaseModel, Field, field_validator, model_validator
from scipy.special import eval_legendre, loggamma, spherical_jn, spherical_yn

from app.services.calculator_adapter import CalculatorSelection
from app.services.fit_quality import compare_fit_quality, evaluate_fit_quality, solve_curve_fit
from app.services.fit_protocol import (
    assess_parameter_drift,
    assess_physical_result,
    build_physical_fit_policy,
    enforce_physical_constraints,
)
from app.services.nuclear_utils import parse_nucleus
from app.services.omp_presets import choose_preset
from app.services.potential_validation import validate_optical_result

HBARC = 197.3269804
AMU_MEV = 931.49410242
E2 = 1.4399764
ZERO_EPS = 1e-12
# Rutherford scattering diverges at exactly zero degrees.  Both built-in
# solvers must use the same plotting regularisation; older versions used
# different floors (1e-10 vs 1e-14 in sin²(theta/2)), creating an artificial
# eight-order difference at theta=0.
COULOMB_MIN_ANGLE_DEG = 0.1


FitEngine = Literal["nrv_ai", "nrv_legacy"]
DEFAULT_FIT_ENGINE: FitEngine = "nrv_legacy"
DEFAULT_FIT_TOLERANCE = 1.0e-3


class OpticalModelInput(BaseModel):
    projectile: str = "n"
    target: str = "Fe-56"
    energy_mev: float = Field(5.0, gt=0)
    energy_frame: str = "lab"  # lab | cm | per_nucleon
    external_calculator: CalculatorSelection | None = None

    potential_mode: str = "woods_saxon"
    # The real and imaginary central terms may independently use a volume,
    # surface, or superposition Woods-Saxon shape, as in legacy NRV.
    real_form: str = "superposition"  # volume | surface | superposition
    imaginary_form: str = "superposition"  # volume | surface | superposition
    v0: float = 48.0
    w0: float = 3.0
    r0: float = 1.25
    a: float = 0.65
    imag_r0: float | None = None
    imag_a: float | None = None
    # Surface terms are independent. Legacy surface_r0/surface_a remain as
    # compatibility fallbacks for older NRV files and stored runs.
    surface_v0: float = 0.0
    surface_w0: float = 7.0
    surface_r0: float = 1.28
    surface_a: float = 0.55
    surface_real_r0: float | None = None
    surface_real_a: float | None = None
    surface_imag_r0: float | None = None
    surface_imag_a: float | None = None

    # Participant geometry shown in the legacy NRV header. The actual radii are
    # R = r0 * A^(1/3). They are kept separately for projectile and target.
    projectile_radius_r0: float = Field(1.25, gt=0.0, le=3.0)
    target_radius_r0: float = Field(1.22, gt=0.0, le=3.0)

    # The built-in spherical solver supports the legacy NRV spin choices 0 and 1/2.
    # None means automatic inference from the projectile.
    projectile_spin: float | None = None
    # Four-parameter spin-orbit term: real depth Vso, imaginary depth Wso,
    # and a shared Woods-Saxon derivative geometry rso/aso.
    spin_orbit_v0: float = 5.5
    spin_orbit_w0: float = 0.0
    spin_orbit_r0: float = 1.1
    spin_orbit_a: float = 0.6
    spin_orbit_real_r0: float | None = None
    spin_orbit_real_a: float | None = None

    # One Coulomb radius coefficient for the collision potential.  The two
    # participant fields remain input-only compatibility aliases for old saved
    # workspaces and are converted to one equivalent coefficient by _geometry.
    coulomb_r0: float | None = Field(None, ge=0.0, le=3.0)
    projectile_coulomb_r0: float | None = Field(None, ge=0.0, le=3.0)
    target_coulomb_r0: float | None = Field(None, ge=0.0, le=3.0)

    # Older files may contain separate imaginary geometry. It is accepted only
    # for compatibility; the current four-parameter form shares rso and aso.
    spin_orbit_imag_r0: float | None = Field(None, exclude=True)
    spin_orbit_imag_a: float | None = Field(None, exclude=True)


    solver_mode: Literal["nrv_original", "numerov", "fast"] = "nrv_original"
    coulomb_matching: str = "auto"  # auto | asymptotic | free
    spin_orbit_mode: str = "j_split"  # off | approximate_l | j_split
    lcut: int = Field(0, ge=0, le=160)
    lmax: int | None = None
    rmax: float = 28.0
    radial_step: float = 0.06
    auto_integration_grid: bool = True
    # When automatic integration is enabled and an experiment is attached,
    # calculate the visible angular curve slightly beyond the measured range.
    auto_angle_padding_deg: float = Field(7.5, ge=0.0, le=20.0)
    angles_deg: list[float] | None = None

    experimental_points: list[dict[str, Any]] | None = None
    experimental_angle_frame: Literal["cm", "lab"] = "cm"
    experimental_value_frame: Literal["cm", "lab"] | None = None
    dataset_frame_id: str | None = None
    # Observable of the selected experiment.  "auto" uses Rutherford ratio
    # for charged systems and an absolute differential cross section for
    # neutral projectiles.  EXFOR/KB datasets should pass their own observable.
    experimental_observable: str | None = None
    cross_section_scale: float = Field(1.0, gt=0.0, le=1e8)
    # Optional nuisance scale. It is disabled by default: a normal calculation
    # and a normal fit compare the observable exactly as supplied by the dataset.
    fit_profile_normalization: bool = False
    # Parameter drift is an advisory diagnostic unless this switch is enabled.
    fit_limit_parameter_drift: bool = False
    fit_enforce_physical_bounds: bool = True
    fit_protocol: str = "auto"
    fit: bool = False
    fit_engine: FitEngine = DEFAULT_FIT_ENGINE
    legacy_fit_steps: int = Field(50, ge=1, le=100)
    legacy_fit_accuracy: float = Field(DEFAULT_FIT_TOLERANCE, ge=DEFAULT_FIT_TOLERANCE, le=1)
    experimental_energy_mev: float | None = Field(None, gt=0)
    experimental_energy_frame: Literal["lab", "cm", "per_nucleon"] | None = None
    fit_max_nfev: int = Field(40, ge=1, le=50)
    # 0 selects an automatic CPU-aware worker count. The workers are used for
    # deterministic seed screening and finite-difference Jacobian columns.
    fit_parallel_workers: int = Field(0, ge=0, le=16)
    fit_relative_tolerance: float = Field(DEFAULT_FIT_TOLERANCE, gt=0.0, le=0.1)
    fit_max_relative_change: float = Field(0.10, ge=0.0, le=5.0)
    fit_parameter_limit: int = Field(5, ge=1, le=5)
    fit_angle_min_deg: float | None = Field(None, ge=0, le=180)
    fit_angle_max_deg: float | None = Field(None, ge=0, le=180)
    output_angle_min_deg: float = Field(0.0, ge=0, le=180)
    output_angle_max_deg: float = Field(180.0, ge=0, le=180)
    output_angle_step_deg: float = Field(2.0, gt=0, le=30)
    fit_parameters: list[str] = ["v0", "r0"]
    # Optional per-parameter bounds supplied by the researcher. Keys must be
    # supported fit parameters and values are [lower, upper].
    fit_bounds: dict[str, list[float]] | None = None

    @field_validator("fit_relative_tolerance")
    @classmethod
    def limit_fit_tolerance(cls, value: float) -> float:
        # Older inputs can be replayed with the current minimum tolerance.
        return max(DEFAULT_FIT_TOLERANCE, value)

    @field_validator("energy_frame", mode="before")
    @classmethod
    def validate_energy_frame(cls, value: str) -> str:
        normalized = str(value or "lab").strip().lower().replace("/", "_").replace("-", "_")
        aliases = {"laboratory": "lab", "e_a": "per_nucleon", "ea": "per_nucleon", "per_a": "per_nucleon", "center_of_mass": "cm", "centre_of_mass": "cm"}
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
            check(self.w0, self.imag_r0 if self.imag_r0 is not None else self.r0, self.imag_a if self.imag_a is not None else self.a, "Imaginary volume term")
        if real_surface_on:
            check(self.surface_v0, self.surface_real_r0 if self.surface_real_r0 is not None else self.surface_r0, self.surface_real_a if self.surface_real_a is not None else self.surface_a, "Real surface term")
        if imag_surface_on:
            check(self.surface_w0, self.surface_imag_r0 if self.surface_imag_r0 is not None else self.surface_r0, self.surface_imag_a if self.surface_imag_a is not None else self.surface_a, "Imaginary surface term")
        spin_zero = self.projectile_spin is not None and math.isclose(float(self.projectile_spin), 0.0, abs_tol=1e-9)
        if self.projectile_spin is None:
            projectile = parse_nucleus(self.projectile)
            if projectile is not None:
                normalized = projectile.normalized
                if normalized in {"d", "alpha"}:
                    spin_zero = True
                elif normalized not in {"n", "p", "t", "He-3"}:
                    neutrons = projectile.a - projectile.z
                    spin_zero = (projectile.z % 2 == 0 and neutrons % 2 == 0) or projectile.a % 2 == 0
        if not spin_zero and (abs(float(self.spin_orbit_v0)) > ZERO_EPS or abs(float(self.spin_orbit_w0)) > ZERO_EPS):
            shared_r0 = self.spin_orbit_real_r0 if self.spin_orbit_real_r0 is not None else self.spin_orbit_r0
            shared_a = self.spin_orbit_real_a if self.spin_orbit_real_a is not None else self.spin_orbit_a
            check(max(abs(float(self.spin_orbit_v0)), abs(float(self.spin_orbit_w0))), shared_r0, shared_a, "Spin-orbit term")
        return self



def parse_system(projectile: str, target: str) -> dict[str, Any]:
    p = parse_nucleus(projectile)
    t = parse_nucleus(target)
    if not p or not t:
        raise ValueError(f"Could not recognize the system {projectile} + {target}. / Не удалось распознать систему {projectile} + {target}")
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
    # The physical model has one Coulomb radius coefficient for the collision
    # potential: Rc = rc * (Ap^(1/3) + At^(1/3)).  Older workspaces stored two
    # coefficients; equal values are migrated directly and unequal values are
    # converted to the coefficient that preserves their old contact radius.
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
        # Compatibility aliases retain the original legacy inputs for audit,
        # while the solver itself uses the single equivalent coefficient above.
        "projectile_coulomb_r0": float(projectile_coulomb_r0) if projectile_coulomb_r0 is not None else coulomb_r0,
        "target_coulomb_r0": float(target_coulomb_r0) if target_coulomb_r0 is not None else coulomb_r0,
        "projectile_coulomb_radius_fm": (float(projectile_coulomb_r0) if projectile_coulomb_r0 is not None else coulomb_r0) * ap13,
        "target_coulomb_radius_fm": (float(target_coulomb_r0) if target_coulomb_r0 is not None else coulomb_r0) * at13,
        "coulomb_contact_radius_fm": coulomb_radius,
    }


def woods_saxon(r: np.ndarray, depth: float, radius: float, diffuseness: float) -> np.ndarray:
    if abs(float(depth)) <= ZERO_EPS:
        return np.zeros_like(r, dtype=float)
    if radius <= 0 or diffuseness <= 0:
        raise ValueError("A non-zero volume term requires positive r0 and a. / Ненулевая объёмная часть требует положительных r0 и a")
    x = np.clip((r - radius) / diffuseness, -100.0, 100.0)
    # The UI and published OMP catalogues use a positive depth magnitude, while
    # legacy NRV files often store the same attractive term with a minus sign.
    # Accept both conventions and keep the physical central term attractive.
    return -abs(float(depth)) / (1.0 + np.exp(x))


def surface_form(r: np.ndarray, depth: float, radius: float, diffuseness: float) -> np.ndarray:
    if abs(float(depth)) <= ZERO_EPS:
        return np.zeros_like(r, dtype=float)
    if radius <= 0 or diffuseness <= 0:
        raise ValueError("A non-zero surface term requires positive r0 and a. / Ненулевая поверхностная часть требует положительных r0 и a")
    x = np.clip((r - radius) / diffuseness, -100.0, 100.0)
    ex = np.exp(x)
    return -4.0 * abs(float(depth)) * ex / (1.0 + ex) ** 2


def spin_orbit_profile(r: np.ndarray, depth: float, radius: float, diffuseness: float) -> np.ndarray:
    if abs(float(depth)) <= ZERO_EPS:
        return np.zeros_like(r, dtype=float)
    if radius <= 0 or diffuseness <= 0:
        raise ValueError("A non-zero spin-orbit term requires positive r0 and a. / Ненулевая спин-орбитальная часть требует положительных r0 и a")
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


def build_potential(inp: OpticalModelInput, system: dict[str, Any], overrides: dict[str, float] | None = None) -> dict[str, Any]:
    parameters = {**inp.model_dump(), **(overrides or {})}
    geometry = _geometry(parameters, system)
    step = min(max(float(parameters["radial_step"]), 0.0025), 0.2)
    requested_rmax = min(max(float(parameters["rmax"]), 12.0), 80.0)
    # Manual/agent Rmax is now respected.  Automatic calculations are guarded
    # by _stabilize_integration_grid, while convergence/rescue runs must be
    # able to test the explicitly requested Rmax rather than silently restoring
    # interaction_radius+12 fm here.
    rmax = requested_rmax
    r = np.arange(step, rmax + step * 0.1, step)

    # Woods-Saxon component radii retain the conventional reduced-radius form.
    radius_scale = system["ap"] ** (1.0 / 3.0) + system["at"] ** (1.0 / 3.0)
    radius = float(parameters["r0"]) * radius_scale
    imag_r0 = parameters.get("imag_r0") if parameters.get("imag_r0") is not None else parameters["r0"]
    imag_radius = float(imag_r0) * radius_scale
    imag_diffuseness = float(parameters.get("imag_a") if parameters.get("imag_a") is not None else parameters["a"])

    surface_real_r0 = parameters.get("surface_real_r0") if parameters.get("surface_real_r0") is not None else parameters["surface_r0"]
    surface_real_a = parameters.get("surface_real_a") if parameters.get("surface_real_a") is not None else parameters["surface_a"]
    surface_imag_r0 = parameters.get("surface_imag_r0") if parameters.get("surface_imag_r0") is not None else parameters["surface_r0"]
    surface_imag_a = parameters.get("surface_imag_a") if parameters.get("surface_imag_a") is not None else parameters["surface_a"]
    surface_real_radius = float(surface_real_r0) * radius_scale
    surface_imag_radius = float(surface_imag_r0) * radius_scale

    so_r0 = parameters.get("spin_orbit_real_r0") if parameters.get("spin_orbit_real_r0") is not None else parameters["spin_orbit_r0"]
    so_a = parameters.get("spin_orbit_real_a") if parameters.get("spin_orbit_real_a") is not None else parameters["spin_orbit_a"]
    so_radius = float(so_r0) * radius_scale
    projectile_spin, spin_source = _resolved_projectile_spin(parameters, system)
    spin_enabled = (
        parameters.get("spin_orbit_mode") != "off"
        and math.isclose(projectile_spin, 0.5, abs_tol=1e-9)
        and (abs(float(parameters["spin_orbit_v0"])) > ZERO_EPS or abs(float(parameters.get("spin_orbit_w0", 0.0))) > ZERO_EPS)
    )

    real_form = str(parameters.get("real_form", "superposition"))
    imaginary_form = str(parameters.get("imaginary_form", "superposition"))
    real_volume_on = real_form in {"volume", "superposition"}
    real_surface_on = real_form in {"surface", "superposition"}
    imag_volume_on = imaginary_form in {"volume", "superposition"}
    imag_surface_on = imaginary_form in {"surface", "superposition"}

    volume_real = woods_saxon(r, float(parameters["v0"]), radius, float(parameters["a"])) if real_volume_on else np.zeros_like(r)
    volume_imag = woods_saxon(r, float(parameters["w0"]), imag_radius, imag_diffuseness) if imag_volume_on else np.zeros_like(r)
    surface_real = surface_form(r, float(parameters["surface_v0"]), surface_real_radius, float(surface_real_a)) if real_surface_on else np.zeros_like(r)
    surface_imag = surface_form(r, float(parameters["surface_w0"]), surface_imag_radius, float(surface_imag_a)) if imag_surface_on else np.zeros_like(r)
    so_real = spin_orbit_profile(r, float(parameters["spin_orbit_v0"]), so_radius, float(so_a)) if spin_enabled else np.zeros_like(r)
    so_imag = spin_orbit_profile(r, float(parameters.get("spin_orbit_w0", 0.0)), so_radius, float(so_a)) if spin_enabled else np.zeros_like(r)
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
    return E2 * system["zp"] * system["zt"] * system["mu_mev"] / (HBARC ** 2 * max(k, 1e-12))


def _matching_functions(l: int, k: float, radius: float, eta: float, mode: str) -> tuple[complex, complex, complex, complex, str]:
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
    return complex(x * jl), complex(-x * nl), complex(k * (jl + x * jlp)), complex(-k * (nl + x * nlp)), "free_bessel"


def _solve_s_l(energy: float, system: dict[str, Any], r: np.ndarray, potential: np.ndarray, l: int, matching: str) -> tuple[complex, str]:
    mu = system["mu_mev"]
    k = math.sqrt(2.0 * mu * energy) / HBARC
    coeff = 2.0 * mu / HBARC ** 2
    h = float(r[1] - r[0])
    q = l * (l + 1) / np.maximum(r * r, 1e-12) + coeff * potential - k * k
    u = np.zeros(len(r), dtype=np.complex128)
    u[0] = complex(r[0] ** (l + 1))
    u[1] = complex(r[1] ** (l + 1))
    h2 = h * h
    for i in range(1, len(r) - 1):
        # Numerov for u''(r) = q(r) u(r).  The previous implementation used
        # the opposite sign, which turns oscillatory scattering solutions into
        # exponentially distorted ones and creates non-physical angular drops.
        denom = 1.0 - h2 * q[i + 1] / 12.0
        if abs(denom) < 1e-14:
            denom = complex(1e-14)
        u[i + 1] = (
            2.0 * u[i] * (1.0 + 5.0 * h2 * q[i] / 12.0)
            - u[i - 1] * (1.0 - h2 * q[i - 1] / 12.0)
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
    """Vectorised Numerov propagation for a group of partial waves.

    The radial recurrence is still evaluated in its natural sequential order,
    but every requested partial wave is propagated by NumPy in one operation.
    This removes the Python ``for l`` bottleneck that made ordinary fitting use
    only a small fraction of a multi-core CPU even when Jacobian evaluations
    were scheduled concurrently.
    """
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
    coeff = 2.0 * mu / HBARC ** 2
    h = float(r[1] - r[0])
    h2 = h * h
    centrifugal = l_array.astype(float) * (l_array.astype(float) + 1.0)
    q = centrifugal[:, None] / np.maximum(np.asarray(r, dtype=float)[None, :] ** 2, 1e-12) + coeff * potential_matrix - k * k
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
            2.0 * u[:, i] * (1.0 + 5.0 * h2 * q[:, i] / 12.0)
            - u[:, i - 1] * (1.0 - h2 * q[:, i - 1] / 12.0)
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


def solve_s_matrices(inp: OpticalModelInput, system: dict[str, Any], potential: dict[str, Any]) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    r = np.asarray(potential["r"], dtype=float)
    central = np.asarray(potential["central"], dtype=np.complex128)
    so = np.asarray(potential["spin_orbit"], dtype=np.complex128)
    lmax = _lmax(inp, system, potential["interaction_radius_fm"])
    l_values = np.arange(lmax + 1, dtype=int)
    matching_modes: set[str] = set()
    spin_active = inp.spin_orbit_mode != "off" and np.max(np.abs(so)) > 1e-12
    energy_frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
    energy_cm = float(energy_frames["energy_cm_mev"])

    # Propagate all partial waves together.  The point-Coulomb reference is
    # calculated on the identical mesh and divided out exactly as in the
    # scalar implementation.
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
        raw_plus, plus_modes = _solve_s_batch(energy_cm, system, r, plus_potential, l_values, inp.coulomb_matching)
        raw_minus, minus_modes = _solve_s_batch(energy_cm, system, r, minus_potential, l_values, inp.coulomb_matching)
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
        raw_values, central_modes = _solve_s_batch(energy_cm, system, r, effective, l_values, inp.coulomb_matching)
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
        "spin_orbit": "j_split" if spin_active and inp.spin_orbit_mode == "j_split" else "approximate_l" if spin_active else "off",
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
    """Point-Coulomb amplitude with the conventional Coulomb phase.

    Its absolute square is the Rutherford cross section in fm^2/sr.  The
    phase is essential: adding Rutherford and nuclear intensities
    incoherently destroys the oscillatory pattern used by the legacy NRV
    benchmark and can create artificial drops at large angles.
    """
    sin_sq = _safe_coulomb_sin_sq(angles_deg)
    sigma0 = _coulomb_phase(0, eta)
    phase = -eta * np.log(sin_sq) + 2.0 * sigma0
    return -(eta / (2.0 * max(k, 1e-12) * sin_sq)) * np.exp(1j * phase)


def differential_cross_section(angles_deg: np.ndarray, system: dict[str, Any], s: dict[str, np.ndarray], meta: dict[str, Any]) -> dict[str, np.ndarray]:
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
            nuclear_a += coulomb_phase * (
                (l + 1) * (s["plus"][l] - 1) + l * (s["minus"][l] - 1)
            ) * p_l
            if l > 0:
                # Associated Legendre P_l^1 with a stable recurrence form.
                p_prev = eval_legendre(l - 1, x)
                p1 = l * (x * p_l - p_prev) / np.maximum(np.sqrt(1.0 - x * x), 1e-9)
                nuclear_b += coulomb_phase * (s["plus"][l] - s["minus"][l]) * p1
        else:
            nuclear_a += coulomb_phase * (2 * l + 1) * (s["central"][l] - 1) * p_l
    nuclear_a /= 2j * max(k, 1e-12)
    nuclear_b /= 2j * max(k, 1e-12)
    coulomb_a = _coulomb_amplitude(angles_deg, eta, k) if charged else np.zeros_like(nuclear_a)
    total_a = coulomb_a + nuclear_a
    # 1 fm^2 = 10 mb.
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
    # Divide by the conventional 1.25 fm coefficient to preserve the scale of
    # the previous surrogate while making both participant radii effective.
    scale = (geometry["interaction_radius_fm"] / 1.25) ** 2
    real_form = str(parameters.get("real_form", "superposition"))
    imaginary_form = str(parameters.get("imaginary_form", "superposition"))
    v0 = max(0.0, float(parameters["v0"])) if real_form in {"volume", "superposition"} else 0.0
    v0 += 0.55 * abs(float(parameters.get("surface_v0", 0.0))) if real_form in {"surface", "superposition"} else 0.0
    w0 = max(0.0, float(parameters["w0"])) if imaginary_form in {"volume", "superposition"} else 0.0
    w0 += 0.75 * abs(float(parameters.get("surface_w0", 0.0))) if imaginary_form in {"surface", "superposition"} else 0.0
    energy_cm = float(_energy_frames(inp.energy_mev, inp.energy_frame, system)["energy_cm_mev"])
    forward = (20.0 + v0 ** 1.2) * scale * np.exp(-theta / max(0.25, 0.9 + energy_cm / 120.0))
    oscillation = (1.0 + 0.25 * np.cos((2.0 + system["at"] ** (1 / 3)) * theta)) ** 2
    absorption = np.exp(-0.015 * w0 * theta)
    nuclear = np.maximum(1e-9, forward * oscillation * absorption)
    if system["charged"]:
        k = math.sqrt(2.0 * system["mu_mev"] * energy_cm) / HBARC
        nuclear += _rutherford(angles_deg, _coulomb_eta(system, k), k)
    return nuclear


def _resolved_point_uncertainty(point: dict[str, Any], measured_value: float) -> tuple[float, float, str, bool]:
    """Resolve one experimental uncertainty without confusing abs and percent.

    Canonical DatasetFrame stores ``uncertainty`` in observable units and
    ``uncertainty_percent`` as a derived display value.  If both fields disagree,
    the explicit EXFOR source mode wins; otherwise the canonical absolute field
    wins and percent is recomputed.  This prevents a raw absolute DATA-ERR value
    from being accidentally interpreted as a percentage.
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
    source_mode = str(point.get("uncertainty_source_mode") or point.get("error_source_mode") or point.get("uncertainty_kind") or "").lower()
    explicit_percent = any(token in source_mode for token in ("percent", "per-cent", "pct", "%"))
    explicit_relative = any(token in source_mode for token in ("relative", "fraction", "no-dim"))
    mismatch = False
    if explicit_percent and math.isfinite(percent):
        absolute = abs(measured_value) * percent / 100.0
        return max(absolute, 1e-12), percent, "percent", False
    if explicit_relative and math.isfinite(absolute):
        # A relative source should normally have been canonicalized earlier.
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
    """Return experimental values, fit weights and reported uncertainties.

    Missing EXFOR uncertainties are allowed.  The optimiser receives a clearly
    documented 8% fallback only for those rows, while the graph receives zero
    for a missing error bar.  Earlier versions replaced missing rows in the
    plotted series by the fallback and could make synthetic error bars look as
    though they came from EXFOR.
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
    elastic = math.pi / k ** 2 * np.sum(weight * np.abs(s - 1) ** 2) * 10.0
    reaction = math.pi / k ** 2 * np.sum(weight * np.maximum(0.0, 1.0 - np.abs(s) ** 2)) * 10.0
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


def calculate_once(inp: OpticalModelInput, overrides: dict[str, float] | None = None, angles: np.ndarray | None = None, *, native_result=None) -> dict[str, Any]:
    system = parse_system(inp.projectile, inp.target)
    angle_values = angles if angles is not None else np.asarray(inp.angles_deg or np.linspace(2.0, 178.0, 89), dtype=float)
    if inp.solver_mode == "nrv_original":
        from app.services.nrv1_elastic import forward

        parameters = {**inp.model_dump(), **(overrides or {})}
        potential = build_potential(inp, system, overrides)
        native = native_result if native_result is not None else forward(parameters, system, potential["geometry"], potential["projectile_spin"],
                         angle_values, int(inp.lmax) if inp.lmax is not None else _lmax(inp, system, float(inp.rmax)))
        frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
        meta = native["meta"]
        if meta.get("fit_mode") == "legacy" and potential["projectile_spin"] == 0:
            from app.services.nrv1_elastic import legacy_wave_request

            meta["partial_wave_request"] = legacy_wave_request(parameters, system, potential["geometry"], meta)
        effective = meta["effective_input"]
        frames.update(energy_cm_mev=effective["energy_cm_mev"], energy_lab_mev=effective["energy_lab_mev"],
                      energy_per_nucleon_mev=effective["energy_lab_mev"] / system["ap"])
        k = math.sqrt(2.0 * system["mu_mev"] * float(frames["energy_cm_mev"])) / HBARC
        eta = _coulomb_eta(system, k)
        native["meta"].update(energy_frames=frames, k_fm_minus_1=k, eta=eta,
                              rutherford_source="analytic Coulomb denominator using effective NRV1 energy")
        return {
            "angles": angle_values, "total": native["curves"]["total_mb_sr"],
            "nuclear": None, "coulomb_nuclear_interference": None,
            "rutherford": _rutherford(angle_values, eta, k) if system["charged"] else np.zeros_like(angle_values),
            "native_curves": native["curves"], "system": system,
            "solver_meta": native["meta"], "potential": potential,
            "integral_cross_sections": native["integrals"],
        }
    if inp.solver_mode == "fast":
        total = fast_cross_section(angle_values, inp, system, overrides)
        frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
        energy_cm = float(frames["energy_cm_mev"])
        k = math.sqrt(2.0 * system["mu_mev"] * energy_cm) / HBARC
        rutherford = _rutherford(angle_values, _coulomb_eta(system, k), k) if system["charged"] else np.zeros_like(total)
        nuclear = np.maximum(total - rutherford, 0.0)
        return {
            "angles": angle_values,
            "total": total,
            "nuclear": nuclear,
            "rutherford": rutherford,
            "coulomb_nuclear_interference": np.zeros_like(total),
            "system": system,
            "solver_meta": {"solver": "fast_surrogate", "energy_frames": frames, "k_fm_minus_1": k, "eta": _coulomb_eta(system, k)},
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
    if any(token in value for token in ("dimensionless", "unknown_ratio", "angular_distribution_ratio")) or value == "ratio":
        # A generic dimensionless EXFOR quantity is not automatically RTH.
        # The reaction modifier must explicitly identify Rutherford or Mott.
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
    # For identical charged partners EXFOR may publish a Mott ratio.  The
    # full spin-dependent Mott expression is outside the spherical solver;
    # the symmetrised spin-zero Coulomb denominator is nevertheless a much
    # better comparison basis than an absolute mb/sr curve.
    if kind == "ratio_to_mott" and run["system"].get("zp") == run["system"].get("zt") and run["system"].get("ap") == run["system"].get("at"):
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
        warnings.append(f"Detected {len(jump_indices)} adjacent change(s) larger than 10^4; the plot is segmented at those positions.")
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
    """Keep the radial mesh inside a stable, traceable numerical envelope.

    Legacy NRV warns when Rmax/r-step creates an unnecessarily large mesh.
    The web solver applies the equivalent guard before calculation and reports
    every adjustment instead of producing a late integration warning.
    """
    if inp.solver_mode == "nrv_original":
        minimum_step = float(inp.rmax) / 500
        if inp.radial_step >= minimum_step - 1e-12:
            return inp, []
        if not inp.auto_integration_grid:
            raise ValueError("NRV1 manual radial grid exceeds the supported 500 intervals.")
        return inp.model_copy(update={"radial_step": minimum_step}), [{
            "field": "radial_step", "requested": inp.radial_step, "used": minimum_step,
            "reason": "The NRV1 automatic radial mesh is limited to 500 intervals.",
        }]
    if not inp.auto_integration_grid or inp.solver_mode == "fast":
        return inp, []
    system = parse_system(inp.projectile, inp.target)
    geometry = _geometry(inp.model_dump(), system)
    requested_rmax = float(inp.rmax)
    requested_step = float(inp.radial_step)
    minimum_rmax = max(12.0, float(geometry["interaction_radius_fm"]) + 2.0)
    effective_rmax = max(requested_rmax, minimum_rmax)
    # The batched Numerov solver can use a substantially finer mesh than the
    # old scalar loop.  Keep only a generous 5000-interval safety guard so the
    # researcher protocol h=min(0.05,1/(10k)) and the h/2 convergence check are
    # not silently cancelled.
    minimum_step_for_mesh = effective_rmax / 5000.0
    effective_step = max(requested_step, 0.0025, minimum_step_for_mesh)
    adjustments: list[dict[str, Any]] = []
    if not math.isclose(effective_rmax, requested_rmax, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append({"field": "rmax", "requested": requested_rmax, "used": effective_rmax, "reason": "Rmax was kept at least 2 fm beyond the interaction radius."})
    if not math.isclose(effective_step, requested_step, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append({"field": "radial_step", "requested": requested_step, "used": effective_step, "reason": "Integration step was increased only to keep the Numerov mesh below 5000 intervals."})
    update: dict[str, Any] = {"rmax": effective_rmax, "radial_step": effective_step}
    frames = _energy_frames(inp.energy_mev, inp.energy_frame, system)
    k = math.sqrt(max(2.0 * system["mu_mev"] * float(frames["energy_cm_mev"]), 0.0)) / HBARC
    recommended_lmax = max(8, int(math.ceil(k * effective_rmax + 3.0)))
    if inp.lmax is not None and int(inp.lmax) < max(int(inp.lcut), recommended_lmax):
        update["lmax"] = max(int(inp.lcut), recommended_lmax)
        adjustments.append({"field": "lmax", "requested": int(inp.lmax), "used": update["lmax"], "reason": "Lmax was raised to cover k·Rmax and Lcut."})
    return inp.model_copy(update=update), adjustments


def _filter_experimental_points(points: list[dict[str, Any]] | None, lo: float, hi: float) -> list[dict[str, Any]] | None:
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
    """Build the visible calculation grid and enforce the requested window.

    Saved workspaces and external clients may provide ``angles_deg``. Earlier
    versions trusted that list verbatim, so a stale 1..179 grid overrode newly
    entered limits such as 100..179. The explicit list is now clipped first;
    an empty/invalid list falls back to the requested regular grid.
    """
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
    """Build only the radial potential profile for live calculator previews.

    This intentionally skips the partial-wave solver, so changing a depth or
    geometry field can refresh the potential chart without starting a full
    elastic-scattering calculation.
    """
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
        adjustments.append({
            "field": "output_angle_min_deg", "requested": requested_lo, "used": base_lo,
            "reason": (
                f"Charged-particle Coulomb scattering is singular at zero degrees; "
                f"the shared fast/Numerov floor is {COULOMB_MIN_ANGLE_DEG:g} degrees."
            ),
        })
    if not math.isclose(base_hi, requested_hi, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append({
            "field": "output_angle_max_deg", "requested": requested_hi, "used": base_hi,
            "reason": "The physical center-of-mass angular range ends at 180 degrees.",
        })
    if not inp.auto_integration_grid:
        return base_lo, base_hi, adjustments

    extent = _experimental_angle_extent(inp.experimental_points)
    if extent is None:
        return base_lo, base_hi, adjustments
    padding = float(inp.auto_angle_padding_deg)
    # Auto-padding may narrow the visible range to the experiment, but it must
    # not silently cross the explicit researcher limits or introduce theta=0
    # for a charged reaction. At theta=0 the Rutherford observable is singular.
    used_lo = max(base_lo, float(extent[0]) - padding)
    used_hi = min(base_hi, float(extent[1]) + padding)
    if used_lo > used_hi:
        used_lo, used_hi = base_lo, base_hi
    if not math.isclose(used_lo, base_lo, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append({
            "field": "output_angle_min_deg", "requested": base_lo, "used": used_lo,
            "reason": f"Automatic angular grid extends {padding:g} degrees before the first experimental point.",
        })
    if not math.isclose(used_hi, base_hi, rel_tol=0.0, abs_tol=1e-12):
        adjustments.append({
            "field": "output_angle_max_deg", "requested": base_hi, "used": used_hi,
            "reason": f"Automatic angular grid extends {padding:g} degrees after the last experimental point.",
        })
    return used_lo, used_hi, adjustments


def _sample_on_angles(source_angles: np.ndarray, values: np.ndarray, target_angles: np.ndarray) -> np.ndarray:
    """Select values from a union grid without angular interpolation."""
    source = np.asarray(source_angles, dtype=float)
    data = np.asarray(values)
    lookup = {round(float(angle), 10): index for index, angle in enumerate(source)}
    indices: list[int] = []
    for angle in np.asarray(target_angles, dtype=float):
        key = round(float(angle), 10)
        if key not in lookup:
            # This is only a defensive fallback. The caller builds source as the
            # exact union of display and experimental angles.
            indices.append(int(np.argmin(np.abs(source - float(angle)))))
        else:
            indices.append(lookup[key])
    return data[np.asarray(indices, dtype=int)]

def _scale_alignment_audit(experimental: np.ndarray | None, predicted: np.ndarray | None, *, unit: str) -> dict[str, Any]:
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
        "median_theory_over_experiment": float(10.0 ** median_signed) if abs(median_signed) < 300 else None,
        "orders_of_magnitude_mismatch": bool(median_abs >= 2.0),
        "hidden_normalization_used": False,
    }


def _external_calculator_request(inp, selection, profile, system=None):
    from app.services.calculator_adapter import CalculatorRequest, LIGHT_PROJECTILES

    system = system or parse_system(inp.projectile, inp.target)
    projectile_za = (system["zp"], system["ap"])
    supported = profile.input["capabilities"]["projectiles"]
    kind = next((name for name, za in LIGHT_PROJECTILES.items() if za == projectile_za), "ion")
    if kind not in supported and "ion" in supported and projectile_za[0] > 0:
        kind = "ion"
    return CalculatorRequest.model_validate({
        **selection.model_dump(exclude_none=True),
        "reaction": "elastic_scattering",
        "projectile": {"kind": kind, "z": projectile_za[0], "a": projectile_za[1]},
        "target": {"z": system["zt"], "a": system["at"]},
        "energy_lab_mev": _energy_frames(inp.energy_mev, inp.energy_frame, system)["energy_lab_mev"],
    })


def _calculate_external_elastic(inp: OpticalModelInput, selection: CalculatorSelection,
                                cancel: Callable[[], bool] | None, profile=None, *, prepared=None) -> dict[str, Any]:
    from app.services.calculator_adapter import CalculatorRegistry, _run, prepare_single_input

    if inp.fit:
        raise ValueError("This calculator supports forward elastic scattering only")
    if profile is None:
        profile = CalculatorRegistry().get(selection.calculator_id, selection.profile_revision)
    actual, native_input = prepared or prepare_single_input(profile, _external_calculator_request(inp, selection, profile))
    result = _run(profile, actual, native_input, cancel)
    angle, value = result["angle"], result["value"]
    calculation = {
        "input": {
            **inp.model_dump(include={"projectile", "target", "energy_mev", "energy_frame", "dataset_frame_id"}),
            "external_calculator": {key: result["input"][key] for key in CalculatorSelection.model_fields
                                    if key in result["input"]},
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
        from app.services.profile_optical_workflow import attach_external_experiment, read_external_experiment

        dataset = read_external_experiment(inp.dataset_frame_id)
        attach_external_experiment(calculation, dataset, profile, parse_system(inp.projectile, inp.target),
                                   actual["energy_lab_mev"])
    return calculation


def calculate_elastic_scattering(inp: OpticalModelInput, *, cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
    if inp.external_calculator is not None:
        return _calculate_external_elastic(inp, inp.external_calculator, cancel)
    legacy = inp.fit and inp.fit_engine == "nrv_legacy"
    if legacy and inp.solver_mode != "nrv_original":
        raise ValueError("NRV Legacy requires the NRV1 (OpticMod) solver. Choose NRV1 or select NRV-AI.")
    if legacy and (inp.cross_section_scale != 1.0 or inp.fit_profile_normalization):
        raise ValueError("NRV Legacy does not support an adjustable cross-section scale.")
    # The legacy nuisance scale is retained in the schema only so old saved
    # workspaces still load.  It is not an executable fit option anymore.
    if inp.fit_profile_normalization:
        inp = inp.model_copy(update={"fit_profile_normalization": False})
    requested_input = inp.model_dump(exclude={"external_calculator"})
    if inp.experimental_points:
        inp = inp.model_copy(update={
            "experimental_points": [{**row, "_nrv_source_index": index}
                                    for index, row in enumerate(inp.experimental_points)],
        })
    coordinate_audit = None
    value_frame = inp.experimental_value_frame or inp.experimental_angle_frame
    if inp.experimental_points and (inp.experimental_angle_frame == "lab" or value_frame == "lab"):
        from app.services.coordinate_systems import canonicalize_angular_points

        observable = _observable_kind(inp, {})
        points, coordinate_audit = canonicalize_angular_points(
            inp.experimental_points, projectile=inp.projectile, target=inp.target,
            angle_frame=inp.experimental_angle_frame, value_frame=value_frame,
            observable="unknown_ratio" if observable == "unknown_dimensionless" else observable,
        )
        if len(points) != len(inp.experimental_points) or coordinate_audit["ambiguous_points"]:
            raise ValueError("The experimental LAB points cannot be uniquely converted to CM.")
        inp = inp.model_copy(update={"experimental_points": points,
                                    "experimental_angle_frame": "cm", "experimental_value_frame": "cm"})
    inp, radial_adjustments = _stabilize_integration_grid(inp)
    output_lo, output_hi, angle_adjustments = _resolved_output_angle_window(inp)
    integration_adjustments = [*radial_adjustments, *angle_adjustments]
    if inp.solver_mode == "nrv_original":
        from app.services.nrv1_elastic import MIN_ANGLE, MAX_ANGLE

        requested_lo = min(inp.output_angle_min_deg, inp.output_angle_max_deg)
        requested_hi = max(inp.output_angle_min_deg, inp.output_angle_max_deg)
        if not inp.auto_integration_grid and (requested_lo < MIN_ANGLE or requested_hi > MAX_ANGLE):
            raise ValueError("NRV1 manual angular range must be inside 1–179° CM.")
        fit_requested_lo = requested_lo if inp.fit_angle_min_deg is None else max(requested_lo, inp.fit_angle_min_deg)
        fit_requested_hi = requested_hi if inp.fit_angle_max_deg is None else min(requested_hi, inp.fit_angle_max_deg)
        extent = _experimental_angle_extent(_filter_experimental_points(
            inp.experimental_points, fit_requested_lo, fit_requested_hi,
        ))
        if inp.fit and extent and (extent[0] < MIN_ANGLE or extent[1] > MAX_ANGLE):
            raise ValueError("NRV1 cannot fit measured angles outside 1–179° CM. Select a supported fit range.")
        original = (output_lo, output_hi)
        output_lo, output_hi = max(output_lo, MIN_ANGLE), min(output_hi, MAX_ANGLE)
        if output_lo > output_hi:
            raise ValueError("The selected angular window does not intersect the supported NRV1 range.")
        if inp.output_angle_step_deg < 0.01 or len(inp.angles_deg or []) > 20001:
            raise ValueError("NRV1 requires an angular step of at least 0.01° and at most 20001 display points.")
        if original != (output_lo, output_hi):
            integration_adjustments.append({"field": "angular_window", "requested": original,
                "used": [output_lo, output_hi], "reason": "NRV1 verified angular domain is 1–179° CM."})
    default_angles = _output_angle_grid(inp, output_lo, output_hi)
    if inp.solver_mode == "nrv_original":
        default_angles = default_angles[default_angles <= output_hi + 1e-9]
        default_angles = np.clip(default_angles, output_lo, output_hi)
    # Experimental points define the comparison/fitting grid, while the visible
    # theory curve uses a regular grid that extends beyond the measurement when
    # automatic integration is enabled. Both grids are solved together as one
    # union, so no second partial-wave integration is required.
    output_points = _filter_experimental_points(inp.experimental_points, output_lo, output_hi)
    fit_lo = output_lo if inp.fit_angle_min_deg is None else float(inp.fit_angle_min_deg)
    fit_hi = output_hi if inp.fit_angle_max_deg is None else float(inp.fit_angle_max_deg)
    fit_points = _filter_experimental_points(output_points, fit_lo, fit_hi)
    selected_experimental_points = fit_points if inp.fit else output_points
    angles, experimental, errors, reported_errors = _experimental_arrays(selected_experimental_points, default_angles)
    comparison_points = []
    if experimental is not None:
        usable = []
        for point in selected_experimental_points or []:
            try:
                angle = float(point.get("angle_deg", point.get("angle")))
                value = float(point.get("value", point.get("data")))
            except (TypeError, ValueError):
                continue
            if math.isfinite(angle) and math.isfinite(value):
                usable.append((angle, point["_nrv_source_index"], point))
        for i, index in enumerate(np.argsort([row[0] for row in usable])):
            angle, source_index, point = usable[index]
            original = requested_input["experimental_points"][source_index]
            reported = float(reported_errors[i]) if reported_errors is not None else None
            weight = float(errors[i]) if errors is not None else max(0.08 * abs(float(experimental[i])), 1e-6)
            comparison_points.append({
                "point_id": original.get("id") or original.get("point_id") or f"{inp.dataset_frame_id or 'points'}:{source_index + 1}",
                "angle_deg": angle, "value": float(experimental[i]), "reported_uncertainty": reported if reported else None,
                "original_angle_deg": original.get("angle_deg", original.get("angle")),
                "original_uncertainty": original.get("uncertainty", original.get("error")),
                "original_uncertainty_percent": original.get("uncertainty_percent"),
                "weight_uncertainty": weight, "weight_source": "reported" if reported else "fallback_8_percent",
            })
    uncertainty_percent_values = _uncertainty_percent_series(selected_experimental_points)
    display_angles = np.asarray(default_angles, dtype=float)
    calculation_angles = np.unique(np.concatenate((display_angles, np.asarray(angles, dtype=float))))
    native_fit = None
    if legacy and experimental is not None and len(experimental) >= 4:
        from nrv_opticmod.contracts import ExperimentalDataset
        from app.services.nrv1_elastic import legacy_curve, legacy_fit

        observable = _observable_kind(inp, {})
        if observable not in {"absolute_mb_sr", "ratio_to_rutherford"}:
            raise ValueError("NRV Legacy requires absolute cross sections or an explicit Rutherford ratio.")
        if (len(angles) != len(fit_points) or reported_errors is None or
                np.any(reported_errors <= 0) or np.any(experimental <= 0)):
            raise ValueError("NRV Legacy requires positive cross sections and reported uncertainties for every selected point.")
        system = parse_system(inp.projectile, inp.target)
        energy = _energy_frames(inp.experimental_energy_mev or inp.energy_mev,
                                inp.experimental_energy_frame or inp.energy_frame, system)
        experiment = ExperimentalDataset(
            energy_mev=energy["energy_lab_mev"], energy_frame="lab",
            angle_frame="cm", observable=observable,
            points=[{"angle_deg": angle, "value": value, "error_percent": float(error / value * 100)}
                    for angle, value, error in zip(angles, experimental, reported_errors, strict=True)],
        )
        potential = build_potential(inp, system)
        lmax = int(inp.lmax) if inp.lmax is not None else _lmax(inp, system, float(inp.rmax))
        legacy_parameters = {**inp.model_dump(), "spin_orbit_imag_r0": inp.spin_orbit_imag_r0,
                             "spin_orbit_imag_a": inp.spin_orbit_imag_a}
        native_fit = legacy_fit(legacy_parameters, system, potential["geometry"],
                                potential["projectile_spin"], calculation_angles, lmax, experiment)
        initial = calculate_once(inp, angles=calculation_angles,
                                 native_result=legacy_curve(native_fit[0], calculation_angles, fitted=False))
    else:
        initial = calculate_once(inp, angles=calculation_angles)
    # A no-fit calculation must remain a true prediction. Older code silently
    # rescaled every curve to the experiment, which hid poor starting OMPs.
    normalization = float(inp.cross_section_scale)
    calculated_all = _observable_values(initial, inp)
    calculated = _sample_on_angles(calculation_angles, calculated_all, angles)
    calculated_display = _sample_on_angles(calculation_angles, calculated_all, display_angles)
    calculated_normalized = calculated * normalization
    calculated_display_normalized = calculated_display * normalization
    observable_kind = _observable_kind(inp, initial["system"])
    comparison_ready = observable_kind != "unknown_dimensionless"
    if inp.solver_mode == "nrv_original" and observable_kind.startswith("ratio_to_") and not initial["system"]["charged"]:
        raise ValueError("An elastic Coulomb ratio requires two charged collision partners.")
    if inp.solver_mode == "nrv_original" and observable_kind == "ratio_to_mott":
        system = initial["system"]
        if (system["zp"], system["ap"]) != (system["zt"], system["at"]) or initial["potential"]["projectile_spin"] != 0:
            raise ValueError("NRV1 Mott comparison currently requires identical charged spin-zero partners.")
    observable_audit = {
        "declared_observable": inp.experimental_observable or "auto",
        "interpreted_kind": observable_kind,
        "comparison_ready": comparison_ready,
        "comparison_unit": ("ratio" if observable_kind.startswith("ratio_to_") else "mb/sr" if observable_kind == "absolute_mb_sr" else "unknown dimensionless"),
        "native_solver_unit": "mb/sr",
        "cross_section_scale": normalization,
        "hidden_normalization_used": False,
        "coulomb_zero_angle_floor_deg": COULOMB_MIN_ANGLE_DEG,
        "theory_transform": (
            "total differential cross section divided by Mott denominator" if observable_kind == "ratio_to_mott" else
            "total differential cross section divided by Rutherford denominator" if observable_kind == "ratio_to_rutherford" else
            "absolute differential cross section in mb/sr" if observable_kind == "absolute_mb_sr" else
            "disabled until the EXFOR modifier is identified as RTH, MOT, or absolute"
        ),
        "warning": (
            "The dataset is dimensionless but has no explicit RTH/MOT modifier. NRV will display it but will not fit or calculate chi-square against an assumed Rutherford denominator."
            if not comparison_ready else None
        ),
    }

    def chi2(pred: np.ndarray) -> float | None:
        if experimental is None or not comparison_ready:
            return None
        sigma = errors if errors is not None else np.maximum(0.08 * np.abs(experimental), 1e-6)
        residuals = np.nan_to_num((pred - experimental) / sigma, nan=1e100, posinf=1e100, neginf=-1e100)
        residuals = np.clip(residuals, -1e100, 1e100)
        return float(np.mean(np.square(residuals)))

    profiled_normalization = normalization
    normalization_profile: dict[str, Any] = {
        "enabled": bool(inp.fit and inp.fit_profile_normalization and experimental is not None),
        "input_scale": normalization,
        "profiled_initial_scale": normalization,
        "method": "weighted least-squares nuisance scale",
    }
    if normalization_profile["enabled"]:
        sigma_for_scale = errors if errors is not None else np.maximum(0.08 * np.abs(experimental), 1e-6)
        weights = 1.0 / np.maximum(np.asarray(sigma_for_scale, dtype=float), 1e-12) ** 2
        denominator = float(np.sum(weights * calculated * calculated))
        if denominator > 1e-30:
            candidate_scale = float(np.sum(weights * calculated * experimental) / denominator)
            if math.isfinite(candidate_scale) and candidate_scale > 0:
                profiled_normalization = min(1e8, max(1e-8, candidate_scale))
        normalization_profile["profiled_initial_scale"] = profiled_normalization
        normalization_profile["scale_ratio_to_input"] = profiled_normalization / max(normalization, 1e-30)

    allowed_parameter_change = (
        float(inp.fit_max_relative_change)
        if inp.fit_limit_parameter_drift and float(inp.fit_max_relative_change) > 0
        else None
    )
    quality_before = (
        evaluate_fit_quality(
            angles,
            experimental,
            calculated_normalized,
            errors,
            fitted_parameter_count=0,
            max_allowed_parameter_change=allowed_parameter_change,
        )
        if comparison_ready else
        {"available": False, "accepted": False, "reason": observable_audit["warning"], "chi2_per_point": None}
    )
    experimental_absolute = None
    experimental_absolute_uncertainty = None
    if experimental is not None and observable_kind in {"ratio_to_rutherford", "ratio_to_mott"}:
        denominator_all = _observable_denominator(initial, observable_kind)
        denominator_at_experiment = _sample_on_angles(calculation_angles, denominator_all, angles)
        experimental_absolute = experimental * denominator_at_experiment
        if errors is not None:
            experimental_absolute_uncertainty = errors * denominator_at_experiment

    def display_component(name: str) -> list[float] | None:
        value = initial.get(name)
        return None if value is None else _sample_on_angles(calculation_angles, np.asarray(value), display_angles).round(8).tolist()

    result: dict[str, Any] = {
        "mode": "optical_model_transparent_v2_5",
        "input": inp.model_dump(),
        "requested_input": requested_input,
        "integration_adjustments": integration_adjustments,
        "system": initial["system"],
        "preset_suggestion": choose_preset(inp.projectile, inp.target, inp.energy_mev),
        "solver_meta": initial["solver_meta"],
        "integral_cross_sections": initial["integral_cross_sections"],
        "potential": _serialize_potential(initial["potential"]),
        "series": {
            "angles_deg": display_angles.round(6).tolist(),
            "experimental_angles_deg": angles.round(6).tolist() if experimental is not None else None,
            "observable": observable_kind,
            "calculated_before": calculated_display_normalized.round(8).tolist(),
            "calculated_before_at_experiment": calculated_normalized.tolist() if experimental is not None else None,
            "total_mb_sr": _sample_on_angles(calculation_angles, np.asarray(initial["total"]), display_angles).round(8).tolist(),
            "nuclear_mb_sr": display_component("nuclear"),
            "rutherford_mb_sr": _sample_on_angles(calculation_angles, np.asarray(initial["rutherford"]), display_angles).round(8).tolist(),
            "coulomb_nuclear_interference_mb_sr": display_component("coulomb_nuclear_interference"),
            # Compatibility names retained for existing front-end clients.
            "nuclear": display_component("nuclear"),
            "rutherford": _sample_on_angles(calculation_angles, np.asarray(initial["rutherford"]), display_angles).round(8).tolist(),
            "experimental": experimental.tolist() if experimental is not None else None,
            "experimental_uncertainty": reported_errors.tolist() if reported_errors is not None else None,
            "experimental_uncertainty_percent": uncertainty_percent_values,
            "fit_uncertainty": errors.round(8).tolist() if errors is not None else None,
            "experimental_absolute_mb_sr": experimental_absolute.round(8).tolist() if experimental_absolute is not None else None,
            "experimental_absolute_uncertainty_mb_sr": experimental_absolute_uncertainty.round(8).tolist() if experimental_absolute_uncertainty is not None else None,
        },
        "metrics": {
            "chi2_before": chi2(calculated_normalized),
            "normalization_before": normalization,
            "observable": observable_kind,
            "points_count": int(len(angles)),
            "display_points_count": int(len(display_angles)),
        },
        "quality_before": quality_before,
        "observable_audit": observable_audit,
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
                "projectile-specific physical bounds and R_W > R_V enforcement",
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
            "comparison_points": comparison_points,
            "dataset_frame_id": inp.dataset_frame_id,
            "coordinate_conversion": coordinate_audit,
            "experimental_points_used": experimental is not None,
            "uncertainties_used": reported_errors is not None,
            "uncertainty_convention": "percentage residuals: ((theory-experiment)/experiment)/(error_percent/100)",
            "reported_uncertainty_percent": uncertainty_percent_values,
            "uncertainty_consistency_audit": _uncertainty_consistency_audit(selected_experimental_points),
            "reported_uncertainty_points": int(np.sum(np.asarray(reported_errors) > 0)) if reported_errors is not None else 0,
            "fit_fallback_uncertainty": "8% only for rows without a reported uncertainty" if errors is not None and reported_errors is not None and np.any(np.asarray(reported_errors) <= 0) else None,
            "available_points": len(inp.experimental_points or []),
            "points_in_output_range": len(output_points or []),
            "points_in_fit_range": len(fit_points or []),
            "output_angle_range_deg": [output_lo, output_hi],
            "effective_series_angle_range_deg": [float(np.min(display_angles)), float(np.max(display_angles))] if len(display_angles) else None,
            "experimental_angle_range_deg": [float(np.min(angles)), float(np.max(angles))] if experimental is not None and len(angles) else None,
            "fit_angle_range_deg": [min(fit_lo, fit_hi), max(fit_lo, fit_hi)],
            "auto_angle_padding_deg": float(inp.auto_angle_padding_deg) if inp.auto_integration_grid else 0.0,
        },
        "curve_diagnostics": _curve_diagnostics(display_angles, calculated_display_normalized),
        "unit_alignment_audit": _scale_alignment_audit(
            experimental,
            calculated_normalized if comparison_ready else None,
            unit=observable_audit["comparison_unit"],
        ),
    }
    if inp.fit:
        result["fit_engine"] = inp.fit_engine
    if inp.solver_mode == "nrv_original":
        result["backend_id"] = "nrv_original"
        result["model_card"]["implemented"] = [
            "Original OpticMod forward calculation",
            "OpticMod native fitting with CURRENT post-fit assessment" if legacy else "CURRENT constrained fitting and quality assessment",
            "Analytic radial potential preview in the CURRENT convention",
        ]
        result["model_card"]["limitations"] = [
            "Native angular coverage is restricted to 1–179 degrees CM.",
            "Native integrals and decomposition into nuclear and interference terms are unavailable.",
            "The radial potential plot is a reconstruction, not an OpticMod output.",
        ]
        for key, values in initial["native_curves"].items():
            if key != "total_mb_sr":
                result["series"][key] = _sample_on_angles(calculation_angles, values, display_angles).tolist()
    result["validation_before"] = validate_optical_result(result)

    if inp.fit and (experimental is None or len(experimental) < 4):
        result["fit"] = {
            "success": False,
            "accepted": False,
            "selected_parameters": [],
            "selected_count": 0,
            "message": f"Only {0 if experimental is None else len(experimental)} experimental point(s) are inside the selected fitting-angle range; at least 4 are required.",
            "angle_range_deg": [min(fit_lo, fit_hi), max(fit_lo, fit_hi)],
        }
        return result

    if native_fit is not None:
        native, starting_parameters, fitted_parameters = native_fit
        after = calculate_once(inp, overrides=fitted_parameters, angles=calculation_angles,
                               native_result=legacy_curve(native, calculation_angles, fitted=True))
        after_values = _observable_values(after, inp)
        predicted = _sample_on_angles(calculation_angles, after_values, angles)
        predicted_display = _sample_on_angles(calculation_angles, after_values, display_angles)
        changes = {
            name: abs(value - starting_parameters[name]) / max(abs(starting_parameters[name]), ZERO_EPS)
            for name, value in fitted_parameters.items()
        }
        drift = assess_parameter_drift(changes, limit_enabled=inp.fit_limit_parameter_drift,
                                       limit=inp.fit_max_relative_change)
        quality_after = evaluate_fit_quality(
            angles, experimental, predicted, errors, fitted_parameter_count=len(fitted_parameters),
            parameter_changes=changes, max_allowed_parameter_change=allowed_parameter_change,
        )
        comparison = compare_fit_quality(quality_before, quality_after,
                                         max_allowed_parameter_change=allowed_parameter_change)
        result["quality_after"] = quality_after
        result["series"]["calculated_after"] = predicted_display.round(8).tolist()
        result["series"]["calculated_after_at_experiment"] = predicted.tolist()
        result["curve_diagnostics_after"] = _curve_diagnostics(display_angles, predicted_display)
        result["metrics"].update(chi2_after=chi2(predicted), normalization_after=1.0,
                                 chi2_improvement=chi2(calculated_normalized) - chi2(predicted))
        result["unit_alignment_audit_after"] = _scale_alignment_audit(
            experimental, predicted, unit=observable_audit["comparison_unit"])
        result["potential_after"] = _serialize_potential(after["potential"])
        result["solver_meta_after"] = after["solver_meta"]
        if "polarization" in after.get("native_curves", {}):
            result["series"]["polarization_after"] = _sample_on_angles(
                calculation_angles, after["native_curves"]["polarization"], display_angles
            ).tolist()
        result["integral_cross_sections_after"] = after["integral_cross_sections"]
        final_parameters = {**result["input"], **fitted_parameters}
        result["validation_after"] = validate_optical_result({
            **result, "input": final_parameters, "potential": result["potential_after"],
            "solver_meta": result["solver_meta_after"], "integral_cross_sections": result["integral_cross_sections_after"],
            "curve_diagnostics": result["curve_diagnostics_after"],
        })
        policy = build_physical_fit_policy(inp.projectile, inp.target, inp.energy_mev, protocol_hint=inp.fit_protocol)
        physical = assess_physical_result(policy=policy, parameters=final_parameters, validation=result["validation_after"])
        physical["enforced"] = inp.fit_enforce_physical_bounds
        rejections = []
        if drift["limit_exceeded"]:
            rejections.append("the enabled parameter-drift limit was exceeded")
        if not result["validation_after"].get("ok", False):
            rejections.append("the fitted calculation did not pass numerical validation")
        if inp.fit_enforce_physical_bounds and not physical["ok"]:
            rejections.append("the fitted parameters violate the selected physical protocol")
        if any(name in fitted_parameters and not bounds[0] <= fitted_parameters[name] <= bounds[1]
               for name, bounds in (inp.fit_bounds or {}).items()):
            rejections.append("the fitted parameters violate explicit parameter bounds")
        if rejections:
            comparison["accepted"] = False
            comparison["reason"] = ". ".join(filter(None, [comparison.get("reason"), *rejections]))
        result["fit_comparison"] = comparison
        result["fit"] = {
            "fit_engine": inp.fit_engine, "success": True, "accepted": bool(comparison.get("accepted")),
            "selected_parameters": list(fitted_parameters), "selected_physical_parameters": list(fitted_parameters),
            "selected_count": len(fitted_parameters), "parameters": fitted_parameters,
            "starting_parameters": starting_parameters, "quality_decision": comparison,
            "message": comparison.get("reason"), "physical_assessment": physical,
            "parameter_relative_changes": changes, "parameter_drift_assessment": drift,
            "statistical_diagnostics": {"available": False, "reason": "OpticMod does not report a Jacobian or covariance."},
            "maximum_steps": inp.legacy_fit_steps, "native_accuracy": inp.legacy_fit_accuracy,
            "native_summary_before": native["native_fit_summary"], "native_summary_after": native["native_fit_final"],
            "native_trials": after["solver_meta"]["native_calls"],
        }
        result["data_card"]["fit_fallback_uncertainty"] = None
        return result

    if inp.fit and experimental is not None and len(experimental) >= 4 and comparison_ready:
        geometry = initial["potential"]["geometry"]
        physical_policy = build_physical_fit_policy(
            inp.projectile, inp.target, inp.energy_mev, protocol_hint=inp.fit_protocol
        )
        fit_catalog = {
            "v0": (abs(inp.v0), 0.0, 300.0),
            "w0": (abs(inp.w0), 0.0, 200.0),
            "r0": (inp.r0, 0.05, 2.2),
            "a": (inp.a, 0.01, 1.8),
            "imag_r0": (inp.imag_r0 if inp.imag_r0 is not None else inp.r0, 0.05, 2.2),
            "imag_a": (inp.imag_a if inp.imag_a is not None else inp.a, 0.01, 1.8),
            "surface_v0": (abs(inp.surface_v0), 0.0, 150.0),
            "surface_w0": (abs(inp.surface_w0), 0.0, 150.0),
            "surface_r0": (inp.surface_r0, 0.05, 2.2),
            "surface_a": (inp.surface_a, 0.01, 1.8),
            "surface_real_r0": (inp.surface_real_r0 if inp.surface_real_r0 is not None else inp.surface_r0, 0.05, 2.2),
            "surface_real_a": (inp.surface_real_a if inp.surface_real_a is not None else inp.surface_a, 0.01, 1.8),
            "surface_imag_r0": (inp.surface_imag_r0 if inp.surface_imag_r0 is not None else inp.surface_r0, 0.05, 2.2),
            "surface_imag_a": (inp.surface_imag_a if inp.surface_imag_a is not None else inp.surface_a, 0.01, 1.8),
            "spin_orbit_v0": (inp.spin_orbit_v0, -50.0, 50.0),
            "spin_orbit_w0": (inp.spin_orbit_w0, -50.0, 50.0),
            "spin_orbit_r0": (inp.spin_orbit_r0, 0.05, 2.2),
            "spin_orbit_a": (inp.spin_orbit_a, 0.01, 1.8),
            "spin_orbit_real_r0": (inp.spin_orbit_real_r0 if inp.spin_orbit_real_r0 is not None else inp.spin_orbit_r0, 0.05, 2.2),
            "spin_orbit_real_a": (inp.spin_orbit_real_a if inp.spin_orbit_real_a is not None else inp.spin_orbit_a, 0.01, 1.8),
            "coulomb_r0": (geometry["coulomb_r0"], 0.0, 3.0),
            "projectile_coulomb_r0": (geometry["projectile_coulomb_r0"], 0.0, 3.0),
            "target_coulomb_r0": (geometry["target_coulomb_r0"], 0.0, 3.0),
            "projectile_radius_r0": (inp.projectile_radius_r0, 0.6, 2.0),
            "target_radius_r0": (inp.target_radius_r0, 0.6, 2.0),
            "normalization": (profiled_normalization, 1e-8, 1e8),
        }
        requested: list[str] = []
        ignored_parameters: dict[str, str] = {}
        for name in inp.fit_parameters:
            if name in fit_catalog and name not in requested:
                if len(requested) >= inp.fit_parameter_limit:
                    ignored_parameters[name] = f"fit parameter limit is {inp.fit_parameter_limit}"
                    continue
                requested.append(name)

        if inp.fit_profile_normalization and "normalization" not in requested:
            requested.append("normalization")
        requested_set = set(requested)
        real_volume_on = inp.real_form in {"volume", "superposition"}
        real_surface_on = inp.real_form in {"surface", "superposition"}
        imag_volume_on = inp.imaginary_form in {"volume", "superposition"}
        imag_surface_on = inp.imaginary_form in {"surface", "superposition"}
        geometry_dependencies = {
            "r0": (inp.v0, "v0", "real volume term is disabled by zero depth"),
            "a": (inp.v0, "v0", "real volume term is disabled by zero depth"),
            "imag_r0": (inp.w0, "w0", "imaginary volume term is disabled by zero depth"),
            "imag_a": (inp.w0, "w0", "imaginary volume term is disabled by zero depth"),
            "surface_real_r0": (inp.surface_v0, "surface_v0", "real surface term is disabled by zero depth"),
            "surface_real_a": (inp.surface_v0, "surface_v0", "real surface term is disabled by zero depth"),
            "surface_imag_r0": (inp.surface_w0, "surface_w0", "imaginary surface term is disabled by zero depth"),
            "surface_imag_a": (inp.surface_w0, "surface_w0", "imaginary surface term is disabled by zero depth"),
            "spin_orbit_r0": (max(abs(inp.spin_orbit_v0), abs(inp.spin_orbit_w0)), "spin_orbit_v0", "spin-orbit term is disabled by zero real and imaginary depths"),
            "spin_orbit_a": (max(abs(inp.spin_orbit_v0), abs(inp.spin_orbit_w0)), "spin_orbit_v0", "spin-orbit term is disabled by zero real and imaginary depths"),
            "spin_orbit_real_r0": (max(abs(inp.spin_orbit_v0), abs(inp.spin_orbit_w0)), "spin_orbit_v0", "spin-orbit term is disabled by zero real and imaginary depths"),
            "spin_orbit_real_a": (max(abs(inp.spin_orbit_v0), abs(inp.spin_orbit_w0)), "spin_orbit_v0", "spin-orbit term is disabled by zero real and imaginary depths"),
        }
        allowed: list[str] = []
        for name in requested:
            if name in physical_policy.fixed_parameters:
                ignored_parameters[name] = "fixed by the selected physical protocol"
                continue
            if inp.solver_mode == "fast" and name not in {"v0", "w0", "surface_v0", "surface_w0", "normalization"}:
                ignored_parameters[name] = "the fast screening solver does not depend on this parameter; use Numerov for fitting"
                continue
            if name in {"v0", "r0", "a"} and not real_volume_on:
                ignored_parameters[name] = "real potential form does not include a volume term"
                continue
            if name in {"surface_v0", "surface_r0", "surface_a", "surface_real_r0", "surface_real_a"} and not real_surface_on:
                ignored_parameters[name] = "real potential form does not include a surface term"
                continue
            if name in {"w0", "imag_r0", "imag_a"} and not imag_volume_on:
                ignored_parameters[name] = "imaginary potential form does not include a volume term"
                continue
            if name in {"surface_w0", "surface_imag_r0", "surface_imag_a"} and not imag_surface_on:
                ignored_parameters[name] = "imaginary potential form does not include a surface term"
                continue
            dependency = geometry_dependencies.get(name)
            if dependency and abs(float(dependency[0])) <= ZERO_EPS and dependency[1] not in requested_set:
                ignored_parameters[name] = dependency[2]
                continue
            if name.startswith("spin_orbit") and not math.isclose(float(initial["potential"]["projectile_spin"]), 0.5, abs_tol=1e-9):
                ignored_parameters[name] = "spin-orbit is inactive for projectile spin 0"
                continue
            if name in {"coulomb_r0", "projectile_coulomb_r0", "target_coulomb_r0"} and not initial["system"]["charged"]:
                ignored_parameters[name] = "Coulomb potential is zero for a neutral system"
                continue
            if abs(float(fit_catalog[name][0])) <= ZERO_EPS and name not in (inp.fit_bounds or {}) and name != "normalization":
                ignored_parameters[name] = "a zero inactive parameter is not auto-activated without explicit bounds"
                continue
            allowed.append(name)
        if not allowed:
            result["fit"] = {
                "success": False,
                "accepted": False,
                "selected_parameters": [],
                "selected_count": 0,
                "ignored_parameters": ignored_parameters,
                "message": "No active parameters remain for fitting.",
            }
            return result

        initial_values = {name: float(fit_catalog[name][0]) for name in fit_catalog}
        broad_bounds = {name: (float(fit_catalog[name][1]), float(fit_catalog[name][2])) for name in fit_catalog}
        if inp.fit_enforce_physical_bounds:
            for name, physical_bound in physical_policy.bounds.items():
                if name in broad_bounds:
                    lo = max(broad_bounds[name][0], float(physical_bound[0]))
                    hi = min(broad_bounds[name][1], float(physical_bound[1]))
                    if lo < hi:
                        broad_bounds[name] = (lo, hi)
        bounds: dict[str, tuple[float, float]] = {}
        for name, base in initial_values.items():
            lo_broad, hi_broad = broad_bounds[name]
            if name == "normalization":
                bounds[name] = (lo_broad, hi_broad)
                continue
            relative_limit = float(inp.fit_max_relative_change)
            if not inp.fit_limit_parameter_drift or relative_limit <= ZERO_EPS:
                # With the checkbox off, drift does not clip the optimiser.
                # Broad/projectile-specific physical bounds still apply.
                bounds[name] = (lo_broad, hi_broad)
                continue
            delta = abs(base) * relative_limit
            if delta <= ZERO_EPS:
                bounds[name] = (lo_broad, hi_broad)
            else:
                bounds[name] = (max(lo_broad, base - delta), min(hi_broad, base + delta))
        for name, pair in (inp.fit_bounds or {}).items():
            if name not in bounds or not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            lo, hi = float(pair[0]), float(pair[1])
            if lo < hi:
                lo_broad, hi_broad = broad_bounds[name]
                bounds[name] = (max(lo_broad, lo), min(hi_broad, hi))
        x0 = np.asarray([initial_values[name] for name in allowed], dtype=float)
        lower = np.asarray([bounds[name][0] for name in allowed], dtype=float)
        upper = np.asarray([bounds[name][1] for name in allowed], dtype=float)
        # Guard against a custom bound placing x0 exactly outside due to rounding.
        x0 = np.minimum(np.maximum(x0, lower + 1e-12), upper - 1e-12)
        sigma = errors if errors is not None else np.maximum(0.08 * np.abs(experimental), 1e-6)
        sigma = np.maximum(np.abs(sigma), 1e-12)
        relative_sigma = np.clip(sigma / np.maximum(np.abs(experimental), 1e-12), 0.01, 5.0)
        dynamic_range = float(np.max(np.maximum(experimental, 1e-300)) / np.min(np.maximum(experimental, 1e-300)))

        constraint_events: list[dict[str, Any]] = []

        def constrained_overrides(raw_values: dict[str, float]) -> tuple[dict[str, float], float, list[dict[str, Any]]]:
            values = dict(raw_values)
            norm = float(values.pop("normalization", normalization))
            if not inp.fit_enforce_physical_bounds:
                return values, norm, []
            full = {**inp.model_dump(), **values}
            constrained, adjustments = enforce_physical_constraints(full, physical_policy)
            projected = {name: float(constrained[name]) for name in values if constrained.get(name) is not None}
            return projected, norm, adjustments

        configured_workers = int(inp.fit_parallel_workers or int(os.getenv("NRV_FIT_WORKERS", "0") or 0))
        cpu_count = max(1, int(os.cpu_count() or 1))
        fit_workers = configured_workers if configured_workers > 0 else min(8, max(1, cpu_count - 1))
        fit_workers = max(1, min(fit_workers, max(1, len(allowed)), 16))
        native_fit_calls: list[dict[str, Any]] = []
        prediction_cache: dict[tuple[float, ...], np.ndarray] = {}
        prediction_lock = threading.Lock()
        model_evaluation_count = 0
        cache_hit_count = 0

        def predicted_for(x: np.ndarray) -> np.ndarray:
            nonlocal model_evaluation_count, cache_hit_count
            key = tuple(round(float(value), 12) for value in np.asarray(x, dtype=float))
            with prediction_lock:
                cached = prediction_cache.get(key)
                if cached is not None:
                    cache_hit_count += 1
                    return cached.copy()
            values, norm, _adjustments = constrained_overrides(dict(zip(allowed, x)))
            trial_angles = calculation_angles if inp.solver_mode == "nrv_original" else angles
            trial = calculate_once(inp, overrides=values, angles=trial_angles)
            predicted = _sample_on_angles(trial_angles, _observable_values(trial, inp), angles) * norm
            if inp.solver_mode == "nrv_original" and trial["solver_meta"]["binary_sha256"] != initial["solver_meta"]["binary_sha256"]:
                raise RuntimeError("OpticMod changed during the fit.")
            with prediction_lock:
                prediction_cache[key] = np.asarray(predicted, dtype=float).copy()
                model_evaluation_count += 1
                native_fit_calls.extend(trial["solver_meta"].get("native_calls", []))
            return np.asarray(predicted, dtype=float)

        def residual(x: np.ndarray) -> np.ndarray:
            predicted = predicted_for(x)
            linear = (predicted - experimental) / sigma
            logarithmic = (
                np.log(np.maximum(predicted, 1e-300)) - np.log(np.maximum(experimental, 1e-300))
            ) / np.maximum(np.log1p(relative_sigma), 0.02)
            linear = np.clip(np.nan_to_num(linear, nan=1e6, posinf=1e6, neginf=-1e6), -1e6, 1e6)
            logarithmic = np.clip(np.nan_to_num(logarithmic, nan=1e6, posinf=1e6, neginf=-1e6), -1e6, 1e6)
            linear_weight = 0.35 if dynamic_range > 30.0 else 0.70
            return np.concatenate((linear_weight * linear, logarithmic))

        def parallel_jacobian(x: np.ndarray) -> np.ndarray:
            x = np.asarray(x, dtype=float)
            base = residual(x)
            jobs: list[tuple[int, np.ndarray, float]] = []
            for index in range(len(x)):
                span = max(float(upper[index] - lower[index]), 1e-9)
                step = max(1e-6, 1e-4 * max(abs(float(x[index])), 1.0), 1e-5 * span)
                if inp.solver_mode == "nrv_original":
                    step = max(step, 0.002 if any(part in allowed[index] for part in ("r0", "radius", "_a")) or allowed[index] == "a" else 0.01)
                direction = 1.0 if x[index] + step <= upper[index] else -1.0
                shifted = x.copy()
                shifted[index] = np.clip(x[index] + direction * step, lower[index] + 1e-12, upper[index] - 1e-12)
                delta = float(shifted[index] - x[index])
                if abs(delta) <= 1e-15:
                    jobs.append((index, shifted, 1.0))
                else:
                    jobs.append((index, shifted, delta))
            if fit_workers > 1 and len(jobs) > 1:
                with ThreadPoolExecutor(max_workers=fit_workers, thread_name_prefix="nrv-fit-jac") as pool:
                    futures = [pool.submit(copy_context().run, residual, job[1]) for job in jobs]
                    shifted_residuals = [future.result() for future in futures]
            else:
                shifted_residuals = [residual(job[1]) for job in jobs]
            columns = []
            for job, shifted_residual in zip(jobs, shifted_residuals):
                delta = job[2]
                columns.append((shifted_residual - base) / delta if abs(delta) > 1e-15 else np.zeros_like(base))
            return np.column_stack(columns)

        tolerance = max(DEFAULT_FIT_TOLERANCE, float(inp.fit_relative_tolerance))
        evaluation_budget = min(50, max(1, int(inp.fit_max_nfev)))

        # A single local least-squares start can stall on oscillatory angular
        # distributions because the numerical Jacobian is almost flat at the
        # initial OMP. Spend a small part of the same evaluation budget on
        # deterministic one-coordinate probes, then optimise from the best
        # physically bounded seed.
        seeds: list[np.ndarray] = [x0.copy()]
        if evaluation_budget >= 8:
            for index in range(len(x0)):
                span = max(float(upper[index] - lower[index]), 0.0)
                if span <= 1e-14:
                    continue
                step = min(0.35 * max(abs(float(x0[index])), 0.1), 0.25 * span)
                for direction in (-1.0, 1.0):
                    seed = x0.copy()
                    seed[index] = np.clip(seed[index] + direction * step, lower[index] + 1e-12, upper[index] - 1e-12)
                    if not any(np.allclose(seed, existing, rtol=0.0, atol=1e-12) for existing in seeds):
                        seeds.append(seed)
                if len(seeds) >= max(3, min(evaluation_budget // 3, 2 * len(x0) + 1)):
                    break

        def evaluate_seed(seed: np.ndarray) -> float:
            try:
                return float(np.mean(np.square(residual(seed))))
            except InterruptedError:
                raise
            except Exception:
                return math.inf

        if fit_workers > 1 and len(seeds) > 1:
            with ThreadPoolExecutor(max_workers=fit_workers, thread_name_prefix="nrv-fit-seed") as pool:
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

        remaining_budget = max(2, evaluation_budget - len(seed_trials))
        fit = solve_curve_fit(
            residual,
            jac=parallel_jacobian,
            x0=best_seed,
            bounds=(lower, upper),
            max_nfev=remaining_budget,
            ftol=tolerance,
            xtol=tolerance,
            gtol=tolerance,
        )
        fit_search = {
            "objective": "hybrid uncertainty-weighted linear and logarithmic residual",
            "dynamic_range": dynamic_range,
            "evaluation_budget": evaluation_budget,
            "seed_evaluations": len(seed_trials),
            "optimizer_budget": remaining_budget,
            "initial_objective": seed_trials[0]["objective"] if seed_trials else None,
            "best_seed_objective": best_seed_score,
            "seed_trials": seed_trials,
            "parallel_workers": fit_workers,
            "cpu_count": cpu_count,
            "model_evaluations": model_evaluation_count,
            "cache_hits": cache_hit_count,
            "jacobian": "parallel bounded finite differences",
        }
        fitted_all = dict(zip(allowed, [float(x) for x in fit.x]))
        fitted_potential, norm_after, final_constraint_adjustments = constrained_overrides(fitted_all)
        after = calculate_once(inp, overrides=fitted_potential, angles=calculation_angles)
        if inp.solver_mode == "nrv_original" and after["solver_meta"]["binary_sha256"] != initial["solver_meta"]["binary_sha256"]:
            raise RuntimeError("OpticMod changed during the fit.")
        predicted_after_all = _observable_values(after, inp) * norm_after
        predicted_after = _sample_on_angles(calculation_angles, predicted_after_all, angles)
        predicted_after_display = _sample_on_angles(calculation_angles, predicted_after_all, display_angles)
        relative_changes: dict[str, float] = {}
        for name, current in fitted_potential.items():
            base = initial_values[name]
            relative_changes[name] = 0.0 if abs(base) <= ZERO_EPS and abs(current) <= ZERO_EPS else (
                float("inf") if abs(base) <= ZERO_EPS else (current - base) / abs(base)
            )
        # Estimate local covariance from the least-squares Jacobian.  This is
        # a linearised diagnostic, not a substitute for a full Bayesian or
        # profile-likelihood analysis, but it exposes poorly constrained and
        # strongly correlated parameter combinations instead of hiding them.
        statistical_diagnostics: dict[str, Any] = {
            "available": False,
            "reason": "Jacobian covariance could not be estimated",
        }
        try:
            jac = np.asarray(fit.jac, dtype=float)
            rank = int(np.linalg.matrix_rank(jac))
            dof = max(1, int(len(fit.fun) - len(allowed)))
            residual_variance = float(2.0 * fit.cost / dof)
            normal = jac.T @ jac
            covariance = np.linalg.pinv(normal, rcond=1e-12) * residual_variance
            variances = np.maximum(np.diag(covariance), 0.0)
            standard_errors = np.sqrt(variances)
            denom = np.outer(standard_errors, standard_errors)
            correlation = np.divide(covariance, denom, out=np.zeros_like(covariance), where=denom > 0)
            condition = float(np.linalg.cond(normal)) if normal.size else math.inf
            confidence = {
                name: [float(fit.x[i] - 1.96 * standard_errors[i]), float(fit.x[i] + 1.96 * standard_errors[i])]
                for i, name in enumerate(allowed)
            }
            bound_hits = {
                name: bool(abs(fit.x[i] - lower[i]) <= 1e-6 * max(1.0, abs(lower[i])) or abs(fit.x[i] - upper[i]) <= 1e-6 * max(1.0, abs(upper[i])))
                for i, name in enumerate(allowed)
            }
            statistical_diagnostics = {
                "available": True,
                "linearised": True,
                "degrees_of_freedom": dof,
                "jacobian_rank": rank,
                "parameter_count": len(allowed),
                "rank_deficient": rank < len(allowed),
                "normal_matrix_condition": condition,
                "ill_conditioned": not math.isfinite(condition) or condition > 1e10,
                "residual_variance": residual_variance,
                "covariance": covariance.tolist(),
                "correlation": correlation.tolist(),
                "standard_errors": {name: float(standard_errors[i]) for i, name in enumerate(allowed)},
                "confidence_95": confidence,
                "bound_hits": bound_hits,
                "parameter_order": allowed,
            }
        except Exception as exc:
            statistical_diagnostics = {"available": False, "reason": str(exc)}

        quality_after = evaluate_fit_quality(
            angles,
            experimental,
            predicted_after,
            errors,
            fitted_parameter_count=len(allowed),
            parameter_changes=relative_changes,
            max_allowed_parameter_change=allowed_parameter_change,
        )
        comparison = compare_fit_quality(
            quality_before, quality_after,
            max_allowed_parameter_change=allowed_parameter_change,
        )
        result["series"]["calculated_after"] = predicted_after_display.round(8).tolist()
        result["curve_diagnostics_after"] = _curve_diagnostics(display_angles, predicted_after_display)
        result["metrics"]["chi2_after"] = chi2(predicted_after)
        result["metrics"]["normalization_after"] = float(norm_after)
        result["metrics"]["chi2_improvement"] = (
            result["metrics"]["chi2_before"] - result["metrics"]["chi2_after"]
            if result["metrics"]["chi2_before"] is not None else None
        )
        result["quality_after"] = quality_after
        result["unit_alignment_audit_after"] = _scale_alignment_audit(
            experimental, predicted_after, unit=observable_audit["comparison_unit"]
        )
        drift_assessment = assess_parameter_drift(
            relative_changes,
            limit_enabled=bool(inp.fit_limit_parameter_drift),
            limit=float(inp.fit_max_relative_change),
        )
        if drift_assessment.get("limit_exceeded"):
            comparison = {
                **comparison,
                "accepted": False,
                "reason": ((comparison.get("reason") + "; ") if comparison.get("reason") else "")
                + "the enabled parameter-drift limit was exceeded",
            }
        result["fit_comparison"] = comparison
        optimizer_usable = bool(
            np.all(np.isfinite(fit.x))
            and np.isfinite(float(fit.cost))
            and np.all(np.isfinite(predicted_after))
        )
        result["fit"] = {
            # Reaching max_nfev is not a numerical failure: SciPy reports
            # success=False even though the best bounded point is finite and
            # may be much better than the start. Keep convergence and
            # usability separate so a 50-step NRV fit is not silently thrown
            # away merely because it used the whole requested budget.
            "fit_engine": inp.fit_engine,
            "success": optimizer_usable,
            "optimizer_converged": bool(fit.success),
            "accepted": bool(optimizer_usable and comparison.get("accepted")),
            "selected_parameters": allowed,
            "selected_physical_parameters": [name for name in allowed if name != "normalization"],
            "nuisance_parameters": [name for name in allowed if name == "normalization"],
            "selected_count": len([name for name in allowed if name != "normalization"]),
            "total_parameter_count": len(allowed),
            "ignored_parameters": ignored_parameters,
            "angle_range_deg": [float(np.min(angles)), float(np.max(angles))] if len(angles) else None,
            "message": str(fit.message),
            "nfev": int(fit.nfev),
            "total_evaluations": int(model_evaluation_count),
            "parallel_workers": int(fit_workers),
            "prediction_cache_hits": int(cache_hit_count),
            "search": fit_search,
            "maximum_steps": min(50, int(inp.fit_max_nfev)),
            "stop_relative": tolerance,
            "parameter_drift_limit_enabled": bool(inp.fit_limit_parameter_drift),
            "maximum_relative_change": float(inp.fit_max_relative_change),
            "bounds": {name: [float(bounds[name][0]), float(bounds[name][1])] for name in allowed},
            "parameters": ({**fitted_potential, "normalization": float(norm_after)} if inp.fit_profile_normalization else dict(fitted_potential)),
            "normalization_diagnostics": {
                **normalization_profile,
                "fitted_scale": float(norm_after),
                "scale_ratio_to_input": float(norm_after) / max(normalization, 1e-30),
                "large_scale_correction": not (0.2 <= float(norm_after) / max(normalization, 1e-30) <= 5.0),
                "interpretation": "A large nuisance scale suggests an observable-unit or dataset-normalisation mismatch; shape parameters remain fitted independently.",
            },
            "parameter_relative_changes": relative_changes,
            "parameter_drift_assessment": drift_assessment,
            "physical_policy": physical_policy.as_dict(),
            "constraint_adjustments": final_constraint_adjustments,
            "quality_decision": comparison,
            "statistical_diagnostics": statistical_diagnostics,
        }
        if inp.solver_mode == "nrv_original":
            result["fit"]["native_trials"] = native_fit_calls
        result["potential_after"] = _serialize_potential(after["potential"])
        result["solver_meta_after"] = after["solver_meta"]
        if "polarization" in after.get("native_curves", {}):
            result["series"]["polarization_after"] = _sample_on_angles(
                calculation_angles, after["native_curves"]["polarization"], display_angles
            ).tolist()
        result["integral_cross_sections_after"] = after["integral_cross_sections"]
        validation_view = dict(result)
        validation_view["input"] = {**result.get("input", {}), **fitted_potential}
        validation_view["potential"] = result["potential_after"]
        validation_view["solver_meta"] = result["solver_meta_after"]
        validation_view["integral_cross_sections"] = result["integral_cross_sections_after"]
        validation_view["curve_diagnostics"] = result.get("curve_diagnostics_after") or {}
        result["validation_after"] = validate_optical_result(validation_view)
        physical_parameters = {**result.get("input", {}), **fitted_potential}
        physical_assessment = assess_physical_result(
            policy=physical_policy,
            parameters=physical_parameters,
            validation=result["validation_after"],
        )
        physical_assessment["enforced"] = bool(inp.fit_enforce_physical_bounds)
        result["fit"]["physical_assessment"] = physical_assessment
        if inp.fit_enforce_physical_bounds and not physical_assessment.get("ok", True):
            result["fit_comparison"] = {
                **(result.get("fit_comparison") or {}),
                "accepted": False,
                "reason": (((result.get("fit_comparison") or {}).get("reason") + "; ") if (result.get("fit_comparison") or {}).get("reason") else "")
                + "the fitted parameters violate the selected physical protocol",
            }
            result["fit"]["accepted"] = False
            result["fit"]["quality_decision"] = result["fit_comparison"]
    elif inp.fit and experimental is not None and not comparison_ready:
        result["fit"] = {
            "success": False,
            "accepted": False,
            "message": observable_audit["warning"],
            "observable_audit": observable_audit,
        }
    elif inp.fit and experimental is None:
        result["fit"] = {"success": False, "accepted": False, "message": "Experimental DatasetFrame points are required for fitting."}

    return result

