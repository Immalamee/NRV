import pytest
from scripts.fit_runs import assess, checked
from pathlib import Path
import json

root = Path(__file__).resolve().parents[2] / "data/fit_benchmark/v1"
criteria = json.loads((root / "acceptance.json").read_text())


def test_q18_tamper(tmp_path):
    p = tmp_path / "manifest.json"
    p.write_text("{}")
    with pytest.raises(ValueError):
        checked(p, root / "acceptance.json")


def test_q19_gate():
    def result(i):
        return dict(delta=-2 if i < 4 else 0, tolerance=0.05, cost_delta=None, physical=True)

    cases = [result(i) for i in range(7)]
    assert assess(cases, criteria)["promote"]
    cases[-1]["delta"] = 0.06
    assert not assess(cases, criteria)["promote"]
    cases[-1]["delta"] = 0
    cases[0]["physical"] = False
    assert not assess(cases, criteria)["promote"]
    assert not assess(cases[:4], criteria)["promote"]


@pytest.mark.parametrize(
    "win_count,loss_count,expected",
    [(4, 0, True), (3, 0, False), (4, 1, False), (0, 0, False)],
)
def test_q19_cost(win_count, loss_count, expected):
    pairs = [
        dict(
            delta=0,
            tolerance=0.05,
            cost_delta=-150 if i < win_count else None,
            physical=True,
            target_lost=i >= 7 - loss_count,
        )
        for i in range(7)
    ]
    assert assess(pairs, criteria)["promote"] == expected


def test_q18_metric():
    from scripts.fit_runs import score

    s = dict(points=[dict(value=1, sigma=0.5), dict(value=4, sigma=2.0)])
    assert score(s, [2, 6]) == pytest.approx(2.5)
    with pytest.raises(ValueError):
        score(s, [2])
