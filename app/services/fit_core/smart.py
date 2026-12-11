"""Прогноз задаёт порядок проверки групп, сам шаг вычисляет TRF"""

import numpy as np
from scipy.optimize import OptimizeResult, lsq_linear
from app.services.fit_quality import solve_curve_fit
from . import BudgetLimit, count, metrics, history, cache_enabled


def objective(r):
    return float(2 * np.sum(np.hypot(1.0, r) - 1.0))


def choose(r, columns, bounds, *, limit=5, requires=None, tried=(), costs=None):
    weights = np.hypot(1.0, r) ** -0.5
    current = objective(r)
    group = ()
    gain = 0.0
    while len(group) < limit:
        candidates = []
        for name in sorted(columns.keys() - set(group)):
            required = (requires or {}).get(name)
            trial = tuple(sorted(set(group) | {name} | ({required} if required else set())))
            if len(trial) > limit or trial in tried or not set(trial) <= columns.keys():
                continue
            j = np.column_stack([columns[k] for k in trial])
            norms = np.linalg.norm(j, axis=0)
            if np.any(norms == 0) or np.linalg.matrix_rank(j / norms, tol=1e-8) < len(trial):
                continue
            low, high = np.array([bounds[k] for k in trial]).T
            solution = lsq_linear(
                weights[:, None] * j / norms,
                -weights * r,
                bounds=(low * norms, high * norms),
                method="bvls",
            )
            predicted = current - objective(r + (j / norms) @ solution.x)
            extra = predicted - gain
            if extra <= 1e-12 * max(1.0, current):
                continue
            cost = sum((costs or {}).get(k, 1.0) for k in trial if k not in group)
            candidates.append((-extra / cost, cost, len(trial), trial, predicted))
        if not candidates:
            break
        *_, group, gain = min(candidates)
    return group, gain


def optimize(
    residual,
    names,
    x0,
    bounds,
    steps,
    budget,
    tolerance,
    *,
    limit=5,
    requires=None,
    effective=None,
    check=None,
    verify=None,
    chi=None,
    record=False,
):
    x = np.array(x0, float)
    low, high = (np.broadcast_to(v, x.shape) for v in bounds)
    if np.any((x < low) | (x > high)) or np.any(low >= high):
        raise ValueError("Invalid Smart Fit start")
    names = list(names)
    trace = []
    cache = {}
    costs = {}
    skipped = {}
    used = 0
    tried = set()
    message = "Iteration limit"

    def evaluate(point):
        key = point.tobytes()
        if key not in cache or not cache_enabled():
            value = np.array(residual(point), float)
            if not np.isfinite(value).all():
                raise ValueError("Invalid fit residual")
            cache[key] = value
        return cache[key]

    def columns(point, indices):
        base = evaluate(point)
        result = {}
        for i in indices:
            name = names[i]
            size = steps[i]
            for delta in (size, -size):
                probe = point.copy()
                probe[i] = np.clip(probe[i] + delta, low[i], high[i])
                if probe[i] == point[i]:
                    continue
                try:
                    if effective and effective(probe) == effective(point):
                        continue
                    start = (metrics() or {}).get("spent", 0)
                    diff = evaluate(probe) - base
                    spent = (metrics() or {}).get("spent", 0) - start
                    if spent:
                        costs[name] = (costs.get(name, spent) + spent) / 2
                    result[name] = diff / (probe[i] - point[i])
                    break
                except (ValueError, FloatingPointError):
                    continue
            else:
                skipped[name] = "No distinct valid probe"
        return result

    r = evaluate(x)
    accepted = False
    while used < budget:
        try:
            skipped.clear()
            j = columns(x, range(len(names)))
            intervals = dict(zip(names, zip(low - x, high - x)))
            group, gain = choose(
                r,
                j,
                intervals,
                limit=limit,
                requires=requires,
                tried=tried,
                costs=costs,
            )
            if not group:
                for name in j:
                    skipped.setdefault(name, "No independent feasible gain or already tried")
                message = "No feasible predicted improvement"
                break
            tried.add(group)
            idx = [names.index(k) for k in group]
            # У границы x = 0 начальный радиус доверительной области TRF может оказаться нулевым
            center = (low[idx] + high[idx]) / 2

            def expand(values):
                point = x.copy()
                point[idx] = np.clip(values + center, low[idx], high[idx])
                return point

            def jac(values):
                cols = columns(expand(values), idx)
                return np.column_stack([cols.get(k, np.zeros_like(r)) for k in group])

            if record:
                history.select(
                    dict(zip(names, x.tolist())),
                    list(group),
                    "math",
                    score=gain,
                    groups=sorted(j),
                    excluded=skipped,
                    features={"costs": costs, "objective": objective(r)},
                )
            start = (metrics() or {}).get("spent", 0)
            local = solve_curve_fit(
                lambda v: evaluate(expand(v)),
                jac=jac,
                x0=x[idx] - center,
                bounds=(low[idx] - center, high[idx] - center),
                max_nfev=budget - used,
                ftol=tolerance,
                xtol=tolerance,
                gtol=tolerance,
            )
            used += local.nfev
            count("iterations", local.nfev)
            candidate = expand(local.x)
            valid = check is None or check(candidate)
            actual = np.asarray(verify(candidate) if valid and verify else local.fun, float)
            if not np.isfinite(actual).all() or actual.shape != r.shape:
                raise ValueError("Invalid verification result")
            improvement = objective(r) - objective(actual)
            q = chi(candidate) if chi else float(actual @ actual)
            q0 = chi(x) if chi else float(r @ r)
            ok = bool(valid and improvement > 1e-12 * max(1.0, objective(r)) and q <= q0)
            reason = "Improved" if ok else "Constraint violation" if not valid else "No verified improvement"
            trace.append(
                dict(
                    group=list(group),
                    rank=len(group),
                    predicted_calls=sum(costs.get(k, 1) for k in group),
                    predicted=gain,
                    actual=improvement,
                    chi2=q,
                    initial_chi2=q0,
                    accepted=ok,
                    reason=reason,
                    calls=(metrics() or {}).get("spent", 0) - start,
                )
            )
            if record:
                history.evaluated(
                    dict(
                        stage_fitted_parameters=dict(zip(names, candidate.tolist())),
                        comparison=dict(accepted=ok, reason=reason),
                        after_quality=dict(robust_score=objective(actual), chi2=q),
                        stop=local.message,
                        physical_assessment=dict(ok=bool(valid)),
                    )
                )
            if ok:
                x, r = candidate, actual
                cache = {x.tobytes(): r}
                tried.clear()
                accepted = True
                if improvement <= tolerance * max(1.0, objective(r)):
                    message = "Relative tolerance"
                    break
        except BudgetLimit:
            message = "Solver budget exhausted"
            if record:
                history.evaluated(None, message)
            break
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            message = str(exc)
            if record:
                history.evaluated(None, message)
            break
    return OptimizeResult(
        x=x,
        fun=r,
        cost=objective(r) / 2,
        nfev=used,
        success=accepted,
        status=int(accepted),
        message=message,
        trace=trace,
        skipped=skipped.copy(),
        jac=None,
    )
