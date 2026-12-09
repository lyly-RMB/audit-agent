import json
from pathlib import Path
spec = json.loads(Path("specs/B001/3.0.rulespec.json").read_text(encoding="utf-8"))
print("keys:", list(spec.keys()))
print("applicability:", json.dumps(spec.get("applicability"), ensure_ascii=False))
print("checks:")
for c in spec.get("checks", []):
    print(" -", c.get("id"), "|", c.get("type"), "|", {k: v for k, v in c.items() if k not in ("id","type")})
print("clarifications:", json.dumps(spec.get("clarifications"), ensure_ascii=False)[:300])
print("parts:", json.dumps(spec.get("parts"), ensure_ascii=False)[:300])
