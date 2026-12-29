"""Physics and source regression tests. No network access required."""

import json
import math
import pytest
from app.services import nuclide_panel as panel, nuclide_reference as ref
from app.services.mass_table import _load


def test_local_source_coverage():
    m = json.loads(ref.archive().read("manifest.json"))
    assert m["counts"]["levels"] == 179910
    assert m["counts"]["density"] == 264
    assert panel.panel_card("H-1")["identity"]["spin"] == "1/2+"
    assert panel.panel_card("He-4")["identity"]["spin"] == "0+"
    assert panel.panel_card("C-12")["mass"]["excess"]["value"] == 0
    assert panel.reference_levels(panel.parse_nucleus("He-4"), 0)["total"] == 16
    assert panel.panel_card("Ni-78")["mass"]["excess"]["quality"] == "estimated"


def test_isomer_sources(monkeypatch):
    monkeypatch.setattr(panel.gateway, "ensdf_bundle", lambda *a, **kw: dict(available=False, errors=True))
    cases = [("K-40", 89.28, 10.72), ("Na-22", 100, None)]
    for name, p, q in cases:
        rows = panel.panel_card(name)["decays"]["rows"]
        assert sum(x["branch"]["value"] for x in rows) == 100
        assert any(x["channel"] == "β⁺/EC" and x["branch"]["value"] == (q or p) for x in rows)
    for name, expected in [("Co-60", [0.25, 99.75]), ("Tc-99", [0.0037, 99.9963]), ("U-238", [2.6, 97.4])]:
        rows = panel.panel_card(name, live=True)["decays"]["rows"]
        assert sorted(x["branch"]["value"] for x in rows if x["group"] == "excited") == expected
    parent = dict(halfLifeSeconds=dict(value=21625.92), spinParity=dict(stringRepresentation="1/2-"))
    level = dict(halflifeSeconds=21625.92, energy=dict(value=142.6836, unit="keV"))
    assert panel._parent_level(parent, [level])["value"] == 142.6836
    assert panel._parent_level(parent, [level, level]) is None
    assert panel._parent_level(parent, [dict(level, offsetLabel="X")]) is None
    assert panel._parent_level({}, [level]) is None


def test_merged_k40():
    g = dict(
        id=1,
        energy=dict(value=0, unit="keV"),
        halflifeSeconds=12,
        decayBranchingRatios={"EC+B+": dict(value=10.72, unit="%"), "B-": dict(value=89.28, unit="%")},
    )
    data = dict(
        levels=[g],
        decays=[
            dict(id=i, decayMode=m, parent=dict(halfLifeSeconds=dict(value=12)))
            for i, m in enumerate(["EC", "B-"])
        ],
    )
    card = panel.compact_card(dict(notation="K-40", summary=dict(z=19, a=40)), data)
    assert [(r["channel"], r["branch"]["value"]) for r in card["decays"]["rows"]] == [
        ("β⁺/EC", 10.72),
        ("β⁻", 89.28),
    ]


def test_mass_and_deformation():
    card = ref.summary(48, 110)
    assert card["theory"]["excess"] == -89.97
    assert card["theory"]["emic"] == 2.2
    assert card["geometry"]["charge"]["value"] == 4.5765
    assert [card["geometry"]["beta" + str(i)]["value"] for i in [2, 3, 4, 6]] == [0.152, 0, -0.041, 0.004]
    d = ref.extras(ref.records(48, 110))
    assert len(d["moments"]) == 6
    assert sorted(x["strength"]["value"] for x in d["transitions"]) == [0.115, 0.426, 0.4283]
    assert ref.transition_value(dict(beta="1.071", dbeta="-20+26"), "beta")["minus"] == 0.020
    assert not d["spectra"]


@pytest.mark.parametrize(
    "z,a,expected", [(92, 235, {"α": 21, "γ": 51}), (27, 60, {"β⁻": 5, "γ": 10}), (11, 22, {"β⁺": 2, "γ": 1})]
)
def test_spectra(z, a, expected):
    d = ref.extras(ref.records(z, a))
    assert {r["kind"]: len(r["values"]) for r in d["spectra"]} == expected
    for r in d["spectra"]:
        assert r["values"] == sorted(r["values"], reverse=True)
    if a == 235:
        values = {r["reaction"]: float(r["sigma"]) for r in d["thermal"]}
        assert values["F"] == 582.6 and values["N"] == 2.4251


def test_all_density_families():
    kinds = set()
    for key in ref.archive().namelist():
        if key.endswith(".json"):
            continue
        z, a = map(int, key.split("-"))
        for d in ref.supplement(z, a, "density"):
            kinds.add(d["model"])
            h = d["xmax"] / 120
            # Verify independently on the downsampled curve returned to the browser.
            integral = 4 * math.pi * h * sum((i * h) ** 2 * v for i, v in enumerate(d["values"]))
            assert integral == pytest.approx(z, rel=0.003)
            assert d["calculated_rms"] > 0
    assert kinds == {"HO", "MHO", "2pF", "3pF", "3pG", "FB", "GS"}


