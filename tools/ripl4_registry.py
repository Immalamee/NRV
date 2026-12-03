from __future__ import annotations

import argparse
import sys
from pathlib import Path
import json

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.ripl4 import RIPL4Library


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect or refresh the bundled RIPL-4 optical registry")
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--projectile")
    parser.add_argument("--target")
    parser.add_argument("--energy", type=float)
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()

    library = RIPL4Library()
    if args.sync:
        print(json.dumps(library.sync(), ensure_ascii=False, indent=2))
        return
    if args.projectile and args.target and args.energy is not None:
        result = library.candidates(
            projectile=args.projectile,
            target=args.target,
            energy_mev=args.energy,
            limit=args.limit,
        )
    else:
        result = library.summary()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
