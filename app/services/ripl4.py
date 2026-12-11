from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from app.config import STORAGE_ROOT
from app.services.nuclear_utils import Nucleus, parse_nucleus

RIPL_ROOT = STORAGE_ROOT / "external" / "ripl4"
INDEX_PATH = RIPL_ROOT / "om-index.txt"
PARAMETERS_PATH = RIPL_ROOT / "om-parameter-u.dat"
DEFORMATIONS_PATH = RIPL_ROOT / "om-deformations.dat"
SOURCE_PATH = RIPL_ROOT / "source.json"
REGISTRY_CACHE = RIPL_ROOT / "registry-cache.json"

INDEX_URL = "https://raw.githubusercontent.com/IAEA-NDS/RIPL-4/refs/heads/main/optical/om-data/om-index.txt"
PARAMETERS_URL = (
    "https://raw.githubusercontent.com/IAEA-NDS/RIPL-4/refs/heads/main/optical/om-data/om-parameter-u.dat"
)
DEFORMATION_URLS = (
    "https://raw.githubusercontent.com/IAEA-NDS/RIPL-4/refs/heads/main/optical/om-data/om-deformations.dat",
    "https://www-nds.iaea.org/RIPL-2/optical/om-deformations.dat",
)

INDEX_RE = re.compile(
    r"^\s*(?P<library_id>\d+)\s+"
    r"(?P<projectile>\S+)\s+"
    r"(?P<model>spher\.|CC\s+\S+)\s+"
    r"(?P<dispersive>yes|no)\s+"
    r"(?P<relativistic>yes|no)\s+"
    r"(?P<z_min>\d+)\s*-\s*(?P<z_max>\d+)\s+"
    r"(?P<a_min>\d+)\s*-\s*(?P<a_max>\d+)\s+"
    r"(?P<e_min>[+\-.\d]+)\s*-\s*(?P<e_max>[+\-.\d]+)\s+"
    r"(?P<reference_no>\d+)\s+(?P<author>.+?)\s*$",
    re.I,
)

COMPONENT_NAMES = (
    "real_volume",
    "imag_volume",
    "real_surface",
    "imag_surface",
    "real_spin_orbit",
    "imag_spin_orbit",
)

PROJECTILE_ALIASES = {
    "n": "n",
    "p": "p",
    "d": "d",
    "t": "t",
    "a": "alpha",
    "alpha": "alpha",
    "he3": "He-3",
    "3he": "He-3",
}


class RIPL4Error(RuntimeError):
    pass


@dataclass
class NumericCursor:
    tokens: list[str]
    pos: int = 0

    def take_float(self) -> float:
        if self.pos >= len(self.tokens):
            raise RIPL4Error("Unexpected end of RIPL-4 record")
        token = self.tokens[self.pos]
        self.pos += 1
        return _fortran_float(token)

    def take_int(self) -> int:
        return int(round(self.take_float()))

    def take_floats(self, count: int) -> list[float]:
        return [self.take_float() for _ in range(count)]

    def take_ints(self, count: int) -> list[int]:
        return [self.take_int() for _ in range(count)]


def _fortran_float(token: str) -> float:
    text = token.strip().replace("D", "E").replace("d", "E")
    if "E" not in text.upper() and "." in text:
        match = re.fullmatch(r"([+-]?(?:\d+\.\d*|\.\d+))([+-]\d+)", text)
        if match:
            text = f"{match.group(1)}E{match.group(2)}"
    return float(text)


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _projectile_key(value: str) -> str:
    low = str(value).strip().lower().replace("-", "")
    return PROJECTILE_ALIASES.get(low, value.strip())


def _projectile_matches(index_projectile: str, projectile: Nucleus) -> bool:
    """В RIPL один и тот же снаряд может быть записан символом частицы или обозначением изотопа"""
    expected = _projectile_key(index_projectile)
    parsed = parse_nucleus(expected)
    if parsed is None:
        return False
    return parsed.z == projectile.z and parsed.a == projectile.a


