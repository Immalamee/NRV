from __future__ import annotations
import json, os, platform, re, sys, time
from pathlib import Path

ROOT = Path(os.getenv("NRV_OPTICMOD_HOME", str(Path.cwd()))).resolve()
sys.path.insert(0, str(ROOT))


def main(full=None):
    full = "--full" in sys.argv if full is None else full
    from . import runner
    from .contracts import OriginalRequest, ExperimentalDataset

    status = runner.status()
    started = time.monotonic()
    cases = []
    report = {
        "schema_version": "1.0",
        "purpose": "real original executable smoke test, not an independent physics benchmark",
        "platform": platform.platform(),
        "backend": status,
        "cases": cases,
        "native_executed": False,
    }
    logs = ROOT / "_logs"
    logs.mkdir(exist_ok=True)
    path = logs / ("original_check_" + time.strftime("%Y%m%d_%H%M%S") + ".json")

    def save():
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if not status.get("ready"):
        report.update(status="not_run", error=status.get("error"))
        save()
        print(status.get("error"))
        print("Report: " + str(path))
        return 2
    sample = json.loads(
        (Path(__file__).resolve().parent / "bin/REFERENCE_SAMPLE.json").read_text(encoding="utf-8")
    )
    request = OriginalRequest.model_validate(sample["request"])
    with_exp = request.model_copy(
        update={"experiment": ExperimentalDataset.model_validate(sample["original_experiment"])}
    )
    requests = [("archive_sample_without_experiment", request), ("archive_sample_with_experiment", with_exp)]
    if full:
        proton = OriginalRequest.model_validate(
            {
                **request.model_dump(),
                "system": {
                    "projectile": {"z": 1, "a": 1},
                    "target": {"z": 20, "a": 40},
                    "energy_mev": 20,
                    "energy_frame": "lab",
                },
                "experiment": None,
            }
        )
        requests += [("p_Ca40_lab", proton)]
        cm = proton.model_copy(deep=True)
        cm.system.energy_frame = "cm"
        cm.system.energy_mev = 20 * 40 / 41
        requests.append(("p_Ca40_cm", cm))
        neutron = proton.model_copy(deep=True)
        neutron.system.projectile.z = 0
        neutron.system.target.z = 26
        neutron.system.target.a = 56
        neutron.system.energy_mev = 5
        neutron.potential.spin_orbit_real_mev = 0
        requests.append(("n_Fe56_lab", neutron))
    if True:
        from .contracts import Folding, LegacyFit, Wavefunctions

        prox = request.model_copy(deep=True)
        prox.potential.real_form = "proximity"
        fold = request.model_copy(deep=True)
        fold.potential.real_form = "folding"
        fold.folding = Folding()
        fit = with_exp.model_copy(deep=True)
        fit.fit_mode = "legacy"
        fit.legacy_fit = LegacyFit(parameter_codes=[1])
        wave = request.model_copy(deep=True)
        wave.potential.spin2 = 0
        wave.system.projectile.a = 4
        wave.system.target.a = 12
        wave.wavefunctions = Wavefunctions(partial_l=[0, 1, 2], spatial_3d=True)
        requests += [
            ("proximity_transport", prox),
            ("folding_transport_example_densities", fold),
            ("legacy_fit", fit),
            ("partial_and_spatial", wave),
        ]
    results = {}
    for name, req in requests:
        print("Running " + name + " ...", flush=True)
        try:
            result = runner.run(req)
            report["native_executed"] = True
            results[name] = result
            cases.append(
                {
                    "name": name,
                    "status": "completed",
                    "call_id": result["call_id"],
                    "binary_sha256": result["binary_sha256"],
                    "process_exit_code": result["process_exit_code"],
                    "wave_process": json.loads(
                        (runner.work_root() / "calls" / result["call_id"] / "wave_process.json").read_text()
                    )
                    if req.wavefunctions.spatial_3d
                    else None,
                    "points": len(result["angular_distribution"]["angles_deg"]),
                    "elapsed_seconds": result["timing"]["elapsed_seconds"],
                }
            )
        except Exception as e:
            item = {"name": name, "status": "failed", "error": str(e)}
            calls = re.findall(r"NRV-[a-f0-9]{32}", str(e))
            if calls:
                f = runner.work_root() / "calls" / calls[-1] / "failure.json"
                if f.is_file():
                    failure = json.loads(f.read_text())
                    item.update(
                        call_id=calls[-1],
                        process_started=failure.get("process_started"),
                        process_exit_code=failure.get("process_exit_code"),
                    )
                    report["native_executed"] = report["native_executed"] or bool(
                        failure.get("process_started")
                    )
            cases.append(item)
        save()

    def compare(a, b):
        if a not in results or b not in results:
            return {"available": False}
        x, y = results[a]["angular_distribution"], results[b]["angular_distribution"]
        if x["angles_deg"] != y["angles_deg"]:
            return {"available": True, "same_grid": False, "ok": False}
        delta = max(
            abs(t - u) / max(abs(t), abs(u), 1e-30) for t, u in zip(x["total_mb_sr"], y["total_mb_sr"])
        )
        return {
            "available": True,
            "same_grid": True,
            "maximum_relative_change": delta,
            "threshold": 1e-5,
            "ok": delta <= 1e-5,
        }

    report["forward_experiment_independence"] = compare(
        "archive_sample_without_experiment", "archive_sample_with_experiment"
    )
    if full:
        report["lab_cm_consistency"] = compare("p_Ca40_lab", "p_Ca40_cm")
    checks = [
        v
        for k, v in report.items()
        if k in {"forward_experiment_independence", "lab_cm_consistency"} and v.get("available")
    ]
    passed = all(x["status"] == "completed" for x in cases) and all(x.get("ok") for x in checks)
    report["status"] = "passed" if passed else "failed"
    report["independent_physics_reference"] = (
        "not supplied; successful execution/consistency does not prove physical accuracy"
    )
    save()
    print("Result: " + report["status"])
    print("Report: " + str(path))
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("Original NRV check failed: " + str(e))
        sys.exit(1)
