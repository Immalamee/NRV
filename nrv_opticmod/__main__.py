import argparse, json, sys
from pathlib import Path
from . import OriginalRequest, run, preview, status


def main():
    parser = argparse.ArgumentParser(description="Original NRV standalone adapter")
    parser.add_argument("command", choices=["status", "schema", "preview", "run", "check"])
    parser.add_argument("request", nargs="?")
    parser.add_argument(
        "--full", action="store_true", help="Run additional Windows checks with the check command"
    )
    args = parser.parse_args()
    try:
        if args.command == "status":
            result = status()
            code = 0 if result.get("ready") else 2
        elif args.command == "schema":
            result = OriginalRequest.model_json_schema()
            code = 0
        elif args.command == "check":
            from .check import main as check

            return check(full=args.full)
        else:
            if not args.request:
                parser.error("A request JSON file is required")
            request = OriginalRequest.model_validate_json(Path(args.request).read_text(encoding="utf-8-sig"))
            result = preview(request) if args.command == "preview" else run(request)
            code = 0
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return code
    except Exception as e:
        print(json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
