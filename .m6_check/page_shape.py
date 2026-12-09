import json, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
rows = [json.loads(l) for l in (ROOT / ".m6_check/smoke/smoke_pred.jsonl.trace.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
tr = next(r for r in rows if r["rule_id"] == "R001")
print("R001 smoke:", tr.get("cache"), tr.get("decision"))
print(json.dumps(tr.get("materials"), ensure_ascii=False)[:600])
# dev set: distribution of face_edges / ocr line counts on package pages
traces = [json.loads(l) for l in (ROOT / ".m3_check/pred_all.jsonl.trace.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
import collections
c = collections.Counter()
for t in traces:
    for m in t.get("materials", []):
        if m.get("role") in ("package_photos", "tag_photos"):
            c[(m.get("role"), m.get("ocr_lines"), len(m.get("labels", [])))] += 1
for k, v in sorted(c.items()):
    print(k, v)
