import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

from app.services import calculator_adapter as adapter
from app.services.calculator_profile_sources import catalog_option
from app.services.exfor import ExforClient, _rows_from_table, format_exfor_subentry
from app.services import exfor_tables
from app.services import global_omp, optical_model, profile_optical_workflow
from app.services.profile_optical_workflow import Comparison, search_profile_experiment
from app.services.optical_model import parse_system


@pytest.fixture
def descriptors():
    template = Path(__file__).parents[1] / "frontend/calculator-profile-template.zip"
    with ZipFile(template) as zip_file:
        return [json.loads(zip_file.read(f"fixed/{name}.json")) for name in ("input", "output")]


def test_v11_argument_only_keeps_scalar_types_and_derived_values(descriptors, tmp_path):
    inp, out = descriptors
    names = {"enabled": False, "empty": "", "zero": 0, "depth": 2.12346, "twice": 0}
    types = ("boolean", "string", "integer", "number", "number")
    inp["options"] = {
        name: {"type": kind, "label": name, "description": name, "default": value, "required": True}
        for (name, value), kind in zip(names.items(), types)
    }
    inp["options"]["twice"].pop("default")
    inp["options"]["depth"]["precision"] = 3
    inp["schema_version"] = "1.1"
    inp["agent"] = {"mode": "fixed", "derived": {"twice": {"op": "sum", "operands": ["depth", "depth"]}}}
    inp["input"] = {
        "format": "text",
        "template": "",
        "bindings": {name: {"source": "options." + name} for name in names},
    }
    inp["launch"].update(delivery="argv", argv=[{"field": name} for name in names])
    path = tmp_path / "input.json"
    path.write_text(json.dumps(inp), encoding="utf-8")
    adapter._descriptor(path, "input")
    adapter._check_pair(inp, out)
    profile = adapter.Profile(inp, out, path, 1)
    request = adapter.CalculatorRequest(
        calculator_id=inp["id"],
        reaction=inp["reaction"],
        energy_lab_mev=2.5,
        projectile={"kind": "p", "z": 1, "a": 1},
        target={"z": 23, "a": 51},
    )
    actual, body = adapter.prepare_input(profile, request)
    assert body == ""
    assert actual["native_arguments"] == ["false", "", "0", "2.123", "4.246"]
    assert actual["option_provenance"]["twice"]["source"] == "derived"
    with pytest.raises(adapter.CalculatorError, match="locked.*twice"):
        adapter.check_workspace_options(inp, {"twice": 3})
    inp["agent"]["derived"]["twice"]["operands"][0] = "twice"
    with pytest.raises(adapter.CalculatorError, match="cyclic.*twice"):
        adapter._check_pair(inp, out)


def test_catalog_conversion_is_explicit_and_requires_compatible_shape():
    payload = {"w0": 4.1, "r0": 1.2}
    context = {"target": {"a": 27}, "projectile": {"a": 8}}
    field = "woods_saxon_volume_absorption_depth_mev"
    depth, _ = catalog_option({"field": field, "sign": -1}, {"unit": "keV"}, payload, context)
    assert depth == pytest.approx(-4100)
    field = "woods_saxon_volume_real_reduced_radius_fm"
    for mode, expected in (("reduced", 1.2), ("target", 3.6), ("sum", 6)):
        radius, _ = catalog_option({"field": field, "radius": mode}, {"unit": "pm"}, payload, context)
        assert radius == pytest.approx(expected / 1000)
    with pytest.raises(ValueError, match="volume"):
        catalog_option(field, {"unit": "fm"}, payload | {"real_form": "surface"}, context)


