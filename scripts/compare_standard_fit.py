"""Сравнение OpticMod и переносимого решателя на одних и тех же синтетических данных"""

from app.services.optical_model import assess_physical_result, build_physical_fit_policy
import argparse
import json
from pathlib import Path
import numpy as np
from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
from app.services.standard_fit import solve_standard_fit
from app.services.nrv1_elastic import FIT_CODES


def compare(size, steps=12):
    names = ["v0", "r0", "a", "w0", "surface_w0"][:size]
    base = OpticalModelInput(
        projectile="n",
        target="Fe-56",
        energy_mev=5.0,
        v0=48.0,
        w0=3.0,
        surface_w0=7.0,
        imag_r0=1.30,
        imag_a=0.65,
        auto_integration_grid=False,
        output_angle_min_deg=10.0,
        output_angle_max_deg=60.0,
        output_angle_step_deg=1.0,
        fit_engine="nrv_legacy",
    )
    start = np.array([getattr(base, name) for name in names])

    def curve(x):
        result = calculate_elastic_scattering(base.model_copy(update=dict(zip(names, x.tolist()))))
        return np.array(result["series"]["total_mb_sr"])

    target = curve(start * np.array([1.02, 0.995, 1.005, 1.02, 0.99][:size]))
    sigma = target * 0.03
    points = [dict(angle_deg=10 + i, value=y, uncertainty=e) for i, (y, e) in enumerate(zip(target, sigma))]
    native = calculate_elastic_scattering(
        base.model_copy(
            update=dict(
                fit=True,
                fit_parameters=names,
                legacy_fit_steps=steps,
                experimental_points=points,
                fit_enforce_physical_bounds=True,
            )
        )
    )
    info = native["fit"]
    first = np.array(native["series"]["calculated_before"])
    last = np.array(native["series"]["calculated_after"])
    nx = np.array([info["parameters"][k] for k in names])
    np.testing.assert_allclose(first, curve(start), rtol=1e-6)
    fit = solve_standard_fit(
        lambda x: (curve(x) - target) / sigma,
        x0=start,
        bounds=(start * 0.5, start * 1.5),
        max_steps=steps,
        tolerance=0.001,
    )
    check = calculate_elastic_scattering(base.model_copy(update=dict(zip(names, fit.x.tolist()))))
    final = np.array(check["series"]["total_mb_sr"])
    physical = assess_physical_result(
        policy=build_physical_fit_policy(
            base.projectile,
            base.target,
            base.energy_mev,
            protocol_hint=base.fit_protocol,
        ),
        parameters=check["input"],
        validation=check["validation_before"],
    )
    rms = float(np.mean(((last - final) / last) ** 2) ** 0.5)
    params = float(np.max(abs(nx - fit.x) / abs(nx)))
    q0, qn, qp = [float(np.mean(((v - target) / sigma) ** 2)) for v in (first, last, final)]
    criteria = json.loads(
        (Path(__file__).resolve().parents[1] / "data/fit_benchmark/v1/acceptance.json").read_text()
    )
    allowed = criteria["standard"]
    diff = criteria["chi2_N"]
    match = (
        params <= allowed["parameter_relative"]
        and rms <= allowed["curve_rms_relative"]
        and abs(qn - qp) <= max(diff["absolute"], qn * diff["relative"])
    )
    return dict(
        parameters=names,
        codes=[FIT_CODES[k] for k in names],
        steps=steps,
        start=start.tolist(),
        native_x=nx.tolist(),
        portable_physical=physical,
        points=points,
        inputs=base.model_dump(),
        portable_x=fit.x.tolist(),
        param_max=params,
        rms=rms,
        chi2_N=[q0, qn, qp],
        within_numeric_limits=bool(match),
        native_accept=info["accepted"],
        native_physical=info["physical_assessment"],
        native_summary=info["native_summary_after"],
        portable_stop=fit.message,
        portable_calls=fit.calls,
        native_curve=last.tolist(),
        portable_curve=final.tolist(),
        start_curve=first.tolist(),
        trace=fit.trace,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    for size, steps in [(1, 1), (1, 12), (2, 12), (5, 12)]:
        row = compare(size, steps)
        (out / f"{size}-{steps}.json").write_text(json.dumps(row, indent=2, allow_nan=False))
        print(
            size,
            steps,
            row["rms"],
            row["param_max"],
            row["chi2_N"],
            row["within_numeric_limits"],
            flush=True,
        )
