import unittest, tempfile, time, json
from pathlib import Path
from unittest.mock import patch
from app.services import chart_decay as d
from app.services.mass_table import nuclide_chart
from app.api import nuclear_data as r


class ChartTests(unittest.TestCase):
    def test_aliases(self):
        for mode, expected in [
            ("α", "alpha"),
            ("alpha", "alpha"),
            ("β−", "beta-minus"),
            ("B-", "beta-minus"),
            ("β+", "beta-plus"),
            ("EC", "beta-plus"),
            ("SF", "sf"),
            ("garbage", "unknown"),
        ]:
            self.assertEqual(d.category(mode), expected)

    def test_classification(self):
        m = lambda mode, p: dict(mode=mode, branch_pct=p)
        for stable, modes, expected in [
            (True, [], "stable"),
            (False, [], "unknown"),
            (None, [], "unknown"),
            ("false", [], "unknown"),
            (True, [m("A", 100)], "stable"),
            (False, [m("A", 90), m("B-", 10)], "alpha"),
            (False, [m("A", 50), m("B-", 50)], "unknown"),
            (False, [m("A", None), m("B-", 10)], "unknown"),
        ]:
            self.assertEqual(d.classify(stable, modes)[1], expected)

    def test_uncertain_dominant(self):
        self.assertEqual(
            d.classify(
                False, [dict(mode="A", branch_pct=None, estimated=True), dict(mode="SF", branch_pct=1)]
            )[1],
            "unknown",
        )
        self.assertEqual(d.classify(False, [dict(mode="A", branch_pct=0)])[1], "unknown")

    def test_secondary_branch(self):
        line = next(x for x in d.SOURCE_PATH.read_text().splitlines() if "B-n=" in x and x[7:8] == "0")
        parsed = d.parse_line(line)[1]
        self.assertTrue(any(m.get("secondary") for m in parsed["decay_modes"]))

    def test_extended_palette(self):
        for mode, c in [
            ("IT", "it"),
            ("p", "proton"),
            ("n", "neutron"),
            ("t", "triton"),
            ("2p", "two-proton"),
            ("2n", "two-neutron"),
        ]:
            self.assertEqual(d.category(mode), c)

    def test_display(self):
        m = lambda mode, p: dict(mode=mode, branch_pct=p)

        def display(modes):
            return d.display_segments(False, modes)

        x = display([m("A", 90), m("SF", 10)])
        self.assertEqual(
            x["decay_segments"], [dict(category="alpha", weight=90), dict(category="sf", weight=10)]
        )
        self.assertFalse(x["decay_schematic"])
        self.assertTrue(display([m("A", None), m("SF", None)])["decay_schematic"])
        self.assertEqual(
            display([m("A", 100), m("SF", 0)])["decay_segments"], [dict(category="alpha", weight=100)]
        )
        self.assertEqual(
            display([m("A", 60), m("SF", None)])["decay_segments"],
            [dict(category="alpha", weight=60), dict(category="sf", weight=40)],
        )
        self.assertTrue(display([m("A", 50), m("SF", None)])["decay_schematic"])

    def test_stable_with_reported_possible_channels(self):
        for z, a, raw, limit in [
            (20, 40, "2B+ ?", ">9.9Zy"),
            (26, 54, "2B+ ?", None),
            (82, 208, "A ?", ">2.6Zy"),
        ]:
            with self.subTest(z=z, a=a):
                row = d.enrich(z, a)
                self.assertIs(row["stable"], True)
                self.assertEqual(row["decay_category"], "stable")
                self.assertIsNone(row["decay_diagnostic"])
                self.assertEqual(row["decay_segments"], [dict(category="stable", weight=100)])
                self.assertIn(raw, [mode["raw"] for mode in row["decay_modes"]])
                if limit:
                    self.assertIn(limit, row["half_life"])
        row = d.enrich(52, 123)
        self.assertEqual(
            (row["decay_category"], row["decay_diagnostic"]), ("stable", "conflicting_stability")
        )
        self.assertIn(">2Py", row["half_life"])
        self.assertIn("EC=100", [mode["raw"] for mode in row["decay_modes"]])

    def test_uranium_primary_with_incomplete_rare_branches(self):
        row = d.enrich(92, 235)
        self.assertEqual((row["primary_decay"], row["decay_category"]), ("A", "alpha"))
        self.assertEqual([s["category"] for s in row["decay_segments"]], ["stable", "alpha", "sf"])
        self.assertAlmostEqual(row["decay_segments"][1]["weight"], 50)
        self.assertFalse(row["decay_schematic"])
        self.assertIn("704 My", row["half_life"])
        self.assertIn("25Ne~8e-10", [mode["raw"] for mode in row["decay_modes"]])

    def test_nrv1_palette_and_abundance(self):
        row = d.enrich(20, 48)
        self.assertEqual(row["primary_decay"], "2B-")
        self.assertEqual(
            row["decay_segments"],
            [dict(category="stable", weight=50), dict(category="beta-minus", weight=50)],
        )
        double, single = row["decay_modes"]
        self.assertTrue(double["intensity_unknown"])
        self.assertFalse(double["possible"])
        self.assertTrue(single["possible"])
        self.assertEqual(row["abundance"]["value"], 0.187)
        for z, a in [(32, 76), (54, 136)]:
            self.assertEqual(d.enrich(z, a)["decay_segments"][-1], dict(category="beta-minus", weight=50))
        self.assertEqual(
            d.enrich(19, 40)["decay_segments"],
            [
                dict(category="stable", weight=50),
                dict(category="beta-plus", weight=5.36),
                dict(category="beta-minus", weight=44.64),
            ],
        )

    def test_only_possible_channels_are_gray(self):
        for z, a in [(97, 248), (75, 159), (77, 164)]:
            row = d.enrich(z, a)
            self.assertEqual(row["decay_segments"], [dict(category="unknown", weight=100)])
            self.assertTrue(all(m["possible"] for m in row["decay_modes"]))

    def test_all_segments_use_the_nrv1_palette(self):
        for row in nuclide_chart()["items"]:
            segments = row["decay_segments"]
            self.assertAlmostEqual(sum(s["weight"] for s in segments), 100)
            self.assertTrue(all(s["category"] in d.DISPLAY_ORDER for s in segments))

    def test_unknown_diagnostics(self):
        self.assertEqual(d.classify(False, []), (None, "unknown", "missing_decay"))
        self.assertEqual(
            d.classify(False, [dict(mode="unlisted", branch_pct=100)]),
            (None, "unknown", "unrecognized_decay"),
        )

    def test_half_life_unit(self):
        self.assertIn("y", d.enrich(92, 238)["half_life"])
        self.assertEqual(d.enrich(92, 238)["stable"], False)

    def test_ground_states(self):
        lines = d.SOURCE_PATH.read_text().splitlines()
        iso = next(x for x in lines if not x.startswith("#") and x[7:8] == "1")
        self.assertIsNone(d.parse_line(iso))
        self.assertIsNone(d.parse_line("bad"))

    def test_real_fixtures(self):
        for z, a, c in [
            (26, 56, "stable"),
            (6, 14, "beta-minus"),
            (27, 60, "beta-minus"),
            (55, 137, "beta-minus"),
            (19, 40, "beta-minus"),
            (11, 22, "beta-plus"),
            (92, 238, "alpha"),
            (0, 1, "beta-minus"),
        ]:
            self.assertEqual(d.enrich(z, a)["decay_category"], c)

    def test_offline_and_filters(self):
        with patch("requests.get", side_effect=AssertionError("network")):
            full = nuclide_chart()
            measured = nuclide_chart(include_estimated=False)
        self.assertGreater(len(full["items"]), len(measured["items"]))
        self.assertTrue(all(not x["estimated"] for x in measured["items"]))
        self.assertTrue(all(x["z"] == 0 for x in nuclide_chart(z_min=0, z_max=0)["items"]))

    def test_missing_source(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(d, "SOURCE_PATH", Path(td) / d.SOURCE_PATH.name),
        ):
            self.assertFalse(d.metadata()["decay_source"]["available"])
            self.assertEqual(d.enrich(26, 56)["decay_category"], "unknown")
            d.SOURCE_PATH.write_bytes(d.PREFERRED_SOURCE.read_bytes())
            self.assertTrue(d.metadata()["decay_source"]["available"])
            self.assertEqual(d.enrich(26, 56)["decay_category"], "stable")

    def test_cache_lifecycle(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(r, "_HUB_CHART_PATH", Path(td) / "cache.json"),
            patch.object(r, "_HUB_CHART_CACHE", dict(payload=None, building=False, error=None)),
        ):
            r._HUB_CHART_PATH.write_text("{bad")
            self.assertTrue(r.hub_nuclide_chart_fast()["building"])
            for _ in range(100):
                if not r._HUB_CHART_CACHE["building"]:
                    break
                time.sleep(0.01)
            result = r.hub_nuclide_chart_fast()
            self.assertFalse(result["building"])
            expected = nuclide_chart(nrv1_display=True)["items"]
            self.assertEqual(result["items"], expected)
            self.assertTrue(r.hub_nuclide_chart_fast(0, 0)["items"])
            r._HUB_CHART_CACHE.update(payload=None, building=False)
            r._HUB_CHART_PATH.write_text(json.dumps({"items": []}))
            r.hub_nuclide_chart_fast()
            for _ in range(100):
                if not r._HUB_CHART_CACHE["building"]:
                    break
                time.sleep(0.01)
            self.assertEqual(r.hub_nuclide_chart_fast()["items"], expected)

    def test_build_failure(self):
        with (
            patch.object(r, "_HUB_CHART_CACHE", dict(payload=None, building=True, error=None)),
            patch.object(r, "nuclide_chart", side_effect=OSError("failure")),
        ):
            r._build_hub_chart_cache()
            self.assertFalse(r._HUB_CHART_CACHE["building"])
            self.assertEqual(r._HUB_CHART_CACHE["error"], "failure")

    def test_card_colors_match_main_chart(self):
        for row in nuclide_chart(nrv1_display=True)["items"]:
            z, a = row["z"], row["a"]
            branches = d.card_branches(d.enrich(z, a), z=z, a=a)
            self.assertEqual(branches["segments"], row["decay_segments"], (z, a))

    def test_reference_chart_unknowns(self):
        chart = nuclide_chart(nrv1_display=True)["items"]
        reference = d.nrv1_map()[0]
        if reference is None:
            self.skipTest("Original NRV1 palette fixture is not distributed with the repository")
        self.assertEqual(len(chart), len(reference))
        self.assertEqual(
            {x["compact"] for x in chart if x["decay_segments"] == [dict(category="unknown", weight=100)]},
            {"248Bk", "159Re", "164Ir"},
        )
        for row in chart:
            self.assertAlmostEqual(sum(s["weight"] for s in row["decay_segments"]), 100)
        calcium = next(x for x in chart if x["compact"] == "48Ca")
        self.assertEqual(
            calcium["decay_segments"],
            [dict(category="stable", weight=50), dict(category="beta-minus", weight=50)],
        )
        self.assertEqual([m["raw"] for m in calcium["decay_modes"]], ["2B-=?", "B- ?"])

    def test_rebuild_from_previous_schema(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(r, "_HUB_CHART_PATH", Path(td) / "cache.json"),
            patch.object(r, "_HUB_CHART_CACHE", dict(payload=None, building=False, error=None)),
        ):
            r._HUB_CHART_PATH.write_text(
                json.dumps(
                    {
                        **d.metadata(),
                        "schema": d.SCHEMA - 1,
                        "items": [{"z": 20, "a": 40, "decay_category": "unknown"}],
                    }
                )
            )
            self.assertTrue(r.hub_nuclide_chart_fast()["building"])
            for _ in range(100):
                if not r._HUB_CHART_CACHE["building"]:
                    break
                time.sleep(0.01)
            result = r.hub_nuclide_chart_fast(20, 20)
            self.assertFalse(result["building"])
            self.assertEqual(result["schema"], d.SCHEMA)
            self.assertEqual(next(x for x in result["items"] if x["a"] == 40)["decay_category"], "stable")
            self.assertEqual(json.loads(r._HUB_CHART_PATH.read_text(encoding="utf-8"))["schema"], d.SCHEMA)


if __name__ == "__main__":
    unittest.main()
