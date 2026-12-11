from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.kb_store import overview, sync_article_extractions_to_kb  # noqa: E402


def main() -> int:
    result = sync_article_extractions_to_kb(0)
    counts = overview(synchronize=False).get("counts") or {}
    print(
        json.dumps({"synchronization": result, "knowledge_base_counts": counts}, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
