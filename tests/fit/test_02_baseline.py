import io
import json
import stat
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest

from app.services.fit_quality import evaluate_fit_quality
from app.services.profile_optical_workflow import Comparison
from scripts import fit_benchmark as b

ARCHIVE = b.ROOT / "data/fit_benchmark/v1/NRV1_baseline.zip"


def test_q02_reference(tmp_path):
    from unittest.mock import patch

    with patch.object(b, "ROOT", tmp_path):
        for name in ("first", "second"):
            m = b.prepare(ARCHIVE, tmp_path / name)
    assert (tmp_path / "first/manifest.json").read_bytes() == (tmp_path / "second/manifest.json").read_bytes()
    assert len({tuple(s["key"]) for s in m["series"]}) == 9
    assert sum(len(s["points"]) for s in m["series"]) == 502
    assert len([s for s in m["series"] if s["key"][1] == "C0624-002-0"]) == 2


@pytest.mark.parametrize("name", ["../bad", "/absolute", "C:/bad", "raw/../../bad", "raw\\bad", "link"])
def test_q02_unsafe(name):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        info = zipfile.ZipInfo(name)
        if name == "link":
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "target")
    with pytest.raises(ValueError, match="unsafe"):
        b.read_inputs(buf.getvalue().replace(b"raw/bad", name.encode()))


def test_q02_corrupt(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(ARCHIVE.read_bytes() + b"x")
    with pytest.raises(ValueError, match="checksum"):
        b.prepare(bad, tmp_path / "output")
    assert not (tmp_path / "output").exists()
    files = b.read_inputs(ARCHIVE.read_bytes())
    with pytest.raises(ValueError, match="raw missing"):
        b.series(files, b.records(files, "summary")[0], {}, [])


def test_q03_frames_and_angles():
    files = b.read_inputs(ARCHIVE.read_bytes())
    row = b.records(files, "summary")[0]
    raw = {b.digest(data): name for name, data in files.items() if name.startswith("raw/")}
    name = "Ca-40_30.0.data"
    src = json.loads(files[name])
    for change in (
        {"points": src["points"][::-1]},
        {"angle_frame": "lab"},
        {"observable": "differential_cross_section_ratio_to_rutherford"},
    ):
        with pytest.raises(ValueError):
            b.series(files | {name: json.dumps(src | change)}, row, raw, [])
    sample = SimpleNamespace(angles=np.array([5, 10, 20]), theory=lambda _: ([10, 20], [1, 2]))
    assert Comparison.interval_mask(sample, 10, 20).tolist() == [False, True, True]
    with pytest.raises(ValueError, match="cover"):
        Comparison.predict(sample, {})


@pytest.mark.parametrize("error", [None, 0, -1, float("nan"), float("inf")])
def test_q04_sigma_rejection(error):
    with pytest.raises(ValueError):
        b.sigma(10, error)


def test_q04_expected():
    assert b.sigma(20, 15, percent=True) == 3
    args = ([10, 20], [10, 20], [12, 17], [2, 3])
    q = evaluate_fit_quality(*args, fitted_parameter_count=1)
    assert (q["chi2"], q["chi2_per_point"], q["reduced_chi2"]) == (2, 1, 2)
    assert evaluate_fit_quality(*args, fitted_parameter_count=2)["reduced_chi2"] is None
    penalty = evaluate_fit_quality(*args, normalization_penalty=4)
    assert penalty["chi2"] == 6 and penalty["points"] == 2
