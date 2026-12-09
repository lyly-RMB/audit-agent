import json
from pathlib import Path
spec = json.loads(Path("iteration/candidate/artifacts/rules/B001/3.0/rulespec.json").read_text(encoding="utf-8"))
print(json.dumps(spec["checks"][:2], ensure_ascii=False, indent=1)[:800])
