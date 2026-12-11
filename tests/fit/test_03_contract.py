import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

import pytest

from app.services.fit_core import (
    Budget,
    BudgetLimit,
    scope,
    launch,
    metrics,
)
from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
from app.api.schemas import OpticalWorkflowRequest


@pytest.mark.parametrize("cls", [OpticalModelInput, OpticalWorkflowRequest])
def test_q06_route(cls):
    system = dict(projectile="p", target="Ca-40", energy_mev=35.0)
    p = cls(**system, fit_strategy="standard")
    assert p.fit_engine == "nrv_legacy" and p.fit_kernel == "native_legacy"
    for invalid in [
        dict(fit_engine="nrv_ai"),
        dict(fit_budget_calls=1),
        dict(fit_policy="model"),
        dict(fit_kernel="portable_standard"),
        dict(uncertainty_policy="explicit_relative"),
    ]:
        with pytest.raises(ValueError):
            cls(**system, fit_strategy="standard", **invalid)


def test_q07_concurrent():
    b = Budget(5, reserve=1)
    gate = threading.Barrier(8)

    def run():
        gate.wait()
        try:
            return launch(lambda: 1)
        except BudgetLimit:
            return 0

    with scope(b), ThreadPoolExecutor(max_workers=8) as pool:
        tasks = [pool.submit(copy_context().run, run) for i in range(8)]
        assert sum(t.result() for t in tasks) == 4
        assert metrics()["spent"] == 4
        b.verify()
        launch(lambda: 1)
        b.verify()
        with pytest.raises(BudgetLimit):
            launch(lambda: 1)
        assert metrics()["spent"] == 5
    assert metrics() is None


def test_q07_cancel_and_launch_failure():
    cancelled = []
    b = Budget(1, cancel=lambda: bool(cancelled))
    with scope(b):
        with pytest.raises(OSError):
            launch(lambda: (_ for _ in ()).throw(OSError("pre-start")))
        cancelled.append(True)
        with pytest.raises(InterruptedError):
            launch(lambda: 1)
        assert metrics()["spent"] == 0
        cancelled.clear()
        launch(lambda: 1)
        assert metrics()["spent"] == 1
    for limit in [0, -1]:
        with pytest.raises(ValueError):
            Budget(limit)


def test_q05_native():
    result = calculate_elastic_scattering(
        OpticalModelInput(
            projectile="p",
            target="Ca-40",
            energy_mev=35,
            solver_mode="nrv_original",
            fit_strategy="standard",
        )
    )
    assert result["solver_meta"]["solver"] == "OpticMod.exe"
    assert result["fit_usage"]["spent"] > 0


def test_q08_cache_lifetime_and_forced_run():
    from app.services.fit_core import predict

    def compute():
        return launch(lambda: {"curve": [2, 4]})

    for _ in range(2):
        cache = {}
        with scope(Budget(4)):
            key = ("p", 35.0, "v1", 10, 95)
            for k in (key, key, key[:-1] + (100,), ("p", 35.0, "v2", 10, 95)):
                assert predict(cache, k, compute)["curve"] == [2, 4]
            predict(cache, key, compute, force=True)
            assert metrics()["spent"] == 4 and metrics()["cache_hits"] == 1
            with pytest.raises(InterruptedError):
                predict(cache, key, compute, cancel=lambda: True)


def test_q05_analytic_adapter_and_failed_probe():
    from app.services.fit_core import predict, checked_points

    cache = {}
    with scope(Budget(2)):

        def error():
            launch(lambda: 1)
            raise ValueError("solver error")

        with pytest.raises(ValueError):
            predict(cache, 1, error)
        assert not cache and metrics()["spent"] == 1
        assert predict(cache, 1, lambda: launch(lambda: [2 * x + 1 for x in range(3)])) == [1, 3, 5]
    points = [dict(value=5, uncertainty=0)]
    with pytest.raises(ValueError):
        checked_points(points, dict(fit_strategy="standard"))
    assert (
        checked_points(points, dict(fit_strategy="standard", uncertainty_relative=0.08))[0]["uncertainty"]
        == 0.4
    )
    assert points[0]["uncertainty"] == 0


def test_q06_job_and_compatibility(monkeypatch):
    from app.services import job_queue

    queued = []
    monkeypatch.setattr(job_queue, "start", lambda: None)
    monkeypatch.setattr(job_queue, "_write", queued.append)
    monkeypatch.setattr(job_queue._QUEUE, "put", lambda _: None)
    job = job_queue.submit("optical_calculation", dict(fit=True, fit_strategy="standard"))
    assert job["payload"]["fit_kernel"] == "native_legacy"
    with pytest.raises(ValueError):
        job_queue.submit("optical_calculation", dict(fit_strategy="standard", fit_engine="nrv_ai"))
    with pytest.raises(ValueError):
        job_queue.submit("optical_calculation", dict(fit_strategy="unknown"))
    assert len(queued) == 1
