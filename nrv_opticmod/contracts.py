from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Nucleus(Contract):
    z: int = Field(ge=0, le=118)
    a: int = Field(ge=1, le=350)
    radius_r0: float = Field(1.2, gt=0, le=3)
    inertia: float = 1
    deformation: float = 0

    @model_validator(mode="after")
    def physical(self):
        if self.z > self.a:
            raise ValueError("Z cannot exceed A")
        if self.z == 0 and self.a != 1:
            raise ValueError("Only a neutron is supported at Z=0")
        return self


class CollisionSystem(Contract):
    projectile: Nucleus
    target: Nucleus
    energy_mev: float = Field(72, gt=0, le=100000)
    energy_frame: Literal["lab", "cm", "per_nucleon"] = "lab"


class WoodsSaxon(Contract):
    depth_mev: float = Field(
        0, ge=-1000, le=1000, description="Signed value passed unchanged to the original input"
    )
    r0_fm: float = Field(1.2, gt=0, le=3)
    a_fm: float = Field(0.65, gt=0, le=3)


class PotentialSpecification(Contract):
    real_form: Literal["volume", "surface", "superposition", "proximity", "folding"] = "volume"
    imaginary_form: Literal["volume", "surface", "superposition"] = "volume"
    real_volume: WoodsSaxon = Field(default_factory=lambda: WoodsSaxon(depth_mev=-100))
    real_surface: WoodsSaxon = Field(default_factory=WoodsSaxon)
    imaginary_volume: WoodsSaxon = Field(default_factory=lambda: WoodsSaxon(depth_mev=-10))
    imaginary_surface: WoodsSaxon = Field(default_factory=WoodsSaxon)
    proximity_b_fm: float = Field(1, gt=0, le=5)
    coulomb_r0_fm: float = Field(1.2, ge=0, le=3)
    spin2: Literal[0, 1] = 0
    spin_orbit_real_mev: float = Field(0, ge=-1000, le=1000)
    spin_orbit_imag_mev: float = Field(0, ge=-1000, le=1000)
    spin_orbit_r0_fm: float = Field(1.2, gt=0, le=3)
    spin_orbit_a_fm: float = Field(0.65, gt=0, le=3)


class NumericalSettings(Contract):
    rmax_fm: float = Field(28, gt=0, le=500)
    radial_step_fm: float = Field(0.06, gt=0, le=2)
    lmax: int = Field(80, ge=0, le=499)
    lcut: int = Field(0, ge=0, le=499)
    theta_min_deg: float = Field(1, gt=0, le=180)
    theta_max_deg: float = Field(179, gt=0, le=180)
    theta_step_deg: float = Field(1, ge=0.01, le=30)
    b_min_fm: float = Field(0, ge=0)
    b_max_fm: float = Field(20, ge=0)
    b_count: int = Field(100, ge=1, le=10000)

    @model_validator(mode="after")
    def grid(self):
        if self.lcut > self.lmax:
            raise ValueError("LCUT exceeds LMAX")
        if self.theta_max_deg <= self.theta_min_deg:
            raise ValueError("The angular interval must increase")
        if (self.theta_max_deg - self.theta_min_deg) / self.theta_step_deg > 20000:
            raise ValueError("Angular grid exceeds 20000 intervals")
        if self.radial_step_fm >= self.rmax_fm:
            raise ValueError("Radial step exceeds RMAX")
        return self


class ExperimentalPoint(Contract):
    angle_deg: float = Field(ge=0, le=180)
    value: float = Field(ge=0)
    error_percent: float = Field(gt=0, le=100000)


class ExperimentalDataset(Contract):
    energy_frame: Literal["lab", "cm"] = "lab"
    energy_mev: float = Field(gt=0)
    angle_frame: Literal["lab", "cm"] = "cm"
    observable: Literal["absolute_mb_sr", "ratio_to_rutherford"] = "absolute_mb_sr"
    points: list[ExperimentalPoint] = Field(min_length=1, max_length=999)


class Density(Contract):
    type: Literal[0, 1, 2, 3] = 0
    radius_fm: float = Field(2, gt=0, le=20)
    diffuseness_fm: float = Field(0.5, gt=0, le=6)
    w: float = Field(0, ge=-5, le=5)


