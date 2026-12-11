"""OpticMod читает поля по позициям, порядок соответствует исходному PHP-коду записи"""

from __future__ import annotations
import math
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from .contracts import OriginalRequest


class NativeFormatError(ValueError):
    pass


def rounded(value):
    return float(Decimal(str(value)).quantize(Decimal(".001"), rounding=ROUND_HALF_UP))


def number(value):
    v = float(value)
    if not math.isfinite(v):
        raise NativeFormatError("Nonfinite native number")
    return format(v, ".15g")


def geometry_alpha(ap, at):
    return sum(a ** (1 / 3) for a in [ap, at] if a > 1) or 1.0


def serialize(request: OriginalRequest):
    s = request.system
    p = request.potential
    n = request.numerical_settings
    ap, at = s.projectile.a, s.target.a
    alpha = geometry_alpha(ap, at)
    elab = (
        s.energy_mev
        if s.energy_frame == "lab"
        else s.energy_mev * ap
        if s.energy_frame == "per_nucleon"
        else s.energy_mev * (ap + at) / at
    )
    ecm = elab * at / (ap + at)
    nuc = [
        s.projectile.z,
        ap,
        s.projectile.radius_r0,
        s.projectile.inertia,
        s.target.z,
        at,
        s.target.radius_r0,
        s.target.inertia,
        rounded(elab),
        rounded(ecm),
        rounded(s.projectile.radius_r0 * ap ** (1 / 3)),
        rounded(s.target.radius_r0 * at ** (1 / 3)),
        s.projectile.deformation,
        s.target.deformation,
    ]
    if nuc[8] <= 0 or nuc[9] <= 0:
        raise NativeFormatError("Energy becomes zero after legacy rounding")
    rv, rs, iv, is_ = p.real_volume, p.real_surface, p.imaginary_volume, p.imaginary_surface
    real = rv if p.real_form != "surface" else rs
    imag = iv if p.imaginary_form != "surface" else is_
    pot = [1.0] * 18
    pot[0] = p.coulomb_r0_fm
    pot[1] = 2 if p.real_form == "superposition" else 1
    pot[2] = 2 if p.real_form == "surface" else 1
    pot[3:6] = [real.depth_mev, real.r0_fm, real.a_fm]
    if p.real_form == "superposition":
        pot[6:10] = [2, rs.depth_mev, rs.r0_fm, rs.a_fm]
    pot[14] = rounded(alpha * p.coulomb_r0_fm)
    pot[15] = rounded(alpha * real.r0_fm)
    if p.real_form == "superposition":
        pot[16] = rounded(alpha * rs.r0_fm)
    impot = [1.0] * 17
    impot[0] = 2 if p.imaginary_form == "superposition" else 1
    impot[1] = 2 if p.imaginary_form == "surface" else 1
    impot[2:5] = [imag.depth_mev, imag.r0_fm, imag.a_fm]
    impot[9] = rounded(alpha * imag.r0_fm)
    if p.imaginary_form == "superposition":
        impot[5:9] = [2, is_.depth_mev, is_.r0_fm, is_.a_fm]
        impot[10] = rounded(alpha * is_.r0_fm)
    impot[11:17] = [
        p.spin2,
        p.spin_orbit_real_mev,
        p.spin_orbit_imag_mev,
        p.spin_orbit_r0_fm,
        p.spin_orbit_a_fm,
        rounded(alpha * p.spin_orbit_r0_fm),
    ]
    if p.real_form == "proximity":
        pot = (
            [p.coulomb_r0_fm, 1, 3, p.proximity_b_fm]
            + [1.0] * 10
            + [rounded(alpha * p.coulomb_r0_fm), 1, 1, 1]
        )
    fitda = [0] * 8
    fold = [0] * 6
    if request.legacy_fit:
        f = request.legacy_fit
        fitda = [
            len(f.parameter_codes),
            *f.parameter_codes,
            *([0] * (5 - len(f.parameter_codes))),
            f.max_steps,
            f.accuracy,
        ]
    integration = [
        n.rmax_fm,
        n.radial_step_fm,
        n.b_min_fm,
        n.b_max_fm,
        n.b_count,
        n.theta_min_deg,
        n.theta_max_deg,
        n.theta_step_deg,
        n.lmax,
        n.lcut,
    ]
    lines = ["0"]
    for title, values in [
        ("nuc[14]", nuc),
        ("pot[18]", pot),
        ("impot[17]", impot),
        ("fitda[8]", fitda),
        ("fold[6]", fold),
        ("integration parameters", integration),
    ]:
        header = "***" + title.replace(" ", "-") + "***"
        lines.append(header)
        if title == "fold[6]":
            lines += ["0.000000"] * 6
        elif title == "integration parameters":
            suffixes = [
                "\tRmax",
                "  R-step",
                "  b1",
                "  bmax",
                "  nb",
                "  t1",
                "  tmax",
                "  dtheta",
                "  L_max",
                "  l_cut",
            ]
            lines += [number(v) + suffix for v, suffix in zip(values, suffixes)]
        else:
            lines += [number(v) for v in values]
    files = {"elastic.txt": ("\n".join(lines) + "\n").encode("ascii")}
    if request.experiment:
        e = request.experiment
        unit = "mb" if e.observable == "absolute_mb_sr" else "ratio"
        if e.observable == "ratio_to_rutherford" and not s.projectile.z * s.target.z:
            raise NativeFormatError("Rutherford ratio requires charged participants")
        source_elab = e.energy_mev if e.energy_frame == "lab" else e.energy_mev * (ap + at) / at
        if not math.isclose(source_elab, elab, rel_tol=0.001, abs_tol=0.002):
            raise NativeFormatError("Experiment energy does not match the calculation")
        rows = [
            f"{s.projectile.z} {ap} {s.target.z} {at} /Z1 A1 Z2 A2/",
            f"{number(e.energy_mev)} {e.energy_frame} /energy/",
            e.angle_frame + " /angles/",
            unit + " /observable/",
            str(len(e.points)) + " /count/",
            "*angle (deg)* *cross-section* *error (%)*",
        ]
        rows += [" ".join(number(v) for v in [q.angle_deg, q.value, q.error_percent]) for q in e.points]
        files["expdata.els"] = ("\n".join(rows) + "\n").encode("ascii")
    effective = {
        "energy_lab_mev": nuc[8],
        "energy_cm_mev": nuc[9],
        "geometry_alpha": alpha,
        "nuc": nuc,
        "pot": pot,
        "impot": impot,
        "fitda": fitda,
        "integration": integration,
    }
    if request.folding:
        from .extensions import folding_input

        files = {
            "elastic2.txt": folding_input(request),
            **{k: v for k, v in files.items() if k != "elastic.txt"},
        }
    return files, effective


