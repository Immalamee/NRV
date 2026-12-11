import math

import pytest

from app.services import dataset_catalog
from app.services.coordinate_systems import lab_to_cm_cross_section_factor, projectile_cm_angle_to_lab
from app.services.custom_experiment_import import parse_experiment_table
from app.services.optical_model import E2, OpticalModelInput, calculate_elastic_scattering


@pytest.fixture
def series(monkeypatch):
    request = OpticalModelInput(
        projectile="p",
        target="V-51",
        energy_mev=7.25,
        solver_mode="numerov",
        output_angle_min_deg=20,
        output_angle_max_deg=100,
        output_angle_step_deg=1,
        fit_engine="nrv_ai",
    )
    curve = calculate_elastic_scattering(request)["series"]
    values = dict(zip(curve["angles_deg"], curve["calculated_before"], strict=True))
    common = {
        "projectile": "p",
        "target": "V-51",
        "reaction_type": "elastic",
        "energy_mev": 7.25,
        "energy_frame": "lab",
        "angle_frame": "cm",
        "value_frame": "cm",
        "x_unit": "deg",
        "y_unit": "mb/sr",
        "observable": "differential_cross_section",
    }

    def frame(ident, angles, scale):
        return {
            **common,
            "id": ident,
            "source_id": ident,
            "points": [
                {
                    "id": "shared-original-id",
                    "angle_deg": angle,
                    "value": values[angle] * scale,
                    "uncertainty": values[angle] * 0.06,
                }
                for angle in angles
            ],
        }

    left = frame("left", [*range(20, 30), 45, 60], 0.95)
    right = frame("right", [45, *range(62, 86)], 1.05)
    records = [left, right]
    monkeypatch.setattr(
        dataset_catalog, "_read", lambda path, limit: [] if path == dataset_catalog.EVENTS else records
    )
    return request.model_copy(update={"dataset_series_ids": ["left", "right"]}), right


def test_joint_fit_keeps_both_residuals_at_the_same_angle(series):
    request, _ = series
    result = calculate_elastic_scattering(
        request.model_copy(
            update={
                "fit": True,
                "fit_parameters": ["v0"],
                "fit_max_nfev": 12,
            }
        )
    )
    assert result["series"]["calculated_after"]
    quality = result["quality_after"]
    assert quality["points"] == 37
    assert [quality["by_series"][ident]["points"] for ident in ("left", "right")] == [12, 25]
    assert math.isclose(quality["chi2"], sum(row["chi2"] for row in quality["by_series"].values()))
    observations = [p for p in result["data_card"]["comparison_points"] if p["angle_deg"] == 45]
    assert len({point["point_id"] for point in observations}) == 2
    assert {point["series_id"] for point in observations} == {"left", "right"}


def test_fit_stays_positive_with_full_drift_and_relaxed_physical_bounds(series):
    request, _ = series
    request = request.model_copy(
        update={
            "fit": True,
            "fit_parameters": ["w0"],
            "fit_enforce_physical_bounds": False,
            "fit_limit_parameter_drift": True,
            "fit_max_relative_change": 1.0,
            "fit_max_nfev": 12,
        }
    )
    result = calculate_elastic_scattering(request)
    assert result["fit"]["bounds"]["w0"][0] > 0
    assert result["fit"]["parameters"]["w0"] > 0
    with pytest.raises(ValueError, match="No valid positive fitting interval for: w0"):
        calculate_elastic_scattering(request.model_copy(update={"fit_bounds": {"w0": [-1, 0]}}))


def test_stitch_keeps_original_measurements_and_prefers_higher_quality(series):
    request, right = series
    stitched = request.model_copy(update={"stitch_series": True})
    for _ in range(2):
        result = calculate_elastic_scattering(stitched)
        assert result["quality_before"]["points"] == 36
        assert len(result["experimental_measurements"]) == 36
        assert len(right["points"]) == 25
        points = result["data_card"]["comparison_points"]
        assert [p["series_id"] for p in points if p["angle_deg"] == 45] == ["right"]
        assert not any(p["angle_deg"] == 61 for p in points)
        assert 61 in result["series"]["angles_deg"]
    fitted = calculate_elastic_scattering(
        stitched.model_copy(
            update={
                "fit": True,
                "fit_parameters": ["v0"],
                "fit_max_nfev": 12,
            }
        )
    )
    assert fitted["quality_after"]["points"] == 36


def test_stitch_accepts_series_at_different_energies(series):
    request, right = series
    right["energy_mev"] = 25.0
    with pytest.raises(ValueError, match="right: .*energy"):
        calculate_elastic_scattering(request)

    result = calculate_elastic_scattering(
        request.model_copy(
            update={
                "stitch_series": True,
                "fit": True,
                "fit_parameters": ["v0"],
                "fit_max_nfev": 12,
            }
        )
    )
    assert result["input"]["energy_mev"] == request.energy_mev
    assert result["quality_after"]["points"] == 36
    assert set(result["quality_after"]["by_series"]) == {"left", "right"}
    assert result["input"]["fit_limit_parameter_drift"]
    assert result["input"]["fit_max_relative_change"] == 1.0


