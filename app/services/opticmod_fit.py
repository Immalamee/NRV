"""Перевод между единицами формы NRV и штатным форматом OpticMod."""

import math
import os
from dataclasses import dataclass

import numpy as np
from nrv_opticmod.contracts import LegacyFit, OriginalRequest
from nrv_opticmod.native_io import geometry_alpha, serialize
from app.sessions import private
from app.services import dataset_catalog as catalog
from app.services import optical_model as om
from app.services.nrv1_elastic import FIT_CODES, _CENTRAL_DEPTH_CODES, _RADIUS_CODES, _request_fields

NAMES = {code: name for name, code in FIT_CODES.items()}


def snapshot(payload):
    """Фиксируем состав и точки выбранных серий до постановки в очередь."""
    inp = om.OpticalModelInput.model_validate(payload)
    if not inp.fit or inp.external_calculator or inp.solver_mode != "nrv_original":
        raise ValueError("Select OpticMod for this fit")
    ids, frames = catalog._load_series(
        inp.dataset_series_ids or [inp.dataset_frame_id],
        inp.series_locale,
        single=not inp.dataset_series_ids and not inp.stitch_series,
    )
    series = catalog._prepare_series(
        ids,
        frames,
        projectile=inp.projectile,
        target=inp.target,
        energy_mev=inp.energy_mev,
        requested_frame=inp.energy_frame,
        locale=inp.series_locale,
        stitch_series=False,
    )
    if any(not math.isclose(s["energy_lab_mev"], series[0]["energy_lab_mev"]) for s in series):
        raise ValueError("Select series at the same energy")
    if any(s["observable"] != catalog.ABSOLUTE for s in series):
        raise ValueError("Absolute differential cross sections required")
    if inp.stitch_series:
        series, duplicates = catalog.unique_series(frames, series)
        ids = [row["id"] for row in series]
    data = catalog._assemble(series, ids, working=True, preserve_order=True)
    if inp.stitch_series:
        for row in data["metadata"]["series"]:
            row["duplicate_ids"] = [k for k, v in duplicates.items() if v == row["series_id"]]
    points = catalog.stitched_points(data) if inp.stitch_series else data["points"]
    return dict(
        payload,
        experimental_points=points,
        experimental_observable=catalog.ABSOLUTE,
        experimental_angle_frame="cm",
        experimental_value_frame="cm",
        experimental_energy_mev=series[0]["energy_lab_mev"],
        experimental_energy_frame="lab",
        fit_series=data["metadata"]["series"],
    )


def positions(lines):
    result = {}
    for offset, first in ((18, 1), (36, 7)):
        for i in range(int(lines[offset])):
            pos = offset + 1 + 4 * i
            start = first + 3 * (int(lines[pos]) - 1)
            for k in range(3):
                result[start + k] = pos + 1 + k
    if lines[47] == "1":
        result.update({k: 35 + k for k in range(13, 17)})
    if int(lines[2]) * int(lines[6]):
        result[17] = 17
    return result


@dataclass
class Request:
    mode: str
    files: dict
    factors: dict
    links: dict
    mask: list
    points: list
    system: dict

    def physical(self, params):
        values = params.copy()
        for code, source in self.links.items():
            values[NAMES[code]] = values[NAMES[source]]
        return values