def parse_index(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in text.replace("\r", "").splitlines():
        match = INDEX_RE.match(line)
        if not match:
            continue
        item = match.groupdict()
        records.append(
            {
                "library_id": int(item["library_id"]),
                "projectile": _projectile_key(item["projectile"]),
                "model": item["model"].replace("  ", " "),
                "dispersive": item["dispersive"].lower() == "yes",
                "relativistic": item["relativistic"].lower() == "yes",
                "z_min": int(item["z_min"]),
                "z_max": int(item["z_max"]),
                "a_min": int(item["a_min"]),
                "a_max": int(item["a_max"]),
                "energy_min_mev": float(item["e_min"]),
                "energy_max_mev": float(item["e_max"]),
                "reference_no": int(item["reference_no"]),
                "first_author": item["author"].strip(),
            }
        )
    return records


def _parse_parameter_block(block: str) -> dict[str, Any]:
    lines = block.replace("\r", "").splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if len(lines) < 8:
        raise RIPL4Error("Short RIPL-4 parameter block")

    library_id = int(lines[0].split()[0])
    author = lines[1].strip()
    reference = lines[2].strip()
    summary = " ".join(line.strip() for line in lines[3:7] if line.strip())
    cursor = NumericCursor(" ".join(lines[7:]).split())

    energy_min_mev, energy_max_mev = cursor.take_floats(2)
    z_min, z_max = cursor.take_ints(2)
    a_min, a_max = cursor.take_ints(2)
    model, projectile_z, projectile_a, relativistic_mode, dispersion_mode = cursor.take_ints(5)

    components: dict[str, dict[str, Any]] = {}
    for name in COMPONENT_NAMES:
        jrange = cursor.take_int()
        ranges: list[dict[str, Any]] = []
        for _ in range(abs(jrange)):
            ranges.append(
                {
                    "energy_max_mev": cursor.take_float(),
                    "radius_coefficients": cursor.take_floats(13),
                    "diffuseness_coefficients": cursor.take_floats(13),
                    "strength_coefficients": cursor.take_floats(25),
                }
            )
        components[name] = {
            "jrange": jrange,
            "input_kind": "strength" if jrange >= 0 else "volume_integral",
            "ranges": ranges,
        }

    coulomb_ranges = cursor.take_int()
    coulomb: list[dict[str, Any]] = []
    for _ in range(abs(coulomb_ranges)):
        values = cursor.take_floats(8)
        coulomb.append(
            {
                "energy_max_mev": values[0],
                "r0_a_minus_1_3": values[1],
                "r0": values[2],
                "r0_a_minus_2_3": values[3],
                "r0_a_minus_5_3": values[4],
                "nonlocality_beta": values[5],
                "diffuseness": values[6],
                "r0_linear_a": values[7],
            }
        )

    return {
        "library_id": library_id,
        "author": author,
        "reference": reference,
        "summary": summary,
        "energy_min_mev": energy_min_mev,
        "energy_max_mev": energy_max_mev,
        "z_min": z_min,
        "z_max": z_max,
        "a_min": a_min,
        "a_max": a_max,
        "model_code": model,
        "projectile_z": projectile_z,
        "projectile_a": projectile_a,
        "relativistic_mode": relativistic_mode,
        "dispersion_mode": dispersion_mode,
        "components": components,
        "coulomb_ranges": coulomb,
    }


def parse_parameter_library(text: str) -> dict[int, dict[str, Any]]:
    blocks = re.split(r"^\+{20,}\s*$", text.replace("\r", ""), flags=re.M)
    records: dict[int, dict[str, Any]] = {}
    for block in blocks:
        if not block.strip():
            continue
        record = _parse_parameter_block(block)
        records[int(record["library_id"])] = record
    return records


def parse_deformation_library(text: str) -> list[dict[str, Any]]:
    """Формат уровней деформации RIPL - 2i4,1x,a2,1x,f10.6,1x,f4.1,i3,i2,1x,f10.6,2x,a13
    На некоторых зеркалах пробелы сжаты, поэтому нужен и разбор по разделителям
    """
    rows: list[dict[str, Any]] = []
    for raw in text.replace("\r", "").splitlines():
        if not raw.strip() or raw.lstrip().startswith(("#", "!", "*")):
            continue
        try:
            z = int(raw[0:4])
            a = int(raw[4:8])
            symbol = raw[9:11].strip()
            excitation = float(raw[12:22])
            spin = float(raw[23:27])
            parity = int(raw[27:30])
            multipolarity = int(raw[30:32])
            beta = float(raw[33:43])
            reference = raw[45:58].strip()
        except ValueError:
            parts = raw.split()
            if len(parts) < 8:
                continue
            try:
                z, a = int(parts[0]), int(parts[1])
                symbol, excitation, spin = parts[2], float(parts[3]), float(parts[4])
                parity, multipolarity, beta = int(parts[5]), int(parts[6]), float(parts[7])
                reference = " ".join(parts[8:])
            except ValueError:
                continue
        if z < 0 or a <= 0 or a < z or not math.isfinite(beta):
            continue
        rows.append(
            {
                "z": z,
                "a": a,
                "symbol": symbol,
                "excitation_mev": excitation,
                "spin": spin,
                "parity": parity,
                "multipolarity": multipolarity,
                "beta": beta,
                "reference": reference,
                "solver_requirement": "coupled_channels",
                "supported_by_builtin_spherical_solver": False,
            }
        )
    return rows


def _select_range(component: dict[str, Any], energy_mev: float) -> dict[str, Any] | None:
    ranges = component.get("ranges") or []
    if not ranges:
        return None
    for item in ranges:
        if energy_mev <= float(item["energy_max_mev"]) + 1e-9:
            return item
    return ranges[-1]


def _choose_coulomb_range(ranges: list[dict[str, Any]], energy_mev: float) -> dict[str, Any] | None:
    if not ranges:
        return None
    for item in ranges:
        if energy_mev <= float(item["energy_max_mev"]) + 1e-9:
            return item
    return ranges[-1]


def _fermi_energy(coefficients: list[float], target: Nucleus, projectile: Nucleus) -> tuple[float, bool]:
    if coefficients[17]:
        return coefficients[17] + coefficients[18] * target.a, False
    from app.services.mass_table import lookup_mass
    from app.services.nuclear_utils import SYMBOL_BY_Z

    lower = SYMBOL_BY_Z.get(target.z - projectile.z)
    upper = SYMBOL_BY_Z.get(target.z + projectile.z)
    if lower and upper:
        neighbours = (
            lookup_mass(f"{lower}-{target.a - projectile.a}"),
            lookup_mass(f"{upper}-{target.a + projectile.a}"),
            lookup_mass(projectile),
        )
        if all(row is not None and row.mass_excess_kev is not None for row in neighbours):
            before, after, added = (row.mass_excess_kev for row in neighbours)
            return round((after - before - 2 * added) / 2000, 4), False
    return -8.0, True


def _radius_value(coeff: list[float], *, a: int, eta: float, energy_mev: float, fermi_energy: float) -> float:
    a_float = float(max(a, 1))
    if abs(coeff[12]) < 1e-15:
        factor = (
            abs(coeff[0])
            + coeff[2] * eta
            + coeff[3] / a_float
            + coeff[4] / math.sqrt(a_float)
            + coeff[5] * a_float ** (2.0 / 3.0)
            + coeff[6] * a_float
            + coeff[7] * a_float**2
            + coeff[8] * a_float**3
            + coeff[9] * a_float ** (1.0 / 3.0)
            + coeff[10] * a_float ** (-1.0 / 3.0)
            + coeff[1] * energy_mev
            + coeff[11] * energy_mev**2
        )
        return factor * a_float ** (1.0 / 3.0)

    delta = energy_mev - fermi_energy
    power = max(1, int(round(abs(coeff[6]))))
    denominator_scale = coeff[4] + coeff[5] * a_float
    fraction = abs(delta) ** power / max(abs(delta) ** power + abs(denominator_scale) ** power, 1e-12)
    factor = (abs(coeff[0]) + coeff[1] * a_float) * (1.0 - (coeff[2] + coeff[3] * a_float) * fraction)
    return factor * a_float ** (1.0 / 3.0)


def _diffuseness_value(coeff: list[float], *, a: int, eta: float, energy_mev: float) -> float:
    af = float(max(a, 1))
    return (
        abs(coeff[0])
        + coeff[1] * energy_mev
        + coeff[2] * eta
        + coeff[3] / af
        + coeff[4] / math.sqrt(af)
        + coeff[5] * af ** (2.0 / 3.0)
        + coeff[6] * af
        + coeff[7] * af**2
        + coeff[8] * af**3
        + coeff[9] * af ** (1.0 / 3.0)
        + coeff[10] * af ** (-1.0 / 3.0)
        + coeff[11] * energy_mev
    )


def _standard_strength(
    coefficients: list[float],
    *,
    a: int,
    z: int,
    eta: float,
    energy_mev: float,
    coulomb_radius: float,
) -> float:
    af = float(max(a, 1))
    ecoul1 = 0.4 * z / af ** (1.0 / 3.0)
    ecoul2 = 1.73 * z / max(coulomb_radius, 1e-9)
    shifted_energy = energy_mev - coefficients[24] * z / af ** (1.0 / 3.0)
    e = max(shifted_energy, 1e-9)
    return (
        coefficients[0]
        + coefficients[6] * eta
        + coefficients[7] * ecoul1
        + coefficients[8] * af
        + coefficients[9] * af ** (1.0 / 3.0)
        + coefficients[10] * af ** (-2.0 / 3.0)
        + coefficients[11] * ecoul2
        + (coefficients[1] + coefficients[12] * eta + coefficients[13] * af) * e
        + coefficients[2] * e**2
        + coefficients[3] * e**3
        + coefficients[5] * math.sqrt(e)
        + (coefficients[4] + coefficients[14] * eta + coefficients[15] * e) * math.log(e)
        + coefficients[16] * ecoul1 / e**2
    )


def _nonlocal_depth(energy: float, alpha: float, beta: float, gamma: float, mu: float) -> float:
    # Итерация Perey-Buck по функции Vhf из кода МАГАТЭ
    from app.services.optical_model import HBARC

    reduced = mu / HBARC**2
    linear = -0.5 * beta**2 * reduced
    quadratic = 4 * (gamma * reduced) ** 2
    potential = -45.0
    for _ in range(10000):
        effective = energy - potential
        exponent = linear * effective + quadratic * effective**2
        if not math.isfinite(exponent) or exponent > 700:
            break
        value = alpha * math.exp(exponent)
        if abs(value - potential) <= 0.0001:
            return -value
        potential = value
    raise RIPL4Error("The implicit nonlocal potential did not converge.")


def _extended_strength(
    component_name: str,
    c: list[float],
    *,
    target: Nucleus,
    projectile: Nucleus,
    energy_mev: float,
    coulomb_radius: float,
    fermi_energy: float,
) -> float:
    # Порядок дополнительных коэффициентов зависит от компоненты потенциала, см. bcoget в om_retrieve_final.f
    flag = int(c[23])
    a, z = target.a, target.z
    eta = (target.n - z) / a
    shift = c[24] * z / a ** (1 / 3) if projectile.z == 1 and c[24] > 0 else 0
    reference = (c[19] or fermi_energy) if component_name in {"imag_volume", "imag_surface"} else fermi_energy
    delta = energy_mev - reference - shift
    coulomb = 1.73 * z / max(coulomb_radius, 1e-9)

    if flag not in {1, 2, 3}:
        raise RIPL4Error(f"Unsupported extended strength form {flag}.")
    if component_name in {"real_volume", "real_spin_orbit"} and flag == 2:
        from app.services.optical_model import AMU_MEV

        amplitude = c[0] + c[1] * a + c[7] * eta if component_name == "real_volume" else c[0]
        beta, gamma = (c[2] + c[3] * a, c[4] + c[5] * a)
        mu = projectile.a * a / (projectile.a + a) * AMU_MEV
        depth = _nonlocal_depth(energy_mev - shift, amplitude, beta, gamma, mu)
        return depth + (c[8] * coulomb if component_name == "real_volume" else 0)
    if component_name == "real_spin_orbit":
        return (c[9] + c[10] * a) * math.exp(-c[11] * delta)
    if component_name == "real_volume":
        amplitude = c[0] + c[1] * a + c[7] * eta
        if flag == 3:
            return amplitude - (c[2] + c[3] * eta) * delta
        scale = c[13] + c[14] * a
        if c[19] and scale + c[15]:
            amplitude += c[19] * eta / (scale + c[15])
        scale = scale if scale + c[15] else 1.0
        linear, quadratic, cubic = c[2] + c[3] * a, c[4] + c[5] * a, c[6]
        derivative = linear - 2 * quadratic * delta + 3 * cubic * delta**2
        exponential = c[15] * math.exp(-c[16] * delta) if c[15] else 0
        return (
            amplitude * (scale - linear * delta + quadratic * delta**2 - cubic * delta**3 + exponential)
            + c[8] * coulomb * amplitude * (derivative + c[16] * exponential)
            + (c[9] + c[10] * a) * math.exp(-c[11] * delta)
        )

    power = int(c[12])
    if component_name == "imag_volume":
        amplitude, width = c[0] + c[1] * a + c[7] * eta, c[2] + c[3] * a + c[7] * eta
    elif component_name == "imag_spin_orbit":
        amplitude, width = c[0], c[2]
    elif component_name == "imag_surface":
        amplitude = c[0] + c[7] * eta + c[6] * a + c[8] * a ** (-1 / 3)
        slope = c[1] + c[9] * a
        if c[2] and c[4]:
            slope += c[2] / (1 + math.exp((a - c[3]) / c[4]))
        amplitude *= math.exp(-slope * delta ** max(1, round(c[11])))
        width = c[5] + c[10] * a
    else:
        raise RIPL4Error(f"Extended strength is unavailable for {component_name}.")
    denominator = delta**power + width**power
    return amplitude * delta**power / denominator if denominator else 0.0


def _component_values(
    record: dict[str, Any],
    component_name: str,
    *,
    target: Nucleus,
    projectile: Nucleus,
    energy_mev: float,
    coulomb_radius: float,
) -> dict[str, Any] | None:
    component = record["components"][component_name]
    if component["jrange"] == 0:
        return None
    if component["jrange"] < 0:
        raise RIPL4Error(f"{component_name} is specified as a volume integral, not a potential strength")
    selected = _select_range(component, energy_mev)
    if not selected:
        return None

    eta = (target.n - target.z) / max(target.a, 1)
    fermi_energy, approximate_fermi = _fermi_energy(selected["strength_coefficients"], target, projectile)
    radius = _radius_value(
        selected["radius_coefficients"],
        a=target.a,
        eta=eta,
        energy_mev=energy_mev,
        fermi_energy=fermi_energy,
    )
    diffuseness = _diffuseness_value(
        selected["diffuseness_coefficients"],
        a=target.a,
        eta=eta,
        energy_mev=energy_mev,
    )
    coefficients = selected["strength_coefficients"]
    if int(round(coefficients[23])) != 0:
        strength = _extended_strength(
            component_name,
            coefficients,
            target=target,
            projectile=projectile,
            energy_mev=energy_mev,
            coulomb_radius=coulomb_radius,
            fermi_energy=fermi_energy,
        )
        warnings = []
    else:
        strength = _standard_strength(
            coefficients,
            a=target.a,
            z=target.z,
            eta=eta,
            energy_mev=energy_mev,
            coulomb_radius=coulomb_radius,
        )
        warnings = []
    if approximate_fermi and int(round(coefficients[23])) != 0:
        warnings.append("Fermi energy was not stored; -8 MeV adapter value was used")

    geometry_denominator = projectile.a ** (1.0 / 3.0) + target.a ** (1.0 / 3.0)
    return {
        "strength_mev": float(strength),
        "radius_fm": float(radius),
        "r0_for_nrv": float(radius / max(geometry_denominator, 1e-12)),
        "diffuseness_fm": float(abs(diffuseness)),
        "energy_range_max_mev": selected["energy_max_mev"],
        "warnings": warnings,
    }


def _coulomb_radius(
    record: dict[str, Any], target: Nucleus, projectile: Nucleus, energy_mev: float
) -> tuple[float, float]:
    selected = _choose_coulomb_range(record.get("coulomb_ranges") or [], energy_mev)
    denominator = projectile.a ** (1.0 / 3.0) + target.a ** (1.0 / 3.0)
    if not selected:
        radius = 1.25 * target.a ** (1.0 / 3.0)
        return radius, radius / denominator
    af = float(target.a)
    radius = (
        selected["r0_a_minus_1_3"] * af ** (-1.0 / 3.0)
        + selected["r0"]
        + selected["r0_a_minus_2_3"] * af ** (-2.0 / 3.0)
        + selected["r0_a_minus_5_3"] * af ** (-5.0 / 3.0)
        + selected["r0_linear_a"] * af
    ) * af ** (1.0 / 3.0)
    if radius <= 0:
        radius = 1.25 * af ** (1.0 / 3.0)
    return radius, radius / max(denominator, 1e-12)


def parameter_status(record: dict[str, Any]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if record["model_code"] != 0:
        return "external_solver_only", [
            "Coupled-channel/deformed record requires OPTMAN or another CC solver"
        ]
    if any(component["jrange"] < 0 for component in record["components"].values()):
        return "unsupported", ["At least one component is specified by volume integral"]
    if record["dispersion_mode"] not in {0}:
        reasons.append("Dispersion contribution is not fully reconstructed in the NRV adapter")
    if record["relativistic_mode"] not in {0}:
        reasons.append("RIPL relativistic correction is represented only by current NRV kinematics")
    if reasons:
        return "adapted", reasons
    return "native", []


def evaluate_record(
    record: dict[str, Any], *, projectile: Nucleus, target: Nucleus, energy_mev: float
) -> dict[str, Any]:
    status, status_reasons = parameter_status(record)
    if status in {"external_solver_only", "unsupported"}:
        raise RIPL4Error("; ".join(status_reasons))

    coulomb_radius, coulomb_r0 = _coulomb_radius(record, target, projectile, energy_mev)
    evaluated: dict[str, Any] = {}
    warnings = list(status_reasons)
    for name in COMPONENT_NAMES:
        try:
            value = _component_values(
                record,
                name,
                target=target,
                projectile=projectile,
                energy_mev=energy_mev,
                coulomb_radius=coulomb_radius,
            )
        except ArithmeticError as exc:
            raise RIPL4Error(f"The {name} expression is not finite at {energy_mev:g} MeV.") from exc
        if value and not all(
            math.isfinite(value[key]) for key in ("strength_mev", "radius_fm", "diffuseness_fm")
        ):
            raise RIPL4Error(f"The {name} expression is not finite at {energy_mev:g} MeV.")
        evaluated[name] = value
        if value:
            warnings.extend(value.get("warnings") or [])

    real_volume = evaluated.get("real_volume")
    if not real_volume:
        raise RIPL4Error("RIPL record does not define a real volume term")

    imag_volume = evaluated.get("imag_volume")
    real_surface = evaluated.get("real_surface")
    imag_surface = evaluated.get("imag_surface")
    real_so = evaluated.get("real_spin_orbit")
    imag_so = evaluated.get("imag_spin_orbit")
    spin_geometry = real_so or imag_so or real_volume
    if real_so and imag_so:
        if (
            abs(float(real_so["r0_for_nrv"]) - float(imag_so["r0_for_nrv"])) > 1e-6
            or abs(float(real_so["diffuseness_fm"]) - float(imag_so["diffuseness_fm"])) > 1e-6
        ):
            warnings.append(
                "RIPL-4 defines different real/imaginary spin-orbit geometries; "
                "the NRV four-parameter form uses the real geometry as shared r0/a."
            )

    if projectile.normalized in {"n", "p", "t", "He-3"}:
        projectile_spin = 0.5
    elif projectile.normalized in {"d", "alpha"} or (projectile.z % 2 == 0 and projectile.n % 2 == 0):
        projectile_spin = 0.0
    elif projectile.a % 2 == 1:
        projectile_spin = 0.5
    else:
        projectile_spin = 0.0

    real_form = "superposition" if real_surface else "volume"
    imaginary_form = (
        "superposition" if (imag_volume and imag_surface) else "surface" if imag_surface else "volume"
    )
    payload = {
        "potential_mode": "woods_saxon",
        "real_form": real_form,
        "imaginary_form": imaginary_form,
        "projectile_spin": projectile_spin,
        "v0": abs(real_volume["strength_mev"]),
        "w0": abs(imag_volume["strength_mev"]) if imag_volume else 0.0,
        "r0": real_volume["r0_for_nrv"],
        "a": real_volume["diffuseness_fm"],
        "surface_v0": abs(real_surface["strength_mev"]) if real_surface else 0.0,
        "surface_w0": abs(imag_surface["strength_mev"]) if imag_surface else 0.0,
        "surface_r0": (real_surface or imag_surface or real_volume)["r0_for_nrv"],
        "surface_a": (real_surface or imag_surface or real_volume)["diffuseness_fm"],
        "surface_real_r0": (real_surface or real_volume)["r0_for_nrv"],
        "surface_real_a": (real_surface or real_volume)["diffuseness_fm"],
        "surface_imag_r0": (imag_surface or real_surface or real_volume)["r0_for_nrv"],
        "surface_imag_a": (imag_surface or real_surface or real_volume)["diffuseness_fm"],
        "spin_orbit_v0": abs(real_so["strength_mev"]) if real_so else 0.0,
        "spin_orbit_w0": imag_so["strength_mev"] if imag_so else 0.0,
        "spin_orbit_r0": spin_geometry["r0_for_nrv"],
        "spin_orbit_a": spin_geometry["diffuseness_fm"],
        "spin_orbit_real_r0": spin_geometry["r0_for_nrv"],
        "spin_orbit_real_a": spin_geometry["diffuseness_fm"],
        "coulomb_r0": coulomb_r0,
        "projectile_coulomb_r0": coulomb_r0,
        "target_coulomb_r0": coulomb_r0,
        "spin_orbit_mode": "j_split" if (real_so or imag_so) else "off",
    }
    return {
        "status": status,
        "payload": payload,
        "components": evaluated,
        "coulomb_radius_fm": coulomb_radius,
        "warnings": list(dict.fromkeys(warnings)),
    }


def _decode_and_validate_download(url: str, content: bytes) -> tuple[str, dict[str, Any]]:
    if not content or len(content) < 512:
        raise RIPL4Error(f"Downloaded RIPL-4 file is unexpectedly small: {url}")
    text = content.decode("utf-8", errors="replace")
    head = text[:500].lower()
    if "<html" in head or "<!doctype html" in head:
        raise RIPL4Error(f"RIPL-4 download returned HTML instead of data: {url}")
    if url.endswith("om-index.txt"):
        records = parse_index(text)
        if len(records) < 20:
            raise RIPL4Error(f"RIPL-4 index validation failed: only {len(records)} records parsed")
        return text, {"kind": "index", "records": len(records)}
    if "deformation" in url:
        records = parse_deformation_library(text)
        if len(records) < 20:
            raise RIPL4Error(f"RIPL deformation validation failed: only {len(records)} records parsed")
        return text, {"kind": "deformations", "records": len(records)}
    records = parse_parameter_library(text)
    if len(records) < 20:
        raise RIPL4Error(f"RIPL-4 parameter validation failed: only {len(records)} records parsed")
    return text, {"kind": "parameters", "records": len(records)}


def _atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


class RIPL4Library:
    def __init__(self) -> None:
        RIPL_ROOT.mkdir(parents=True, exist_ok=True)
        self._index: list[dict[str, Any]] | None = None
        self._parameters: dict[int, dict[str, Any]] | None = None
        self._deformations: list[dict[str, Any]] | None = None

    def available(self) -> bool:
        return INDEX_PATH.exists() and PARAMETERS_PATH.exists()

    def sync(self, timeout: float = 60.0) -> dict[str, Any]:
        RIPL_ROOT.mkdir(parents=True, exist_ok=True)
        session = requests.Session()
        session.headers["User-Agent"] = "NRV-Systematics-Lab/2.5.11"
        staged: list[tuple[Path, bytes, dict[str, Any]]] = []
        for url, path in ((INDEX_URL, INDEX_PATH), (PARAMETERS_URL, PARAMETERS_PATH)):
            response = session.get(url, timeout=(10.0, timeout))
            response.raise_for_status()
            _, validation = _decode_and_validate_download(url, response.content)
            staged.append(
                (
                    path,
                    response.content,
                    {
                        "url": url,
                        "path": str(path),
                        "bytes": len(response.content),
                        "content_type": response.headers.get("content-type"),
                        "etag": response.headers.get("etag"),
                        "last_modified": response.headers.get("last-modified"),
                        "validation": validation,
                    },
                )
            )
        deformation_error = None
        for url in DEFORMATION_URLS:
            try:
                response = session.get(url, timeout=(10.0, timeout))
                response.raise_for_status()
                _, validation = _decode_and_validate_download(url, response.content)
                staged.append(
                    (
                        DEFORMATIONS_PATH,
                        response.content,
                        {
                            "url": url,
                            "path": str(DEFORMATIONS_PATH),
                            "bytes": len(response.content),
                            "content_type": response.headers.get("content-type"),
                            "etag": response.headers.get("etag"),
                            "last_modified": response.headers.get("last-modified"),
                            "validation": validation,
                        },
                    )
                )
                deformation_error = None
                break
            except Exception as exc:
                deformation_error = str(exc)

        # Сначала проверяем оба файла, иначе при обрыве загрузки останутся данные из разных выпусков
        downloaded: list[dict[str, Any]] = []
        for path, content, metadata in staged:
            _atomic_write(path, content)
            downloaded.append({**metadata, "sha256": _sha256(path)})
        source = {
            "library": "RIPL-4",
            "segment": "optical",
            "repository": "IAEA-NDS/RIPL-4",
            "branch": "main",
            "index_url": INDEX_URL,
            "parameters_url": PARAMETERS_URL,
            "deformation_urls": list(DEFORMATION_URLS),
            "deformation_sync_error": deformation_error,
            "synced_at": int(time.time()),
            "files": downloaded,
            "validated": True,
        }
        _atomic_write(SOURCE_PATH, json.dumps(source, ensure_ascii=False, indent=2).encode("utf-8"))
        REGISTRY_CACHE.unlink(missing_ok=True)
        self._index = None
        self._parameters = None
        self._deformations = None
        return {**source, "diagnostics": self.diagnostics(check_remote=False)}

    def index(self) -> list[dict[str, Any]]:
        if self._index is None:
            if not INDEX_PATH.exists():
                raise RIPL4Error("RIPL-4 om-index.txt is missing. Run sync first.")
            self._index = parse_index(INDEX_PATH.read_text(encoding="utf-8", errors="ignore"))
        return self._index

    def parameters(self) -> dict[int, dict[str, Any]]:
        if self._parameters is None:
            if not PARAMETERS_PATH.exists():
                raise RIPL4Error("RIPL-4 om-parameter-u.dat is missing. Run sync first.")
            self._parameters = parse_parameter_library(
                PARAMETERS_PATH.read_text(encoding="utf-8", errors="ignore")
            )
        return self._parameters

    def deformations(self) -> list[dict[str, Any]]:
        if self._deformations is None:
            if not DEFORMATIONS_PATH.exists():
                return []
            self._deformations = parse_deformation_library(
                DEFORMATIONS_PATH.read_text(encoding="utf-8", errors="ignore")
            )
        return self._deformations

    def deformation_levels(self, target: str, *, limit: int = 200) -> list[dict[str, Any]]:
        nucleus = parse_nucleus(target)
        if not nucleus:
            raise RIPL4Error(f"Cannot parse target {target}")
        return [row for row in self.deformations() if row["z"] == nucleus.z and row["a"] == nucleus.a][
            : max(1, limit)
        ]

    def diagnostics(self, *, check_remote: bool = False, timeout: float = 20.0) -> dict[str, Any]:
        index = self.index() if INDEX_PATH.exists() else []
        parameters = self.parameters() if PARAMETERS_PATH.exists() else {}
        index_ids = {int(item["library_id"]) for item in index}
        parameter_ids = {int(item) for item in parameters}
        deformations = self.deformations()
        local_ok = (
            len(index) >= 20
            and len(parameters) >= 20
            and not (index_ids - parameter_ids)
            and len(index_ids & parameter_ids) >= 20
        )
        result: dict[str, Any] = {
            "ok": local_ok,
            "available": self.available(),
            "official_repository": "IAEA-NDS/RIPL-4",
            "urls": {
                "index": INDEX_URL,
                "parameters": PARAMETERS_URL,
                "deformations": list(DEFORMATION_URLS),
            },
            "local": {
                "ok": local_ok,
                "index_records": len(index),
                "parameter_records": len(parameters),
                "linked_records": len(index_ids & parameter_ids),
                "index_without_parameters": len(index_ids - parameter_ids),
                "parameters_without_index": len(parameter_ids - index_ids),
                "index_sha256": _sha256(INDEX_PATH),
                "parameters_sha256": _sha256(PARAMETERS_PATH),
                "deformation_records": len(deformations),
                "deformations_sha256": _sha256(DEFORMATIONS_PATH),
            },
            "remote": None,
            "remote_ok": None,
        }
        if check_remote:
            session = requests.Session()
            session.headers["User-Agent"] = "NRV-Systematics-Lab/2.5.11"
            remote: list[dict[str, Any]] = []
            for url in (INDEX_URL, PARAMETERS_URL, DEFORMATION_URLS[0]):
                try:
                    response = session.get(url, timeout=(10.0, timeout))
                    response.raise_for_status()
                    _, validation = _decode_and_validate_download(url, response.content)
                    remote.append(
                        {
                            "ok": True,
                            "url": url,
                            "status_code": response.status_code,
                            "bytes": len(response.content),
                            "content_type": response.headers.get("content-type"),
                            "etag": response.headers.get("etag"),
                            "last_modified": response.headers.get("last-modified"),
                            "validation": validation,
                        }
                    )
                except Exception as exc:
                    remote.append({"ok": False, "url": url, "error": str(exc)})
            result["remote"] = remote
            result["remote_core_ok"] = all(item.get("ok") for item in remote[:2])
            result["remote_deformation_ok"] = bool(remote[2].get("ok")) if len(remote) > 2 else None
            result["remote_ok"] = bool(
                result["remote_core_ok"] and (result["remote_deformation_ok"] is not False)
            )
        return result

    def summary(self) -> dict[str, Any]:
        index = self.index() if INDEX_PATH.exists() else []
        parameters = self.parameters() if PARAMETERS_PATH.exists() else {}
        deformations = self.deformations()
        status_counts: dict[str, int] = {}
        for record in parameters.values():
            status, _ = parameter_status(record)
            status_counts[status] = status_counts.get(status, 0) + 1
        source = {}
        if SOURCE_PATH.exists():
            try:
                source = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError):
                source = {}
        return {
            "available": self.available(),
            "index_records": len(index),
            "parameter_records": len(parameters),
            "deformation_records": len(deformations),
            "adapter_status_counts": status_counts,
            "files": {
                "index": {"path": str(INDEX_PATH), "sha256": _sha256(INDEX_PATH)},
                "parameters": {"path": str(PARAMETERS_PATH), "sha256": _sha256(PARAMETERS_PATH)},
                "deformations": {"path": str(DEFORMATIONS_PATH), "sha256": _sha256(DEFORMATIONS_PATH)},
            },
            "source": source,
        }

    def candidates(
        self,
        *,
        projectile: str,
        target: str,
        energy_mev: float,
        include_external: bool = True,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        p = parse_nucleus(projectile)
        t = parse_nucleus(target)
        if not p or not t:
            raise RIPL4Error(f"Cannot parse {projectile} + {target}")
        parameters = self.parameters()
        candidates: list[dict[str, Any]] = []
        for meta in self.index():
            if not _projectile_matches(meta["projectile"], p):
                continue
            if not (meta["z_min"] <= t.z <= meta["z_max"] and meta["a_min"] <= t.a <= meta["a_max"]):
                continue
            if not (meta["energy_min_mev"] - 1e-9 <= energy_mev <= meta["energy_max_mev"] + 1e-9):
                continue
            record = parameters.get(meta["library_id"])
            if record:
                status, reasons = parameter_status(record)
            else:
                status, reasons = "registry_only", ["No matching record in bundled om-parameter-u.dat"]
            if not include_external and status in {"external_solver_only", "unsupported", "registry_only"}:
                continue
            z_width = meta["z_max"] - meta["z_min"]
            a_width = meta["a_max"] - meta["a_min"]
            exact_target = meta["z_min"] == meta["z_max"] == t.z and meta["a_min"] == meta["a_max"] == t.a
            globality = (
                "local" if exact_target else "regional" if z_width <= 5 and a_width <= 20 else "global"
            )
            edge_distance = min(
                energy_mev - meta["energy_min_mev"],
                meta["energy_max_mev"] - energy_mev,
            )
            candidates.append(
                {
                    **meta,
                    "adapter_status": status,
                    "adapter_notes": reasons,
                    "globality": globality,
                    "exact_target": exact_target,
                    "energy_edge_distance_mev": edge_distance,
                    "parameter_author": record.get("author") if record else None,
                    "reference": record.get("reference") if record else None,
                    "summary": record.get("summary") if record else None,
                    "declared_validation_scope": "target_specific"
                    if exact_target
                    else "regional"
                    if globality == "regional"
                    else "global_range",
                    "training_provenance": "unknown_from_registry",
                }
            )
        priority = {
            "native": 0,
            "adapted": 1,
            "external_solver_only": 2,
            "registry_only": 3,
            "unsupported": 4,
        }
        candidates.sort(
            key=lambda item: (
                priority.get(item["adapter_status"], 9),
                0 if item["globality"] == "global" else 1,
                -item["energy_edge_distance_mev"],
                item["library_id"],
            )
        )
        return candidates[: max(1, limit)]

    def nearby_candidates(
        self,
        *,
        projectile: str,
        target: str,
        energy_mev: float,
        include_external: bool = True,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """У соседних систем сохраняем тот же снаряд, даже если для другого есть более близкая энергия"""
        p = parse_nucleus(projectile)
        t = parse_nucleus(target)
        if not p or not t:
            raise RIPL4Error(f"Cannot parse {projectile} + {target}")

        def distance(value: float, low: float, high: float) -> float:
            if low <= value <= high:
                return 0.0
            return min(abs(value - low), abs(value - high))

        parameters = self.parameters()
        nearby: list[dict[str, Any]] = []
        for meta in self.index():
            if not _projectile_matches(meta["projectile"], p):
                continue
            exact = (
                meta["z_min"] <= t.z <= meta["z_max"]
                and meta["a_min"] <= t.a <= meta["a_max"]
                and meta["energy_min_mev"] - 1e-9 <= energy_mev <= meta["energy_max_mev"] + 1e-9
            )
            if exact:
                continue
            record = parameters.get(meta["library_id"])
            if record:
                status, reasons = parameter_status(record)
            else:
                status, reasons = "registry_only", ["No matching record in bundled om-parameter-u.dat"]
            if not include_external and status in {"external_solver_only", "unsupported", "registry_only"}:
                continue

            z_distance = distance(float(t.z), float(meta["z_min"]), float(meta["z_max"]))
            a_distance = distance(float(t.a), float(meta["a_min"]), float(meta["a_max"]))
            energy_distance = distance(
                float(energy_mev), float(meta["energy_min_mev"]), float(meta["energy_max_mev"])
            )
            target_span = max(float(meta["a_max"] - meta["a_min"]), 1.0)
            energy_span = max(float(meta["energy_max_mev"] - meta["energy_min_mev"]), 1.0)
            distance_score = 8.0 * z_distance + a_distance / target_span + energy_distance / energy_span
            nearby.append(
                {
                    **meta,
                    "adapter_status": status,
                    "adapter_notes": reasons,
                    "globality": "nearby_reference",
                    "exact_target": False,
                    "energy_edge_distance_mev": -energy_distance,
                    "parameter_author": record.get("author") if record else None,
                    "reference": record.get("reference") if record else None,
                    "summary": record.get("summary") if record else None,
                    "declared_validation_scope": "outside_declared_range",
                    "training_provenance": "published_ripl_record_outside_requested_scope",
                    "applicability_match": "nearby_reference",
                    "target_z_distance": z_distance,
                    "target_a_distance": a_distance,
                    "energy_distance_mev": energy_distance,
                    "distance_score": distance_score,
                }
            )

        priority = {
            "native": 0,
            "adapted": 1,
            "external_solver_only": 2,
            "registry_only": 3,
            "unsupported": 4,
        }
        nearby.sort(
            key=lambda item: (
                priority.get(item["adapter_status"], 9),
                float(item["distance_score"]),
                item["library_id"],
            )
        )
        return nearby[: max(1, limit)]

    def projectile_analogue_candidates(
        self,
        *,
        projectile: str,
        target: str,
        energy_mev: float,
        include_external: bool = True,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Потенциалы для похожих снарядов выводим отдельно от совпадений по изотопу"""
        p = parse_nucleus(projectile)
        t = parse_nucleus(target)
        if not p or not t:
            raise RIPL4Error(f"Cannot parse {projectile} + {target}")

        def interval_distance(value: float, low: float, high: float) -> float:
            if low <= value <= high:
                return 0.0
            return min(abs(value - low), abs(value - high))

        parameters = self.parameters()
        rows: list[dict[str, Any]] = []
        for meta in self.index():
            source_projectile = parse_nucleus(str(meta.get("projectile") or ""))
            if not source_projectile or _projectile_matches(meta["projectile"], p):
                continue
            # У нейтронов и заряженных частиц разные граничные условия
            if (p.z == 0) != (source_projectile.z == 0):
                continue
            record = parameters.get(meta["library_id"])
            if record:
                status, reasons = parameter_status(record)
            else:
                status, reasons = "registry_only", ["No matching record in bundled om-parameter-u.dat"]
            if not include_external and status in {"external_solver_only", "unsupported", "registry_only"}:
                continue

            z_distance = interval_distance(float(t.z), float(meta["z_min"]), float(meta["z_max"]))
            a_distance = interval_distance(float(t.a), float(meta["a_min"]), float(meta["a_max"]))
            energy_distance = interval_distance(
                float(energy_mev), float(meta["energy_min_mev"]), float(meta["energy_max_mev"])
            )
            projectile_distance = 12.0 * abs(float(p.z - source_projectile.z)) + 2.0 * abs(
                float(p.a - source_projectile.a)
            )
            if p.a >= 4 and source_projectile.a <= 1:
                projectile_distance += 50.0
            target_span = max(float(meta["a_max"] - meta["a_min"]), 1.0)
            energy_span = max(float(meta["energy_max_mev"] - meta["energy_min_mev"]), 1.0)
            distance_score = (
                projectile_distance
                + 8.0 * z_distance
                + a_distance / target_span
                + energy_distance / energy_span
            )
            rows.append(
                {
                    **meta,
                    "adapter_status": status,
                    "adapter_notes": reasons,
                    "globality": "projectile_analogue",
                    "exact_target": False,
                    "parameter_author": record.get("author") if record else None,
                    "reference": record.get("reference") if record else None,
                    "summary": record.get("summary") if record else None,
                    "declared_validation_scope": "outside_projectile_scope",
                    "training_provenance": "published_ripl_record_for_analogue_projectile",
                    "applicability_match": "projectile_analogue",
                    "source_projectile": source_projectile.normalized,
                    "requested_projectile": p.normalized,
                    "projectile_distance": projectile_distance,
                    "target_z_distance": z_distance,
                    "target_a_distance": a_distance,
                    "energy_distance_mev": energy_distance,
                    "distance_score": distance_score,
                }
            )

        priority = {
            "native": 0,
            "adapted": 1,
            "external_solver_only": 2,
            "registry_only": 3,
            "unsupported": 4,
        }
        rows.sort(
            key=lambda item: (
                priority.get(item["adapter_status"], 9),
                float(item["distance_score"]),
                item["library_id"],
            )
        )
        return rows[: max(1, limit)]

    def evaluate(self, library_id: int, *, projectile: str, target: str, energy_mev: float) -> dict[str, Any]:
        p = parse_nucleus(projectile)
        t = parse_nucleus(target)
        if not p or not t:
            raise RIPL4Error(f"Cannot parse {projectile} + {target}")
        record = self.parameters().get(int(library_id))
        if not record:
            raise RIPL4Error(f"RIPL-4 potential {library_id} is not available in parameter file")
        evaluated = evaluate_record(record, projectile=p, target=t, energy_mev=energy_mev)
        meta = next((item for item in self.index() if item["library_id"] == int(library_id)), None)
        return {
            "library_id": int(library_id),
            "metadata": meta,
            "deformation_levels": self.deformation_levels(target, limit=200),
            "deformation_note": "RIPL deformation records are exposed for coupled-channel/OPTMAN workflows and are not applied by the spherical NRV solver.",
            "record": {
                "author": record["author"],
                "reference": record["reference"],
                "summary": record["summary"],
                "model_code": record["model_code"],
                "dispersion_mode": record["dispersion_mode"],
                "relativistic_mode": record["relativistic_mode"],
            },
            **evaluated,
        }