def test_stitch_aligns_units_angular_coordinates_and_energy_frames(series):
    request, right = series
    before = dict(right["points"][0])
    right.update(
        energy_mev=request.energy_mev * 51 / 52,
        energy_frame="cm",
        angle_frame="lab",
        value_frame="lab",
        x_unit="rad",
        y_unit="1e1 b/sr",
    )
    for point in right["points"]:
        angle = point["angle_deg"]
        jacobian = lab_to_cm_cross_section_factor(angle, "p", "V-51")
        point["angle_deg"] = math.radians(projectile_cm_angle_to_lab(angle, "p", "V-51"))
        point["value"] /= 10000 * jacobian
        point["uncertainty"] /= 10000 * jacobian
    result = calculate_elastic_scattering(request.model_copy(update={"stitch_series": True}))
    overlap = [point for point in result["experimental_measurements"] if abs(point["angle_deg"] - 45) < 1e-8]
    assert len(overlap) == 1
    assert overlap[0]["series_id"] == "right"
    assert overlap[0]["value"] == pytest.approx(before["value"])
    assert overlap[0]["uncertainty"] == pytest.approx(before["uncertainty"])
    assert overlap[0]["source_angle_unit"] == "rad"
    assert overlap[0]["source_value_unit"] == "1e1 b/sr"


def test_stitch_converts_published_rutherford_percentages_to_absolute(series):
    request, right = series
    expected = dict(right["points"][0])
    right.update(observable="differential_cross_section_ratio_to_rutherford", y_unit="%")
    energy_cm = request.energy_mev * 51 / 52
    for point in right["points"]:
        angle = math.radians(point["angle_deg"])
        reference = 10 * (23 * E2 / (4 * energy_cm * math.sin(angle / 2) ** 2)) ** 2
        point["value"] *= 100 / reference
        point["uncertainty"] *= 100 / reference
    result = calculate_elastic_scattering(request.model_copy(update={"stitch_series": True}))
    overlap = next(p for p in result["experimental_measurements"] if p["angle_deg"] == 45)
    assert overlap["value"] == pytest.approx(expected["value"])
    assert overlap["uncertainty"] == pytest.approx(expected["uncertainty"])
    assert overlap["source_value_unit"] == "%"


def test_csv_decodes_scientific_notation_and_units_declared_in_headers():
    data = (
        "# projectile: p\n# target: V-51\n# energy_mev: 7.25\n"
        "theta [rad];value [1e1 b/sr];uncertainty [%]\n"
        "0.5;2e-4;10\n0.6;3e-4;10\n0.7;4e-4;10\n0.8;5e-4;10\n"
    )
    frame = parse_experiment_table("measurements.csv", data.encode(), use_llm=False)["dataset_frame"]
    assert frame["y_unit"] == "mb/sr"
    assert frame["x_unit"] == "deg"
    point = frame["points"][0]
    assert point["angle_deg"] == pytest.approx(math.degrees(0.5))
    assert point["value"] == pytest.approx(2)
    assert point["uncertainty"] == pytest.approx(0.2)


def test_joint_calculation_decodes_legacy_percent_error_without_losing_points(series):
    request, right = series
    right["metadata"] = {"uncertainty_mode": "percent"}
    original = right["points"][0]
    original["uncertainty"] = 6
    right["points"].append(dict(original))
    result = calculate_elastic_scattering(request)
    duplicates = [
        p for p in result["experimental_measurements"] if p["series_id"] == "right" and p["angle_deg"] == 45
    ]
    assert len(duplicates) == 2
    assert result["quality_before"]["points"] == 38
    assert all(
        p["source_uncertainty"] == 6 and math.isclose(p["uncertainty"], p["value"] * 0.06) for p in duplicates
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("projectile", "V-51", "projectile"),
        ("reaction_type", "inelastic", "reaction channel"),
        ("energy_mev", 7.4, "energy"),
        ("energy_frame", "unknown", "energy reference frame"),
        ("angle_frame", "unknown", "angular or cross section reference frame"),
        ("observable", "", "observable"),
        ("y_unit", "counts", "cross section unit"),
        ("normalization", 2, "normalization"),
    ],
)
def test_joint_calculation_names_incompatible_series(series, field, value, message):
    request, right = series
    right[field] = value
    with pytest.raises(ValueError, match=f"right: .*{message}"):
        calculate_elastic_scattering(request)


def test_merge_rejects_different_targets_before_archiving(series, monkeypatch):
    _, right = series
    right["target"] = "Ni-58"
    monkeypatch.setattr(
        dataset_catalog, "append_dataset_frame", lambda *a, **kw: pytest.fail("unexpected write")
    )
    monkeypatch.setattr(dataset_catalog, "set_status", lambda *a: pytest.fail("unexpected archive"))
    with pytest.raises(ValueError, match="мишень"):
        dataset_catalog.merge(["left", "right"])