def test_all_channels_neutral_atomic_masses():
    result = ref.q_channels(48, 110)
    # Regression vector in keV for AME2020, in the order of the spec.
    values = [
        -2865.34187,
        -3878,
        -3912.6609,
        -2890.663,
        -8917.509064,
        -15401.696128,
        -9914.95706,
        -17238.18212,
        -4505.976,
        -11929.76106,
        -22370.77712,
        -14231.268895,
        -18307.4549,
        -5830.48587,
        -13773.35493,
        -10030.456064,
        -19894.755128,
        -6410.22887,
    ]
    assert [x["value"] for x in result] == pytest.approx(values, abs=0.00001)
    assert len(set(x["channel"] for x in result)) == 18
    assert result[3]["value"] - result[2]["value"] == pytest.approx(1021.9979)
    assert result[6]["value"] == pytest.approx(
        _load()[48, 110].mass_excess_kev - _load()[48, 109].mass_excess_kev - _load()[0, 1].mass_excess_kev
    )
    assert all(x["channel"] != "α" for x in ref.q_channels(2, 4))


def test_theory_pair(monkeypatch):
    m = dict(_load())
    m.pop((48, 109))
    monkeypatch.setattr("app.services.mass_table._load", lambda: m)
    n = ref.q_channels(48, 110)[6]
    assert n["source"] == "Möller"
    assert n["value"] == pytest.approx(
        ref.theory_me(48, 110) - ref.theory_me(48, 109) - m[0, 1].mass_excess_kev
    )


def test_decay_page(monkeypatch):
    monkeypatch.setattr(panel.gateway, "read_ensdf_snapshot", lambda _: dict(nuclide=dict(id=41)))
    meta = dict(total=145, offset=80, limit=80)
    monkeypatch.setattr(
        panel.gateway,
        "_fetch_json",
        lambda path, timeout: dict(
            meta=meta, items=[dict(id=i, decayMode="f", daughter=dict(name="138Xe")) for i in range(80, 145)]
        ),
    )
    result = panel.panel_decays("Cf-252", 80)
    assert len(result["rows"]) == 65 and result["next_offset"] is None
    assert all(r["group"] == "products" for r in result["rows"])
    meta["offset"] = 0
    with pytest.raises(ValueError):
        panel.panel_decays("Cf-252", 80)


def test_legacy_q_cd110_source_snapshot():
    # Historical PHP constants belong only to this fixture, all inputs in MeV.
    residual = {
        (46, 106): -89.907404,
        (49, 110): -86.470765,
        (47, 110): -87.457761,
        (47, 109): -88.719883,
        (46, 108): -89.524361,
        (48, 109): -88.504363,
        (48, 108): -89.252551,
        (50, 110): -85.841983,
        (49, 109): -86.487931,
        (49, 108): -84.119941,
        (48, 107): -86.990248,
        (47, 106): -86.942262,
        (47, 105): -87.070828,
        (46, 109): -87.606632,
        (45, 108): -85.03192,
        (45, 106): -86.361788,
    }

    def be(z, a, me):
        return 8.0713 * (a - z) + 7.289 * z - me

    b = 939.56518 - 938.271845 - 0.511
    alpha = be(2, 4, 2.4249)
    terms = [
        alpha,
        b,
        -b - 1.022,
        -b,
        0,
        0,
        0,
        0,
        2 * b,
        b,
        b,
        b + be(1, 2, 13.1357),
        b + be(1, 3, 14.9498),
        b + alpha,
        b + alpha,
        -b,
        -b,
        -b + alpha,
    ]
    expected = [
        -2866.26,
        -3877.96,
        -3913.04,
        -2891.04,
        -8917.88,
        -15402.40,
        -9915.70,
        -17238.81,
        -4506.71,
        -11932.10,
        -22371.39,
        -14231.88,
        -18308.28,
        -5831.37,
        -13774.10,
        -10031.17,
        -19894.88,
        -6411.91,
    ]
    for (_, dz, da, _, _), term, q in zip(ref.CHANNELS, terms, expected, strict=True):
        z, a = 48 + dz, 110 + da
        assert (be(z, a, residual[z, a]) - be(48, 110, -90.348765) + term) * 1000 == pytest.approx(
            q, abs=0.00501
        )


