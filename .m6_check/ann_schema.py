import json
from pathlib import Path
s = json.loads(Path("schemas/annotation.schema.json").read_text(encoding="utf-8"))
print("required:", s.get("required"))
print("props:", sorted((s.get("properties") or {}).keys()))
