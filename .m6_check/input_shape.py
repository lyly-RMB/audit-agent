import io, json, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
INP = r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\inputs\audit_inputs.jsonl"
rows = [json.loads(l) for l in io.open(INP, encoding="utf-8") if l.strip()]
roles = collections.Counter()
ctx_keys = collections.Counter()
meta_keys = collections.Counter()
for r in rows:
    for m in r["materials"]:
        roles[m["role"]] += 1
    for k in (r.get("metadata") or {}):
        meta_keys[k] += 1
    for _mid, c in ((r.get("metadata") or {}).get("material_context") or {}).items():
        for k in c:
            ctx_keys[k] += 1
print("roles", dict(roles))
print("metadata keys", dict(meta_keys))
print("material_context keys", dict(ctx_keys))
