import json, subprocess, sys
from pathlib import Path
DEV = Path(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集")
rows = [json.loads(l) for l in (DEV/"inputs"/"audit_inputs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
gold = {g["audit_unit_id"]: g for g in [json.loads(l) for l in (DEV/"references"/"audit_gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]}
picked = [r for r in rows if r["rule_id"] == "R041"]
cases = []
for i, r in enumerate(picked):
    new = json.loads(json.dumps(r))
    new["audit_unit_id"] = f"u-new-{i:04d}"
    new["sample_id"] = f"s-new-{i:04d}"
    cases.append((new, gold[r["audit_unit_id"]]["label"]))
out = Path(".m5_check/novelty")
out.mkdir(parents=True, exist_ok=True)
(out/"inputs.jsonl").write_text("\n".join(json.dumps(c[0], ensure_ascii=False) for c in cases)+"\n", encoding="utf-8")
art = Path(".m5_check/web/data/builds")
cand = sorted([p for p in art.iterdir() if p.name.startswith("b-")], key=lambda p: p.stat().st_mtime)[-1]
proc = subprocess.run([sys.executable, "app.py", "infer", "--input", str(out/"inputs.jsonl"),
                       "--artifacts", str(cand/"artifacts"), "--out", str(out/"pred.jsonl")],
                      capture_output=True, text=True)
print("rc=", proc.returncode, proc.stdout[-200:], proc.stderr[-200:])
pred = [json.loads(l) for l in (out/"pred.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
for p, (src, want) in zip(pred, cases):
    ok = p["label"] == want and p["applicability"] == "applicable" and p["execution_status"] == "completed"
    print(f'{p["audit_unit_id"]} rule={p["rule_id"]}@{p["rule_version"]} 期望={want} 实得={p["label"]} status={p["execution_status"]} reason={p["reason_code"]} -> {"OK" if ok else "DIFF"}')
