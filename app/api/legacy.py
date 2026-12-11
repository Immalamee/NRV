from __future__ import annotations

import json

from fastapi import APIRouter, File, Form, UploadFile

from app.services.kb_store import (
    append_dataset_frame,
    append_validation_report,
    read_validation_reports,
)
from app.services.legacy_io import parse_legacy_experimental, parse_legacy_input
from app.services.optical_model import (
    OpticalModelInput,
)
from app.services.validation import validate_cross_section, validate_potential

router = APIRouter()


@router.post("/legacy/parse-input")
async def legacy_parse_input(file: UploadFile = File(...)):
    return parse_legacy_input(file.filename or "legacy_input.txt", await file.read())


@router.post("/legacy/parse-experimental")
async def legacy_parse_experimental(
    file: UploadFile = File(...),
    projectile: str | None = Form(None),
    target: str | None = Form(None),
    energy_mev: float | None = Form(None),
    save: bool = Form(True),
):
    parsed = parse_legacy_experimental(
        file.filename or "legacy.els", await file.read(), projectile, target, energy_mev
    )
    if save and parsed.get("dataset_frame"):
        parsed["storage"] = append_dataset_frame(parsed["dataset_frame"], source="legacy_experimental")
    return parsed


@router.post("/legacy/validate-cross-section")
async def legacy_validate_cross_section(
    file: UploadFile = File(...),
    projectile: str = Form("n"),
    target: str = Form("Fe-56"),
    energy_mev: float = Form(5.0),
    model_json: str = Form("{}"),
    normalize: bool = Form(True),
    save: bool = Form(True),
):
    overrides = json.loads(model_json or "{}")
    model_input = OpticalModelInput(projectile=projectile, target=target, energy_mev=energy_mev, **overrides)
    report = validate_cross_section(file.filename or "crsect.dat", await file.read(), model_input, normalize)
    if save:
        report["storage"] = append_validation_report(report)
    return report


@router.post("/legacy/validate-potential")
async def legacy_validate_potential(
    file: UploadFile = File(...),
    projectile: str = Form("n"),
    target: str = Form("Fe-56"),
    energy_mev: float = Form(5.0),
    model_json: str = Form("{}"),
    save: bool = Form(True),
):
    overrides = json.loads(model_json or "{}")
    model_input = OpticalModelInput(projectile=projectile, target=target, energy_mev=energy_mev, **overrides)
    report = validate_potential(file.filename or "Pot.txt", await file.read(), model_input)
    if save:
        report["storage"] = append_validation_report(report)
    return report


@router.get("/legacy/validation-reports")
def validation_reports(limit: int = 50):
    return {"items": read_validation_reports(limit)}
