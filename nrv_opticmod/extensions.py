"""Форматы дополнительных расчётов восстановлены по dialog.php и чтению волновых функций"""

from pathlib import Path
from .native_io import number, rounded, geometry_alpha, _lines, _float, _count, NativeFormatError


def folding_input(r):
    s, p, n, f = r.system, r.potential, r.numerical_settings, r.folding
    a = geometry_alpha(s.projectile.a, s.target.a)
    elab = (
        s.energy_mev
        if s.energy_frame == "lab"
        else s.energy_mev * s.projectile.a
        if s.energy_frame == "per_nucleon"
        else s.energy_mev * (s.projectile.a + s.target.a) / s.target.a
    )

    def row(values, comment):
        return " ".join(number(v) for v in values) + " " + comment

    lines = [
        "//---------------Reaction-----------------",
        row([s.projectile.z, s.projectile.a, s.target.z, s.target.a], "# Z1 A1 Z2 A2"),
        number(elab) + " #Elab (MeV)",
        "//--------------Densities-----------------",
    ]
    for density, name in [
        (f.projectile_neutron, "projectile neutron"),
        (f.projectile_proton, "projectile proton"),
        (f.target_neutron, "target neutron"),
        (f.target_proton, "target proton"),
    ]:
        lines.append(
            row(
                [density.type, -density.radius_fm, density.diffuseness_fm, density.w],
                "# type R a w: " + name + " density",
            )
        )
    lines += [
        "//--------------Interaction---------------",
        row(
            [8, f.nr, f.v1, f.r1, f.v2, f.r2, f.energy_factor, f.j_exchange, f.c, f.alpha, f.beta, f.gamma],
            "# real OM potential",
        ),
    ]
    iv, is_ = p.imaginary_volume, p.imaginary_surface
    imag = (
        [8, f.ni, 0, 0, 0, 0, 0]
        if f.imaginary_from_folding
        else [
            {"volume": 0, "surface": 1, "superposition": 3}[p.imaginary_form],
            iv.depth_mev,
            rounded(a * iv.r0_fm),
            iv.a_fm,
            is_.depth_mev,
            rounded(a * is_.r0_fm),
            is_.a_fm,
        ]
    )
    lines += [
        row([*imag, 0, 0], "# imag OM potential"),
        row(
            [0, p.spin_orbit_real_mev, rounded(a * p.spin_orbit_r0_fm), p.spin_orbit_a_fm],
            "# real S-O: type V0_SO Rv_SO av_SO",
        ),
        row(
            [0, p.spin_orbit_imag_mev, rounded(a * p.spin_orbit_r0_fm), p.spin_orbit_a_fm],
            "# imag S-O: type W0_SO Rw_SO aw_SO",
        ),
        number(rounded(a * p.coulomb_r0_fm)) + " # rc",
        "//-------Integration parameters-----------",
    ]
    for value, comment in [
        (n.lmax, "Lmax"),
        (p.spin2, "Double Total Spin (0,1,2)= (0h,h/2,h)"),
        (n.rmax_fm, "Rmax"),
        (n.radial_step_fm, "dr - shag integrirovaniya (0.05 - 0.1)"),
    ]:
        lines.append(number(value) + " # " + comment)
    lines += [
        "//-------Cross section parameters---------",
        number(n.theta_min_deg) + " # theta min",
        number(n.theta_max_deg) + " # theta max",
        number(n.theta_step_deg) + " # dtheta",
        "mb # cross-section units (ratio, mb)",
        "cm # angle defining system (cm, lab)",
        "//------- for Classical model ----------",
        number(n.b_min_fm) + " # b0",
        number(n.b_max_fm) + " # bmax",
        number(n.b_count) + " # Nb",
    ]
    return ("\n".join(lines) + "\n").encode("ascii")


def read_partial(path):
    lines = _lines(Path(path))
    count = _count(lines[0], 200000) if lines else 0
    if count < 2 or len(lines) != count + 1:
        raise NativeFormatError("Partial wave count/EOF mismatch")
    rows = []
    for line in lines[1:]:
        w = line.split()
        if len(w) != 3:
            raise NativeFormatError("Partial wave requires r Re Im")
        r, re, im = map(_float, w)
        if r < 0 or rows and r <= rows[-1][0]:
            raise NativeFormatError("Partial radii must increase")
        rows.append([r, re, im])
    return {
        "radius_fm": [r[0] for r in rows],
        "real": [r[1] for r in rows],
        "imaginary": [r[2] for r in rows],
        "normalization": "original native convention; not independently calibrated",
    }


def read_spatial(path):
    lines = _lines(Path(path))
    if len(lines) < 3:
        raise NativeFormatError("Truncated 3D wavefunction")
    nz, nx = _count(lines[1], 10000), _count(lines[2], 10000)
    if min(nz, nx) < 2 or nz * nx > 1000000 or len(lines) != 3 + nz * nx:
        raise NativeFormatError("3D wave grid count/EOF mismatch")
    xs = []
    zs = []
    values = []
    for iz in range(nz):
        vals = []
        z0 = None
        for ix in range(nx):
            w = lines[3 + iz * nx + ix].split()
            if len(w) != 3:
                raise NativeFormatError("3D wave row requires z x density")
            z, x, v = map(_float, w)
            if v < 0:
                raise NativeFormatError("Negative wavefunction density")
            if ix == 0:
                z0 = z
                zs.append(z)
            if z != z0:
                raise NativeFormatError("3D z grid is inconsistent")
            if iz == 0:
                xs.append(x)
            elif x != xs[ix]:
                raise NativeFormatError("3D x grid is inconsistent")
            vals.append(v)
        values.append(vals)
    if any(b <= a for a, b in zip(xs, xs[1:])) or any(b <= a for a, b in zip(zs, zs[1:])):
        raise NativeFormatError("3D axes must increase")
    return {
        "description": lines[0],
        "x_fm": xs,
        "z_fm": zs,
        "density": values,
        "section": "y=0",
        "quantity": "|Psi|^2",
        "native_values_unmodified": True,
        "normalization": "native; unverified",
    }
