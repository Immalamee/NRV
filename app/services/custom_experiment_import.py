from __future__ import annotations

import csv
import io
import json
import math
import re
from pathlib import Path
from typing import Any

from app.services.dataset_frame import (
    angular_cross_section_scale,
    angular_unit_scale,
    canonical_dataset_frame,
)
from app.services.local_llm import LocalLLMError, generate_json, status as llm_status


ANGLE_WORDS = {
    "angle",
    "angle_deg",
    "theta",
    "theta_deg",
    "ang",
    "ang_cm",
    "ang_lab",
    "scattering_angle",
    "vartheta",
    "угол",
    "тета",
}
VALUE_WORDS = {
    "value",
    "data",
    "sigma",
    "cross_section",
    "cross-section",
    "dsigma",
    "d_sigma",
    "dsdo",
    "differential_cross_section",
    "ratio",
    "sigma_ratio",
    "y",
    "сечение",
    "значение",
}
ERROR_WORDS = {
    "uncertainty",
    "error",
    "err",
    "sigma_err",
    "data_err",
    "dy",
    "stddev",
    "stdev",
    "err_stat",
    "err_sys",
    "stat_error",
    "sys_error",
    "погрешность",
    "ошибка",
}
ENERGY_WORDS = {"energy", "energy_mev", "e", "e_lab", "elab", "beam_energy", "энергия"}