@pytest.mark.parametrize(
    ("listing", "mirror", "excluded", "status"),
    [
        ({}, {}, [], "unavailable"),
        ({}, {"listing_available": True}, [], "no_match"),
        ({"attempts": [{"source": "remote"}]}, {}, [({}, "download_unavailable")], "partial"),
        ({}, {"listing_available": True, "errors": ["timeout for table"]}, [], "partial"),
    ],
)
def test_strict_exfor_distinguishes_failure_paths(monkeypatch, listing, mirror, excluded, status):
    def report(self, **query):
        assert query["strict_live"] and not query["use_cache"] and query["require_confirmed_energy"]
        return {
            "list_result": listing,
            "mirror_fallback": mirror,
            "excluded_datasets": excluded,
            "dataset_frames": [
                {
                    "source": "exfor_api",
                    "id": "cached",
                    "metadata": {"raw_sha256": "a" * 64, "cache_status": "disk-cache"},
                }
            ],
        }

    monkeypatch.setattr(ExforClient, "search_angular_distribution", report)
    backend = SimpleNamespace(
        profile=SimpleNamespace(output={"value": {"quantity": "differential_cross_section"}}),
        request=SimpleNamespace(projectile="n", target="V-51"),
        lab_energy=1.03,
    )
    dataset, candidates, audit = search_profile_experiment(backend)
    assert dataset is None and not candidates and audit["status"] == status
    assert any("live EXFOR provenance" in row["reason"] for row in audit["rejected"])


def test_published_shared_uncertainty_is_separate_from_point_errors():
    labels = [
        {"name": "ANG-CM", "unit": "ADEG"},
        {"name": "DATA-CM", "unit": "B/SR"},
        {"name": "ERR-STAT", "unit": "PER-CENT"},
        {"name": "NORM-ERR", "unit": "PER-CENT"},
    ]
    points = _rows_from_table(labels, [[10, 0.1, 5, 10], [50, 0.15, 5, 10]], separate_normalization=True)
    assert [point["uncertainty"] for point in points] == pytest.approx([0.005, 0.0075])
    assert [point["normalization_relative_std"] for point in points] == [0.1, 0.1]
    labels.append({"name": "ERR-T", "unit": "B/SR"})
    total = _rows_from_table(labels, [[10, 0.1, 5, 10, 0.03]], separate_normalization=True)
    assert total[0]["uncertainty"] == pytest.approx(0.03)
    assert "normalization_relative_std" not in total[0]
    normalization = {"model": "shared_multiplicative", "source": "published table", "relative_std": 0.1}
    comparison = Comparison(
        "cm",
        "cm",
        "cm",
        "differential_cross_section",
        {},
        {},
        np.array([10, 50]),
        np.array([100, 150]),
        np.array([5, 7.5]),
        [],
        [],
        normalization,
    )
    scale, pull = comparison.profile_normalization(np.array([80, 120]))
    assert scale == pytest.approx(740 / 612)
    assert pull == pytest.approx((740 / 612 - 1) / 0.1)
    assert format_exfor_subentry("20408-012-0") == "20408.012"


def test_comparison_does_not_apply_canonicalized_relative_error_twice(descriptors):
    profile = SimpleNamespace(output=descriptors[1])
    dataset = {
        "source": "exfor_api",
        "projectile": "n",
        "target": "V-51",
        "reaction_type": "elastic",
        "energy_mev": 1.03,
        "energy_frame": "lab",
        "observable": "differential_cross_section",
        "angle_frame": "cm",
        "value_frame": "cm",
        "y_unit": "mb/sr",
        "points": [
            {
                "angle_deg": theta,
                "value": 500,
                "uncertainty": 25,
                "uncertainty_percent": 5,
                "uncertainty_kind": "absolute",
                "uncertainty_source_mode": "relative",
            }
            for theta in (20, 50, 80)
        ],
    }
    comparison = Comparison.from_dataset(dataset, profile, parse_system("n", "V-51"), 1.03)
    assert comparison.errors.tolist() == [25, 25, 25]


