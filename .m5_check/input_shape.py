import json
from pathlib import Path
DEV = Path(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集")
rows = [json.loads(l) for l in (DEV/"inputs"/"audit_inputs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
for r in rows:
    if r["rule_id"] == "R041":
        print(json.dumps(r, ensure_ascii=False, indent=1)[:1200]); break
