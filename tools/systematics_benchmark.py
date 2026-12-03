from __future__ import annotations

import argparse
import sys
from pathlib import Path
import json

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.systematics import benchmark_systematics, build_applicability_map


def main() -> None:
    parser = argparse.ArgumentParser(description="NRV RIPL-4 systematics laboratory CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    single = sub.add_parser("single", help="Benchmark one projectile-target-energy case")
    single.add_argument("--projectile", required=True)
    single.add_argument("--target", required=True)
    single.add_argument("--energy", required=True, type=float)
    single.add_argument("--dataset-id")
    single.add_argument("--max-systematics", type=int, default=12)
    single.add_argument("--solver", choices=["fast", "numerov"], default="fast")
    single.add_argument("--no-exfor", action="store_true")
    single.add_argument("--allow-demo", action="store_true")
    single.add_argument("--no-save", action="store_true")
    single.add_argument("--output")

    batch = sub.add_parser("batch", help="Build applicability/research-priority map from local DatasetFrame")
    batch.add_argument("--max-cases", type=int, default=25)
    batch.add_argument("--max-systematics", type=int, default=6)
    batch.add_argument("--solver", choices=["fast", "numerov"], default="fast")
    batch.add_argument("--allow-demo", action="store_true")
    batch.add_argument("--no-save", action="store_true")
    batch.add_argument("--output")

    args = parser.parse_args()
    if args.command == "single":
        result = benchmark_systematics(
            projectile=args.projectile,
            target=args.target,
            energy_mev=args.energy,
            dataset_id=args.dataset_id,
            fetch_exfor=not args.no_exfor,
            import_exfor=not args.no_exfor,
            max_systematics=args.max_systematics,
            solver_mode=args.solver,
            allow_demo=args.allow_demo,
            include_external=True,
            save=not args.no_save,
        )
    else:
        result = build_applicability_map(
            max_cases=args.max_cases,
            max_systematics=args.max_systematics,
            solver_mode=args.solver,
            allow_demo=args.allow_demo,
            save=not args.no_save,
        )

    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
        print(args.output)
    else:
        print(rendered)


if __name__ == "__main__":
    main()
