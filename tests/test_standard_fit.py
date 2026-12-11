import numpy as np
import pytest

from app.services.standard_fit import solve_standard_fit, _line_step


def test_standard_recovers_two_parameters_and_uses_original_probes():
    seen = []

    def residual(x):
        seen.append(x)
        return np.array([x[0] + x[1] - 4, x[0] - x[1] - 2, x[0] - 3])

    fit = solve_standard_fit(residual, x0=[2, 0], bounds=([-5, -5], [5, 5]), max_steps=30, tolerance=1e-6)
    assert seen[1] == pytest.approx([2.02, 0])
    assert seen[2] == pytest.approx([2, 0.01])
    assert fit.x == pytest.approx([3, 1])
    assert fit.calls == len(seen)


def test_limited_negative_and_dependent_parameters():
    def residual(x):
        assert np.all(x >= -1) and np.all(x <= 0)
        return np.array([x.sum() + 0.5, 2 * x.sum() + 1])

    fit = solve_standard_fit(residual, x0=[-1, -1], bounds=(-1, 0), max_steps=40, tolerance=0.001)
    assert fit.cost < 1e-10
    assert np.linalg.matrix_rank(fit.jac) == 1


def test_line_search_rules():
    assert _line_step(1, 4, 1, 0) == 4
    assert _line_step(1, 1, 0, 1) == 1
    assert _line_step(1, 3, 2, 1) == 3
    assert _line_step(1, 1, 2, 3) == -1


def test_invalid_input_and_cancellation():
    with pytest.raises(ValueError):
        solve_standard_fit(lambda x: x, x0=[1], bounds=(2, 3), max_steps=5, tolerance=0.001)

    def cancel(x):
        raise InterruptedError

    with pytest.raises(InterruptedError):
        solve_standard_fit(cancel, x0=[1], bounds=(0, 2), max_steps=5, tolerance=0.001)
