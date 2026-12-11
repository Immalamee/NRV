from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any


ELEMENTS = (
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu "
    "Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba "
    "La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb "
    "Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs "
    "Mt Ds Rg Cn Nh Fl Mc Lv Ts Og"
).split()
Z_BY_SYMBOL = {symbol.lower(): index + 1 for index, symbol in enumerate(ELEMENTS)}
COMMON_SPINS = {
    "li6": 1.0,
    "li7": 1.5,
    "p": 0.5,
    "proton": 0.5,
    "n": 0.5,
    "neutron": 0.5,
    "d": 1.0,
    "deuteron": 1.0,
    "alpha": 0.0,
    "he4": 0.0,
}


def finite(value: Any, name: str, *, minimum: float | None = None) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    if minimum is not None and result < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return result


def parse_nuclide(value: Any, role: str) -> dict[str, Any]:
    if isinstance(value, dict):
        name = str(value.get("name") or value.get("normalized") or value.get("symbol") or role).strip()
        a = value.get("a", value.get("A", value.get("mass")))
        z = value.get("z", value.get("Z", value.get("charge")))
        spin = value.get("spin", value.get("j"))
        parity = int(value.get("parity", 1) or 1)
    else:
        name = str(value or "").strip()
        a = z = spin = None
        parity = 1
    token = re.sub(r"[^A-Za-z0-9]", "", name).lower()
    aliases = {
        "p": ("p", 1, 1),
        "proton": ("p", 1, 1),
        "n": ("n", 1, 0),
        "neutron": ("n", 1, 0),
        "d": ("d", 2, 1),
        "deuteron": ("d", 2, 1),
        "t": ("t", 3, 1),
        "triton": ("t", 3, 1),
        "alpha": ("alpha", 4, 2),
        "he4": ("He4", 4, 2),
    }
    if token in aliases:
        alias_name, alias_a, alias_z = aliases[token]
        name, a, z = alias_name, a or alias_a, z if z is not None else alias_z
    match = re.search(r"(?:(\d{1,3})\s*[- ]?\s*([A-Za-z]{1,2})|([A-Za-z]{1,2})\s*[- ]?\s*(\d{1,3}))", name)
    symbol = ""
    if match:
        if match.group(1):
            a = a or int(match.group(1))
            symbol = match.group(2)
        else:
            symbol = match.group(3)
            a = a or int(match.group(4))
        symbol = symbol[:1].upper() + symbol[1:].lower()
        if z is None:
            z = Z_BY_SYMBOL.get(symbol.lower())
        name = f"{symbol}{int(a)}"
    if a is None or z is None:
        raise ValueError(f"{role} must specify isotope mass A and charge Z")
    a_value = finite(a, f"{role}.a", minimum=1)
    z_value = finite(z, f"{role}.z", minimum=0)
    if spin is None:
        spin = COMMON_SPINS.get(token, 0.0)
    return {
        "name": re.sub(r"[^A-Za-z0-9_+-]", "", name)[:8] or role[:8],
        "a": a_value,
        "z": z_value,
        "spin": finite(spin, f"{role}.spin", minimum=0),
        "parity": 1 if parity >= 0 else -1,
    }


