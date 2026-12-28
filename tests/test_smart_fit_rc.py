import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock
from contextlib import nullcontext
import pytest

from app.services import smart_fit as rc
from app.services.opticmod_fit import NAMES, positions, prepare, read_answer
from app.services.optical_model import OpticalModelInput

DATA = Path(__file__).parent / "fixtures/smart_fit"


def example(number=66, **options):
    folder = DATA / f"in{number}"
    lines = (folder / "elastic.txt").read_text().splitlines()
    a = int(lines[7])
    scale = a ** (1 / 3) / (1 + a ** (1 / 3))
    fields = {
        NAMES[k]: float(lines[i]) * (-1 if k in (1, 4, 7, 10) else scale if k in (2, 5, 8, 11, 15) else 1)
        for k, i in positions(lines).items()
    }
    points = [
        dict(id=str(n), angle_deg=float(x), value=float(y), uncertainty=float(s))
        for n, (_, x, y, s) in enumerate(r.split() for r in (folder / "points.txt").read_text().splitlines())
    ]
    data = dict(
        projectile="n",
        target=f"Ni-{a}",
        energy_mev=float(lines[10]),
        real_form="volume",
        coulomb_r0=float(lines[17]) * scale,
        rmax=float(lines[70].split()[0]),
        radial_step=0.05,
        lmax=int(lines[78].split()[0]),
        fit_parameters=["v0", "r0", "a"],
        fit=True,
        fit_kernel="smart_fit_rc",
        fit_strategy="smart",
        experimental_points=points,
        experimental_value_frame="cm",
        experimental_observable="differential_cross_section",
        **fields,
    )
    return OpticalModelInput(**(data | options))


@pytest.mark.parametrize("number", [60, 66])
def test_export(number):
    for name, data in prepare(example(number)).files.items():
        assert data.decode().splitlines() == (DATA / f"in{number}" / name).read_text().splitlines()


@pytest.mark.parametrize("n", [3, 4, 100, 101])
def test_count(n):
    rows = example().experimental_points
    inp = example(experimental_points=[dict(rows[i % 5], id=str(i)) for i in range(n)])
    if 4 <= n <= 100:
        assert [p["id"] for p in prepare(inp).points] == list(map(str, range(n)))
    else:
        with pytest.raises(ValueError):
            prepare(inp)


@pytest.mark.parametrize(
    "key,value", [("value", 0), ("uncertainty", -1), ("angle_deg", float("nan")), ("angle_deg", 180)]
)
def test_bad_points(key, value):
    inp = example()
    inp.experimental_points[0][key] = value
    with pytest.raises(ValueError):
        prepare(inp)


@pytest.fixture
def publication(tmp_path):
    shutil.copytree(DATA / "out66", tmp_path / "answer")
    (tmp_path / "branches.tsv").write_text(
        "1 standard 223.08055144611566 41 0 0 0 1\n1 budget 345 461 0 0 0 1\n"
    )
    return tmp_path


@pytest.mark.parametrize("case", ["standard", "tie", "sole_valid", "auto", "early", "recovered"])
def test_winner(publication, case):
    path = publication / "answer/answer.txt"
    a, q, n, reason, status = path.read_text().splitlines()
    other = "1 budget 345 461 0 0 0 1"
    first = f"1 standard {q} 41 0 0 0 1"
    if case == "tie":
        reason = "tie"
        other = other.replace("345", q)
    if case in ("sole_valid", "early"):
        reason = "sole_valid"
        other = "0 numerical_no_valid_checkpoint 0 461 0 0 0 1"
        if case == "early":
            (publication / "early.txt").write_text("numerical\nstopped\n")
    if case in ("auto", "recovered"):
        a = "auto"
        status = "budget" if case == "auto" else "recovered_numerical"
        first = first.replace(q, "300")
        other = f"1 {status} {q} 461 0 0 0 1"
        if case == "recovered":
            (publication / "early.txt").write_text(f"numerical\nstopped\n{status}\n400\n{q}\n")
    (publication / "branches.tsv").write_text(first + "\n" + other + "\n")
    path.write_text("\n".join([a, q, n, reason, status]))
    inp = example()
    result = read_answer(publication, prepare(inp), inp)[-1]
    assert result["winner"] == a and result["reason"] == reason
    assert result["recovered"] == (case == "recovered")
    assert bool(result["early"]) == (case in ("early", "recovered"))


