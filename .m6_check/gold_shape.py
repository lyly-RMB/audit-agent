import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
GOLD = r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\references\audit_gold.jsonl"
rows = [json.loads(l) for l in io.open(GOLD, encoding="utf-8") if l.strip()]
keys = set()
for r in rows:
    keys |= set(r.keys())
print("gold top keys:", sorted(keys))
r = next(x for x in rows if x["rule_id"] == "R021" and x["label"] == "ambiguous")
print(json.dumps(r, ensure_ascii=False)[:1200])
