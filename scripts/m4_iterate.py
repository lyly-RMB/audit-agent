"""M4-② acceptance: the iterate adjudicator.

Builds a deliberately wrong baseline (B001 3.0 threshold 90 mm, while the rule
text states 100 mm), then feeds four teacher items:

  p-bad      invents an 80 mm criterion   -> must be rejected, citing the rule text
  p-good     asks for the 100 mm the text states -> accepted, minimal spec diff
  p-label    only reassigns the label     -> deferred (no checkable claim)
  p-unknown  points at a unit we don't have -> deferred

Assertions (03 §M4 exit): a wrong suggestion is refused *with the original text*
as citation; the baseline stays byte identical; the candidate is a new directory
and its manifest re-seals the patched entry.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import artifacts  # noqa: E402
from core.official import artifact_hash  # noqa: E402

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m4_check"
PKG = data_pack()
RULES = WORK / "all_rules.jsonl"
INPUTS = PKG / "03_公开开发集" / "inputs" / "audit_inputs.jsonl"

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
        raise SystemExit("run scripts/m4_incremental.py first (it assembles all_rules.jsonl)")
    shutil.rmtree(WORK / "it_base", ignore_errors=True)
    shutil.rmtree(WORK / "it_candidate", ignore_errors=True)

    # baseline: a spec that contradicts its own rule text
    specs_bad = WORK / "specs_bad"
    shutil.rmtree(specs_bad, ignore_errors=True)
    shutil.copytree(ROOT / "specs", specs_bad)
    spec_path = specs_bad / "B001" / "3.0.rulespec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    for check_obj in spec["checks"]:
        if check_obj.get("threshold_mm") == 100:
            check_obj["threshold_mm"] = 90
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    config_bad = ROOT / "configs" / "m4_bad.config.json"
    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["specs_dir"] = str(specs_bad)
    config_bad.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    code, build, _ = run_app(["build", "--rules", str(RULES), "--config", str(config_bad),
                              "--out", str(WORK / "it_base")])
    check("baseline built", code == 0 and build.get("counts", {}).get("compiled") == 62,
          str(build.get("counts")))
    base = WORK / "it_base"
    base_digest = artifact_hash.path_digest(base)
    rule_text = (base / "rules" / "B001" / "3.0" / "rule_text.md").read_text(encoding="utf-8")

    # pick a real B001@3.0 unit from the repair set
    units = [json.loads(line) for line in INPUTS.read_text(encoding="utf-8").splitlines() if line.strip()]
    b001_unit = next(u for u in units
                     if u.get("rule_id") == "B001" and str(u.get("rule_version")) == "3.0")
    other_unit = next(u for u in units if u.get("rule_id") not in (None, "B001"))
    repair = WORK / "it_repair.jsonl"
    repair.write_text("\n".join(json.dumps(u, ensure_ascii=False) for u in units) + "\n", encoding="utf-8")

    packet = {
        "schema_version": "1.3.1",
        "feedback_id": "fb-m4-selfcheck",
        "base_artifact_sha256": base_digest,
        "items": [
            {"packet_id": "p-bad", "audit_unit_id": b001_unit["audit_unit_id"],
             "teacher_proposal": "该样本应判 reject：外包装与标签距离小于 80mm，不满足要求。",
             "teacher_source": "selfcheck"},
            {"packet_id": "p-good", "audit_unit_id": b001_unit["audit_unit_id"],
             "teacher_proposal": "规则要求包装最长边不小于 100 毫米，当前阈值应改为 100 毫米。",
             "teacher_source": "selfcheck"},
            {"packet_id": "p-label", "audit_unit_id": other_unit["audit_unit_id"],
             "teacher_proposal": "这条我判 pass，建议直接改成 pass。",
             "teacher_source": "selfcheck"},
            {"packet_id": "p-unknown", "audit_unit_id": "u-not-in-repair-set",
             "teacher_proposal": "阈值应为 100 毫米。",
             "teacher_source": "selfcheck"},
        ],
    }
    feedback = WORK / "it_feedback.json"
    feedback.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    code, result, err = run_app(["iterate", "--base", str(base), "--feedback", str(feedback),
                                 "--input", str(repair), "--out", str(WORK / "it_candidate")])
    check("iterate ran", code == 0, err[-120:] or str(result.get("error_code")))
    report = json.loads((WORK / "it_candidate" / "iteration_report.json").read_text(encoding="utf-8"))
    decisions = {d["packet_id"]: d for d in report["decisions"]}

    bad = decisions["p-bad"]
    check("wrong suggestion rejected", bad["decision"] == "reject", bad["decision"])
    check("rejection cites the rule text",
          bad["rule_citations"] and bad["rule_citations"][0] in rule_text,
          str(bad["rule_citations"])[:80])
    check("rejection names the invented number", "80" in bad["reason"], bad["reason"][:60])
    check("80mm is genuinely absent from the rule", "80" not in rule_text,
          "rule text only states 100 毫米")

    good = decisions["p-good"]
    check("text-backed suggestion accepted", good["decision"] == "accept", good["decision"])
    check("acceptance cites the sentence", good["rule_citations"][0] in rule_text,
          str(good["rule_citations"])[:60])
    patched = json.loads((WORK / "it_candidate" / "rules" / "B001" / "3.0"
                          / "rulespec.json").read_text(encoding="utf-8"))
    check("candidate carries the 100 mm threshold",
          all(c.get("threshold_mm") == 100 for c in patched["checks"] if "threshold_mm" in c),
          str([c.get("threshold_mm") for c in patched["checks"] if "threshold_mm" in c]))
    check("rule text untouched in the candidate",
          (WORK / "it_candidate" / "rules" / "B001" / "3.0" / "rule_text.md").read_text(encoding="utf-8")
          == rule_text, "rule_text.md is byte identical")

    check("label-only suggestion deferred", decisions["p-label"]["decision"] == "defer",
          decisions["p-label"]["decision"])
    check("unknown unit deferred", decisions["p-unknown"]["decision"] == "defer",
          decisions["p-unknown"]["decision"])
    check("only one patch applied", report["action"] == "changed"
          and len(report["applied_patches"]) == 1, str(report["action"]))

    manifest = json.loads((WORK / "it_candidate" / artifacts.MANIFEST_NAME).read_text(encoding="utf-8"))
    entry = next(e for e in manifest["entries"] if e["rule_id"] == "B001" and e["rule_version"] == "3.0")
    check("candidate manifest resealed",
          entry["sha256"] == artifact_hash.path_digest(WORK / "it_candidate" / "rules" / "B001" / "3.0"),
          entry["sha256"][:10])
    check("baseline untouched", artifact_hash.path_digest(base) == base_digest,
          f"{base_digest[:10]} unchanged")

    # negative controls
    code, result, _ = run_app(["iterate", "--base", str(base), "--feedback", str(feedback),
                               "--input", str(repair), "--out", str(WORK / "it_candidate")])
    check("candidate is never overwritten", code != 0
          and result.get("error_code") == "candidate_exists", str(result.get("error_code")))

    tampered = dict(packet, base_artifact_sha256="0" * 64)
    bad_fb = WORK / "it_feedback_bad.json"
    bad_fb.write_text(json.dumps(tampered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    code, result, _ = run_app(["iterate", "--base", str(base), "--feedback", str(bad_fb),
                               "--input", str(repair), "--out", str(WORK / "it_cand2")])
    check("baseline hash binding enforced", code != 0
          and result.get("error_code") == "feedback_baseline_mismatch", str(result.get("error_code")))

    print(json.dumps({"cases": len(CASES), "passed": sum(CASES), "failed": len(FAILS)}, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