def test_pinned_absolute_legacy_record_can_be_compared_to_rutherford_ratio(descriptors):
    profile = SimpleNamespace(output=descriptors[1])
    profile.output["value"].update(quantity="rutherford_ratio", unit="1")
    system = parse_system("p", "V-51")
    record = {
        "projectile": "p",
        "target": "V-51",
        "reaction_type": "elastic",
        "energy_mev": 12,
        "energy_frame": "lab",
        "observable": "dsigma_domega",
        "angle_frame": "cm",
        "value_frame": "cm",
        "y_unit": "b/sr",
        "source": "exfor_api",
        "points": [{"angle_deg": 60, "value": 0.32, "uncertainty": 0.016}],
    }
    weighted = Comparison.from_dataset(record, profile, system, 12, allow_rutherford=True)
    plotted = Comparison.from_dataset(record, profile, system, 12, for_display=True)
    energy_cm = 12 * 51 / 52
    rutherford = 10 * (optical_model.E2 * 23 / (4 * energy_cm * 0.25)) ** 2
    assert weighted.values.tolist() == pytest.approx([320 / rutherford])
    assert weighted.errors.tolist() == pytest.approx([16 / rutherford])
    assert plotted.values.tolist() == weighted.values.tolist()
    with pytest.raises(ValueError, match="experimental reaction does not match"):
        Comparison.from_dataset(record | {"projectile": "n"}, profile, system, 12, allow_rutherford=True)


def test_missing_mapped_options_use_a_single_compatible_reference(descriptors, tmp_path, monkeypatch):
    inp, out = descriptors
    inp["capabilities"]["projectiles"] = ["n"]
    fields = {
        "depth": ("MeV", "woods_saxon_volume_absorption_depth_mev"),
        "radius": ("fm", "woods_saxon_volume_absorption_reduced_radius_fm"),
    }
    inp["schema_version"] = "1.1"
    inp["options"] = {
        name: {"type": "number", "unit": unit, "required": True, "label": name, "description": name}
        for name, (unit, _) in fields.items()
    }
    inp["input"] = {
        "format": "json",
        "bindings": {name: {"source": f"options.{name}"} for name in fields},
        "body": {name: {"$field": name} for name in fields},
    }
    inp["agent"] = {
        "mode": "fixed",
        "physical": {name: field for name, (_, field) in fields.items()},
        "operations": {"radius": ["manual"]},
    }
    adapter._check_pair(inp, out)
    profile = adapter.Profile(inp, out, tmp_path / "engine", 1)
    sources = [
        {"id": name, "name": label, "calculation_kind": "published_formula", "adapter_status": "native"}
        for name, label in (("bad", "Wrong shape"), ("ripl:401", "Wilmore-Hodgson"))
    ]
    monkeypatch.setattr(global_omp, "list_global_omp_candidates", lambda *args, **kwargs: {"items": sources})

    def evaluate(identifier, projectile, target, energy, **kwargs):
        assert (projectile, target, energy) == ("n", "Ca-48", 12)
        form = "surface" if identifier == "bad" else "superposition"
        return {"payload": {"imaginary_form": form, "w0": 4.5, "imag_r0": 1.28}}

    monkeypatch.setattr(global_omp, "evaluate_global_omp", evaluate)
    request = adapter.CalculatorRequest(
        calculator_id=inp["id"],
        reaction=inp["reaction"],
        energy_lab_mev=12,
        projectile={"kind": "n", "z": 0, "a": 1},
        target={"z": 20, "a": 48},
    )
    actual, _ = adapter.prepare_single_input(profile, request)
    assert actual["options"] == {"depth": 4.5, "radius": 1.28}
    assert "Wilmore-Hodgson" in actual["option_provenance"]["depth"]["source"]
    actual, _ = adapter.prepare_single_input(
        profile, request.model_copy(update={"options": {"radius": 1.42}})
    )
    assert actual["options"] == {"depth": 4.5, "radius": 1.42}
    assert actual["option_provenance"]["radius"]["source"] == "workspace"
    inp["agent"]["starts"] = [{"id": "given", "options": {"depth": 6, "radius": 1.33}}]
    actual, _ = adapter.prepare_single_input(profile, request)
    assert actual["options"] == {"depth": 6, "radius": 1.33}
    assert actual["option_provenance"]["depth"]["source"] == "profile start:given"


