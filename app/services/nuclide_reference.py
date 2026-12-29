"""Read-only, per-isotope supplements for the nuclide panel."""

from functools import lru_cache
import json
from pathlib import Path
from zipfile import ZipFile

ARCHIVE = Path(__file__).resolve().parents[1] / "reference_data/nuclides.zip"


@lru_cache(maxsize=1)
def archive():
    return ZipFile(ARCHIVE)


@lru_cache(maxsize=128)
def records(z, a):
    try:
        return json.loads(archive().read(f"{z}-{a}"))
    except KeyError:
        return {}


def summary(z, a):
    data = records(z, a)
    model = next(iter(data.get("moller95", [])), {})
    theory = {}
    if model.get("mth") is not None and a > 0:
        from app.services.mass_table import _load

        masses = _load()
        me = float(model["mth"])
        theory["excess"] = me
        if (0, 1) in masses and (1, 1) in masses:
            be = ((a - z) * masses[0, 1].mass_excess_kev + z * masses[1, 1].mass_excess_kev) / 1000 - me
            theory.update(binding=round(be, 3), per_nucleon=round(be / a, 3))
        if "emic" in model:
            theory["emic"] = float(model["emic"])
    geo = {}
    for radius in data.get("radii", []):
        for j in (1, 2, 3):
            if float(radius.get(f"r{j}", 0)) > 0:
                geo["charge"] = dict(
                    value=float(radius[f"r{j}"]),
                    unit="fm",
                    symmetric=float(radius.get(f"dr{j}", 0)) or None,
                    source="NRV",
                )
                break
        if geo:
            break
    for j in (2, 3, 4, 6):
        if f"bet{j}" in model:
            geo[f"beta{j}"] = dict(value=float(model[f"bet{j}"]), unit="1", precision=3, source="Möller")
    return dict(
        q=q_channels(z, a),
        geometry=geo,
        theory=theory,
        has_density=bool(data.get("density")),
        has_details=any(
            k in data
            for k in ("radalpha", "radgamma", "radbetam", "radbetap", "thermon", "mq2", "transition_strength")
        ),
    )


def supplement(z, a, part):
    if part == "summary":
        return summary(z, a)
    if part == "density":
        return [curve(z, d) for d in records(z, a).get("density", [])]
    if part == "extras":
        return extras(records(z, a))
    raise ValueError("Unknown group")


def curve(z, d):
    from math import exp, sin, pi, sqrt

    kind = d["model"]
    c, b, w, *_ = d["params"]

    def rho(r):
        u = (r / c) ** 2
        if kind in ("HO", "MHO"):
            return (1 + b * u) * exp(-u)
        if kind in ("2pF", "3pF", "3pG"):
            exponent = (r * r - c * c) / (b * b) if kind == "3pG" else (r - c) / b
            return (1 + (w * u if kind != "2pF" else 0)) / (1 + exp(min(700, exponent)))
        if kind == "FB":
            if r >= c:
                return 0
            x = pi * r / c
            return sum(coef * (sin(i * x) / (i * x) if x else 1) for i, coef in enumerate(d["params"][1:], 1))
        if kind == "GS":
            g2 = 2 * c * c / 3
            return sum(
                q * (exp(-((r - R) ** 2) / g2) + exp(-((r + R) ** 2) / g2)) / (1 + 2 * R * R / g2)
                for R, q in zip(d["params"][1::2], d["params"][2::2])
            )
        raise ValueError("Unsupported density")

    xmax = c if kind == "FB" else max(10, round(2.6 * d["rms"] + 2))
    step = xmax / 600
    samples = [rho(i * step) for i in range(601)]

    def moment(power):
        return step * sum(
            (v / 2 if i in (0, 600) else v) * (i * step) ** power for i, v in enumerate(samples)
        )

    norm = moment(2)
    if norm <= 0:
        raise ValueError("Invalid density")
    return dict(
        **d,
        xmax=xmax,
        calculated_rms=sqrt(moment(4) / norm),
        values=[round(x * z / (4 * pi * norm), 8) for x in samples[::5]],
    )


def last_digits(value, error):
    from decimal import Decimal

    if not error or not str(error).isdigit():
        return None
    return float(Decimal(str(error)).scaleb(Decimal(str(value)).as_tuple().exponent))


