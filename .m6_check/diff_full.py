import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
b = [json.loads(l) for l in io.open(".m6_check/pred_before_quality.jsonl", encoding="utf-8") if l.strip()]
a = [json.loads(l) for l in io.open(".m3_check/pred_all.jsonl", encoding="utf-8") if l.strip()]
print("rows", len(b), len(a))
bi = {r["audit_unit_id"]: r for r in b}; ai = {r["audit_unit_id"]: r for r in a}
print("ids equal", set(bi) == set(ai))
n = 0
for uid in bi:
    if uid not in ai: continue
    x, y = bi[uid], ai[uid]
    if (x.get("label"), x.get("applicability"), x.get("execution_status"), x.get("reason_code")) != (y.get("label"), y.get("applicability"), y.get("execution_status"), y.get("reason_code")):
        n += 1
        print(uid[:14], x.get("rule_id"), "before", x.get("label"), x.get("applicability"), x.get("execution_status"), x.get("reason_code"), "| after", y.get("label"), y.get("applicability"), y.get("execution_status"), y.get("reason_code"))
print("changed", n)