def _lines(path: Path):
    if path.is_symlink():
        raise NativeFormatError("Symbolic links are not accepted as solver outputs")
    if not path.is_file():
        raise NativeFormatError("Required output is missing: " + path.name)
    if path.stat().st_size > 50 * 1024 * 1024:
        raise NativeFormatError("Output exceeds the parser size limit: " + path.name)
    return [
        x.strip() for x in path.read_text(encoding="utf-8-sig", errors="replace").splitlines() if x.strip()
    ]


def _float(token):
    try:
        v = float(token.replace("D", "E").replace("d", "e"))
    except ValueError as e:
        raise NativeFormatError("Invalid output number: " + token[:60]) from e
    if not math.isfinite(v):
        raise NativeFormatError("Nonfinite output number")
    return v


def _count(line, maximum):
    n = _float(line.split()[0])
    if n != int(n) or not 0 <= n <= maximum:
        raise NativeFormatError("Invalid row count")
    return int(n)


def read_angular(path):
    lines = _lines(Path(path))
    if not lines:
        raise NativeFormatError("Empty angular output")
    count = _count(lines[0], 20001)
    if count < 2 or len(lines) != count + 1:
        raise NativeFormatError("Angular count does not match actual rows")
    rows = []
    for line in lines[1:]:
        words = line.split()
        if len(words) != 5:
            raise NativeFormatError("An angular row must contain five columns")
        row = [_float(t) for t in words]
        if not 0 <= row[0] <= 180 or row[1] < 0:
            raise NativeFormatError("Invalid angle or negative total cross section")
        if rows and row[0] <= rows[-1][0]:
            raise NativeFormatError("Output angles must strictly increase")
        rows.append(row)
    return {
        "angles_deg": [r[0] for r in rows],
        "total_mb_sr": [r[1] for r in rows],
        "near_mb_sr": [r[2] for r in rows],
        "far_mb_sr": [r[3] for r in rows],
        "polarization": [r[4] for r in rows],
        "angle_frame": "cm",
        "native_units": "mb/sr",
        "interpretation_source": "provided JS result reader; binary benchmark pending",
    }