def get(mapping: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if name in mapping and mapping[name] is not None:
            return mapping[name]
    return default


def build_input(payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    projectile = parse_nuclide(payload.get("projectile"), "projectile")
    target = parse_nuclide(payload.get("target"), "target")
    energy = finite(get(payload, "energy_mev", "elab"), "energy_mev", minimum=1e-12)
    potential = dict(payload.get("potential") or {})
    angles = dict(payload.get("angles") or {})
    numerics = dict(payload.get("numerics") or {})

    v = finite(get(potential, "v_mev", "v0", "v", default=50.0), "potential.v_mev", minimum=0)
    rv = finite(get(potential, "rv_fm", "r0", "rv", default=1.2), "potential.rv_fm", minimum=0.01)
    av = finite(get(potential, "av_fm", "a0", "av", default=0.65), "potential.av_fm", minimum=0.01)
    w = finite(get(potential, "w_mev", "w0", "w", default=10.0), "potential.w_mev", minimum=0)
    rw = finite(get(potential, "rw_fm", "imag_r0", "rw", default=1.2), "potential.rw_fm", minimum=0.01)
    aw = finite(get(potential, "aw_fm", "imag_a", "aw", default=0.65), "potential.aw_fm", minimum=0.01)
    wd = finite(get(potential, "wd_mev", "surface_w0", "wd", default=0.0), "potential.wd_mev", minimum=0)
    wdr = finite(
        get(potential, "wdr_fm", "surface_imag_r0", "wdr", default=rw), "potential.wdr_fm", minimum=0.01
    )
    wda = finite(
        get(potential, "wda_fm", "surface_imag_a", "wda", default=aw), "potential.wda_fm", minimum=0.01
    )
    vso = finite(
        get(potential, "vso_mev", "spin_orbit_v0", "vso", default=0.0), "potential.vso_mev", minimum=0
    )
    rso = finite(
        get(potential, "rso_fm", "spin_orbit_real_r0", "rso", default=1.1), "potential.rso_fm", minimum=0.01
    )
    aso = finite(
        get(potential, "aso_fm", "spin_orbit_real_a", "aso", default=0.65), "potential.aso_fm", minimum=0.01
    )
    vsoi = finite(
        get(potential, "vsoi_mev", "spin_orbit_w0", "vsoi", default=0.0), "potential.vsoi_mev", minimum=0
    )
    rc = finite(get(potential, "rc_fm", "coulomb_r0", "rc", default=1.25), "potential.rc_fm", minimum=0.01)

    thmin = finite(get(angles, "min_deg", "min", default=0.0), "angles.min_deg", minimum=0)
    thmax = finite(get(angles, "max_deg", "max", default=180.0), "angles.max_deg", minimum=0)
    thinc = finite(get(angles, "step_deg", "step", default=1.0), "angles.step_deg", minimum=1e-6)
    if thmax <= thmin or thmax > 180:
        raise ValueError("angles.max_deg must be > min_deg and <= 180")
    absolute = bool(get(angles, "absolute_cross_section", default=True))
    fresco_thmax = -abs(thmax) if absolute else abs(thmax)

    hcm = finite(get(numerics, "hcm_fm", "radial_step", "hcm", default=0.05), "numerics.hcm_fm", minimum=1e-5)
    rmatch = finite(
        get(numerics, "rmatch_fm", "rmax", "rmatch", default=40.0), "numerics.rmatch_fm", minimum=1.0
    )
    jtmax = finite(get(numerics, "jtmax", "lmax", default=80.0), "numerics.jtmax", minimum=0)
    absend = finite(get(numerics, "absend_mb", "absend", default=0.001), "numerics.absend_mb")

    title = str(
        payload.get("title") or f"{projectile['name']}+{target['name']} elastic scattering generated by NRV"
    )[:78]
    title = " ".join(title.splitlines())
    lines = [
        f"{title};",
        "NAMELIST",
        f" &FRESCO hcm={hcm:.8g} rmatch={rmatch:.8g}",
        f"  jtmin=0.0 jtmax={jtmax:.8g} absend={absend:.8g}",
        f"  thmin={thmin:.8g} thmax={fresco_thmax:.8g} thinc={thinc:.8g}",
        "  chans=1 smats=2 xstabl=1",
        f"  elab={energy:.10g} /",
        f" &PARTITION namep='{projectile['name']}' massp={projectile['a']:.10g} zp={projectile['z']:.10g}",
        f"  namet='{target['name']}' masst={target['a']:.10g} zt={target['z']:.10g} qval=0.0 nex=1 /",
        f" &STATES jp={projectile['spin']:.8g} bandp={projectile['parity']} ep=0.0 cpot=1",
        f"  jt={target['spin']:.8g} bandt={target['parity']} et=0.0 /",
        " &PARTITION /",
        f" &POT kp=1 ap={projectile['a']:.10g} at={target['a']:.10g} rc={rc:.10g}",
        f"  v={v:.10g} rv={rv:.10g} av={av:.10g}",
        f"  w={w:.10g} rw={rw:.10g} aw={aw:.10g}",
    ]
    if wd > 0:
        lines.append(f"  wd={wd:.10g} wdr={wdr:.10g} wda={wda:.10g}")
    if vso > 0 or vsoi > 0:
        lines.append(
            f"  vso={vso:.10g} rso={rso:.10g} aso={aso:.10g} vsoi={vsoi:.10g} rsoi={rso:.10g} asoi={aso:.10g}"
        )
    lines.extend([" /", " &POT /", " &OVERLAP /", " &COUPLING /", ""])
    summary = {
        "projectile": projectile,
        "target": target,
        "energy_mev": energy,
        "observable": "absolute differential cross section" if absolute else "ratio to Rutherford",
        "angles": {"min_deg": thmin, "max_deg": thmax, "step_deg": thinc},
        "numerics": {"hcm_fm": hcm, "rmatch_fm": rmatch, "jtmax": jtmax, "absend_mb": absend},
        "potential": {
            "v_mev": v,
            "rv_fm": rv,
            "av_fm": av,
            "w_mev": w,
            "rw_fm": rw,
            "aw_fm": aw,
            "wd_mev": wd,
            "wdr_fm": wdr,
            "wda_fm": wda,
            "vso_mev": vso,
            "rc_fm": rc,
        },
    }
    return "\n".join(lines), summary


def configured_executable() -> Path | None:
    value = os.getenv("FRESCO_EXECUTABLE", "").strip()
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("FRESCO_EXECUTABLE must be an absolute operator-configured path")
    path = path.resolve()
    if not path.is_file() or (os.name == "nt" and path.suffix.lower() != ".exe"):
        raise ValueError("FRESCO_EXECUTABLE is not an available native executable")
    return path


def numeric_row(line: str) -> list[float] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith(("#", "@", "!", "&")):
        return None
    values = []
    for token in re.split(r"[\s,]+", stripped):
        try:
            value = float(token.replace("D", "E").replace("d", "e"))
        except ValueError:
            continue
        if math.isfinite(value):
            values.append(value)
    return values if len(values) >= 2 else None


def parse_angular_distribution(output_dir: Path) -> tuple[list[dict[str, float]], str | None]:
    candidates = [output_dir / name for name in ("fort.16", "fort.200", "fort.201", "fort.202")]
    candidates.extend(sorted(output_dir.glob("*.dat")))
    best: list[dict[str, float]] = []
    best_source: str | None = None
    for path in candidates:
        if not path.is_file() or path.stat().st_size > 50_000_000:
            continue
        blocks: list[list[dict[str, float]]] = [[]]
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() == "&":
                blocks.append([])
                continue
            row = numeric_row(line)
            if not row:
                continue
            angle, value = row[0], row[1]
            if 0 <= angle <= 180.0001 and math.isfinite(value):
                blocks[-1].append({"angle_deg": angle, "value": value})
        for block in blocks:
            if len(block) < 4:
                continue
            monotonic = sum(
                block[i]["angle_deg"] >= block[i - 1]["angle_deg"] for i in range(1, len(block))
            ) / max(1, len(block) - 1)
            if monotonic >= 0.9 and len(block) > len(best):
                best, best_source = block, path.name
    return best, best_source


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    input_path = Path(args.input)
    output_json = Path(args.output)
    output_dir = output_json.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("NRV module payload must be a JSON object")

    if "fresco_executable" in payload:
        raise ValueError("FRESCO executable paths are configured by the operator")
    fresco_input, summary = build_input(payload)
    input_file = output_dir / "fresco.in"
    input_file.write_text(fresco_input, encoding="utf-8")
    run_requested = bool(payload.get("run_fresco", False))
    executable = configured_executable() if run_requested else None

    result: dict[str, Any] = {
        "ok": True,
        "adapter": "nrv-fresco-elastic",
        "mode": "input_only",
        "run_requested": run_requested,
        "executable_found": bool(executable),
        "generated_input": "fresco.in",
        "input_summary": summary,
        "notes": [
            "FRESCO uses negative THMAX to request absolute elastic differential cross sections; positive THMAX gives the Rutherford ratio.",
            "The adapter does not bundle a third-party FRESCO binary.",
        ],
    }
    if run_requested:
        if executable is None:
            raise RuntimeError("run_fresco=true requires an operator-configured FRESCO_EXECUTABLE")
        stdout_path = output_dir / "fresco.out"
        stderr_path = output_dir / "fresco.err"
        with (
            input_file.open("r", encoding="utf-8") as stdin_handle,
            stdout_path.open("w", encoding="utf-8") as stdout_handle,
            stderr_path.open("w", encoding="utf-8") as stderr_handle,
        ):
            completed = subprocess.run(
                [str(executable)],
                cwd=str(output_dir),
                stdin=stdin_handle,
                stdout=stdout_handle,
                stderr=stderr_handle,
                text=True,
                timeout=float(payload.get("fresco_timeout_seconds", 540)),
                check=False,
                shell=False,
            )
        result.update(
            {"mode": "fresco_run", "executable": str(executable), "exit_code": completed.returncode}
        )
        if completed.returncode != 0:
            tail = stderr_path.read_text(encoding="utf-8", errors="replace")[-4000:]
            raise RuntimeError(f"FRESCO exited with code {completed.returncode}: {tail or 'empty stderr'}")
        rows, source = parse_angular_distribution(output_dir)
        if rows:
            csv_path = output_dir / "angular_distribution.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["angle_deg", "value"])
                writer.writeheader()
                writer.writerows(rows)
            result["angular_distribution"] = {"source": source, "rows": len(rows), "file": csv_path.name}
        else:
            result["angular_distribution"] = {
                "rows": 0,
                "warning": "No monotonic two-column angular distribution could be identified automatically; inspect fort.* files.",
            }

    output_json.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    print(f"NRV FRESCO adapter completed in {result['mode']} mode")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
