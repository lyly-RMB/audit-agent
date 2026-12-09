import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
INP = r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\inputs\audit_inputs.jsonl"
for l in io.open(INP, encoding="utf-8"):
    r = json.loads(l)
    md = r.get("metadata") or {}
    if "language_mode" in md or "declared_quantity" in md:
        print(r["rule_id"], r["audit_unit_id"][-8:], {k: md[k] for k in ("language_mode","declared_quantity") if k in md})