def prepare(inp):
    if (
        inp.fit_kernel != "smart_fit_rc"
        or not inp.fit
        or inp.solver_mode != "nrv_original"
        or inp.external_calculator
        or inp.fit_profile_normalization
        or inp.cross_section_scale != 1
        or inp.fit_limit_parameter_drift
        or inp.spin_orbit_imag_r0 is not None
        or inp.spin_orbit_imag_a is not None
    ):
        raise ValueError("Unsupported OpticMod fit settings")
    if (
        inp.experimental_observable != catalog.ABSOLUTE
        or inp.experimental_angle_frame != "cm"
        or inp.experimental_value_frame != "cm"
    ):
        raise ValueError("Absolute differential cross sections in CM required")
    points = inp.experimental_points or []
    if not 4 <= len(points) <= 100:
        raise ValueError("Select 4 to 100 experimental points")
    rows, plan = [], []
    for p in points:
        x, y, s = (p.get(k) for k in ("angle_deg", "value", "uncertainty"))
        if (
            not all(type(v) in (float, int) and math.isfinite(v) for v in (x, y, s))
            or not 1 <= x <= 179
            or y <= 0
            or s <= 0
        ):
            raise ValueError("Use angles from 1 to 179 degrees and positive measurements and uncertainties")
        rows.append(dict(angle_deg=x, value=y, error_percent=100 * s / y))
        plan.append(f"point {x} {y} {s}")
    system = om.parse_system(inp.projectile, inp.target)
    params = inp.model_dump()
    spin = om._resolved_projectile_spin(params, system)[0]
    lmax = inp.lmax if inp.lmax is not None else om._lmax(inp, system, inp.rmax)
    scale = (system["ap"] ** (1 / 3) + system["at"] ** (1 / 3)) / geometry_alpha(system["ap"], system["at"])
    factors = {k: scale if k in _RADIUS_CODES else -1 if k in _CENTRAL_DEPTH_CODES else 1 for k in NAMES}
    links = {}
    for k in (5, 6, 8, 9, 11, 12, 15, 16, 17):
        value = params[NAMES[k]]
        if value is not None and (value * scale < 0.5 if k == 17 else value == 0):
            if inp.real_form == "surface":
                raise ValueError(f"{NAMES[k]} requires real volume geometry")
            source = 3 if k in (6, 9, 12, 16) else 2
            links[k] = source
            if k != 17:
                params[NAMES[k]] = params[NAMES[source]]
    collision, potential, numerical = _request_fields(
        params, system, om._geometry(params, system), spin, lmax
    )
    mask = [FIT_CODES.get(name) for name in inp.fit_parameters] or [1, 2, 3]
    if None in mask or len(mask) >= len(points):
        raise ValueError("Check the Standard parameter selection")
    energy = om._energy_frames(
        inp.experimental_energy_mev or inp.energy_mev,
        inp.experimental_energy_frame or inp.energy_frame,
        system,
    )
    native = OriginalRequest(
        system=collision,
        potential=potential,
        numerical_settings=numerical,
        fit_mode="legacy",
        legacy_fit=LegacyFit(
            parameter_codes=mask, max_steps=inp.legacy_fit_steps, accuracy=inp.legacy_fit_accuracy
        ),
        experiment=dict(energy_mev=energy["energy_lab_mev"], points=rows),
    )
    files, _ = serialize(native)
    lines = files["elastic.txt"].decode("ascii").splitlines()
    fields = positions(lines)
    links = {k: v for k, v in links.items() if k in fields}
    for k in links:
        if k in mask:
            raise ValueError(f"{NAMES[k]}: linked field in Standard mask")
        if k != 17:
            lines[fields[k]] = "0"
    files["elastic.txt"] = ("\n".join(lines) + "\n").encode("ascii")
    smart = inp.fit_strategy == "smart"
    fixed, allowed, required = map(set, (inp.fit_fixed, inp.fit_allowed, inp.fit_required))
    bounds = inp.fit_bounds or {}
    if not smart and (fixed or allowed or required or bounds):
        raise ValueError("Standard uses the parameter mask only")
    for name in sorted(fixed | allowed | required | bounds.keys()):
        k = FIT_CODES.get(name)
        if k not in fields or (k in links and name in allowed | required):
            raise ValueError(f"{name}: inactive or linked parameter")
        source = links.get(k, k)
        start = float(np.float32(lines[fields[source]]))
        if name in required and (
            name in fixed
            or (allowed and name not in allowed)
            or not start
            or any(NAMES[j] in fixed and v == k for j, v in links.items())
        ):
            raise ValueError(f"{name}: cannot vary required parameter")
        for group, op in ((fixed, "fix"), (allowed, "allow"), (required, "must")):
            if name in group:
                plan.append(f"{op} {k}")
        if name in bounds:
            pair = bounds[name]
            if len(pair) != 2 or not all(math.isfinite(x) for x in pair) or pair[0] > pair[1]:
                raise ValueError(f"{name}: invalid bounds")
            lo, hi = sorted(x * factors[k] for x in pair)
            if (
                (start < lo and start != np.float32(lo))
                or (start > hi and start != np.float32(hi))
                or (lo == hi and name in required)
            ):
                raise ValueError(f"{name}: incompatible bounds")
            plan.append(f"bound {k} {lo:.17g} {hi:.17g}")
    files["points.txt"] = ("\n".join(plan) + "\n").encode("ascii")
    return Request("Smart" if smart else "Standard", files, factors, links, mask, points, system)


def require(condition):
    if not condition:
        raise ValueError("Invalid published fit result")


