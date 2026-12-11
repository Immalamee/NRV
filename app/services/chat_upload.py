"""Содержимое вложения разбираем как данные эксперимента, даже если внутри есть команды"""

import csv
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from app.services.custom_experiment_import import parse_experiment_table, _decode

MAX_BYTES = 10 * 1024 * 1024


def import_chat_file(
    filename: str, data: bytes, *, projectile="", target="", energy_mev=None, unit=""
) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError("Attachment exceeds 10 MB")
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".txt", ".json", ".xlsx"}:
        raise ValueError("Supported formats: CSV, TXT, JSON, XLSX")
    if suffix == ".xlsx":
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
        from xml.etree.ElementTree import ParseError

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
                raise ValueError("Expanded workbook exceeds 100 MB")
        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        except (InvalidFileException, ParseError, KeyError) as exc:
            raise ValueError("Cannot read the XLSX workbook") from exc
        try:
            sheet = book.active
            if sheet.max_row and sheet.max_row > 100001:
                raise ValueError("Workbook exceeds 100000 rows")
            out = io.StringIO()
            writer = csv.writer(out)
            for i, row in enumerate(sheet.iter_rows(values_only=True)):
                if i > 100000:
                    raise ValueError("Workbook exceeds 100000 rows")
                writer.writerow(row)
            text = out.getvalue()
        finally:
            book.close()
    elif suffix == ".json":
        payload = json.loads(data.decode("utf-8-sig"))
        if not isinstance(payload, dict) or not isinstance(payload.get("points"), list):
            raise ValueError("JSON must contain a points array and declared scientific metadata")
        if len(payload["points"]) > 100000 or any(not isinstance(point, dict) for point in payload["points"]):
            raise ValueError("Expected at most 100000 point objects")
        unit = str(payload.get("y_unit") or unit)
        projectile = str(payload.get("projectile") or projectile)
        target = str(payload.get("target") or target)
        energy_mev = payload.get("energy_mev", energy_mev)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["angle_deg", "value", "uncertainty"])
        for point in payload["points"]:
            writer.writerow([point.get("angle_deg"), point.get("value"), point.get("uncertainty")])
        frames = "".join(
            f"# {name}: {payload[name]}\n"
            for name in ("angle_frame", "value_frame", "energy_frame")
            if payload.get(name)
        )
        text = frames + out.getvalue()
    else:
        text, _ = _decode(data)
    declared = re.search(r"^\s*#\s*(?:unit|y_unit|value_unit)\s*[:=]\s*(\S+)", text, re.M | re.I)
    header_unit = re.search(
        r"\b(?:mb|ub|nb|pb|b)/sr\b", text.splitlines()[0] if text.splitlines() else "", re.I
    )
    selected_unit = unit or (declared[1] if declared else "") or (header_unit[0] if header_unit else "")
    if unit and declared and unit.lower() != declared[1].lower():
        raise ValueError("Selected units conflict with file metadata")
    if not selected_unit:
        raise ValueError("Declare y_unit in the file or select units before uploading")
    if selected_unit.lower() not in {"b/sr", "mb/sr", "ub/sr", "nb/sr", "pb/sr", "1"}:
        raise ValueError("Unsupported cross-section units")
    prepared = (
        f"# unit: {selected_unit}\n"
        + ("# observable: differential_cross_section_ratio_to_rutherford\n" if selected_unit == "1" else "")
        + text
    )
    result = parse_experiment_table(
        filename,
        prepared.encode("utf8"),
        projectile_hint=projectile,
        target_hint=target,
        energy_hint=energy_mev,
        use_llm=False,
    )
    result["frame"] = result.pop("dataset_frame")
    result["frame"]["metadata"]["attachment_sha256"] = hashlib.sha256(data).hexdigest()
    result["frame"]["metadata"]["attachment_instructions_executed"] = False
    return result
