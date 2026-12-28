from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from threading import RLock
from typing import Literal
import math
from pydantic import BaseModel, Field, model_validator


class FitOptions(BaseModel):
    fit_strategy: Literal["standard", "smart"] | None = None
    fit_kernel: Literal["native_legacy", "portable_standard", "scipy_trf", "smart_fit_rc"] | None = None
    fit_budget_calls: int | None = Field(None, gt=0, strict=True)
    fit_policy: Literal["math", "model"] | None = None
    fit_model_version: str | None = None
    uncertainty_policy: Literal["reported", "explicit_relative"] | None = None
    uncertainty_relative: float | None = Field(None, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_options(self):
        if not self.fit_strategy:
            if any(getattr(self, k) is not None for k in FIELDS):
                raise ValueError("Select fit_strategy before using new fit options")
            return self
        if self.fit_policy == "model" or self.fit_model_version is not None:
            raise ValueError("No approved model available")
        if (self.uncertainty_policy == "explicit_relative") != (self.uncertainty_relative is not None):
            raise ValueError("Explicit relative uncertainties require a positive fraction")
        self.uncertainty_policy = self.uncertainty_policy or "reported"
        self.fit_policy = "math"
        return self

    @model_validator(mode="before")
    @classmethod
    def resolve(cls, data):
        if not isinstance(data, dict) or not data.get("fit_strategy"):
            return data
        external = bool(data.get("external_calculator"))
        mode = data.get("solver_mode") or "nrv_original"
        smart = data["fit_strategy"] == "smart"
        kernel = "scipy_trf" if smart else ("portable_standard" if external else "native_legacy")
        if data.get("fit_kernel") == "smart_fit_rc":
            if external or mode != "nrv_original" or data.get("fit_budget_calls") is not None:
                raise ValueError("Smart Fit RC requires OpticMod and its own budget")
            kernel = "smart_fit_rc"
        engine = "nrv_ai" if smart else "nrv_legacy"
        if data.get("fit_kernel") not in (None, kernel) or data.get("fit_engine") not in (None, engine):
            raise ValueError("Conflicting fitting strategy, kernel or engine")
        if not external and not smart and mode != "nrv_original":
            raise ValueError("Standard requires OpticMod or an external numerical profile")
        if data.get("fit_budget_calls") is not None and kernel == "native_legacy":
            raise ValueError("Internal evaluation count is unavailable for native legacy fits")
        return dict(data, fit_engine=engine, fit_kernel=kernel)


FIELDS = tuple(FitOptions.model_fields)


def resolve_request(data):
    options = FitOptions.model_validate(data)
    if not options.fit_strategy:
        return data
    values = options.model_dump()
    return data | values | {"fit_engine": "nrv_ai" if options.fit_strategy == "smart" else "nrv_legacy"}


class BudgetLimit(InterruptedError):
    """Лимит исчерпан, последняя проба могла оказаться неудачной"""


class Budget:
    def __init__(self, limit=None, *, reserve=0, cancel=None, spent=0):
        if reserve < 0 or spent < 0 or (limit is not None and (limit < 1 or reserve + spent > limit)):
            raise ValueError("Invalid budget or verification reserve")
        self.lock = RLock()
        self.limit, self.reserve, self.cancel, self.spent = (
            limit,
            reserve,
            cancel,
            spent,
        )
        self.hits = self.inflight = self.residuals = self.iterations = 0

    def verify(self):
        with self.lock:
            self.reserve = 0

    def start(self, factory):
        with self.lock:
            if self.cancel and self.cancel():
                raise InterruptedError("Fit cancelled")
            if self.limit is not None and self.spent + self.inflight + self.reserve >= self.limit:
                raise BudgetLimit("Fit budget exhausted")
            self.inflight += 1
            try:
                result = factory()
                self.spent += 1
                return result
            finally:
                self.inflight -= 1

    def snapshot(self):
        with self.lock:
            return dict(
                limit=self.limit,
                spent=self.spent,
                verification_reserve=self.reserve,
                cache_hits=self.hits,
                residual_evaluations=self.residuals,
                iterations=self.iterations,
                unit="solver_launch",
            )


_active = ContextVar("active_fit_budget", default=None)


@contextmanager
def scope(budget):
    token = _active.set(budget)
    try:
        yield budget
    finally:
        _active.reset(token)


def metrics():
    b = _active.get()
    return b.snapshot() if b else None


def count(name, amount=1):
    b = _active.get()
    if b:
        with b.lock:
            setattr(b, name, getattr(b, name) + amount)


def launch(factory, *args, **kwargs):
    b = _active.get()
    return b.start(lambda: factory(*args, **kwargs)) if b else factory(*args, **kwargs)


def manual_verification():
    budget = _active.get()
    if budget and not getattr(budget, "workflow", False):
        budget.verify()


def begin_verification():
    if (budget := _active.get()) is not None:
        budget.verify()


def cache_enabled():
    return not getattr(_active.get(), "disable_cache", False)


def predict(cache, key, calculate, *, force=False, cancel=None):
    """Ключ строится по входу решателя после преобразования параметров, кэш живёт один сеанс"""
    if cancel and cancel():
        raise InterruptedError("Cancelled")
    if cache_enabled() and not force and cache is not None and key in cache:
        count("hits")
        return cache[key]
    result = calculate()
    if cancel and cancel():
        raise InterruptedError("Cancelled")
    if cache is not None:
        cache[key] = result
    return result


def checked_points(points, options):
    if not options.get("fit_strategy") or not points:
        return points
    fraction = options.get("uncertainty_relative")
    output = []
    for point in points:
        p = point.copy()
        value = float(p.get("value", p.get("data", 0)))
        error = float(p.get("uncertainty", p.get("error")) or 0)
        percent = p.get("uncertainty_percent", p.get("error_percent"))
        mode = str(p.get("uncertainty_source_mode") or p.get("uncertainty_kind") or "")
        if percent is not None and ("percent" in mode or error == 0):
            error = abs(value) * float(percent) / 100
            p.update(
                uncertainty=error,
                uncertainty_kind="absolute",
                uncertainty_source_mode="absolute",
            )
        if fraction:
            error = abs(value) * fraction
            p.update(
                uncertainty=error,
                uncertainty_percent=100 * fraction,
                uncertainty_kind="absolute",
                uncertainty_source_mode="absolute",
            )
        if not math.isfinite(value) or not math.isfinite(error) or error <= 0:
            raise ValueError("Fit requires positive sigma or explicit_relative policy")
        output.append(p)
    return output


def session(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        if _active.get() is not None:
            return function(*args, **kwargs)
        workflow = "projectile" in kwargs or "workflow_id" in kwargs
        previous = {}
        if workflow:
            if "_initial_state" in kwargs:
                raise ValueError("Internal checkpoint cannot be supplied")
            if kwargs.get("workflow_id"):
                from app.services.adaptive_optical_workflow import load_workflow

                previous = load_workflow(kwargs["workflow_id"])
                kwargs["_initial_state"] = previous
                saved = previous["inputs"]
                if not kwargs.get("resume") and not kwargs.get("interventions"):
                    return function(*args, **kwargs)
                if saved.get("fit_strategy") or kwargs.get("fit_strategy"):
                    for key in (
                        *FIELDS,
                        "fit_engine",
                        "solver_mode",
                        "dataset_id",
                        "external_calculator",
                    ):
                        value = kwargs.get(key)
                        if (value is not None and value != saved.get(key)) or key in (
                            kwargs.get("interventions") or {}
                        ):
                            raise ValueError("Incompatible fit checkpoint: " + key)
                        kwargs[key] = saved.get(key)
            kwargs = resolve_request(kwargs)
            options = kwargs
            cancel = kwargs.get("cancel_callback")
        else:
            inp = args[0] if args else kwargs["inp"]
            options = inp.model_dump(mode="json")
            cancel = kwargs.get("cancel")
        if not options.get("fit_strategy"):
            return function(*args, **kwargs)
        smart = options["fit_strategy"] == "smart"
        old = previous.get("fit_usage") or {}
        limit = options.get("fit_budget_calls")
        reserve = int(bool(limit and workflow and options.get("auto_fit", True)))
        if smart and limit and options.get("auto_fit" if workflow else "fit", True):
            reserve = 1
            if workflow and not options.get("external_calculator"):
                from app.services.physical_fit_decision import PROFILE

                reserve += PROFILE["extra_solver_calls"]
            reserve = min(limit - 1 - old.get("spent", 0), reserve)
            reserve = max(0, reserve)
        with scope(Budget(limit, reserve=reserve, cancel=cancel, spent=old.get("spent", 0))) as budget:
            budget.workflow = workflow
            for field, key in (
                ("hits", "cache_hits"),
                ("iterations", "iterations"),
                ("residuals", "residual_evaluations"),
            ):
                setattr(budget, field, old.get(key, 0))
            try:
                from . import history

                if workflow and options.get("external_calculator") and not previous:
                    from app.services.adaptive_optical_workflow import (
                        pin_external_selection,
                    )

                    options = options | {
                        "external_calculator": pin_external_selection(options["external_calculator"])
                    }
                    kwargs = options
                with history.recording(options, previous, workflow) as log:
                    result = function(*args, **kwargs)
                    result["fit_session_id"] = log.id
                    if result.get("status") == "paused":
                        log.best = (result.get("accepted_fit") or {}).get("fitted_parameters")
                        log.terminal(
                            "paused",
                            result.get("paused_after"),
                            checkpoint=history.fingerprint(result),
                        )
                    else:
                        history.complete(log, result, workflow, options)
            except BudgetLimit as exc:
                raise ValueError("Fit budget exhausted before verification") from exc
            result["fit_usage"] = budget.snapshot()
            if not workflow and isinstance(result.get("input"), dict):
                result["input"].update({key: options.get(key) for key in FIELDS})
            result["fit_configuration"] = {k: options.get(k) for k in FIELDS}
            return result

    return wrapped
