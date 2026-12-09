import json
from pathlib import Path
pred = [json.loads(l) for l in Path(".m5_check/novelty/pred.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
print(json.dumps(pred[0], ensure_ascii=False, indent=1)[:900])
inp = [json.loads(l) for l in Path(".m5_check/novelty/inputs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
print(json.dumps(inp[0]["materials"], ensure_ascii=False))
