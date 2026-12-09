import io, json, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
GOLD = r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\references\audit_gold.jsonl"
INP = r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\inputs\audit_inputs.jsonl"
gold = {json.loads(l)["audit_unit_id"]: json.loads(l) for l in io.open(GOLD, encoding="utf-8") if l.strip()}
rows = [json.loads(l) for l in io.open(INP, encoding="utf-8") if l.strip()]
amb = [gold[r["audit_unit_id"]] for r in rows if gold[r["audit_unit_id"]]["label"] == "ambiguous"]
print("ambiguous gold units:", len(amb))
for g in sorted(amb, key=lambda x: (x["rule_id"], x["case_name"])):
    print(f'{g["rule_id"]} {g["case_name"]:10} | {g["reason"]}')
