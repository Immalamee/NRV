from __future__ import annotations
import argparse, json
from app.services.run_manager import list_runs, get_run, repeat_run, clone_run, compare_runs

p = argparse.ArgumentParser()
sub = p.add_subparsers(dest="command", required=True)
sub.add_parser("list").add_argument("--limit", type=int, default=30)
for name in ["show", "repeat", "clone"]:
    x = sub.add_parser(name)
    x.add_argument("run_id")
x = sub.add_parser("compare")
x.add_argument("first")
x.add_argument("second")
a = p.parse_args()
if a.command == "list":
    out = list_runs(a.limit)
elif a.command == "show":
    out = get_run(a.run_id)
elif a.command == "repeat":
    out = repeat_run(a.run_id)
elif a.command == "clone":
    out = clone_run(a.run_id)
else:
    out = compare_runs(a.first, a.second)
print(json.dumps(out, ensure_ascii=False, indent=2))