def read_answer(output, request, inp):
    folder = output / "answer"

    def read(path):
        require(path.resolve() == path and path.stat().st_size <= 65536)
        return path.read_text("ascii").splitlines()

    winner, value, count, reason, status = read(folder / "answer.txt")
    q, solves = float(value), int(count)
    require(winner in ("standard", "auto") and math.isfinite(q) and q >= 0 and solves > 0)
    require(winner == "standard" or request.mode == "Smart")
    require((status == "standard") == (winner == "standard"))
    branches = [row.split() for row in read(output / "branches.tsv")]
    require(len(branches) == 2 and all(len(b) == 8 and b[0] in ("0", "1") for b in branches))
    for branch in branches:
        require(all(math.isfinite(float(v)) and float(v) >= 0 for v in branch[2:7]))
        require(int(branch[3]) >= 0 and int(branch[7]) >= 0)
        if branch[0] == "1":
            require(int(branch[3]) > 0)
    require(sum(int(b[3]) for b in branches) == solves)
    if request.mode == "Standard":
        require(branches[1][0] == "0" and int(branches[1][3]) == 0)
    if branches[0][0] == "1":
        require(branches[0][1] == "standard")
    best, other = branches if winner == "standard" else reversed(branches)
    require(best[0] == "1" and best[1] == status and float(best[2]) == q and int(best[3]) > 0)
    if other[0] == "0":
        require(reason == "sole_valid")
    else:
        require(request.mode == "Smart" and math.isfinite(float(other[2])))
        require(
            (reason == "tie" and winner == "standard" and q == float(other[2]))
            or (reason == "lower_Q" and q < float(other[2]))
        )
    early = read(output / "early.txt") if (output / "early.txt").exists() else []
    recovered = branches[1][1].startswith("recovered_")
    if early:
        require(len(early) in (2, 5) and early[1] == "stopped" and request.mode == "Smart")
        require(recovered == (len(early) == 5))
    if recovered:
        require(
            len(early) == 5
            and branches[1][0] == "1"
            and early[2] == branches[1][1] == "recovered_" + early[0]
        )
        require(float(early[4]) == float(branches[1][2]) and 0 < int(early[3]) <= int(branches[1][3]))
    if branches[1][0] == "1" and not recovered:
        require(
            branches[1][1].removeprefix("unchanged_")
            in ("budget", "exhausted", "zero", "converged", "all_fixed")
        )
    lines = read(folder / "elastic.txt")
    original = request.files["elastic.txt"].decode().splitlines()
    require(len(lines) == len(original) == 80)
    fields = positions(original)
    fixed = set(inp.fit_fixed) | {NAMES[src] for k, src in request.links.items() if NAMES[k] in inp.fit_fixed}
    mask = request.mask
    if winner == "standard":
        size = int(lines[54])
        actual = [int(x) for x in lines[55 : 55 + size]]
        require(
            1 <= size <= 5
            and actual == [k for k in mask if k in actual]
            and lines[55 + size : 60] == ["0"] * (5 - size)
        )
        require(actual == mask or request.mode == "Smart")
        mask = actual
        original[54:60] = lines[54:60]
    changed = {}
    for k, i in fields.items():
        name = NAMES[k]
        x = float(lines[i])
        require(math.isfinite(x))
        if lines[i] != original[i]:
            require(k not in request.links and name not in fixed and (winner == "auto" or k in mask))
            require(not inp.fit_allowed or name in inp.fit_allowed)
            require(k not in _CENTRAL_DEPTH_CODES or x <= 0)
            if request.mode == "Smart":
                start = float(np.float32(original[i]))
                lo, hi = start - abs(start), start + abs(start)
                for key, pair in (inp.fit_bounds or {}).items():
                    code = FIT_CODES[key]
                    if request.links.get(code, code) == k:
                        a, b = sorted(v * request.factors[k] for v in pair)
                        lo, hi = max(lo, a), min(hi, b)
                require((x >= lo or x == float(np.float32(lo))) and (x <= hi or x == float(np.float32(hi))))
            changed[name] = x / request.factors[k]
            original[i] = lines[i]
    require(lines == original)
    header, *rows = read(folder / "curve.dat")
    require(int(header) == len(rows) == 179)
    curve = []
    for i, row in enumerate(rows, 1):
        values = list(map(float, row.split()))
        require(len(values) == 5 and all(map(math.isfinite, values)) and values[0] == i and values[1] >= 0)
        curve.append(values[1])
    sampled = []
    total = 0.0
    for p in request.points:
        x = p["angle_deg"]
        i = int(x) - 1
        y = curve[i] + (x - i - 1) * (curve[min(i + 1, 178)] - curve[i])
        sampled.append(y)
        residual = (y - p["value"]) / p["uncertainty"]
        total += residual * residual
    require(total / len(sampled) == q)
    return (
        changed,
        curve,
        sampled,
        dict(
            winner=winner,
            q=q,
            solves=solves,
            reason=reason,
            status=status,
            early=early[0] if early else None,
            recovered=recovered,
            elastic=lines,
        ),
    )


