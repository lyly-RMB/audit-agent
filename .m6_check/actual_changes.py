import csv, hashlib, io, json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(".").resolve()
baseline_at = datetime.fromisoformat(json.loads((ROOT/"baseline/baseline_summary.json").read_text(encoding="utf-8"))["generated_at"])
INCLUDE = ["app.py","core","service","plugins","web","scripts","specs","configs","schemas","docs","ledger"]
EXCLUDE = {".venv","__pycache__",".cache","data",".m1_check",".m2_check",".m3_check",".m4_check",".m5_check",".git"}
touched = []
for item in INCLUDE:
    p = ROOT/item
    paths = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()]
    for f in paths:
        rel = f.relative_to(ROOT)
        if EXCLUDE & set(rel.parts) or f.suffix in (".pyc",".log"): continue
        if datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc) > baseline_at:
            touched.append(str(rel).replace("\\","/"))
compare = json.loads((ROOT/"baseline/last_diff.json").read_text(encoding="utf-8"))
union = sorted(set(touched) | set(compare["added"]) | set(compare["changed"]))
missing = sorted(set(union) - set(compare["added"]) - set(compare["changed"]))
report = {
  "baseline_at": baseline_at.isoformat(),
  "touched_by_mtime": len(touched),
  "compare": {"added": compare["added"], "changed": compare["changed"], "removed": compare["removed"]},
  "missed_by_hash_compare": missing,
  "actual_change_set": union,
  "manual_change_count": len(union),
  "note": "hash 比对漏掉的以 mtime 为准补齐；本轮真实改动以 actual_change_set 为准",
}
(ROOT/"baseline/diff_at_quality_pass.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
print("实际改动", len(union), "项；hash 比对漏掉", len(missing), "项:", missing)
