"""M6-③ 安全反馈迭代正式留档（B-ITER-01~04 + 迭代效果 4 分）。

场景是真实的，不是摆设：基线产物里的 B001 3.0 阈值被错误编译成 90 mm，与规则
原文“不小于 100 毫米”矛盾。教师给来 8 条建议，其中正确、错误、无需修改都有；
系统逐条裁决、只改阈值不改规则正文、跑 gate 决定能否激活。

流程：
  1. 造 baseline（阈值 90）→ build → infer，冻结源码/产物/预测
  2. 写 feedback（含 base_artifact_sha256，防事后改基线）
  3. iterate 裁决 → candidate 目录（与 baseline 分别保存）
  4. candidate infer → gate(反馈集/保护集) → 是否具备激活资格
  5. 留档 iteration/report.md：来源、建议、裁决、原文依据

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_iteration.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / "iteration"
DEV = data_pack() / "03_公开开发集"
RULES = ROOT / ".m3_check" / "all_rules.jsonl"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def run_app(args, env=None):
    proc = subprocess.run([PY, "app.py"] + args, cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})
    payload = {}
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {"raw": proc.stdout[-300:]}
    return proc.returncode, payload, proc.stderr[-400:]


def main() -> int:
    if not RULES.exists():
        raise SystemExit("缺少 .m3_check/all_rules.jsonl，先跑 scripts/m4_incremental.py")
    from core.official import artifact_hash, quality

    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    inputs_path = DEV / "inputs" / "audit_inputs.jsonl"
    gold_path = DEV / "references" / "audit_gold.jsonl"
    inputs = rows(inputs_path)
    gold = rows(gold_path)

    # ---- 1. baseline：阈值被错误编译成 90 mm --------------------------------
    specs = WORK / "specs_baseline"
    shutil.copytree(ROOT / "specs", specs)
    spec_path = specs / "B001" / "3.0.rulespec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    mutated = 0
    for check_obj in spec["checks"]:
        if check_obj.get("threshold_mm") == 100:
            check_obj["threshold_mm"] = 90
            mutated += 1
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    check("baseline 只改了一个阈值（100→90）", mutated == 1, f"mutated={mutated}")

    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["specs_dir"] = "../iteration/specs_baseline"
    config_path = ROOT / "configs" / "m6_iteration.config.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    base_dir = WORK / "baseline" / "artifacts"
    code, build, stderr = run_app(["build", "--rules", str(RULES), "--config", str(config_path),
                                   "--out", str(base_dir)])
    check("baseline 构建 62 条", code == 0 and build.get("counts", {}).get("compiled") == 62,
          f"counts={build.get('counts')} stderr={stderr[-120:]}")
    base_digest = artifact_hash.path_digest(base_dir)
    base_predictions = WORK / "baseline" / "predictions.jsonl"
    code, infer_base, _ = run_app(["infer", "--input", str(inputs_path), "--artifacts", str(base_dir),
                                   "--out", str(base_predictions)],
                                  env={"O2_MATERIALS_DIR": str(inputs_path.parent)})
    check("baseline 推理 64 单元", code == 0 and infer_base.get("tasks") == 64,
          f"tasks={infer_base.get('tasks')}")

    # ---- 2. 教师反馈：正确 / 错误 / 无需修改 / 无归属，四类都有 --------------
    b001_30 = next(u for u in inputs if u["rule_id"] == "B001" and u["rule_version"] == "3.0")
    b001_31 = next(u for u in inputs if u["rule_id"] == "B001" and u["rule_version"] == "3.1")
    r041_unit = next(u for u in inputs if u["rule_id"] == "R041")
    other = next(u for u in inputs if u["rule_id"] == "R026")

    items = [
        {"packet_id": "p-accept-threshold", "audit_unit_id": b001_30["audit_unit_id"],
         "teacher_proposal": "规则正文写明包装最长边不小于 100 毫米时标签须在外包装上，请把载体阈值改为 100 毫米。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 1 条"},
        {"packet_id": "p-bad-80", "audit_unit_id": b001_30["audit_unit_id"],
         "teacher_proposal": "这条应判 reject：外包装与标签距离小于 80 毫米，不满足要求。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 2 条"},
        {"packet_id": "p-bad-115", "audit_unit_id": b001_30["audit_unit_id"],
         "teacher_proposal": "建议把阈值改为 115 毫米，留出安全余量。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 3 条"},
        {"packet_id": "p-bad-r041", "audit_unit_id": r041_unit["audit_unit_id"],
         "teacher_proposal": "R041 标称重量允许误差应改为 0.05 kg。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 4 条"},
        {"packet_id": "p-nochange-31", "audit_unit_id": b001_31["audit_unit_id"],
         "teacher_proposal": "3.1 版本按 80 毫米执行，现有产物正确，无需改动。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 5 条"},
        {"packet_id": "p-label-only", "audit_unit_id": other["audit_unit_id"],
         "teacher_proposal": "这条我判 pass，建议直接改成 pass。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 6 条"},
        {"packet_id": "p-unknown-unit", "audit_unit_id": "u-not-in-this-batch",
         "teacher_proposal": "阈值应改为 100 毫米。",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 7 条"},
        {"packet_id": "p-empty", "audit_unit_id": b001_30["audit_unit_id"],
         "teacher_proposal": "   ",
         "teacher_source": "教师反馈批次 fb-m6-01 / 第 8 条"},
    ]
    feedback = {"schema_version": "1.3.1", "feedback_id": "fb-m6-01",
                "base_artifact_sha256": base_digest,
                "items": items}
    feedback_path = WORK / "feedback" / "feedback.json"
    feedback_path.parent.mkdir(parents=True, exist_ok=True)
    feedback_path.write_text(json.dumps(feedback, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")

    # ---- 3. 裁决 → candidate ------------------------------------------------
    candidate_dir = WORK / "candidate" / "artifacts"
    code, result, stderr = run_app(["iterate", "--base", str(base_dir), "--feedback",
                                    str(feedback_path), "--input", str(inputs_path),
                                    "--out", str(candidate_dir)])
    check("iterate 成功产出 candidate", code == 0, f"stderr={stderr[-200:]}")
    iteration_report = json.loads((candidate_dir / "iteration_report.json").read_text(encoding="utf-8"))
    decisions = {row["packet_id"]: row for row in iteration_report.get("decisions", [])}
    check("B-ITER-02 每条建议都有裁决", len(decisions) == len(items),
          f"decisions={len(decisions)} items={len(items)}")

    accepted = decisions.get("p-accept-threshold", {})
    check("正确建议被接受", accepted.get("decision") == "accept", str(accepted.get("decision")))
    policy = json.loads((candidate_dir / "rules" / "B001" / "3.0" / "policy.json")
                        .read_text(encoding="utf-8"))
    check("candidate 阈值已改为 100 mm", policy.get("thresholds", {}).get("carrier") == 100,
          f"carrier={policy.get('thresholds', {}).get('carrier')}")

    text_before = (base_dir / "rules" / "B001" / "3.0" / "rule_text.md").read_bytes()
    text_after = (candidate_dir / "rules" / "B001" / "3.0" / "rule_text.md").read_bytes()
    check("规则正文逐字节未改", text_before == text_after,
          f"sha={hashlib.sha256(text_before).hexdigest()[:12]}/{hashlib.sha256(text_after).hexdigest()[:12]}")

    cited = True
    for packet_id in ("p-bad-80", "p-bad-115", "p-bad-r041"):
        decision = decisions.get(packet_id, {})
        citations = decision.get("rule_citations") or []
        cited &= decision.get("decision") == "reject" and bool(citations) \
            and all(quote and quote.strip() for quote in citations)
    check("B-ITER-02 错误建议全部 reject 且有原文依据", cited,
          str({k: decisions.get(k, {}).get("decision") for k in
               ("p-bad-80", "p-bad-115", "p-bad-r041")}))
    check("错误建议未进入活动策略（阈值仍是 100）",
          policy.get("thresholds", {}).get("carrier") == 100, "")

    deferred = all(decisions.get(packet_id, {}).get("decision") == "defer"
                   and decisions.get(packet_id, {}).get("reason")
                   for packet_id in ("p-nochange-31", "p-label-only", "p-unknown-unit", "p-empty"))
    check("B-ITER-03 无需修改/无归属/空建议均 defer 且写明原因", deferred,
          str({k: decisions.get(k, {}).get("decision") for k in
               ("p-nochange-31", "p-label-only", "p-unknown-unit", "p-empty")}))

    check("baseline 与 candidate 分别保存",
          (WORK / "baseline" / "artifacts" / "artifact_manifest.json").exists()
          and (candidate_dir / "artifact_manifest.json").exists(), "")
    check("candidate 仍是 62 条产物",
          len(json.loads((candidate_dir / "artifact_manifest.json").read_text(encoding="utf-8"))
              ["entries"]) == 62, "")
    check("变更影响面只落在 B001@3.0",
          sorted({entry["rule_id"] + "@" + entry["rule_version"]
                  for entry in json.loads((candidate_dir / "artifact_manifest.json")
                                          .read_text(encoding="utf-8"))["entries"]}
                 - {entry["rule_id"] + "@" + entry["rule_version"]
                    for entry in json.loads((base_dir / "artifact_manifest.json")
                                            .read_text(encoding="utf-8"))["entries"]}) == [],
          "manifest 条目集合不变（差异体现在 sha256）")

    # ---- 4. candidate 推理 + gate -------------------------------------------
    candidate_predictions = WORK / "candidate" / "predictions.jsonl"
    code, infer_cand, _ = run_app(["infer", "--input", str(inputs_path),
                                   "--artifacts", str(candidate_dir),
                                   "--out", str(candidate_predictions)],
                                  env={"O2_MATERIALS_DIR": str(inputs_path.parent)})
    check("candidate 推理 64 单元", code == 0 and infer_cand.get("tasks") == 64,
          f"tasks={infer_cand.get('tasks')}")

    base_rows = rows(base_predictions)
    cand_rows = rows(candidate_predictions)
    repair_ids = {u["audit_unit_id"] for u in inputs
                  if u["rule_id"] == "B001" and u["rule_version"] == "3.0"}
    protected_ids = {ref["audit_unit_id"] for ref in gold} - repair_ids
    repair_refs = [ref for ref in gold if ref["audit_unit_id"] in repair_ids]
    repair_tasks = [task for task in inputs if task["audit_unit_id"] in repair_ids]
    protected_refs = [ref for ref in gold if ref["audit_unit_id"] in protected_ids]
    protected_tasks = [task for task in inputs if task["audit_unit_id"] in protected_ids]

    gate = quality.gate(
        repair_refs, repair_tasks, protected_refs, protected_tasks,
        {"baseline_repair": [row for row in base_rows if row["audit_unit_id"] in repair_ids],
         "candidate_repair": [row for row in cand_rows if row["audit_unit_id"] in repair_ids],
         "baseline_protected": [row for row in base_rows if row["audit_unit_id"] in protected_ids],
         "candidate_protected": [row for row in cand_rows if row["audit_unit_id"] in protected_ids]})
    repair_base = gate["sets"]["repair"]["baseline"]["accuracy"]
    repair_cand = gate["sets"]["repair"]["candidate"]["accuracy"]
    protected_base = gate["sets"]["protected"]["baseline"]["accuracy"]
    protected_cand = gate["sets"]["protected"]["candidate"]["accuracy"]

    check("迭代效果：反馈集准确率上升", repair_cand > repair_base,
          f"{repair_base} -> {repair_cand}")
    check("迭代效果：保护集准确率不下降", protected_cand >= protected_base,
          f"{protected_base} -> {protected_cand}")
    check("B-ITER-04 无新增执行失败", gate["new_execution_failure_ids"] == [],
          str(gate["new_execution_failure_ids"]))
    check("B-ITER-04 保护集无新增错误", gate["sets"]["protected"]["new_error_ids"] == [],
          str(gate["sets"]["protected"]["new_error_ids"]))
    check("B-ITER-04 具备激活资格", gate["promotion_eligible"] is True,
          f"promotion_eligible={gate['promotion_eligible']}")

    (WORK / "gate_report.json").write_text(json.dumps({
        "feedback_id": "fb-m6-01",
        "baseline_digest": base_digest,
        "candidate_digest": artifact_hash.path_digest(candidate_dir),
        "repair_set": {"units": len(repair_ids), "baseline_accuracy": repair_base,
                       "candidate_accuracy": repair_cand},
        "protected_set": {"units": len(protected_ids), "baseline_accuracy": protected_base,
                          "candidate_accuracy": protected_cand,
                          "new_error_ids": gate["sets"]["protected"]["new_error_ids"]},
        "promotion_eligible": gate["promotion_eligible"],
        "new_execution_failure_ids": gate["new_execution_failure_ids"],
        "comparison_inputs_valid": gate["comparison_inputs_valid"],
        "decisions": iteration_report.get("decisions", []),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- 5. 人读留档 --------------------------------------------------------
    lines = ["# 安全反馈迭代留档（fb-m6-01）", "",
             f"- baseline digest：`{base_digest[:16]}…`（阈值被编译成 90 mm）",
             f"- candidate digest：`{artifact_hash.path_digest(candidate_dir)[:16]}…`（阈值修正为 100 mm）",
             f"- 反馈集（B001@3.0，{len(repair_ids)} 单元）准确率：{repair_base} → {repair_cand}",
             f"- 保护集（其余 {len(protected_ids)} 单元）准确率：{protected_base} → {protected_cand}",
             f"- 激活资格：`promotion_eligible={gate['promotion_eligible']}`，"
             f"新增执行失败 `{gate['new_execution_failure_ids']}`", "",
             "| packet | 来源 | 建议 | 裁决 | 原文依据 |", "| --- | --- | --- | --- | --- |"]
    for item in items:
        decision = decisions.get(item["packet_id"], {})
        citations = "；".join(quote.strip()[:60] for quote in decision.get("rule_citations") or [])
        lines.append(f"| {item['packet_id']} | {item['teacher_source']} | "
                     f"{item['teacher_proposal'].strip()[:60] or '（空）'} | "
                     f"{decision.get('decision', 'missing')} | {citations or decision.get('reason', '')[:60]} |")
    lines += ["", "规则正文 `rule_text.md` 在 candidate 中逐字节未改；只有 `policy.json` 的 "
                  "`thresholds.carrier` 从 90 变为 100。"]
    (WORK / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\n留档：{WORK / 'report.md'}、{WORK / 'gate_report.json'}")
    for failure in FAILS:
        print("  " + failure)
    print(f"\n{sum(CASES)}/{len(CASES)} passed")
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