@pytest.mark.parametrize(
    "file,index,value",
    [
        ("curve.dat", 54, ""),
        ("curve.dat", 2, "2 nan 1 1 1"),
        ("curve.dat", 31, "31 1 1 1 1"),
        ("elastic.txt", 7, "60"),
        ("answer.txt", 1, "nan"),
        ("answer.txt", 2, "5"),
    ],
)
def test_damage(publication, file, index, value):
    path = publication / "answer" / file
    rows = path.read_text().splitlines()
    rows[index] = value
    path.write_text("\n".join(rows))
    inp = example()
    with pytest.raises(ValueError):
        read_answer(publication, prepare(inp), inp)


@pytest.mark.parametrize(
    "code,status,error",
    [
        (2, "cancelled", "cancelled"),
        (2, "no_valid_result", "No valid"),
        (3, "", "protection"),
        (71, "", "protection"),
        (0, "late", "cancelled"),
    ],
)
def test_exit(tmp_path, monkeypatch, code, status, error):
    monkeypatch.setattr(rc, "RUNS", tmp_path)
    monkeypatch.setattr(rc, "check_installation", lambda: None)
    monkeypatch.setattr(rc, "owned_calculation", lambda process: nullcontext())
    monkeypatch.setattr(rc.subprocess, "CREATE_NO_WINDOW", 0, raising=False)

    def popen(args, **kwargs):
        out = args[-1]
        out.mkdir()
        (out / "status.txt").write_text(status)
        proc = MagicMock()
        proc.__enter__.return_value = proc
        proc.returncode = code
        proc.poll.side_effect = [None, code]
        return proc

    monkeypatch.setattr(rc.subprocess, "Popen", popen)
    with pytest.raises(ValueError, match=error):
        rc.launch("Smart", prepare(example()).files, lambda: status == "late")
    assert bool(list(tmp_path.glob("*/output/cancel"))) == (status == "late")


@pytest.mark.skipif(os.name != "nt", reason="Windows AppContainer")
@pytest.mark.parametrize("slots", ["1", "2"])
def test_concurrent(tmp_path, monkeypatch, slots):
    monkeypatch.setattr(rc, "RUNS", tmp_path / "проверка путей")
    monkeypatch.setattr(rc, "SLOTS", slots)
    files = prepare(example()).files
    with ThreadPoolExecutor(2) as pool:
        smart, standard = pool.map(lambda mode: rc.launch(mode, files)[0], ["Smart", "Standard"])
    assert smart != standard
    for task in (smart, standard):
        for file in ("elastic.txt", "curve.dat"):
            assert (task / "output/answer" / file).read_bytes().splitlines() == (
                DATA / "out66" / file
            ).read_bytes().splitlines()
    assert (smart / "output/answer/answer.txt").read_text() == (DATA / "out66/answer.txt").read_text()
    assert (standard / "output/answer/answer.txt").read_text().splitlines()[1:3] == [
        "223.08055144611566",
        "41",
    ]


def test_plan():
    assert prepare(example(fit_parameters=[])).mask == [1, 2, 3]
    req = prepare(
        example(
            fit_parameters=["r0", "surface_w0"],
            fit_fixed=["a"],
            fit_allowed=["r0", "surface_w0"],
            fit_required=["r0"],
            fit_bounds={"r0": [0.8, 1.3]},
        )
    )
    assert req.mask == [2, 10]
    cmds = req.files["points.txt"].decode().splitlines()[5:]
    assert set(cmds[:3] + cmds[4:]) == {"allow 2", "must 2", "allow 10", "fix 3"}
    assert cmds[3].startswith("bound 2 ")


@pytest.mark.parametrize(
    "args",
    [
        dict(fit_required=["a"], fit_fixed=["a"]),
        dict(fit_required=["a"], fit_allowed=["r0"]),
        dict(fit_bounds={"a": [1, 2]}),
        dict(fit_strategy="standard", fit_fixed=["v0"]),
        dict(fit_required=["w0"], w0=0),
        dict(fit_parameters=["imag_r0"], imag_r0=0),
    ],
)
def test_conflicts(args):
    with pytest.raises(ValueError):
        prepare(example(**args))


@pytest.mark.parametrize(
    "args", [dict(fit_fixed=["v0"]), dict(fit_allowed=["a"]), dict(fit_bounds={"v0": [50, 55]})]
)
def test_incompatible_publication(publication, args):
    inp = example(**args)
    req = prepare(inp)
    with pytest.raises(ValueError):
        read_answer(publication, req, inp)


def test_wrong_branch_metadata(publication):
    path = publication / "branches.tsv"
    path.write_text(path.read_text().replace("budget", "invalid"))
    inp = example()
    with pytest.raises(ValueError):
        read_answer(publication, prepare(inp), inp)
