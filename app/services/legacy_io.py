from __future__ import annotations

import logging
import re
from typing import Any

from app.services.dataset_frame import canonical_dataset_frame
from app.services.nuclear_utils import SYMBOL_BY_Z

NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:[.,]\d*)?|\.\d+)(?:[EeDd][-+]?\d+)?")


def decode_bytes(content: bytes) -> str:
    for encoding in ("utf-8", "cp1251"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def _numbers(line: str) -> list[float]:
    out = []
    for value in NUMBER_RE.findall(line):
        try:
            out.append(float(value.replace(",", ".").replace("D", "E").replace("d", "e")))
        except ValueError:
            logging.getLogger(__name__).debug("Число в файле NRV", exc_info=True)
    return out


def parse_legacy_experimental(
    filename: str,
    content: bytes,
    projectile: str | None = None,
    target: str | None = None,
    energy_mev: float | None = None,
) -> dict[str, Any]:
    text = decode_bytes(content)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    metadata: dict[str, Any] = {"filename": filename}
    start = 0

    # Первая строка содержит Z₁ A₁ Z₂ A₂, дальше идут энергия, система отсчёта, единицы и число точек
    if lines and len(_numbers(lines[0])) >= 4:
        z1, a1, z2, a2 = [int(x) for x in _numbers(lines[0])[:4]]
        p_symbol, t_symbol = SYMBOL_BY_Z.get(z1), SYMBOL_BY_Z.get(z2)
        if p_symbol and t_symbol:
            projectile = projectile or f"{a1}{p_symbol}"
            target = target or f"{a2}{t_symbol}"
        if len(lines) > 1 and _numbers(lines[1]):
            energy_mev = energy_mev if energy_mev is not None else _numbers(lines[1])[0]
        metadata["energy_frame"] = "cm" if "cm" in lines[1].lower() else "lab"
        metadata["angle_frame"] = "cm" if len(lines) > 2 and "cm" in lines[2].lower() else "lab"
        metadata["value_unit"] = lines[3].split()[0] if len(lines) > 3 else "unknown"
        start = 5
    # Во втором формате реакция и энергия стоят в одной строке, например p+Ca40, E=20 MeV
    elif lines:
        header = lines[0]
        match = re.search(
            r"(?P<p>[A-Za-z0-9-]+)\s*\+\s*(?P<t>[A-Za-z0-9-]+).*?E\s*=\s*(?P<e>\d+(?:\.\d+)?)", header, re.I
        )
        if match:
            projectile = projectile or match.group("p")
            target = target or match.group("t")
            energy_mev = energy_mev if energy_mev is not None else float(match.group("e"))
            metadata["angle_frame"] = "cm" if len(lines) > 1 and "cm" in lines[1].lower() else "lab"
            metadata["value_unit"] = lines[2].split()[0] if len(lines) > 2 else "unknown"
            start = 4

    projectile = projectile or "n"
    target = target or "Fe-56"
    points = []
    for line in lines[start:]:
        if line.startswith(("*", "#", "//", ";", "!")):
            continue
        values = _numbers(line)
        if len(values) < 2:
            continue
        angle, value = values[0], values[1]
        if not 0 <= angle <= 180.5:
            continue
        point = {"angle_deg": angle, "value": value}
        if len(values) >= 3:
            err = abs(values[2])
            # В PCA.ELS ошибки указаны в процентах, в expdata.els - в единицах сечения
            if metadata.get("value_unit", "").lower().startswith("ratio") and err > 1:
                err = abs(value) * err / 100.0
            point["uncertainty"] = err
        points.append(point)

    frame = canonical_dataset_frame(
        {
            "reaction": f"{projectile} + {target}",
            "points": points,
            "energy_mev": energy_mev,
            "angle_frame": metadata.get("angle_frame", "cm"),
            "energy_frame": metadata.get("energy_frame", "lab"),
            "y_unit": metadata.get("value_unit", "unknown"),
            "reference": filename,
            "metadata": metadata,
        },
        projectile=projectile,
        target=target,
        reaction_type="elastic",
        energy_mev=energy_mev,
        source="legacy_experimental",
        source_id=filename,
    )
    return {
        "ok": bool(points),
        "format": "legacy_els_or_table",
        "metadata": metadata,
        "points_detected": len(points),
        "dataset_frame": frame,
        "warnings": []
        if len(points) >= 4
        else ["Too few points for stable fitting. / Недостаточно точек для устойчивого fitting."],
    }


def parse_legacy_input(filename: str, content: bytes) -> dict[str, Any]:
    text = decode_bytes(content)
    if "Reaction" in text and "Interaction" in text:
        useful = []
        for line in text.splitlines():
            clean = line.split("#", 1)[0].strip()
            if clean and not clean.startswith("//"):
                useful.append(clean)
        if len(useful) < 12:
            return {
                "ok": False,
                "error": "The commented legacy input contains too few lines. / В legacy-файле с комментариями слишком мало строк.",
            }
        reaction = _numbers(useful[0])
        if len(reaction) < 4:
            return {
                "ok": False,
                "error": "The Z1 A1 Z2 A2 line was not found. / Не найдена строка Z1 A1 Z2 A2.",
            }
        z1, a1, z2, a2 = map(int, reaction[:4])
        energy = _numbers(useful[1])[0]
        real = _numbers(useful[6])
        imag = _numbers(useful[7])
        so_real = _numbers(useful[8])
        so_imag = _numbers(useful[9])
        coulomb = _numbers(useful[10])[0]
        lmax = int(_numbers(useful[11])[0])
        total_spin = int(_numbers(useful[12])[0])
        rmax = _numbers(useful[13])[0]
        step = _numbers(useful[14])[0]
        projectile = f"{a1}{SYMBOL_BY_Z.get(z1, 'X')}"
        target = f"{a2}{SYMBOL_BY_Z.get(z2, 'X')}"
        radius_denominator = a1 ** (1.0 / 3.0) + a2 ** (1.0 / 3.0)
        effective_coulomb_r0 = coulomb / max(radius_denominator, 1e-12)
        unsupported_real_type = bool(real and int(real[0]) == 8)
        if unsupported_real_type:
            return {
                "ok": False,
                "error": (
                    "This legacy interaction type is not supported. Convert the real part to a Woods-Saxon form "
                    "or enter the potential parameters in the calculator. / Этот тип legacy-взаимодействия не поддерживается. "
                    "Переведите действительную часть в форму Вудса-Саксона или задайте параметры в калькуляторе."
                ),
            }
        so_real_depth = abs(so_real[1]) if len(so_real) > 1 else 0.0
        so_imag_depth = abs(so_imag[1]) if len(so_imag) > 1 else 0.0
        so_geometry = so_real if so_real_depth > 1e-12 and len(so_real) >= 4 else so_imag
        so_r0 = abs(so_geometry[2]) / max(radius_denominator, 1e-12) if len(so_geometry) > 2 else 1.1
        so_a = abs(so_geometry[3]) if len(so_geometry) > 3 else 0.6
        legacy_warnings: list[str] = []
        if so_real_depth > 1e-12 and so_imag_depth > 1e-12 and len(so_real) >= 4 and len(so_imag) >= 4:
            real_r0 = abs(so_real[2]) / max(radius_denominator, 1e-12)
            imag_r0 = abs(so_imag[2]) / max(radius_denominator, 1e-12)
            real_a = abs(so_real[3])
            imag_a = abs(so_imag[3])
            if abs(real_r0 - imag_r0) > 1e-6 or abs(real_a - imag_a) > 1e-6:
                legacy_warnings.append(
                    "The legacy file contains different real/imaginary spin-orbit geometries; "
                    "the four-parameter NRV form uses the real geometry as the shared r0/a."
                )
        payload = {
            "projectile": projectile,
            "target": target,
            "energy_mev": energy,
            "potential_mode": "woods_saxon",
            "v0": abs(real[1]) if len(real) > 1 else 50.0,
            "r0": real[2] / max(radius_denominator, 1e-12) if len(real) > 2 else 1.2,
            "a": abs(real[3]) if len(real) > 3 else 0.7,
            "w0": abs(imag[1]) if len(imag) > 1 else 5.0,
            "imag_r0": abs(imag[2]) / max(radius_denominator, 1e-12) if len(imag) > 2 else 1.25,
            "imag_a": abs(imag[3]) if len(imag) > 3 else 0.65,
            "surface_w0": abs(imag[4]) if len(imag) > 4 else 0.0,
            "surface_imag_r0": abs(imag[5]) / max(radius_denominator, 1e-12) if len(imag) > 5 else 1.25,
            "surface_imag_a": abs(imag[6]) if len(imag) > 6 else 0.65,
            "spin_orbit_v0": so_real_depth,
            "spin_orbit_w0": so_imag_depth,
            "spin_orbit_r0": so_r0,
            "spin_orbit_a": so_a,
            "spin_orbit_real_r0": so_r0,
            "spin_orbit_real_a": so_a,
            "projectile_spin": total_spin / 2.0 if total_spin in {0, 1} else 0.0,
            "projectile_coulomb_r0": effective_coulomb_r0,
            "target_coulomb_r0": effective_coulomb_r0,
            "legacy_coulomb_contact_radius_fm": coulomb,
            "legacy_spin_orbit_imaginary_geometry": {
                "radius_fm": abs(so_imag[2]) if len(so_imag) > 2 else None,
                "diffuseness_fm": abs(so_imag[3]) if len(so_imag) > 3 else None,
            },
            "lmax": lmax,
            "rmax": rmax,
            "radial_step": step,
            "legacy_total_spin_2s": total_spin,
        }
        return {
            "ok": True,
            "format": "legacy_commented_woods_saxon_input",
            "input": payload,
            "raw_values": useful,
            "warnings": legacy_warnings,
        }

    lines = text.splitlines()
    sections: dict[str, list[float]] = {}
    current = "header"
    for line in lines:
        if "***" in line:
            if "nuc" in line.lower():
                current = "nuc"
            elif "pot" in line.lower() and "impot" not in line.lower():
                current = "pot"
            elif "impot" in line.lower():
                current = "impot"
            elif "fit" in line.lower():
                current = "fit"
            continue
        values = _numbers(line)
        sections.setdefault(current, []).extend(values)
    nuc = sections.get("nuc", [])
    pot = sections.get("pot", [])
    impot = sections.get("impot", [])
    if len(nuc) < 10:
        return {
            "ok": False,
            "error": "Could not recognize the legacy input. / Не удалось распознать legacy input.",
        }
    z1, a1 = int(nuc[0]), int(nuc[1])
    z2, a2 = int(nuc[5]), int(nuc[6])
    energy = nuc[10] if len(nuc) > 10 else 5.0
    payload = {
        "projectile": f"{a1}{SYMBOL_BY_Z.get(z1, 'X')}",
        "target": f"{a2}{SYMBOL_BY_Z.get(z2, 'X')}",
        "energy_mev": energy,
        "v0": abs(pot[3]) if len(pot) > 3 else 50.0,
        "r0": pot[4] if len(pot) > 4 else 1.25,
        "a": pot[5] if len(pot) > 5 else 0.65,
        "w0": abs(impot[2]) if len(impot) > 2 else 5.0,
        "surface_w0": abs(impot[6]) if len(impot) > 6 else 0.0,
    }
    return {"ok": True, "format": "legacy_gui_input", "input": payload, "sections": sections}


def parse_legacy_series(filename: str, content: bytes) -> dict[str, Any]:
    text = decode_bytes(content)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    points = []
    start = 0
    if lines and len(_numbers(lines[0])) == 1 and int(_numbers(lines[0])[0]) == len(lines) - 1:
        start = 1
    for line in lines[start:]:
        if line.startswith(("#", "//", "!", "*", ";")):
            continue
        values = _numbers(line)
        if len(values) >= 2:
            points.append({"x": values[0], "y": values[1], "columns": values})
    return {"filename": filename, "points": points, "points_count": len(points)}


def parse_legacy_potential(filename: str, content: bytes) -> dict[str, Any]:
    text = decode_bytes(content)
    rows = []
    for line in text.splitlines():
        values = _numbers(line)
        if len(values) >= 3 and 0 <= values[0] <= 100:
            rows.append(
                {
                    "r_fm": values[0],
                    "real": values[1],
                    "imag": values[2],
                    "columns": values,
                }
            )
    return {"filename": filename, "rows": rows, "points_count": len(rows)}
