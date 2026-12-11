"""Импорт старых WF и JSONL идёт в отдельный архив"""

import argparse
from pathlib import Path
import json
from app.services.fit_core import history


def legacy(path):
    if path.is_dir():
        from scripts.export_fit_history import history as rows

        for file in sorted(path.glob("WF-*.json")):
            state = json.loads(file.read_text(encoding="utf-8-sig"))
            inputs = state.setdefault("inputs", {})
            inputs.setdefault("target", None)
            inputs.setdefault("energy_mev", None)
            yield from rows(state)
    else:
        with path.open(encoding="utf-8-sig") as file:
            for line in file:
                if line.strip():
                    yield json.loads(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--legacy", type=Path)
    for name in (
        "origin",
        "solver",
        "version",
        "reaction",
        "status",
        "minimum",
        "maximum",
    ):
        parser.add_argument("--" + name, type=float if name in ("minimum", "maximum") else str)
    args = vars(parser.parse_args())
    source = args.pop("legacy")
    if source:
        history.import_legacy(legacy(source))
        args["root"] = history.ROOT / "imported"
    history.export(**args)
