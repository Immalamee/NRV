from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services import nuclear_data_gateway as gateway
from app.services import nuclide_panel as panel


def fixture_card():
    return {
        "notation": "U-238",
        "summary": {
            "label": "U-238",
            "symbol": "U",
            "a": 238,
            "z": 92,
            "n": 146,
            "charge_radius_fm": 7.4366,
            "mass_excess_kev": 47307.732,
            "half_life": "4.468e+09 years (NRV reference)",
            "half_life_source": "NRV_REFERENCE",
        },
        "mass": {"estimated": True, "mass_excess_unc_kev": 0.0},
        "raw": {"derived": {"radius_fm_estimate": 7.4366}},
        "deformation": {"beta_3": 0},
        "source_audit": [{"id": "AME2020"}],
    }


def test_compact_summary_preserves_provenance_and_zero(monkeypatch):
    monkeypatch.setattr(panel, "_nubase", lambda summary: {})
    card = fixture_card()
    before = deepcopy(card)
    view = panel.compact_card(card)
    assert card == before
    assert view["identity"]["names"] == {"ru": "Уран", "en": "Uranium"}
    assert view["identity"]["half"]["value"] == 4.468e9
    assert view["identity"]["half"]["source"] == "NRV_REFERENCE"
    assert view["identity"]["stable"] is None
    assert view["geometry"]["charge"] is None
    assert view["geometry"]["radius"]["quality"] == "model"
    assert view["geometry"]["beta3"]["value"] == 0
    assert view["mass"]["excess"]["quality"] == "estimated"
    assert view["mass"]["excess"]["symmetric"] == 0


def test_ensdf_levels_decays_and_q_preserve_semantics(monkeypatch):
    monkeypatch.setattr(panel, "_nubase", lambda summary: {})
    ground = {
        "id": 1,
        "isStable": False,
        "energy": {"value": 0, "unit": "keV"},
        "spinParity": {"stringRepresentation": "0+"},
        "decayBranchingRatios": {"A": {"value": 100, "unit": "%"}},
        "halflife": {"value": 4.468e9, "unit": "y", "uncertainty": {"type": "symmetric", "value": 6e6}},
    }
    first = {
        "id": 2,
        "energy": {"value": 0.044916, "unit": "MeV"},
        "isIsomer": True,
        "halflife": {
            "value": 206,
            "unit": "ps",
            "uncertainty": {"type": "asymmetric", "upperLimit": 4, "lowerLimit": 3},
        },
    }
    equivalent = dict(first, id=3, isIsomer=False, state="resonance")
    offset = {"id": 4, "energy": {"value": 0, "unit": "keV", "offsetLabel": "X"}}
    second = {
        "id": 5,
        "energy": {"value": 55, "unit": "keV"},
        "halflife": {
            "value": 2,
            "unit": "s",
            "uncertainty": {"type": "limit", "limitType": "upper", "isInclusive": True},
        },
    }
    branch = {
        "decayMode": "a",
        "parent": {
            "levelEnergy": {"value": 0, "unit": "keV"},
            "normalizations": {"branchingRatio": {"value": 1}},
        },
        "daughter": {"name": "234TH"},
    }
    sf = {"decayMode": "SF", "parent": {"normalizations": {"branchingRatio": {"value": 5.45e-7}}}}
    bundle = {
        "available": True,
        "cache_status": "disk-cache",
        "levels": [offset, first, ground, first, equivalent, second],
        "decays": [branch, sf],
        "q_values": [
            {"value": -147.4, "unit": "keV", "type": "B-", "source": "theory"},
            {"value": 6154.3, "unit": "keV", "type": "n"},
            {"value": 1, "type": "a"},
        ],
        "pagination": {"levels": {"total": 285, "limit": 80, "offset": 0}},
    }
    view = panel.compact_card(fixture_card(), bundle)
    assert view["identity"]["half"]["source"] == "ENSDF"
    assert view["identity"]["stable"] is False
    assert view["levels"]["next_offset"] == 80
    rows = {row["key"]: row for row in view["levels"]["rows"]}
    assert len(rows) == 5 and rows["ENSDF:4"]["offset"] == "X"
    assert abs(rows["ENSDF:2"]["energy"]["value"] - 44.916) < 1e-8
    assert rows["ENSDF:2"]["half"]["plus"] == 4 and rows["ENSDF:2"]["half"]["minus"] == 3
    assert rows["ENSDF:2"]["state"] == "isomer" and rows["ENSDF:3"]["state"] == "resonance"
    assert rows["ENSDF:5"]["half"]["limit"] == "le"
    decays = view["decays"]["rows"]
    assert decays[0]["branch"]["value"] == 100 and decays[0]["daughter"] == "Th-234"
    assert abs(decays[1]["branch"]["value"] - 5.45e-5) < 1e-10
    q = view["q_values"]["rows"]
    assert len(q) == 2
    assert q[0]["energy"]["value"] == -147.4 and q[0]["energy"]["quality"] == "theory"
    assert q[1]["channel"] == "Sₙ" and q[1]["kind"] == "separation"


