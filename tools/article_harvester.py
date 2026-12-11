from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.article_harvester import create_job, manifest_summary, run_job  # noqa: E402
from app.services.local_llm import status as llm_status  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="NRV batch article harvester for local PDF/TXT/HTML collections"
    )
    parser.add_argument("path", nargs="?", help="Файл или папка со статьями")
    parser.add_argument("--no-llm", action="store_true", help="Использовать только deterministic extraction")
    parser.add_argument("--non-recursive", action="store_true", help="Не обходить вложенные папки")
    parser.add_argument(
        "--max-files", type=int, default=0, help="Ограничить число файлов; 0 = без ограничения"
    )
    parser.add_argument("--force", action="store_true", help="Повторно обработать уже известные SHA-256")
    parser.add_argument("--status", action="store_true", help="Показать статус Ollama и manifest")
    args = parser.parse_args()

    if args.status:
        print(
            json.dumps({"llm": llm_status(), "harvester": manifest_summary(20)}, ensure_ascii=False, indent=2)
        )
        return 0

    if not args.path:
        parser.error("Укажи путь к файлу или папке либо используй --status")

    job = create_job(
        args.path,
        recursive=not args.non_recursive,
        use_llm=not args.no_llm,
        max_files=args.max_files,
        force=args.force,
    )
    result = run_job(job["id"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"completed", "completed_with_errors"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
