import json, sys
from pathlib import Path

input_path = Path(sys.argv[1])
output_path = Path(sys.argv[2])
data = json.loads(input_path.read_text(encoding="utf-8"))
output_path.write_text(
    json.dumps({"ok": True, "received": data}, ensure_ascii=False, indent=2), encoding="utf-8"
)
