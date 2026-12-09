import json
from pathlib import Path
m = json.loads(Path(".m4_check/v1/artifact_manifest.json").read_text(encoding="utf-8"))
print(list(m.keys()))
print(json.dumps(m, ensure_ascii=False)[:900])
