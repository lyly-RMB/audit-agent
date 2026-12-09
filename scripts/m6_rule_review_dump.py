"""把无公开样例的规则逐条摊开：原文 vs spec，供人工审查用。

生成的清单只做展示，不参与判定。审查结论写进 docs/M6_rule_review.md，
改动用 m3_gen_specs.py 落地（改生成的 json 会被生成器覆盖）。
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parents[1]
RULES = data_pack() / "01_规则包" / "进阶规则60条.jsonl"
GOLD = data_pack() / "03_公开开发集" / "references" / "audit_gold.jsonl"


def main() -> int:
    gold = [json.loads(l) for l in io.open(GOLD, encoding="utf-8") if l.strip()]
    sampled = {r["rule_id"] for r in gold}
    rules = [json.loads(l) for l in io.open(RULES, encoding="utf-8") if l.strip()]

    out = ["# 无样例规则逐条审查底稿\n"]
    family = None
    for rule in rules:
        rid = rule["rule_id"]
        if rule["rule_family"] != family:
            family = rule["rule_family"]
            out.append(f"\n## {rule['rule_family_id']} {family}\n")
        spec = json.loads((ROOT / "specs" / rid / f"{rule['version']}.rulespec.json")
                          .read_text(encoding="utf-8"))
        mark = "（有样例）" if rid in sampled else ""
        out.append(f"### {rid} {rule['title']}{mark}")
        out.append(f"- 原文：{rule['rule_text']}")
        app = spec.get("applicability") or {}
        if app.get("all"):
            out.append(f"- 适用条件：{json.dumps(app['all'], ensure_ascii=False)}")
        needs = [n["need"] for n in (spec.get("evidence_needs") or [])]
        out.append(f"- 证据：{needs}")
        if spec.get("priority_groups"):
            out.append(f"- 优先组：{json.dumps(spec['priority_groups'], ensure_ascii=False)}")
        for check in spec.get("checks") or []:
            params = {k: v for k, v in check.items() if k not in ("id", "type")}
            out.append(f"- 检查 `{check['id']}` **{check['type']}**："
                       f"{json.dumps(params, ensure_ascii=False)}")
        if spec.get("clarifications"):
            out.append(f"- 澄清：{json.dumps(spec['clarifications'], ensure_ascii=False)}")
        out.append("")

    target = ROOT / ".m6_check" / "rule_review_dump.md"
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"{len(rules)} 条（有样例 {len(sampled)} 条）→ {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
