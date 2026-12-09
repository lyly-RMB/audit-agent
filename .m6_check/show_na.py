import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
g = [json.loads(l) for l in io.open(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\references\audit_gold.jsonl", encoding="utf-8") if l.strip()]
p = {r["audit_unit_id"]: r for r in (json.loads(l) for l in io.open(".m3_check/pred_all.jsonl", encoding="utf-8") if l.strip())}
na = [x for x in g if x["applicability"] != "applicable"]
print("not_applicable 单元", len(na))
for x in na:
    got = p.get(x["audit_unit_id"], {})
    print(f'{x["rule_id"]}@{x["rule_version"]} {x["audit_unit_id"][-8:]} gold={x["label"]}/{x["applicability"]} pred={got.get("label")}/{got.get("applicability")} reason={got.get("reason_code")}')
    print("  case:", x.get("case_name"), "|", x.get("reason"))