class Folding(Contract):
    projectile_neutron: Density = Field(default_factory=Density)
    projectile_proton: Density = Field(default_factory=Density)
    target_neutron: Density = Field(default_factory=lambda: Density(radius_fm=3))
    target_proton: Density = Field(default_factory=lambda: Density(radius_fm=3))
    nr: float = Field(1, ge=0, le=10)
    imaginary_from_folding: bool = False
    ni: float = Field(0.1, ge=0, le=10)
    v1: float = 7999
    r1: float = Field(0.25, gt=0)
    v2: float = -2134
    r2: float = Field(0.4, gt=0)
    energy_factor: float = 0.002
    j_exchange: float = -276
    c: float = 0.2845
    alpha: float = 3.6391
    beta: float = 2.9605
    gamma: float = 0


class LegacyFit(Contract):
    parameter_codes: list[int] = Field(min_length=1, max_length=5)
    max_steps: int = Field(100, ge=1, le=10000)
    accuracy: float = Field(0.001, gt=0, le=1)

    @model_validator(mode="after")
    def codes(self):
        if len(set(self.parameter_codes)) != len(self.parameter_codes) or any(
            type(c) is not int or not 1 <= c <= 17 for c in self.parameter_codes
        ):
            raise ValueError("Native FIT codes must be unique integers 1..17")
        return self


class Wavefunctions(Contract):
    partial_l: list[int] = Field(default_factory=list, max_length=32)
    spatial_3d: bool = False


class OriginalRequest(Contract):
    schema_version: Literal["1.0"] = "1.0"
    backend_id: Literal["nrv_original"] = "nrv_original"
    system: CollisionSystem = Field(
        default_factory=lambda: CollisionSystem(projectile=Nucleus(z=2, a=3), target=Nucleus(z=6, a=14))
    )
    potential: PotentialSpecification = Field(default_factory=PotentialSpecification)
    numerical_settings: NumericalSettings = Field(default_factory=NumericalSettings)
    experiment: ExperimentalDataset | None = None
    fit_mode: Literal["forward", "legacy"] = "forward"
    folding: Folding | None = None
    legacy_fit: LegacyFit | None = None
    wavefunctions: Wavefunctions = Field(default_factory=Wavefunctions)

    @model_validator(mode="after")
    def modes(self):
        folding = self.potential.real_form == "folding"
        if folding != (self.folding is not None):
            raise ValueError("Folding settings required exactly for folding potential")
        if (self.fit_mode == "legacy") != (self.legacy_fit is not None):
            raise ValueError("Legacy mode requires explicit legacy_fit settings")
        if self.fit_mode == "legacy":
            if folding or self.potential.real_form == "proximity":
                raise ValueError("Legacy fit supports Woods-Saxon potentials only")
            if not self.experiment:
                raise ValueError("Legacy fit requires experimental data")
            for code in self.legacy_fit.parameter_codes:
                if code <= 3 and self.potential.real_form not in {"volume", "superposition"}:
                    raise ValueError("Real volume fit code requires volume component")
                if 4 <= code <= 6 and self.potential.real_form not in {"surface", "superposition"}:
                    raise ValueError("Real surface fit code requires surface component")
                if 7 <= code <= 9 and self.potential.imaginary_form not in {"volume", "superposition"}:
                    raise ValueError("Imaginary volume fit code requires volume component")
                if 10 <= code <= 12 and self.potential.imaginary_form not in {"surface", "superposition"}:
                    raise ValueError("Imaginary surface fit code requires surface component")
                if 13 <= code <= 16 and not self.potential.spin2:
                    raise ValueError("SO fit code requires spin 1/2")
                if code == 17 and not self.system.projectile.z * self.system.target.z:
                    raise ValueError("Coulomb fit code requires charged nuclei")
            if self.wavefunctions.partial_l or self.wavefunctions.spatial_3d:
                raise ValueError("Request wavefunctions in a separate forward calculation after legacy fit")
        if len(set(self.wavefunctions.partial_l)) != len(self.wavefunctions.partial_l) or any(
            l < 0 or l > self.numerical_settings.lmax for l in self.wavefunctions.partial_l
        ):
            raise ValueError("Partial L must be unique and within 0..LMAX")
        if (self.wavefunctions.partial_l or self.wavefunctions.spatial_3d) and self.potential.spin2 != 0:
            raise ValueError("Wavefunction reader currently supports spin zero, as original 3D reader")
        if folding and self.numerical_settings.lcut:
            raise ValueError("OpticMod2 contract has no LCUT field")
        return self
