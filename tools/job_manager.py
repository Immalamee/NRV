from __future__ import annotations
import argparse, json
from app.services.job_queue import list_jobs, get_job, cancel, retry

p = argparse.ArgumentParser()
sub = p.add_subparsers(dest="command", required=True)
sub.add_parser("list").add_argument("--limit", type=int, default=30)
for name in ["show", "cancel", "retry"]:
    x = sub.add_parser(name)
    x.add_argument("job_id")
a = p.parse_args()
if a.command == "list":
    out = list_jobs(a.limit)
elif a.command == "show":
    out = get_job(a.job_id)
elif a.command == "cancel":
    out = cancel(a.job_id)
else:
    out = retry(a.job_id)
print(json.dumps(out, ensure_ascii=False, indent=2))
