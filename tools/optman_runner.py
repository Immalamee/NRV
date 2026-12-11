from __future__ import annotations
import argparse, json
from pathlib import Path
from app.services.optman import run_optman, status

p = argparse.ArgumentParser()
p.add_argument("input", nargs="?")
p.add_argument("--status", action="store_true")
p.add_argument("--timeout", type=float)
a = p.parse_args()
if a.status or not a.input:
    out = status()
else:
    path = Path(a.input)
    out = run_optman(
        path.read_text(encoding="utf-8", errors="replace"), input_filename=path.name, timeout=a.timeout
    )
print(json.dumps(out, ensure_ascii=False, indent=2))
