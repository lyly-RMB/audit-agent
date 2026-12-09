import io, json, re, sys
sys.stdout.reconfigure(encoding="utf-8")
rules = [json.loads(l) for l in io.open(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\01_规则包\进阶规则60条.jsonl", encoding="utf-8") if l.strip()]
pat = re.compile(r"未提交|未提供|缺失|缺少|缺页|未列|没有|无[^法]")
for r in rules:
    if not pat.search(r["rule_text"]):
        continue
    d = json.load(io.open(f'specs/{r["rule_id"]}/3.0.rulespec.json', encoding="utf-8"))
    present = any(c["type"] == "field_present" for c in d["checks"])
    codes = sorted({k for c in d["checks"] for k in c if k.endswith("_code") or k.startswith("absent")})
    print(f'{r["rule_id"]} {r["title"]}')
    print(f'   原文: {r["rule_text"][:110]}')
    print(f'   checks={[c["type"] for c in d["checks"]]} field_present={present} codes={codes}')
