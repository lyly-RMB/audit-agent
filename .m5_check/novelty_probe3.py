import json, os, subprocess, sys
from pathlib import Path
DEV = Path(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集")
out = Path(".m5_check/novelty")
cand = None
for d in Path(".m5_check/web/data/builds").iterdir():
    if (d/"artifacts"/"rules"/"R041"/"3.0").exists():
        cand = d
print("artifacts:", cand)
env = {**os.environ, "O2_MATERIALS_DIR": str(DEV/"inputs")}
proc = subprocess.run([sys.executable, "app.py", "infer", "--input", str(out/"inputs.jsonl"),
                       "--artifacts", str(cand/"artifacts"), "--out", str(out/"pred.jsonl")],
                      capture_output=True, text=True, env=env)
pred = [json.loads(l) for l in (out/"pred.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
gold = {g["audit_unit_id"]: g["label"] for g in [json.loads(l) for l in (DEV/"references"/"audit_gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]}
src = [json.loads(l) for l in (DEV/"inputs"/"audit_inputs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
wants = [gold[r["audit_unit_id"]] for r in src if r["rule_id"]=="R041"]
ok_all = True
for p, want in zip(pred, wants):
    ok = p["label"]==want and p["applicability"]=="applicable" and p["execution_status"]=="completed"
    ok_all &= ok
    print(f'{p["audit_unit_id"]:12s} 期望={want:9s} 实得={str(p["label"]):9s} status={p["execution_status"]:10s} reason={p["reason_code"]} -> {"OK" if ok else "DIFF"}')
print("novel-id 上全部一致:", ok_all)