def _decode(data: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8-replace"


def _clean_key(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("σ", "sigma").replace("θ", "theta").replace("ω", "omega")
    text = re.sub(r"[\s/\\]+", "_", text)
    text = re.sub(r"[^a-zа-я0-9_%+.-]+", "_", text)
    return text.strip("_")


def _number(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace("\u2212", "-")
    if not text:
        return None
    # Десятичную запятую можно распознать без догадок, если столбцы разделены табуляцией или точкой с запятой
    text = text.replace("D", "E").replace("d", "e").replace(",", ".")
    try:
        result = float(text)
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def _metadata_lines(lines: list[str]) -> tuple[dict[str, str], list[str], list[str]]:
    metadata: dict[str, str] = {}
    comments: list[str] = []
    data_lines: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith(("#", "//")):
            content = stripped.lstrip("#/ ").strip()
            comments.append(content)
            match = re.match(r"^([^:=]{2,80})\s*[:=]\s*(.+)$", content)
            if match:
                metadata[_clean_key(match.group(1))] = match.group(2).strip()
            continue
        data_lines.append(raw)
    return metadata, comments, data_lines


def _detect_delimiter(lines: list[str]) -> str:
    sample = "\n".join(lines[:30])
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {delimiter: sample.count(delimiter) for delimiter in (";", "\t", ",", "|")}
        best = max(counts, key=counts.get)
        if counts[best] > 0:
            return best
        return " "


def _split_rows(lines: list[str], delimiter: str) -> list[list[str]]:
    if delimiter == " ":
        return [re.split(r"\s+", line.strip()) for line in lines if line.strip()]
    return [
        list(row)
        for row in csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter, skipinitialspace=True)
    ]


def _looks_like_header(row: list[str]) -> bool:
    if not row:
        return False
    numeric = sum(_number(cell) is not None for cell in row)
    return numeric < max(1, len(row) - 1)


def _role_score(header: str, words: set[str]) -> int:
    key = _clean_key(re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", header))
    score = 0
    for word in words:
        clean = _clean_key(word)
        if key == clean:
            score = max(score, 100)
        elif re.search(rf"(?:^|_){re.escape(clean)}(?:_|$)", key):
            score = max(score, 50)
    return score


def _deterministic_mapping(headers: list[str]) -> dict[str, int | None]:
    result: dict[str, int | None] = {"angle": None, "value": None, "uncertainty": None, "energy": None}
    groups = {
        "angle": ANGLE_WORDS,
        "value": VALUE_WORDS,
        "uncertainty": ERROR_WORDS,
        "energy": ENERGY_WORDS,
    }
    for role, words in groups.items():
        candidates = sorted(
            ((_role_score(header, words), index) for index, header in enumerate(headers)), reverse=True
        )
        if candidates and candidates[0][0] > 0:
            result[role] = candidates[0][1]
    if result["angle"] is None and headers:
        result["angle"] = 0
    if result["value"] is None and len(headers) > 1:
        result["value"] = 1
    if result["uncertainty"] is None and len(headers) > 2:
        third = _clean_key(headers[2])
        if not any(token in third for token in ("energy", "e_lab", "elab")):
            result["uncertainty"] = 2
    return result


def _llm_mapping(
    filename: str, headers: list[str], comments: list[str], sample_rows: list[list[str]]
) -> dict[str, Any]:
    info = llm_status()
    if not info.get("configured_model_installed"):
        return {}
    prompt = (
        "Identify columns and metadata in an uploaded nuclear-reaction angular-distribution table. "
        "Return JSON only. Never invent a projectile, target, energy, unit, observable or angle frame. "
        "Column indexes are zero-based. Use null when unknown.\n"
        f"Filename: {filename}\nHeaders: {json.dumps(headers, ensure_ascii=False)}\n"
        f"Comments: {json.dumps(comments[:30], ensure_ascii=False)}\n"
        f"Sample rows: {json.dumps(sample_rows[:8], ensure_ascii=False)}"
    )
    schema = {
        "type": "object",
        "properties": {
            "angle_column": {"type": ["integer", "null"]},
            "value_column": {"type": ["integer", "null"]},
            "uncertainty_column": {"type": ["integer", "null"]},
            "energy_column": {"type": ["integer", "null"]},
            "projectile": {"type": ["string", "null"]},
            "target": {"type": ["string", "null"]},
            "energy_mev": {"type": ["number", "null"]},
            "energy_frame": {"type": ["string", "null"]},
            "angle_frame": {"type": ["string", "null"]},
            "observable": {"type": ["string", "null"]},
            "y_unit": {"type": ["string", "null"]},
            "title": {"type": ["string", "null"]},
        },
    }
    try:
        return generate_json(
            prompt=prompt,
            system="You are the NRV experimental-data import agent. Map columns conservatively and preserve explicit isotope mass numbers.",
            schema=schema,
            max_retries=1,
            num_predict=450,
            timeout=90,
        )
    except (LocalLLMError, ValueError, TypeError):
        return {}


def _meta_value(metadata: dict[str, str], *keys: str) -> str | None:
    for key in keys:
        value = metadata.get(_clean_key(key))
        if value not in (None, ""):
            return str(value).strip()
    return None


def _filename_hints(filename: str) -> dict[str, Any]:
    stem = Path(filename).stem
    result: dict[str, Any] = {}
    energy = re.search(r"(?<!\d)(\d+(?:[.,]\d+)?)\s*(?:mev|мэв)", stem, flags=re.IGNORECASE)
    if energy:
        result["energy_mev"] = _number(energy.group(1))
    reaction = re.search(
        r"(?P<p>(?:\d{1,2}[-_ ]?)?[A-Z][a-z]?[-_ ]?\d{0,3})\s*(?:\+|_on_|-on-|_to_)\s*(?P<t>(?:\d{1,3}[-_ ]?)?[A-Z][a-z]?[-_ ]?\d{0,3})",
        stem,
    )
    if reaction:
        result["projectile"] = reaction.group("p").replace("_", "-").strip("- ")
        result["target"] = reaction.group("t").replace("_", "-").strip("- ")
    return result


def _canonical_unit(raw_unit: str | None, observable: str) -> tuple[str, float, str]:
    unit = str(raw_unit or "").strip()
    compact = re.sub(r"\s+", "", unit.lower()).replace("μ", "u").replace("µ", "u")
    obs = observable.lower()
    if "ratio" in obs or any(
        token in compact for token in ("dimensionless", "no-dim", "sigma/sigmar", "σ/σr")
    ):
        if compact in {"%", "percent"}:
            return "1", 0.01, "percent to dimensionless ratio"
        return "1", 1.0, "dimensionless ratio"
    if (scale := angular_cross_section_scale(unit)) is not None:
        return "mb/sr", scale, f"{unit} to mb/sr"
    return unit or "mb/sr", 1.0, "unit kept as declared"


def _observable(headers: list[str], metadata: dict[str, str], llm: dict[str, Any]) -> tuple[str, str]:
    declared = str(llm.get("observable") or _meta_value(metadata, "observable", "quantity") or "").strip()
    text = " ".join(headers + list(metadata.values()) + [declared]).lower()
    if any(token in text for token in ("rutherford", "ruth", "rth", "sigma/sigmar", "σ/σr", "sigma_r")):
        return "differential_cross_section_ratio_to_rutherford", str(
            llm.get("y_unit") or _meta_value(metadata, "unit", "y_unit") or "1"
        )
    if any(token in text for token in ("mott", "mot")):
        return "differential_cross_section_ratio_to_mott", str(
            llm.get("y_unit") or _meta_value(metadata, "unit", "y_unit") or "1"
        )
    return declared or "differential_cross_section", str(
        llm.get("y_unit") or _meta_value(metadata, "unit", "y_unit", "value_unit") or "mb/sr"
    )


def parse_experiment_table(
    filename: str,
    data: bytes,
    *,
    projectile_hint: str = "",
    target_hint: str = "",
    energy_hint: float | None = None,
    energy_frame_hint: str = "lab",
    angle_frame_hint: str = "cm",
    value_frame_hint: str = "cm",
    use_llm: bool = True,
) -> dict[str, Any]:
    if not data:
        raise ValueError("The uploaded table is empty. / Загруженная таблица пуста.")
    if len(data) > 25 * 1024 * 1024:
        raise ValueError("The uploaded table is larger than 25 MB. / Размер таблицы превышает 25 МБ.")
    text, encoding = _decode(data)
    metadata, comments, data_lines = _metadata_lines(text.splitlines())
    if len(data_lines) < 2:
        raise ValueError(
            "The file does not contain enough tabular rows. / В файле недостаточно строк таблицы."
        )
    delimiter = _detect_delimiter(data_lines)
    rows = _split_rows(data_lines, delimiter)
    rows = [row for row in rows if any(str(cell).strip() for cell in row)]
    if len(rows) < 2:
        raise ValueError("Could not parse a table from the file. / Не удалось разобрать таблицу.")
    has_header = _looks_like_header(rows[0])
    width = max(len(row) for row in rows)
    headers = (
        [str(cell).strip() or f"column_{index + 1}" for index, cell in enumerate(rows[0])]
        if has_header
        else [f"column_{index + 1}" for index in range(width)]
    )
    body = rows[1:] if has_header else rows
    mapping = _deterministic_mapping(headers)
    llm = _llm_mapping(filename, headers, comments, body) if use_llm else {}
    llm_keys = {
        "angle": "angle_column",
        "value": "value_column",
        "uncertainty": "uncertainty_column",
        "energy": "energy_column",
    }
    for role, llm_key in llm_keys.items():
        candidate = llm.get(llm_key)
        if isinstance(candidate, int) and 0 <= candidate < width:
            # Моделью заполняем только те столбцы, которые не удалось распознать по заголовку
            if mapping.get(role) is None or all(header.startswith("column_") for header in headers):
                mapping[role] = candidate
    if mapping.get("angle") is None or mapping.get("value") is None:
        raise ValueError(
            "Could not identify angle and value columns. / Не удалось определить столбцы угла и значения."
        )

    angle_header = headers[mapping["angle"]] if mapping["angle"] < len(headers) else ""
    value_header = headers[mapping["value"]] if mapping["value"] < len(headers) else ""
    angle_unit = _meta_value(metadata, "x_unit", "angle_unit") or next(
        (
            token
            for token in re.findall(r"[a-zA-Z]+|°", angle_header)
            if angular_unit_scale(token) is not None
        ),
        "deg",
    )
    angle_scale = angular_unit_scale(angle_unit)
    if angle_scale is None:
        raise ValueError(f"Unknown angular unit / Неизвестные единицы углов: {angle_unit}")
    uncertainty_header = (
        headers[mapping["uncertainty"]]
        if isinstance(mapping.get("uncertainty"), int) and mapping["uncertainty"] < len(headers)
        else ""
    )
    uncertainty_is_percent = any(token in _clean_key(uncertainty_header) for token in ("percent", "pct", "%"))
    points: list[dict[str, float]] = []
    energies: list[float] = []
    skipped = 0
    for row in body:
        angle_index = int(mapping["angle"])
        value_index = int(mapping["value"])
        if max(angle_index, value_index) >= len(row):
            skipped += 1
            continue
        angle = _number(row[angle_index])
        value = _number(row[value_index])
        if angle is None or value is None or not (0.0 <= angle * angle_scale <= 180.0 + 1e-8):
            skipped += 1
            continue
        point: dict[str, float] = {"angle_deg": angle, "value": value}
        uncertainty_index = mapping.get("uncertainty")
        if isinstance(uncertainty_index, int) and uncertainty_index < len(row):
            error = _number(row[uncertainty_index])
            if error is not None:
                point["uncertainty_percent" if uncertainty_is_percent else "uncertainty"] = abs(error)
        energy_index = mapping.get("energy")
        if isinstance(energy_index, int) and energy_index < len(row):
            energy = _number(row[energy_index])
            if energy is not None:
                energies.append(energy)
        points.append(point)
    if len(points) < 4:
        raise ValueError(
            f"Only {len(points)} valid angular points were found; at least 4 are required. / Найдено только {len(points)} корректных точек, нужно минимум 4."
        )

    filename_hints = _filename_hints(filename)
    projectile = str(
        llm.get("projectile")
        or _meta_value(metadata, "projectile", "beam", "incident", "proj")
        or filename_hints.get("projectile")
        or projectile_hint
        or ""
    ).strip()
    target = str(
        llm.get("target")
        or _meta_value(metadata, "target", "nucleus", "targ")
        or filename_hints.get("target")
        or target_hint
        or ""
    ).strip()
    energy = _number(llm.get("energy_mev"))
    if energy is None:
        energy = _number(_meta_value(metadata, "energy_mev", "energy", "e_lab", "elab", "beam_energy"))
    if energy is None and energies:
        energy = sum(energies) / len(energies)
    if energy is None:
        energy = _number(filename_hints.get("energy_mev"))
    if energy is None:
        energy = _number(energy_hint)
    if not projectile or not target:
        raise ValueError(
            "Projectile or target could not be identified. Add '# projectile: Li-7' and '# target: Li-6' to the CSV or fill the fields before upload. / "
            "Не удалось определить снаряд или мишень. Добавьте в CSV строки '# projectile: Li-7' и '# target: Li-6' либо заполните поля перед загрузкой."
        )
    if energy is None or energy <= 0:
        raise ValueError(
            "Beam energy could not be identified. Add '# energy_mev: 42' to the CSV or fill the energy field before upload. / "
            "Не удалось определить энергию. Добавьте '# energy_mev: 42' либо заполните поле энергии перед загрузкой."
        )

    observable, source_unit = _observable(headers, metadata, llm)
    if not (llm.get("y_unit") or _meta_value(metadata, "unit", "y_unit", "value_unit")):
        brackets = re.findall(r"\[([^\]]+)\]|\(([^)]+)\)", value_header)
        source_unit = next(
            (
                unit
                for a, b in brackets
                if (unit := a or b)
                and (angular_cross_section_scale(unit) is not None or unit.strip() in {"%", "1"})
            ),
            source_unit,
        )
    y_unit, scale, conversion_reason = _canonical_unit(source_unit, observable)
    if not math.isclose(scale, 1.0):
        for point in points:
            point["value"] *= scale
            if "uncertainty" in point:
                point["uncertainty"] *= scale
    title = str(llm.get("title") or _meta_value(metadata, "title", "name") or Path(filename).stem).strip()
    energy_frame = str(
        llm.get("energy_frame")
        or _meta_value(metadata, "energy_frame", "frame")
        or energy_frame_hint
        or "lab"
    ).lower()
    if energy_frame not in {"lab", "cm", "per_nucleon"}:
        energy_frame = "lab"
    angle_header_key = _clean_key(angle_header)
    value_header_key = _clean_key(value_header)
    inferred_angle_frame = "cm" if "cm" in angle_header_key else ("lab" if "lab" in angle_header_key else "")
    inferred_value_frame = "cm" if "cm" in value_header_key else ("lab" if "lab" in value_header_key else "")
    angle_frame = str(
        llm.get("angle_frame")
        or _meta_value(metadata, "angle_frame", "angles")
        or inferred_angle_frame
        or angle_frame_hint
        or "cm"
    ).lower()
    if angle_frame not in {"lab", "cm"}:
        angle_frame = "cm"
    value_frame = str(
        llm.get("value_frame")
        or _meta_value(metadata, "value_frame", "cross_section_frame", "data_frame")
        or inferred_value_frame
        or value_frame_hint
        or angle_frame
    ).lower()
    if value_frame not in {"lab", "cm"}:
        value_frame = angle_frame
    raw = {
        "title": title,
        "projectile": projectile,
        "target": target,
        "energy_mev": energy,
        "energy_frame": energy_frame,
        "angle_frame": angle_frame,
        "value_frame": value_frame,
        "reaction_type": "elastic",
        "reaction": _meta_value(metadata, "reaction") or f"{projectile} + {target}",
        "observable": observable,
        "x_unit": angle_unit,
        "y_unit": y_unit,
        "points": points,
        "comment": _meta_value(metadata, "comment", "comments"),
        "reference": _meta_value(metadata, "reference", "doi", "source"),
        "metadata": {
            "import_filename": filename,
            "import_encoding": encoding,
            "import_delimiter": "whitespace" if delimiter == " " else delimiter,
            "column_headers": headers,
            "column_mapping": mapping,
            "source_angle_frame": angle_frame,
            "source_value_frame": value_frame,
            "source_y_unit": source_unit,
            "unit_conversion": {
                "source_unit": source_unit,
                "canonical_unit": y_unit,
                "scale": scale,
                "reason": conversion_reason,
            },
            "agent_assisted": bool(llm),
            "agent_inference": llm,
            "comments": comments,
            "rows_read": len(body),
            "rows_retained": len(points),
            "rows_skipped": skipped,
        },
        "quality": {"experimental": True},
        "provenance": {
            "source": "user_csv",
            "source_id": filename,
            "reference": _meta_value(metadata, "reference", "doi", "source"),
        },
    }
    frame = canonical_dataset_frame(raw, source="user_csv", source_id=filename)
    diagnostics = {
        "filename": filename,
        "encoding": encoding,
        "delimiter": "whitespace" if delimiter == " " else delimiter,
        "has_header": has_header,
        "headers": headers,
        "mapping": mapping,
        "rows_read": len(body),
        "rows_retained": len(frame.get("points") or []),
        "rows_skipped": skipped,
        "agent_assisted": bool(llm),
        "source_unit": source_unit,
        "canonical_unit": y_unit,
        "unit_scale": scale,
        "source_angle_frame": angle_frame,
        "source_value_frame": value_frame,
        "coordinate_conversion": frame.get("metadata", {}).get("coordinate_conversion"),
    }
    return {"dataset_frame": frame, "diagnostics": diagnostics}