def read_smatrix(path, layout="lmax"):
    lines = _lines(Path(path))
    if not lines:
        raise NativeFormatError("Empty S matrix")
    declared = _count(lines[0], 500 if layout == "opticmod2" else 499)
    count_header = layout == "opticmod2"
    lmax = declared - 1 if count_header else declared
    if lmax < 0 or len(lines) != lmax + 2:
        raise NativeFormatError("S-matrix count does not match LMAX + 1")
    rows = []
    moduli = []
    width = len(lines[1].split())
    if width not in ({5, 7} if count_header else {5}):
        raise NativeFormatError("Unexpected S-matrix row width for this binary layout")
    for l, line in enumerate(lines[1:]):
        words = line.split()
        if len(words) != width:
            raise NativeFormatError("Inconsistent S-matrix row width")
        row = [_float(t) for t in words]
        if row[0] != l:
            raise NativeFormatError("S matrix l indices are not consecutive")
        if width == 7:
            expected = [math.hypot(row[1], row[2]), math.hypot(row[3], row[4])]
            if any(
                not math.isclose(value, reference, rel_tol=2e-5, abs_tol=1e-12)
                for value, reference in zip(row[5:], expected)
            ):
                raise NativeFormatError("OpticMod2 S-matrix modulus does not match the complex amplitude")
            moduli.append(row[5:])
        rows.append(row[:5])
    result = {
        "lmax": lmax,
        "columns": ["l", "Re S+", "Im S+", "Re S-", "Im S-"],
        "rows": rows,
        "phase_convention": "unverified",
        "header_convention": "count" if count_header else "lmax",
        "declared_header": declared,
    }
    if moduli:
        result["native_moduli"] = moduli
    return result


def read_fit_summary(path):
    lines = _lines(Path(path))
    if len(lines) < 6:
        raise NativeFormatError("Truncated fit summary")
    n = _count(lines[0], 100)
    step = _count(lines[1], 1000000)
    if len(lines) < n + 6:
        raise NativeFormatError("Truncated fit parameters")
    parameters = []
    for line in lines[2 : 2 + n]:
        w = line.split()
        if len(w) < 2:
            raise NativeFormatError("Truncated fit parameter")
        parameters.append({"code": _count(w[0], 1000), "value": _float(w[1])})
    raw = [_float(line.split()[0]) for line in lines[2 + n :]]
    return {
        "parameter_count": n,
        "service_integer": step,
        "raw_parameters": parameters,
        "CHI": raw[0],
        "CHIN": raw[1],
        "SIG": raw[2],
        "SIG_TOT": raw[3],
        "extra_scalars": raw[4:],
        "metric_definitions": "unverified; never mapped to modern chi2/integrals",
    }
