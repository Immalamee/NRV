"""Алгоритм из Sgenoaz.cpp, метки l8-l66 в InternetOM-2022
Границы и минимальный различимый шаг для каждого параметра задаёт вызывающий код
"""

import numpy as np
from scipy.optimize import OptimizeResult


def _line_step(z, f0, f1, f2):
    # После ветки l50/l54 значения f1 и f2 соответствуют шагам z и 2z
    curvature = f0 - 2 * f1 + f2
    if curvature <= 0:
        return 3 * z if f2 < f0 else -z
    optimum = 2 * z * ((f0 - f2) / (4 * curvature) + 0.5)
    if optimum < -2 * z:
        return -2 * z
    return 4 * z if optimum >= 2 * z else optimum


def _multiplier(magnitude):
    for bound, factor in ((10, 1.0), (30, 0.5), (50, 0.2), (100, 0.1)):
        if magnitude < bound:
            return factor
    return 5.0 / magnitude


def solve_standard_fit(
    residual,
    *,
    x0,
    bounds,
    max_steps,
    tolerance,
    resolution=None,
    zero_scale=0.1,
    effective=None,
):
    """Как и для счётчика KF в SGENOAz, за шаг считаем одно вычисление в центральной точке"""
    x = np.asarray(x0, dtype=float).copy()
    lo, hi = (np.broadcast_to(v, x.shape) for v in bounds)
    minimum = np.broadcast_to(0.0 if resolution is None else resolution, x.shape)
    if (
        x.ndim != 1
        or not x.size
        or not np.isfinite(x).all()
        or not ((lo <= x) & (x <= hi) & (lo < hi)).all()
        or not np.isfinite(minimum).all()
        or (minimum < 0).any()
        or max_steps < 1
        or not np.isfinite(tolerance)
        or tolerance < 0
    ):
        raise ValueError("Invalid standard fit settings")
    # В Iogenoz.cpp шаг TSP равен 1% от начального значения
    scale = np.where(x != 0, np.abs(x) * 0.01, np.broadcast_to(zero_scale, x.shape))
    if not np.all(np.isfinite(scale) & (scale > 0)):
        raise ValueError("Invalid TSP")
    trace = []
    unavailable = []
    jac_x = None
    rank = None
    best = None
    calls = 0

    def evaluate(point):
        nonlocal calls, best
        values = np.asarray(residual(point.copy()), dtype=float)
        calls += 1
        if values.ndim != 1 or not values.size or (best and values.shape != best[2].shape):
            raise ValueError("Invalid residual dimensions")
        score = float(values @ values)
        if not np.isfinite(score):
            raise ValueError("Non-finite standard fit residual")
        if best is None or score < best[0]:
            best = score, point.copy(), values.copy()
        return score, values

    def derivative(point, values):
        columns = []
        unavailable.clear()
        key = effective(point) if effective else None
        for i, value in enumerate(point):
            size = max(abs(value) * 0.01 if value else 0.01, minimum[i])
            delta = np.copysign(size, value or 1.0)
            for move in (delta, -delta):
                probe = point.copy()
                probe[i] = np.clip(value + move, lo[i], hi[i])
                if probe[i] == value:
                    continue
                if effective:
                    try:
                        if np.array_equal(effective(probe), key):
                            continue
                    except ValueError:
                        continue
                columns.append((evaluate(probe)[1] - values) / (probe[i] - value))
                break
            else:
                unavailable.append(i)
                columns.append(np.zeros_like(values))
        return np.column_stack(columns)

    previous = None
    status, message = 0, "Standard fit iteration limit"
    jac = None
    for step in range(1, max_steps + 1):
        score, values = evaluate(x)
        if score == 0 or (previous is not None and abs(previous - score) < tolerance * score):
            status, message = 1, "Standard fit relative tolerance"
            break
        if step == max_steps:
            break
        jac = derivative(x, values)
        jac_x = x.copy()
        direction, _, rank, _ = np.linalg.lstsq(jac, -values, rcond=None)
        if rank == 0:
            status, message = -1, "No independent resolvable direction"
            break
        magnitude = np.max(np.abs(direction) / scale)
        if np.allclose(jac.T @ values, 0.0, rtol=0.0, atol=1e-13):
            status, message = 2, "Stationary point"
            break
        z = _multiplier(magnitude)
        first = evaluate(np.clip(x + z * direction, lo, hi))[0]
        if first <= score:
            second = evaluate(np.clip(x + 2 * z * direction, lo, hi))[0]
        else:
            z *= 0.5
            first, second = evaluate(np.clip(x + z * direction, lo, hi))[0], first
        trace.append(
            dict(
                step=step,
                x=x.tolist(),
                score=score,
                direction=direction.tolist(),
                branch="double" if z == _multiplier(magnitude) else "half",
                multiplier=z,
                rank=int(rank),
                unavailable=unavailable.copy(),
            )
        )
        previous = score
        x = np.clip(x + _line_step(z, score, first, second) * direction, lo, hi)
    if jac is None:
        jac = np.zeros((len(values), len(x)))
    return OptimizeResult(
        x=best[1],
        fun=best[2],
        cost=best[0] / 2,
        jac=jac,
        nfev=step,
        calls=calls,
        status=status,
        success=status > 0 and (rank is None or rank == len(x)),
        message=message,
        trace=trace,
        rank=rank,
        jac_x=jac_x,
        unavailable=unavailable,
    )
