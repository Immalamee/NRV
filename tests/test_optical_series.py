import copy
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


def test_stitch_averages_overlap_without_modifying_input(series):
    request, right = series
    stitched = request.model_copy(update={"stitch_series": True})
    for _ in range(2):
        result = calculate_elastic_scattering(stitched)
        assert result["quality_before"]["points"] == 36
        assert len(result["experimental_measurements"]) == 36
        sources = result["experimental_series"][0]["display_series"]
        assert [row["series_id"] for row in sources] == ["left", "right"]
        colors = {p["angle_deg"]: p["display_series_id"] for p in result["experimental_measurements"]}
        assert colors[20] == colors[45] == "left"
        assert colors[62] == "right"
        assert len(right["points"]) == 25
        points = result["data_card"]["comparison_points"]
        assert [p["series_id"] for p in points if p["angle_deg"] == 45] == ["combined"]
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
    assert set(result["quality_after"]["by_series"]) == {"combined"}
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
    assert overlap[0]["series_id"] == "combined"
    assert overlap[0]["value"] == pytest.approx(before["value"] / 1.05)
    assert overlap[0]["uncertainty"] == pytest.approx(before["uncertainty"] / math.sqrt(2))
    assert overlap[0]["contributors"][1]["source_angle_unit"] == "rad"
    assert overlap[0]["contributors"][1]["source_value_unit"] == "1e1 b/sr"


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
    assert overlap["value"] == pytest.approx(expected["value"] / 1.05)
    assert overlap["uncertainty"] == pytest.approx(expected["uncertainty"] / math.sqrt(2))
    assert overlap["contributors"][1]["source_value_unit"] == "%"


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


def test_validate_series_reports_retained_points(series):
    from app.api.schemas import DatasetSeriesRequest
    from app.api.workspace import dataset_validate_series

    request, _ = series
    args = DatasetSeriesRequest(
        dataset_ids=request.dataset_series_ids,
        projectile="p",
        target="V-51",
        energy_mev=7.25,
        energy_frame="lab",
    )
    for stitch, count in [(False, 37), (True, 36)]:
        args.stitch_series = stitch
        result = dataset_validate_series(args)
        assert result["original_points"] == 37
        assert result["selected_points"] == count


def test_catalog_duplicate_identity():
    point = dict(angle_deg=30.0, value=1.0, uncertainty=0.1)
    other = dict(point, angle_deg=40.0)
    frame = dict(authors=["A"], points=[point, other], energy_mev=7.25)
    key = dataset_catalog.fingerprint(frame)
    assert key == dataset_catalog.fingerprint(dict(frame, id="copy", points=[other, dict(point, id="new")]))
    for change in [
        dict(authors=["B"]),
        dict(reference="other"),
        dict(energy_mev=7.250001),
        dict(y_unit="b/sr"),
        dict(angle_frame="lab"),
        dict(normalization=2),
        dict(points=[point, other, other]),
        *[
            dict(points=[dict(point, **delta), other])
            for delta in (
                dict(angle_deg=30.00001),
                dict(value=1.000001),
                dict(uncertainty=0.2),
            )
        ],
    ]:
        assert key != dataset_catalog.fingerprint(dict(frame, **change))


def test_stitch_duplicate_reordered_set_does_not_bias_mean(monkeypatch):
    rows = {
        "a": [(10, 5), (20, 2)],
        "copy": [(20.00001, 2.00001), (10, 5)],
        "b": [(20, 8), (30, 3)],
        "c": [(20, 11), (40, 4)],
    }
    frames = [
        measurement(key, pairs, source_id="paper-a" if key in {"a", "copy"} else key)
        for key, pairs in rows.items()
    ]
    original = copy.deepcopy(frames)
    result = combine(monkeypatch, frames)
    points = result["points"]
    assert [(p["angle_deg"], p["value"]) for p in points] == [(10, 5), (20, 7), (30, 3), (40, 4)]
    assert len(points[1]["contributors"]) == 3
    assert sum(len(f["points"]) for f in frames) == 8
    assert frames == original


SYSTEM = dict(projectile="p", target="V-51", energy_frame="lab", energy_mev=7.25)


def measurement(name, pairs=((10, 5), (20, 2)), **fields):
    return dict(
        SYSTEM,
        id=name,
        reaction_type="elastic",
        angle_frame="cm",
        value_frame="cm",
        observable=dataset_catalog.ABSOLUTE,
        x_unit="deg",
        y_unit="mb/sr",
        points=[dict(angle_deg=x, value=y, uncertainty=0.3) for x, y in pairs],
        **fields,
    )


