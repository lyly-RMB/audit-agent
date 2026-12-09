import json
from collections import defaultdict
from pathlib import Path
DEV = Path(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集")
gold = [json.loads(l) for l in (DEV/"references"/"audit_gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
pred = [json.loads(l) for l in Path(".m3_check/pred_all.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
inputs = [json.loads(l) for l in (DEV/"inputs"/"audit_inputs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
gm = {g["audit_unit_id"]: g for g in gold}
pm = {p["audit_unit_id"]: p for p in pred}
per = defaultdict(lambda: [0,0])
for g in gold:
    key = f'{g["rule_id"]}@{g["rule_version"]}'
    per[key][0] += 1
    p = pm.get(g["audit_unit_id"], {})
    if p.get("label")==g["label"] and p.get("applicability")==g["applicability"] and p.get("execution_status")=="completed":
        per[key][1] += 1
print("规则（有样例的）  正确/样例")
for k,v in sorted(per.items()):
    print(f"{k:12s} {v[1]}/{v[0]}")
print("总:", sum(v[1] for v in per.values()), "/", sum(v[0] for v in per.values()))
print("有样例的规则数:", len(per), " 规则总数: 62")
# 材料类型
exts = defaultdict(int)
for t in inputs:
    for m in t["materials"]:
        exts[Path(m["relative_path"]).suffix.lower()] += 1
print("材料扩展名:", dict(exts), " 单元数:", len(inputs))
# 每单元的图片数量分布
n = defaultdict(int)
for t in inputs: n[len(t["materials"])] += 1
print("每单元材料数分布:", dict(n))
