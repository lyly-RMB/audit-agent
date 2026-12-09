import json
from pathlib import Path
line = Path(".m3_check/pred_all.jsonl.trace.jsonl").read_text(encoding="utf-8").splitlines()[0]
t = json.loads(line)
print(list(t.keys()))
print(json.dumps(t, ensure_ascii=False)[:700])