def calculate(calculation, cancel):
    from app.services import smart_fit

    inp = calculation.inp
    inp = inp.model_copy(
        update={"experimental_points": om.fit_core.checked_points(inp.experimental_points, inp.model_dump())}
    )
    request = prepare(inp)
    task, seconds = om.fit_core.launch(smart_fit.launch, request.mode, request.files, cancel)
    try:
        require(task.parent == private(smart_fit.RUNS) and task.resolve() == task)
        changed, curve, sampled, meta = read_answer(task / "output", request, inp)
    except (OSError, ValueError, IndexError, OverflowError, KeyError) as exc:
        raise ValueError("Invalid published fit result") from exc
    if cancel and cancel():
        raise InterruptedError("Calculation cancelled")
    params = inp.model_dump()
    final = params | changed
    system = request.system

    def potential(values):
        return om._serialize_potential(om.build_potential(inp, system, request.physical(values)))

    points = request.points
    xs, ys, errors = ([p[k] for p in points] for k in ("angle_deg", "value", "uncertainty"))
    audit = om._scale_alignment_audit(ys, sampled, unit="mb/sr")
    require(audit.get("available") and not audit.get("orders_of_magnitude_mismatch"))
    quality = om.evaluate_fit_quality(
        xs,
        ys,
        sampled,
        errors,
        fitted_parameter_count=len(changed),
        series_ids=[p["series_id"] for p in points] if len(inp.fit_series) > 1 else None,
    )
    quality.update(chi2_per_point=meta["q"], chi2=meta["q"] * len(points), uncertainty_convention="absolute")
    meta.update(
        id=task.name,
        job_id=os.getenv("NRV_ORIGINAL_PARENT_JOB_ID"),
        version=smart_fit.VERSION,
        mode=request.mode,
        seconds=seconds,
        mask=request.mask,
        initial_elastic=request.files["elastic.txt"].decode().splitlines(),
    )
    comparison = [
        dict(
            p,
            point_id=p.get("source_point_id") or p.get("id"),
            reported_uncertainty=p["uncertainty"],
            weight_uncertainty=p["uncertainty"],
        )
        for p in points
    ]
    after = potential(final)
    diagnostics = om._curve_diagnostics(np.arange(1, 180), np.asarray(curve))
    validation = om.validate_optical_result(
        dict(input=final, potential=after, system=system, curve_diagnostics=diagnostics)
    )
    require(validation["ok"])
    return dict(
        validation_after=validation,
        curve_diagnostics_after=diagnostics,
        mode="elastic_scattering",
        input=params,
        requested_input=calculation.requested_input,
        system=system,
        backend_id="nrv_original",
        fit_engine=inp.fit_engine,
        smart_fit=meta,
        integration_adjustments=calculation.integration_adjustments,
        solver_meta=dict(energy_frames=om._energy_frames(inp.energy_mev, inp.energy_frame, system)),
        series=dict(
            angles_deg=list(range(1, 180)),
            experimental_angles_deg=xs,
            experimental=ys,
            experimental_uncertainty=errors,
            calculated_after=curve,
            calculated_after_at_experiment=sampled,
            observable="absolute_mb_sr",
            y_unit="mb/sr",
        ),
        experimental_measurements=points,
        experimental_series=inp.fit_series if len(inp.fit_series) > 1 else None,
        data_card=dict(
            comparison_points=comparison,
            output_angle_range_deg=[inp.output_angle_min_deg, inp.output_angle_max_deg],
        ),
        quality_after=quality,
        unit_alignment_audit_after=audit,
        potential=potential(params),
        potential_after=after,
        fit=dict(
            accepted=True,
            success=True,
            fit_engine=inp.fit_engine,
            starting_parameters=params,
            parameters=changed,
            selected_parameters=list(changed),
            selected_count=len(changed),
        ),
    )
