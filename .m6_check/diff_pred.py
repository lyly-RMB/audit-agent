import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
gold = {json.loads(l)["audit_unit_id"]: json.loads(l) for l in io.open(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\references\audit_gold.jsonl", encoding="utf-8") if l.strip()}
before = {json.loads(l)["audit_unit_id"]: json.loads(l) for l in io.open(".m6_check/pred_before_quality.jsonl", encoding="utf-8") if l.strip()}
after = {json.loads(l)["audit_unit_id"]: json.loads(l) for l in io.open(".m3_check/pred_all.jsonl", encoding="utf-8") if l.strip()}
def score(rows):
    ok = sum(1 for uid, g in gold.items() if uid in rows and rows[uid].get("label") == g["label"] and rows[uid].get("applicability") == g["applicability"])
    return ok
print("correct before", score(before), "after", score(after), "of", len(gold))
for uid, g in gold.items():
    a, b = before.get(uid), after.get(uid)
    if a and b and (a.get("label") != b.get("label") or a.get("applicability") != b.get("applicability")):
        print(f"{g['rule_id']}@{g['rule_version']} {uid[:14]} gold={g['label']}/{g['applicability']} before={a['label']}/{a['applicability']} after={b['label']}/{b['applicability']} case={g.get('case_name')}")