def combine(monkeypatch, frames):
    monkeypatch.setattr(
        dataset_catalog, "_read", lambda path, limit: [] if path == dataset_catalog.EVENTS else frames
    )
    return dataset_catalog.working_dataset([f["id"] for f in frames], stitch_series=True, **SYSTEM)


@pytest.mark.parametrize(
    "change",
    [
        {"author": "Jones"},
        {"doi": "10.1/other"},
        {"source_id": "O0142008"},
        {"energy_mev": 7.251},
        {"reaction": "other"},
        {"metadata": {"source_angle_frame": "lab"}},
        {"normalization": 1},
        {"metadata": {"published_normalization": {"source": "paper"}}},
    ],
)
def test_distinct_series(monkeypatch, change):
    a = measurement("A", source_id="O0142007")
    c = dict(a, id="C", **change)
    assert len(combine(monkeypatch, [a, c])["points"][0]["contributors"]) == 2


def test_unconfirmed_origin(monkeypatch):
    for fields in ({}, {"authors": ["unknown"]}, {"source": "user_csv", "source_id": "data.csv"}):
        a = measurement("A", **fields)
        assert len(combine(monkeypatch, [a, dict(a, id="C")])["points"][0]["contributors"]) == 2


def test_source_priority_and_errors(monkeypatch):
    a = measurement("A", authors=[" J.  Lee "], doi="https://doi.org/10.1/A")
    ap = measurement("Ap", [(20.00001, 2.00001), (10, 5)], metadata={"author": "j. lee", "doi": "10.1/a"})
    b = measurement("B", [(20, 8), (30, 3)])
    c = dict(a, id="C", authors=["K. Lee"])
    for frames, mean, ids in [([a, ap, b], 5, "AB"), ([a, c, b], 4, "ACB"), ([b, a, c, ap], 4, "BAC")]:
        result = combine(monkeypatch, frames)
        assert [(p["angle_deg"], p["value"]) for p in result["points"]] == [(10, 5), (20, mean), (30, 3)]
        point = result["points"][1]
        assert [p["series_id"] for p in point["contributors"]] == list(ids)
        assert point["display_series_id"] == ids[0]
        assert point["uncertainty"] == pytest.approx(0.3 / math.sqrt(len(ids)))
        assert result["metadata"]["duplicates"] == ({"Ap": "A"} if ap in frames else {})


@pytest.mark.parametrize("field", ["angle_deg", "value"])
def test_decimal_boundaries(monkeypatch, field):
    assert dataset_catalog._four_places(-2.00005) == -20001
    for value, expected in [(2.000049, 20000), (2.000050, 20001), (2.000051, 20001)]:
        assert dataset_catalog._four_places(value) == expected
        a, b = [measurement(i, [(2, 2)], source_id="paper") for i in "AB"]
        b["points"][0][field] = value
        assert bool(combine(monkeypatch, [a, b])["metadata"]["duplicates"]) == (expected == 20000)


@pytest.mark.parametrize(
    "change",
    [
        {"uncertainty": 0.30000000001},
        {"uncertainty": None},
        {"uncertainty": 0},
        {"uncertainty_kind": "relative"},
        {"error_unit": "%"},
        {"source_uncertainty": 0.3},
        {"value": 2.001},
    ],
)
def test_point_identity(monkeypatch, change):
    a, b = [measurement(i, [(10, 2), (10, 2)], source_id="paper") for i in "AB"]
    b["points"][0].update(change)
    assert len(combine(monkeypatch, [a, b])["points"][0]["contributors"]) == 4
    a["points"][1].update(change)
    assert combine(monkeypatch, [a, b])["metadata"]["duplicates"] == {"B": "A"}
    b["points"].pop()
    assert len(combine(monkeypatch, [a, b])["points"][0]["contributors"]) == 3