def test_local_legacy_q_and_tunl_available_without_remote(monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("local summary must not access ENSDF")

    monkeypatch.setattr(gateway, "ensdf_bundle", no_network)
    local = panel.panel_card("238U")
    assert local["identity"]["label"] == "U-238"
    assert local["external"]["available"] is False
    card = fixture_card()
    card["excited_states"] = [{"energy": {"value": 0, "unit": "keV"}, "source": "TUNL"}]
    card["q_values"] = {"a": {"value": 12, "unit": "keV"}}
    assert panel.compact_card(card)["levels"]["rows"][0]["source"] == "TUNL"
    assert panel.compact_card(card)["q_values"]["rows"][0]["channel"] == "α"


def test_local_nubase_branch_and_period(monkeypatch):
    monkeypatch.setattr(
        panel,
        "_nubase",
        lambda summary: {
            "half_life": "5.70 ky 0.03",
            "stable": False,
            "decay_modes": [{"mode": "B-", "branch_pct": 100}],
            "abundance": {"value": 99.2742, "unit": "%", "uncertainty": 0.001},
        },
    )
    card = fixture_card()
    del card["summary"]["half_life"]
    view = panel.compact_card(card)
    assert view["identity"]["half"]["value"] == 5700
    assert view["identity"]["half"]["symmetric"] == 30
    assert view["identity"]["half"]["source"] == "NUBASE2020"
    assert view["decays"]["rows"][0]["channel"] == "β⁻"
    assert view["identity"]["abundance"]["symmetric"] == 0.001


def test_nubase_abundance_is_not_a_decay_channel():
    from app.services.chart_decay import parse_line

    line = "238 0920".ljust(119) + "IS=99.2742 10;A=100"
    key, data = parse_line(line)
    assert key == (92, 238)
    assert data["abundance"] == {"value": 99.2742, "unit": "%", "precision": 4, "uncertainty": 0.001}
    assert [row["mode"] for row in data["decay_modes"]] == ["A"]


def test_installed_tunl_snapshot_preserves_uncertainty():
    card = panel.panel_card("C-12")
    assert card["identity"]["spin"] == "0+"
    assert card["identity"]["spin_source"] == "TUNL"
    assert card["levels"]["rows"][1]["energy"]["symmetric"] == 0.21
    assert card["tunl_version"]


def test_live_same_nuclide_shares_fetch_and_legacy_response_stays_available(monkeypatch):
    started, release = Event(), Event()
    calls = []

    def bundle(notation, **kwargs):
        calls.append(notation)
        started.set()
        assert release.wait(2)
        return {"available": False, "errors": [{"endpoint": "/levels", "error": "timeout"}]}

    monkeypatch.setattr(gateway, "ensdf_bundle", bundle)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(panel.panel_card, "238U", live=True)
        assert started.wait(1)
        # Оба запроса должны дождаться одного Future
        join = Event()
        with panel._LOCK:
            pending = panel._PENDING[("summary", "U-238")]
        original = pending.result

        def joined(*args, **kwargs):
            join.set()
            return original(*args, **kwargs)

        monkeypatch.setattr(pending, "result", joined)
        second = pool.submit(panel.panel_card, "U-238", live=True)
        assert join.wait(1)
        release.set()
        assert first.result()["external"]["unavailable"] == ["levels"]
        assert second.result()["external"]["errors"] is True
    assert calls == ["U-238"]
    client = TestClient(app)
    assert "raw" in client.get("/api/hub/nuclides/U-238").json()
    assert "raw" not in client.get("/api/hub/nuclides/U-238?view=card").json()
    assert client.get("/api/hub/nuclides/U-238/levels?offset=-1").status_code == 422


def test_live_card_retries_failed_endpoint_and_reuses_identity(monkeypatch, tmp_path):
    from collections import Counter

    calls = Counter()
    monkeypatch.setattr(gateway, "_CACHE", {})
    monkeypatch.setattr(gateway, "_CACHE_DIR", tmp_path)

    def fetch(path, **kwargs):
        endpoint = path.split("?")[0]
        calls[endpoint] += 1
        if endpoint == "/nuclides":
            return {"items": [{"id": 42}]}
        if endpoint == "/levels":
            if calls[endpoint] == 1:
                raise gateway.requests.ReadTimeout("Temporary connection delay")
            return {"items": [{"id": 9, "energy": {"value": 35, "unit": "keV"}}]}
        if endpoint == "/decays":
            assert path == "/decays?parent-nuclide-id=42&limit=80"
        return {"items": []}

    monkeypatch.setattr(gateway, "_fetch_json", fetch)
    result = panel.panel_card("Bi-187", live=True)
    assert result["external"]["available"] and not result["external"]["errors"]
    assert any(row["energy"]["value"] == 35 for row in result["levels"]["rows"])
    assert calls == {"/nuclides": 1, "/levels": 2, "/decays": 1, "/qvalues": 1, "/meta/release": 1}
    cached = panel.panel_card("Bi-187", live=True)
    assert cached["external"]["status"] == "memory-cache"
    assert calls["/levels"] == 2


def test_levels_server_builds_fixed_path_and_returns_bounded_page(monkeypatch):
    def fetch(path, **kwargs):
        assert path == "/levels?nuclide=238U&document-type=adopted&offset=80&limit=20"
        return {
            "items": [{"id": 80, "energy": {"value": 4269.7, "unit": "keV"}}],
            "meta": {"total": 101, "offset": 80, "limit": 20},
        }

    monkeypatch.setattr(gateway, "_fetch_json", fetch)
    page = panel.panel_levels("238U", 80)
    assert page["total"] == 101 and page["next_offset"] == 100
    assert page["rows"][0]["key"] == "ENSDF:80"


@pytest.mark.parametrize("body", [b'{"error":"bad response"}', b"null", b"x" * 3_000_001])
def test_invalid_ensdf_payload_is_rejected(monkeypatch, body):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def raise_for_status(self):
            pass

        def iter_content(self, **kwargs):
            yield body

    monkeypatch.setattr(gateway.requests, "get", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError):
        gateway._fetch_json("/levels")