def test_single_calculation_keeps_experimental_points_without_published_errors(
    descriptors, tmp_path, monkeypatch
):
    inp, out = descriptors
    out["value"]["unit"] = "b/sr"
    profile = adapter.Profile(inp, out, tmp_path / "engine", 1)
    monkeypatch.setattr(
        adapter,
        "_run",
        lambda profile, request, body, cancel: {
            "angle": {"frame": "CM", "unit": "deg"},
            "value": out["value"],
            "input": request,
            "points": [{"angle": 30, "value": 0.4}, {"angle": 90, "value": 0.3}],
        },
    )
    series = {
        "source": "exfor_api",
        "projectile": "p",
        "target": "V-51",
        "reaction_type": "elastic",
        "energy_mev": 12,
        "energy_frame": "lab",
        "observable": "differential_cross_section",
        "angle_frame": "cm",
        "value_frame": "cm",
        "y_unit": "mb/sr",
        "points": [{"angle_deg": 20, "value": 470}, {"angle_deg": 100, "value": 260, "uncertainty": 13}],
    }
    monkeypatch.setattr(profile_optical_workflow, "read_external_experiment", lambda identifier: series)
    selection = adapter.CalculatorSelection(calculator_id=inp["id"])
    job = optical_model.OpticalModelInput(
        projectile="p", target="V-51", energy_mev=12, dataset_frame_id="published"
    )
    result = optical_model._calculate_external_elastic(job, selection, None, profile=profile)
    assert result["series"]["angles"] == [30, 90]
    assert result["series"]["experimental_angles"] == [20, 100]
    assert result["series"]["experimental"] == pytest.approx([0.47, 0.26])
    missing, reported = result["series"]["experimental_uncertainty"]
    assert missing is None and reported == pytest.approx(0.013)


def test_official_multienergy_rows_keep_two_distinct_series(monkeypatch):
    client = ExforClient()
    published = [
        {"angle_deg": theta, "value": 20 + energy, "uncertainty": 2, "energy_mev": energy}
        for energy in (1.03, 1.08)
        for theta in (20, 50, 80, 110)
    ]
    listing = {
        "datasets": [
            {"id": "20408012", "RC": "(23-V-51(N,EL)23-V-51,,DA)", "enMin": 1030000, "enMax": 1080000},
            {"id": "20408013", "RC": "(23-V-51(N,INL)23-V-51,,DA)"},
        ],
        "attempts": [{"source": "remote"}],
    }
    monkeypatch.setattr(client, "list_datasets", lambda **kwargs: listing)
    monkeypatch.setattr(
        client,
        "get_dataset",
        lambda dataset_id, **kwargs: {
            "points": published,
            "unit_info": {"kind": "absolute", "canonical_unit": "mb/sr"},
            "frame_info": {
                "angle_frame": "cm",
                "value_frame": "cm",
                "energy_frame": "lab",
                "headings": ["ANG-CM", "DATA-CM"],
            },
            "raw_sha256": "a" * 64,
            "raw_url": "https://example.test/data",
        },
    )
    monkeypatch.setattr(exfor_tables, "search_tables", lambda *args, **kwargs: {"dataset_frames": []})
    report = client.search_angular_distribution(
        projectile="n", target="V-51", energy_mev=1.03, strict_live=True, require_confirmed_energy=True
    )
    group = report["dataset_frames"]
    assert {row["energy_mev"] for row in group} == {1.03, 1.08}
    assert len({row["id"] for row in group}) == 2
    assert all(len(row["points"]) == 4 for row in group)
    assert len({point["id"] for row in group for point in row["points"]}) == 8
    assert {reason for _, reason in report["excluded_datasets"]} == {"unconfirmed_elastic_reaction"}