def test_catalog_roundtrip_and_preview(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services import kb_store, opticmod_fit

    path = tmp_path / "frames.jsonl"
    events = tmp_path / "events.jsonl"
    monkeypatch.setitem(kb_store.PATHS, "datasets", path)
    monkeypatch.setattr(dataset_catalog, "EVENTS", events)
    a = measurement("A", source_id="paper")
    for row in [
        a,
        dict(a, id="Ap"),
        dict(a, id="C", source_id="other"),
        measurement("B", [(20, 8), (30, 3)]),
        dict(a, id="bad", target="Ni-58"),
    ]:
        kb_store._append(path, row)
    initial = path.read_bytes()
    client = TestClient(app)
    merge = "/api/datasets/merge"
    validate = "/api/datasets/validate-series"
    for ids, code in [(["A"], 422), (["A", "A"], 400), (["A", "Ap"], 400), (["A", "bad"], 400)]:
        assert client.post(merge, json={"dataset_ids": ids}).status_code == code
    assert not events.exists()
    ids = ["A", "Ap", "A", "C", "B"]
    result = client.post(validate, json=dict(SYSTEM, dataset_ids=ids, stitch_series=True)).json()
    assert result["duplicates"] == {"Ap": "A"}
    preview = result["preview"]
    assert preview["points"][1]["value"] == 4
    assert [s["series_id"] for s in preview["display_series"]] == ["A", "C", "B"]
    request = dict(SYSTEM, dataset_series_ids=ids, stitch_series=True)
    calc = client.post("/api/optical/calculate?save_run=false", json=dict(request, solver_mode="numerov"))
    assert calc.json()["experimental_measurements"] == preview["points"]
    snapshot = opticmod_fit.snapshot(dict(request, solver_mode="nrv_original", fit=True))
    assert snapshot["experimental_points"] == preview["points"]
    assert snapshot["fit_series"][0]["duplicate_ids"] == ["Ap"]
    bad_request = dict(
        request,
        solver_mode="nrv_original",
        fit=True,
        fit_strategy="smart",
        fit_kernel="smart_fit_rc",
        dataset_series_ids=["A", "bad"],
        experimental_points=preview["points"],
    )
    rejected = client.post("/api/optical/calculate?save_run=false", json=bad_request)
    assert rejected.status_code == 422
    assert "target" in rejected.json()["detail"]
    assert path.read_bytes() == initial
    assert client.post(merge, json={"dataset_ids": ids}).json()["saved"]
    saved = kb_store._read(path, 1)[0]
    assert saved["metadata"]["duplicates"] == {"Ap": "A"}
    assert saved["metadata"]["merged_from"] == ["A", "C", "B"]
    assert [p["series_id"] for p in saved["points"]] == list("AABBCC")
    assert [p["value"] for p in saved["points"]] == [5, 2, 8, 3, 5, 2]
    assert set(dataset_catalog._states()) == {"A", "B", "C"}


@pytest.mark.parametrize("pairs", [[], [(20, float("inf"))], [(10, "bad")], [(float("nan"), 2)]])
def test_bad_points_are_rejected_before_comparison(monkeypatch, pairs):
    a = measurement("A", source_id="paper")
    with pytest.raises(ValueError, match="angular measurement"):
        combine(monkeypatch, [a, measurement("B", pairs, source_id="paper")])


def test_same_numbers_after_conversion_are_not_copies(monkeypatch):
    a = measurement("A", [(30, 1)], source_id="paper")
    ratio = dict(a, id="R", observable=dataset_catalog.RUTHERFORD_RATIO, y_unit="1")
    absolute = dataset_catalog.prepare_calculation_series(ratio)["absolute_points"][0]
    a = dict(a, points=[dict(angle_deg=30, value=absolute["value"], uncertainty=absolute["uncertainty"])])
    result = combine(monkeypatch, [ratio, a])
    assert result["metadata"]["duplicates"] == {}
    assert len(result["points"][0]["contributors"]) == 2
    assert result["points"][0]["value"] == absolute["value"]


def test_exfor_record_and_author_order(monkeypatch):
    a = measurement(
        "A",
        source="exfor_api",
        doi="10.1/test",
        metadata={
            "exfor_record": {"id": "O0142007", "A1": ["Lee", "Jones"]},
        },
    )
    for entry, names in [("O0142008", ["Lee", "Jones"]), ("O0142007", ["Jones", "Lee"])]:
        other = dict(a, id="B", metadata={"exfor_record": {"id": entry, "A1": names}})
        assert combine(monkeypatch, [a, other])["metadata"]["duplicates"] == {}


def test_only_copies_keep_repeated_angles(monkeypatch):
    a = measurement("A", [(10, 5), (10, 6)], source_id="paper")
    result = combine(monkeypatch, [a, dict(a, id="B")])
    assert [point["value"] for point in result["points"]] == [5, 6]
    assert all("contributors" not in p for p in result["points"])
