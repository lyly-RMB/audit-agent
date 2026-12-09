"""M6-③ acceptance: the iterate agent's expanded autonomy.

The old adjudicator could only tune threshold_mm; every rule-semantics repair
(op direction, applicability gate) was deferred to a human. This test builds a
deliberately wrong baseline and shows the upgraded agent now repairs those
spec-level gaps itself, with a diagnosis on every decision:

  R056  applicability op compiled as `gt` while the text says 非正整数->ambiguous
        -> a grounded `gt_positive_int` proposal is ACCEPTED as an op patch
  R018  applicability gate missing while the text says 双语版
        -> a grounded `language_mode eq 双语` proposal is ACCEPTED as a gate patch
  an op proposal the text does not support        -> not applied (defer)
  an invented number                              -> rejected, citing the text
  --predictions enriches the diagnosis with the observed conclusion

The repair-input rows are synthetic locators (rule_id/version only); no gold is
fabricated. The baseline stays byte identical and the candidate re-lints clean.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.official import artifact_hash  # noqa: E402

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m6_check" / "agent"
RULES = ROOT / ".m3_check" / "all_rules.jsonl"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def run_app(args):
    proc = subprocess.run([PY, "app.py"] + args, cwd=ROOT, capture_output=True, text=True)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    return proc.returncode, payload, proc.stderr


def main() -> int:
    if not RULES.exists():
        raise SystemExit("run scripts/m4_incremental.py first (assembles all_rules.jsonl)")
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)

    # ---- baseline: R056 op wrong (gt), R018 gate missing --------------------
    specs_bad = WORK / "specs_bad"
    shutil.copytree(ROOT / "specs", specs_bad)
    r056_path = specs_bad / "R056" / "3.0.rulespec.json"
    r056 = json.loads(r056_path.read_text(encoding="utf-8"))
    r056["applicability"]["all"][0]["op"] = "gt"          # was gt_positive_int
    r056_path.write_text(json.dumps(r056, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    r018_path = specs_bad / "R018" / "3.0.rulespec.json"
    r018 = json.loads(r018_path.read_text(encoding="utf-8"))
    r018["applicability"]["all"] = []                     # drop the 双语 gate
    r018_path.write_text(json.dumps(r018, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["specs_dir"] = "../.m6_check/agent/specs_bad"
    config_path = ROOT / "configs" / "m6_agent.config.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    base = WORK / "base"
    code, build, err = run_app(["build", "--rules", str(RULES), "--config", str(config_path),
                                "--out", str(base)])
    check("wrong baseline built (62)", code == 0 and build.get("counts", {}).get("compiled") == 62,
          str(build.get("counts")) + err[-100:])
    base_digest = artifact_hash.path_digest(base)
    r056_text = (base / "rules" / "R056" / "3.0" / "rule_text.md").read_text(encoding="utf-8")
    r018_text = (base / "rules" / "R018" / "3.0" / "rule_text.md").read_text(encoding="utf-8")
    check("R056 text states 正整数", "正整数" in r056_text, "")
    check("R018 text states 双语", "双语" in r018_text, "")

    # ---- synthetic repair locators + a prediction trace ---------------------
    repair = [
        {"audit_unit_id": "u-r056-agent", "rule_id": "R056", "rule_version": "3.0",
         "metadata": {"declared_quantity": 0}},
        {"audit_unit_id": "u-r018-agent", "rule_id": "R018", "rule_version": "3.0",
         "metadata": {"language_mode": "双语"}},
    ]
    repair_path = WORK / "repair.jsonl"
    repair_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in repair) + "\n",
                           encoding="utf-8")
    pred_path = WORK / "pred.jsonl"
    pred_path.write_text(json.dumps({"audit_unit_id": "u-r056-agent", "conclusion": "ambiguous",
                                     "reason_code": "app_unknown", "applicability": "unknown"},
                                    ensure_ascii=False) + "\n", encoding="utf-8")

    items = [
        {"packet_id": "p-op-r056", "audit_unit_id": "u-r056-agent",
         "teacher_proposal": "数量不是正整数时应判 ambiguous，适用条件 op 应为 gt_positive_int。",
         "teacher_source": "agent-upgrade"},
        {"packet_id": "p-app-r018", "audit_unit_id": "u-r018-agent",
         "teacher_proposal": "本规则仅适用标为双语版的包装，适用条件应加 language_mode eq 双语。",
         "teacher_source": "agent-upgrade"},
        {"packet_id": "p-op-ungrounded", "audit_unit_id": "u-r056-agent",
         "teacher_proposal": "op 应改为 le。", "teacher_source": "agent-upgrade"},
        {"packet_id": "p-invent", "audit_unit_id": "u-r056-agent",
         "teacher_proposal": "阈值应改为 999 毫米。", "teacher_source": "agent-upgrade"},
        {"packet_id": "p-label", "audit_unit_id": "u-r018-agent",
         "teacher_proposal": "这条判 pass。", "teacher_source": "agent-upgrade"},
    ]
    feedback = {"schema_version": "1.3.1", "feedback_id": "fb-agent-upgrade",
                "base_artifact_sha256": base_digest, "items": items}
    feedback_path = WORK / "feedback.json"
    feedback_path.write_text(json.dumps(feedback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    candidate = WORK / "candidate"
    code, result, err = run_app(["iterate", "--base", str(base), "--feedback", str(feedback_path),
                                 "--input", str(repair_path), "--out", str(candidate),
                                 "--predictions", str(pred_path)])
    check("iterate ran with --predictions", code == 0, err[-160:] or str(result.get("error_code")))
    report = json.loads((candidate / "iteration_report.json").read_text(encoding="utf-8"))
    decisions = {d["packet_id"]: d for d in report["decisions"]}

    # ---- expanded autonomy: op patch ----------------------------------------
    op = decisions["p-op-r056"]
    check("op proposal accepted (was defer before upgrade)", op["decision"] == "accept", op["decision"])
    check("op patch kind recorded", op.get("patch", {}).get("kind") == "op", str(op.get("patch")))
    cand_r056 = json.loads((candidate / "rules" / "R056" / "3.0" / "rulespec.json").read_text(encoding="utf-8"))
    check("candidate R056 op repaired to gt_positive_int",
          cand_r056["applicability"]["all"][0]["op"] == "gt_positive_int",
          str(cand_r056["applicability"]["all"][0]))
    check("op acceptance cites the rule text",
          op["rule_citations"] and op["rule_citations"][0] in r056_text, str(op["rule_citations"])[:60])

    # ---- expanded autonomy: applicability gate ------------------------------
    app = decisions["p-app-r018"]
    check("applicability proposal accepted (was defer before)", app["decision"] == "accept", app["decision"])
    check("applicability patch kind recorded", app.get("patch", {}).get("kind") == "applicability",
          str(app.get("patch")))
    cand_r018 = json.loads((candidate / "rules" / "R018" / "3.0" / "rulespec.json").read_text(encoding="utf-8"))
    check("candidate R018 gained the 双语 gate",
          {"field": "metadata.language_mode", "op": "eq", "value": "双语"}
          in cand_r018["applicability"]["all"], str(cand_r018["applicability"]["all"]))

    # ---- guardrails intact --------------------------------------------------
    check("ungrounded op not applied", decisions["p-op-ungrounded"]["decision"] != "accept",
          decisions["p-op-ungrounded"]["decision"])
    inv = decisions["p-invent"]
    check("invented number rejected", inv["decision"] == "reject", inv["decision"])
    check("rejection cites text", inv["rule_citations"] and inv["rule_citations"][0] in r056_text, "")
    check("label-only deferred", decisions["p-label"]["decision"] == "defer", decisions["p-label"]["decision"])

    # ---- diagnosis on every decision ----------------------------------------
    check("every decision carries a diagnosis",
          all(d.get("diagnosis", {}).get("hypothesis") for d in report["decisions"]), "")
    check("diagnosis shows the encoded spec",
          decisions["p-op-r056"]["diagnosis"]["spec_encodes"]["applicability"], "")
    check("diagnosis enriched by the prediction trace",
          decisions["p-op-r056"]["diagnosis"]["observed"]["conclusion"] == "ambiguous",
          str(decisions["p-op-r056"]["diagnosis"]["observed"]))
    check("agent block records the catalog",
          report["agent"]["mode"] == "diagnosis-driven"
          and report["agent"]["catalog"] == ["threshold", "op", "applicability"], str(report["agent"]))
    check("patches_by_kind counts op + applicability",
          report["agent"]["patches_by_kind"] == {"op": 1, "applicability": 1},
          str(report["agent"]["patches_by_kind"]))

    # ---- invariants ---------------------------------------------------------
    check("baseline byte identical", artifact_hash.path_digest(base) == base_digest, "")
    check("rule text untouched (R056)",
          (candidate / "rules" / "R056" / "3.0" / "rule_text.md").read_text(encoding="utf-8") == r056_text, "")
    check("candidate still 62 entries",
          len(json.loads((candidate / "artifact_manifest.json").read_text(encoding="utf-8"))["entries"]) == 62, "")
    check("two patches applied", len(report["applied_patches"]) == 2, str(len(report["applied_patches"])))

    print(json.dumps({"cases": len(CASES), "passed": sum(CASES), "failed": len(FAILS)}, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())