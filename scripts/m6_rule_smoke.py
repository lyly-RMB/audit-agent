"""Smoke every rule on material it was never designed for.

50 of the 60 advanced rules have no public sample, so nothing so far proves they
survive a real image at all. Here each rule is pointed at the same foreign unit:
a rule that crashes, returns an error, or emits no evidence is undecidable on the
hidden set no matter how good its spec reads. The expected answer is "not this
rule's case" (reject / ambiguous with a stated reason) — never an exception.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEV = data_pack() / "03_公开开发集"
def load(path: Path) -> list[dict]:
    with io.open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(DEV / "inputs" / "audit_inputs.jsonl"))
    ap.add_argument("--artifacts", default=str(ROOT / ".m4_check" / "v1"))
    ap.add_argument("--out", default=str(ROOT / ".m6_check" / "rule_smoke.json"))
    args = ap.parse_args()

    work = ROOT / ".m6_check" / "smoke"
    work.mkdir(parents=True, exist_ok=True)
    # `relative_path` is resolved from the JSONL's own directory by default; the
    # probe file lives in .m6_check, so point it at the untouched official assets.
    os.environ.setdefault("O2_MATERIALS_DIR", str(DEV / "inputs"))

    tasks = load(Path(args.input))
    # A plain two-page package unit: foreign to every advanced rule.
    donor = next(t for t in tasks if t["rule_id"] == "B001" and len(t["materials"]) >= 2)

    manifest = json.loads((Path(args.artifacts) / "artifact_manifest.json").read_text(encoding="utf-8"))
    wanted = [(e["rule_id"], e["rule_version"]) for e in manifest["entries"] if e.get("compiled")]

    rows = []
    for index, (rid, ver) in enumerate(wanted):
        rows.append({
            "audit_unit_id": f"smoke-{rid}-{ver}-{index}",
            "sample_id": donor["sample_id"],
            "rule_id": rid,
            "rule_version": ver,
            "review_date": donor["review_date"],
            "metadata": donor.get("metadata") or {},
            "materials": donor["materials"],
        })

    probe_in = work / "smoke_inputs.jsonl"
    probe_in.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["runtime"]["cache"] = {"enabled": False, "dir": "../.m6_check/smoke/cache"}
    cfg = work / "smoke.config.json"
    cfg.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    from service import infer

    pred = work / "smoke_pred.jsonl"
    payload = infer.run(str(probe_in), args.artifacts, str(pred), str(cfg))
    out = load(pred)
    by_unit = {r["audit_unit_id"]: r for r in out}

    failures = []
    reasons: dict[str, int] = {}
    labels: dict[str, int] = {}
    for row in rows:
        got = by_unit.get(row["audit_unit_id"])
        key = f"{row['rule_id']}@{row['rule_version']}"
        if not got:
            failures.append(f"{key}: no prediction row")
            continue
        status = got.get("execution_status")
        if status != "completed":
            failures.append(f"{key}: {status} {got.get('reason_code')} — {str(got.get('reason'))[:80]}")
            continue
        if not got.get("evidence"):
            failures.append(f"{key}: completed but no evidence cited")
        labels[got["label"]] = labels.get(got["label"], 0) + 1
        reasons[got.get("reason_code") or "-"] = reasons.get(got.get("reason_code") or "-", 0) + 1

    report = {
        "rules": len(rows),
        "completed": len(rows) - len(failures),
        "failures": failures,
        "labels": labels,
        "reason_codes": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "note": "同一条陌生材料跑全部 62 条规则；期望各自给出 reject/ambiguous，绝不崩溃",
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"规则冒烟：{report['completed']}/{report['rules']} 正常出结论")
    print(f"结论分布：{labels}")
    for line in failures:
        print("  [FAIL]", line)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
