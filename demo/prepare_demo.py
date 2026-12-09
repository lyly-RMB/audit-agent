# -*- coding: utf-8 -*-
"""Prepare small demo fixtures for the video recording (real public-set rows only)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACK = Path(r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集")
DEMO = ROOT / "demo"
DEMO.mkdir(exist_ok=True)

# B001 two versions only -> fast build
rules = [json.loads(l) for l in (ROOT / ".m3_check" / "all_rules.jsonl").open(encoding="utf-8")]
b001 = [r for r in rules if r.get("rule_id") == "B001"]
assert len(b001) == 2, len(b001)
(DEMO / "demo_rules.jsonl").write_text(
    "\n".join(json.dumps(r, ensure_ascii=False) for r in b001) + "\n", encoding="utf-8")

# one pass + one reject unit (real public-set inputs, unmodified)
want = {"ua9df5148546838d9e1ba5e1f51fd00de",  # B001 3.0 pass 完整单标签与关联证明
        "u43262e78e45325ad844bb28d7b4613dd"}  # B001 3.0 reject 完整区域缺型号
inputs = [json.loads(l) for l in (PACK / "inputs" / "audit_inputs.jsonl").open(encoding="utf-8")]
picked = [r for r in inputs if r["audit_unit_id"] in want]
assert len(picked) == 2, len(picked)
(DEMO / "demo_inputs.jsonl").write_text(
    "\n".join(json.dumps(r, ensure_ascii=False) for r in picked) + "\n", encoding="utf-8")
print("demo fixtures ready:", [p.name for p in DEMO.glob("*.jsonl")])