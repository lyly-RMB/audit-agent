import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
rules = {r["rule_id"]: r for r in (json.loads(l) for l in io.open(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\01_规则包\进阶规则60条.jsonl", encoding="utf-8") if l.strip())}
fam = {}
for r in rules.values():
    fam.setdefault(r["rule_family"], []).append(r["rule_id"])
target = sys.argv[1]
for rid in fam[target]:
    r = rules[rid]
    d = json.load(io.open(f"specs/{rid}/3.0.rulespec.json", encoding="utf-8"))
    print("=" * 78)
    print(f'{rid} {r["title"]}')
    print("原文：" + r["rule_text"])
    print("适用：" + json.dumps(d["applicability"], ensure_ascii=False))
    for c in d["checks"]:
        params = {k: v for k, v in c.items() if k not in ("id", "type")}
        print(f'  [{c["type"]}] {json.dumps(params, ensure_ascii=False)}')
    if d.get("clarifications"):
        print("  clarifications:", json.dumps(d["clarifications"], ensure_ascii=False))
