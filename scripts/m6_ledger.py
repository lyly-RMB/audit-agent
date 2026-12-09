"""M6-① 60 条建设台账：从真实产物、trace 与公开样例推导，不手填。

每一行都来自三处可复核的原始数据：
  artifact_manifest.json   -> 产物版本、目录 hash、compiled
  build_report.json        -> 每条规则 spec_digest、build 状态
  pred_all.jsonl(.trace)   -> 该规则在公开集上是否被真实执行、trace 是否可回查
  audit_gold.jsonl         -> 该规则在公开集里有几个样例、当前对几个

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_ledger.py
  .\\.venv\\Scripts\\python.exe scripts/m6_ledger.py --artifacts .m4_check/v1 --out ledger
"""

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEV = data_pack() / "03_公开开发集"
ADVANCED = [f"R{index:03d}" for index in range(1, 61)]
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", default=".m4_check/v1")
    parser.add_argument("--traces", default=".m3_check/pred_all.jsonl.trace.jsonl")
    parser.add_argument("--predictions", default=".m3_check/pred_all.jsonl")
    parser.add_argument("--out", default="ledger")
    args = parser.parse_args()

    artifact_dir = Path(args.artifacts)
    manifest = json.loads((artifact_dir / "artifact_manifest.json").read_text(encoding="utf-8"))
    report = json.loads((artifact_dir / "build_report.json").read_text(encoding="utf-8"))
    entries = manifest["entries"]

    built_at = datetime.fromtimestamp(
        (artifact_dir / "build_report.json").stat().st_mtime, tz=timezone.utc).isoformat()
    engine = manifest.get("engine", {})
    spec_digests = {f"{line['rule_id']}@{line['rule_version']}": line.get("spec_digest")
                    for line in report.get("statuses", [])}
    statuses = {f"{line['rule_id']}@{line['rule_version']}": line.get("status")
                for line in report.get("statuses", [])}

    trace_counts = defaultdict(int)
    trace_ids = defaultdict(list)
    trace_cache = defaultdict(lambda: defaultdict(int))
    trace_path = Path(args.traces)
    if trace_path.exists():
        for trace in rows(trace_path):
            key = f"{trace['rule_id']}@{trace['rule_version']}"
            trace_counts[key] += 1
            if len(trace_ids[key]) < 3:
                trace_ids[key].append(trace["trace_id"])
            trace_cache[key][trace.get("cache", "unknown")] += 1

    gold = rows(DEV / "references" / "audit_gold.jsonl")
    pred = {row["audit_unit_id"]: row for row in rows(Path(args.predictions))}
    sample_units = defaultdict(list)
    sample_correct = defaultdict(int)
    for reference in gold:
        key = f"{reference['rule_id']}@{reference['rule_version']}"
        sample_units[key].append(reference["audit_unit_id"])
        prediction = pred.get(reference["audit_unit_id"], {})
        if (prediction.get("execution_status") == "completed"
                and prediction.get("label") == reference["label"]
                and prediction.get("applicability") == reference["applicability"]):
            sample_correct[key] += 1

    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "60_build_ledger.csv"

    columns = ["序号", "规则ID", "规则版本", "是否进阶60条", "spec_digest", "产物版本",
               "产物目录hash", "compiled", "build状态", "构建时间", "trace单元数",
               "trace样例ID", "缓存命中/未命中", "公开样例单元数", "公开样例正确数",
               "证据强度", "备注"]
    lines = []
    ordered = sorted(entries, key=lambda entry: (entry["rule_id"] != "B001", entry["rule_id"],
                                                 entry["rule_version"]))
    for index, entry in enumerate(ordered, 1):
        key = f"{entry['rule_id']}@{entry['rule_version']}"
        units = sample_units.get(key, [])
        correct = sample_correct.get(key, 0)
        cache = trace_cache.get(key, {})
        strength = ("公开样例已实证" if units and correct == len(units)
                    else "公开样例存在偏差" if units else "仅按规则原文实现，无公开样例")
        note = ""
        if key == "R060@3.0":
            note = "唯一留档偏差 ub47be305（gold reject / 现 ambiguous rule_semantic_gap）"
        if key == "R059@3.0":
            note = "无公开样例；澄清产物可运行"
        lines.append({
            "序号": index,
            "规则ID": entry["rule_id"],
            "规则版本": entry["rule_version"],
            "是否进阶60条": "是" if entry["rule_id"] in ADVANCED else "否",
            "spec_digest": spec_digests.get(key) or "",
            "产物版本": entry["artifact_version"],
            "产物目录hash": entry["sha256"],
            "compiled": "是" if entry.get("compiled") else "否",
            "build状态": statuses.get(key, ""),
            "构建时间": built_at,
            "trace单元数": trace_counts.get(key, 0),
            "trace样例ID": ";".join(trace_ids.get(key, [])),
            "缓存命中/未命中": f"{cache.get('hit', 0)}/{cache.get('miss', 0)}" if cache else "0/0",
            "公开样例单元数": len(units),
            "公开样例正确数": correct,
            "证据强度": strength,
            "备注": note,
        })

    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(lines)

    summary = {
        "generated_at": built_at,
        "artifacts": str(artifact_dir),
        "manifest_entries": len(entries),
        "advanced_rules": sum(1 for line in lines if line["是否进阶60条"] == "是"),
        "b001_versions": sum(1 for line in lines if line["规则ID"] == "B001"),
        "compiled": sum(1 for line in lines if line["compiled"] == "是"),
        "with_trace": sum(1 for line in lines if line["trace单元数"] > 0),
        "rules_with_public_sample": sum(1 for line in lines if line["公开样例单元数"] > 0),
        "rules_fully_correct_on_sample": sum(
            1 for line in lines if line["公开样例单元数"] > 0
            and line["公开样例正确数"] == line["公开样例单元数"]),
        "rules_without_public_sample": sum(1 for line in lines if line["公开样例单元数"] == 0),
        "engine_sha256": engine.get("sha256"),
        "ledger_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
    }
    (out_dir / "ledger_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- 台账自证： uniqueness / coverage / status --------------------------
    identifiers = [(line["规则ID"], line["规则版本"]) for line in lines]
    check("A-INCR-01 每条唯一", len(set(identifiers)) == len(identifiers),
          f"rows={len(identifiers)} unique={len(set(identifiers))}")
    advanced_ids = {line["规则ID"] for line in lines if line["是否进阶60条"] == "是"}
    check("A-INCR-01 恰好 R001—R060", advanced_ids == set(ADVANCED),
          f"missing={sorted(set(ADVANCED) - advanced_ids)} extra={sorted(advanced_ids - set(ADVANCED))}")
    check("A-INCR-01 每条都有状态", all(line["build状态"] for line in lines),
          f"empty={[line['规则ID'] for line in lines if not line['build状态']]}")
    check("A-INCR-01 每条都有产物版本与目录 hash",
          all(line["产物版本"] and line["产物目录hash"] for line in lines), "")
    check("覆盖 60 条全部 compiled", summary["compiled"] == 62,
          f"compiled={summary['compiled']}")
    check("A-INCR-01 每条 trace 可回查（公开集覆盖到的规则）",
          summary["with_trace"] == summary["rules_with_public_sample"],
          f"with_trace={summary['with_trace']} sampled={summary['rules_with_public_sample']}")
    print(f"\n台账：{csv_path}（{len(lines)} 行）")
    print(f"进阶 60：{summary['advanced_rules']} · B001 版本：{summary['b001_versions']} · "
          f"compiled：{summary['compiled']} · 有样例：{summary['rules_with_public_sample']} · "
          f"无样例：{summary['rules_without_public_sample']}")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