def test_width_and_offsets():
    g = dict(
        energy=dict(value=3030, unit="keV"),
        decayWidths=dict(totalWidth=dict(value=1513, unit="keV", uncertainty=15)),
        halflifeSeconds=3e-22,
        decayBranchingRatios={"A": dict(value=100, unit="%")},
    )
    view = dict(decays=dict(rows=[]))
    panel.supplement_decays(view, dict(levels=[g]), 4, 8)
    width = view["decays"]["rows"][0]["width"]
    assert width["value"] == 1513 and width["symmetric"] == 15
    assert panel._ground([dict(energy=dict(value=0, unit="keV", offsetLabel="X"))]) == {}


@pytest.mark.parametrize("qualifier", ["lt", "gt", "le", "ge", "ap"])
def test_qualifier(qualifier):
    out = panel._kev(dict(value=3, unit="MeV", uncertainty=dict(type=qualifier)))
    assert out["limit"] == qualifier and out["value"] == 3000


@pytest.mark.parametrize(
    "name",
    "H-1 He-4 Be-8 Li-11 C-12 C-14 O-16 Fe-56 Na-22 K-40 Co-60 Tc-99 Cd-110 Cs-137 Pb-208 U-235 U-238 Cf-252 Ni-78 Og-294".split(),
)
def test_no_external_service_or_cache(name, monkeypatch):
    def offline(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(panel.gateway, "ensdf_bundle", offline)
    monkeypatch.setattr(panel.gateway, "read_ensdf_snapshot", lambda *_: {})
    base = panel.panel_card(name)
    data = panel.panel_card(name, live=True)
    assert data["external"]["errors"]
    assert data["identity"]["label"] == panel.parse_nucleus(name).normalized
    assert data["mass"] == base["mass"]
    n = panel.parse_nucleus(name)
    if ref.records(n.z, n.a).get("levels"):
        assert data["levels"]["rows"]
    for group in ("summary", "density", "extras"):
        json.dumps(ref.supplement(n.z, n.a, group), allow_nan=False)


def test_reference_import(tmp_path, monkeypatch):
    from scripts import import_nuclide_reference as importer
    from zipfile import ZipFile

    monkeypatch.setattr(importer, "FIELDS", {"spin_t": "jpi hl abundance"})
    sql = tmp_path / "test.sql"
    schema = (
        "CREATE TABLE `spin_t` (\n"
        + "".join(f"  `{c}` TEXT,\n" for c in "id z n a jpi hl abundance".split())
        + ");\n"
    )
    sql.write_text(
        schema
        + "INSERT INTO `spin_t` VALUES (1,6,6,12,'0+',NULL,0),(2,6,8,14,'0+','',NULL);\nINSERT INTO `ignored` VALUES (1);\n",
        encoding="utf8",
    )
    (tmp_path / "density-deVries.txt").write_text("264\nheader\n" + "6 12 HO 2 1 1 0 0 0 r1\n" * 264)
    (tmp_path / "references-deVries.txt").write_text("header\nr1 Test\n")
    output = tmp_path / "ref.zip"
    importer.build(sql, tmp_path, output)
    with ZipFile(output) as z:
        assert json.loads(z.read("6-12"))["spin_t"] == [{"id": 1, "jpi": "0+", "abundance": "0"}]
        assert json.loads(z.read("6-14"))["spin_t"] == [{"id": 2, "jpi": "0+"}]
    digest = importer.digest(output)
    importer.build(sql, tmp_path, output)
    assert importer.digest(output) == digest
    sql.write_text(schema.replace("jpi", "unknown"))
    with pytest.raises(ValueError):
        importer.build(sql, tmp_path, output)
    assert importer.digest(output) == digest


def test_measurement_edge_cases():
    for inclusive in (True, False):
        interval = panel._kev(
            dict(
                value=1,
                unit="MeV",
                uncertainty=dict(
                    type="range",
                    lowerLimit=-1,
                    upperLimit=2,
                    lowerInclusive=inclusive,
                    upperInclusive=inclusive,
                ),
            )
        )
        assert interval["interval"] == dict(
            lower=-1000, upper=2000, left_closed=inclusive, right_closed=inclusive
        )
        assert interval["plus"] is interval["minus"] is None
    one = panel._kev(dict(value=0, unit="eV", uncertainty=dict(upperLimit=2)))
    assert one["plus"] == 0.002 and one["minus"] is None
    for missing in ("", None):
        assert panel._kev(dict(value=missing, unit="keV")) is None
    assert panel._kev(dict(value=20, unit="s")) is None
    rows = panel._levels([dict(id=i, energy=dict(value=2, unit="keV")) for i in [3, 4]], "ENSDF")
    assert len({r["key"] for r in rows}) == 2
    assert any(r.get("m", "").startswith("-") for r in ref.extras(ref.records(48, 110))["moments"])
    assert (
        float(next(r["sigma"] for r in ref.extras(ref.records(6, 12))["thermal"] if r["reaction"] == "C"))
        == 0.00353
    )
