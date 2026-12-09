import json
from pathlib import Path
r = json.loads(Path("resource_report.json").read_text(encoding="utf-8"))
print(json.dumps(r, ensure_ascii=False)[:700])
