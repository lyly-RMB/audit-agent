"""Audit the quality ceiling: which rules have public evidence, and what the
frozen 40-point block would score on what we can actually verify.

Reads the public gold + our predictions, never writes into the input set.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parents[1]
DEV = data_pack() / "03_公开开发集"
def load(path: Path) -> list[dict]:
    with io.open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=str(DEV / "references" / "audit_gold.jsonl"))
    ap.add_argument("--pred", default=str(ROOT / ".m3_check" / "pred_all.jsonl"))
    ap.add_argument("--out", default=str(ROOT / ".m6_check" / "quality_audit.json"))
    args = ap.parse_args()

    gold = load(Path(args.gold))
    pred = load(Path(args.pred))
    by_unit = {r["audit_unit_id"]: r for r in pred}

    per_rule: dict[str, dict] = {}
    for g in gold:
        rid = g["rule_id"]
        slot = per_rule.setdefault(
            rid, {"gold": 0, "correct": 0, "units": [], "versions": set()}
        )
        slot["gold"] += 1
        slot["units"].append(g["audit_unit_id"])
        slot["versions"].add(g["rule_version"])
        p = by_unit.get(g["audit_unit_id"])
        if not p:
            continue
        if p.get("execution_status") != "completed":
            continue
        if p.get("label") == g["label"] and p.get("applicability") == g["applicability"]:
            slot["correct"] += 1

    rules_adv = [f"R{i:03}" for i in range(1, 61)]
    rows = []
    for rid in ["B001"] + rules_adv:
        s = per_rule.get(rid)
        rows.append(
            {
                "rule_id": rid,
                "public_units": s["gold"] if s else 0,
                "correct": s["correct"] if s else 0,
                "q": (s["correct"] / s["gold"]) if s else None,
                "contrast_ready": bool(s and s["gold"] >= 2),
                "all_correct": bool(s and s["correct"] == s["gold"]),
            }
        )

    with_units = [r for r in rows if r["public_units"]]
    adv_with = [r for r in rows if r["rule_id"] != "B001" and r["public_units"]]
    adv_q = [r["q"] for r in adv_with]

    # Partial 40-point estimate over verifiable rules only. This is a lower
    # bound on the real block: the 50 unverified rules can only move it.
    base_q = []
    for v in ["3.0", "3.1"]:
        g = [x for x in gold if x["rule_id"] == "B001" and x["rule_version"] == v]
        ok = 0
        for x in g:
            p = by_unit.get(x["audit_unit_id"])
            if p and p.get("execution_status") == "completed" and p.get("label") == x["label"] and p.get("applicability") == x["applicability"]:
                ok += 1
        base_q.append(ok / len(g) if g else None)

    adv_contrast_all_correct = sum(1 for r in adv_with if r["all_correct"]) / len(adv_with)
    base_contrast = 1.0 if all(
        r["all_correct"] for r in rows if r["rule_id"] == "B001"
    ) and per_rule["B001"]["gold"] >= 2 else 0.0

    verified_adv_score = 16 * sum(adv_q) / 60 + 4 * sum(1 for r in adv_with if r["all_correct"]) / 60
    verified_base_score = 16 * sum(x for x in base_q if x is not None) / 2 + 4 * base_contrast

    report = {
        "public_units": sum(r["public_units"] for r in rows),
        "rules_with_public_units": len(with_units),
        "rules_without_public_units": 61 - len(with_units),
        "rules_contrast_ready": sum(1 for r in rows if r["contrast_ready"]),
        "base_version_q": {"3.0": base_q[0], "3.1": base_q[1]},
        "advanced_q_mean_on_verified": sum(adv_q) / len(adv_q) if adv_q else None,
        "advanced_contrast_all_correct_on_verified": adv_contrast_all_correct,
        "verified_40_block": {
            "base": round(verified_base_score, 4),
            "advanced": round(verified_adv_score, 4),
            "total": round(verified_base_score + verified_adv_score, 4),
            "note": "只统计有公开单元的规则；剩余 50 条按 0 计，因此是下限",
        },
        "full_40_block_if_unverified_perfect": round(
            16 * ((sum(x for x in base_q if x is not None) / 2))
            + 4 * base_contrast
            + 16 * (sum(adv_q) + 50 * 1.0) / 60
            + 4 * (sum(1 for r in adv_with if r["all_correct"]) + 50) / 60,
            4,
        ),
        "rules": rows,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"公开单元 {report['public_units']} 个，覆盖 {report['rules_with_public_units']}/61 条规则")
    print(f"可作为对照（≥2 单元）的规则：{report['rules_contrast_ready']}/61")
    print(f"B001 3.0 Q={base_q[0]}  3.1 Q={base_q[1]}")
    print(f"进阶已验证 Q 均值 {report['advanced_q_mean_on_verified']:.4f}（{len(adv_with)} 条）")
    print(f"40 分块下限 {report['verified_40_block']['total']}；若 50 条未知规则全对则 {report['full_40_block_if_unverified_perfect']}")
    miss = [r["rule_id"] for r in rows if not r["public_units"]]
    print("无公开单元：" + " ".join(miss))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
