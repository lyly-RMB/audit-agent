"""Per-rule "is there a path to reject/pass" probe.

For each of the 60 advanced rules, take the B001 complete-package unit and
inspect the trace: did the rule reach a decisive outcome, and if not, which
check blocked it and on what evidence field. Purely diagnostic.
"""
import collections
import io
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
PRED = ROOT / ".m6_check" / "smoke" / "smoke_pred.jsonl"
TRACE = ROOT / ".m6_check" / "smoke" / "smoke_pred.jsonl.trace.jsonl"

preds = {json.loads(l)["audit_unit_id"]: json.loads(l) for l in PRED.read_text(encoding="utf-8").splitlines() if l.strip()}
traces = {}
for line in TRACE.read_text(encoding="utf-8").splitlines():
    if line.strip():
        t = json.loads(line)
        traces[t["audit_unit_id"]] = t

rows = []
for uid, p in sorted(preds.items(), key=lambda kv: kv[1].get("rule_id", "")):
    rule = p.get("rule_id") or ""
    tr = traces.get(uid, {})
    decision = tr.get("decision") or {}
    checks = decision.get("checks") or decision.get("steps") or []
    blocked = []
    for c in checks:
        if isinstance(c, dict) and c.get("status") in ("UNKNOWN", "NOT_APPLICABLE", "SKIPPED"):
            blocked.append(f'{c.get("check")}({c.get("reason_code")})')
    rows.append((rule, p.get("label"), p.get("reason_code"), "; ".join(blocked)[:90]))

amb = [r for r in rows if r[1] == "ambiguous"]
print(f"units={len(rows)} ambiguous={len(amb)}")
for rule, label, code, blocked in amb:
    print(f"{rule} {label:9} {code:36} {blocked}")

codes = collections.Counter(r[2] for r in amb)
print("\nambiguous reason codes:")
for code, n in codes.most_common():
    print(f"  {n:2}  {code}")