# Residual (delta Z, delta A), emitted neutral atom or neutron, multiplicity.
CHANNELS = (
    ("α", -2, -4, (2, 4), 1),
    ("β⁻", 1, 0, None, 0),
    ("β⁺", -1, 0, None, 0),
    ("EC", -1, 0, None, 0),
    ("1p", -1, -1, (1, 1), 1),
    ("2p", -2, -2, (1, 1), 2),
    ("1n", 0, -1, (0, 1), 1),
    ("2n", 0, -2, (0, 1), 2),
    ("2β⁻", 2, 0, None, 0),
    ("β⁻n", 1, -1, (0, 1), 1),
    ("β⁻2n", 1, -2, (0, 1), 2),
    ("β⁻d", 0, -2, (1, 2), 1),
    ("β⁻t", 0, -3, (1, 3), 1),
    ("β⁻α", -1, -4, (2, 4), 1),
    ("β⁻nα", -1, -5, (2, 4), 1),
    ("ECp", -2, -1, (1, 1), 1),
    ("EC2p", -3, -2, (1, 1), 2),
    ("ECα", -3, -4, (2, 4), 1),
)
SEPARATION = {"1p": "Sₚ", "2p": "S₂ₚ", "1n": "Sₙ", "2n": "S₂ₙ"}


def theory_me(z, a):
    model = next(iter(records(z, a).get("moller95", [])), {})
    return float(model["mth"]) * 1000 if "mth" in model else None


def q_channels(z, a):
    from app.services.mass_table import _load

    masses = _load()
    result = []
    for channel, dz, da, particle, count in CHANNELS:
        residual = (z + dz, a + da)
        if not (0 <= residual[0] <= residual[1] and residual[1] > 0):
            continue
        inputs = [masses.get((z, a)), masses.get(residual)]
        light = [masses.get(particle)] * count
        if channel == "β⁻nα":
            light.append(masses.get((0, 1)))
        if any(m is None or m.mass_excess_kev is None for m in light):
            continue
        measured = all(m and m.mass_excess_kev is not None for m in inputs)
        pair = [m.mass_excess_kev for m in inputs] if measured else [theory_me(z, a), theory_me(*residual)]
        q = None
        if None not in pair:
            q = pair[0] - pair[1] - sum(m.mass_excess_kev for m in light)
            if channel == "β⁺":
                q -= 2 * 510.99895
        result.append(
            dict(
                channel=channel,
                separation=SEPARATION.get(channel),
                value=round(q, 6) if q is not None else None,
                source="AME2020" if measured else "Möller" if q is not None else None,
                estimated=bool(measured and any(m.estimated for m in inputs + light)),
            )
        )
    return result


def extras(data):
    spectra = []
    for key, label in (("radalpha", "α"), ("radbetam", "β⁻"), ("radbetap", "β⁺"), ("radgamma", "γ")):
        field = "e_end_pt" if "beta" in key else "e_rad"
        values = [float(r[field]) for r in data.get(key, []) if r.get(field) is not None]
        if values:
            spectra.append(dict(kind=label, values=sorted(values, reverse=True)))
    transitions = []
    for r in data.get("transition_strength", []):
        if r["lambda"] not in ("2", "3") or not float(r.get("bel", 0)):
            continue
        transitions.append(
            dict(
                order=int(r["lambda"]),
                id=r["id"],
                energy=r.get("e"),
                strength=transition_value(r, "bel"),
                beta=transition_value(r, "beta"),
            )
        )
    return dict(
        spectra=spectra,
        thermal=data.get("thermon", []),
        moments=data.get("mq2", []),
        transitions=sorted(transitions, key=lambda r: (r["order"], r["id"])),
    )


def transition_value(row, key):
    import re

    v = row.get(key)
    if v is None or float(v) == 0:
        return None
    err = row.get("d" + key, "0")
    result = dict(value=float(v), limit=row.get(key + "_sign"), raw=v, unit="1")
    pair = re.fullmatch(r"-(\d+)\+(\d+)", err)
    if pair:
        result.update(minus=last_digits(v, pair[1]), plus=last_digits(v, pair[2]))
    elif err != "0":
        result.update(symmetric=last_digits(v, err), raw_error=err)
    return result


@lru_cache(maxsize=1)
def previews():
    return json.loads(archive().read("preview.json"))
