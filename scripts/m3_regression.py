"""M3-② regression: compile every authored spec, run the public dev set, score it.

Exit criteria enforced here (M3-② only):
  * every spec compiles (no rulespec_lint_failed)
  * the dev-set output passes the official contract (no invalid row)
  * B001 keeps 20/20 label+applicability
  * the sample-backed M3 rules whose parts are done are exact
The remaining sample-backed rules (R005/R026/R041/R050) need M3-③ perception and
are reported, not gated.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
PACK = data_pack()
BASE_RULES = PACK / "01_规则包" / "基础规则版本.jsonl"
EXT_RULES = PACK / "01_规则包" / "进阶规则60条.jsonl"
DEV_INPUTS = PACK / "03_公开开发集" / "inputs" / "audit_inputs.jsonl"
DEV_GOLD = PACK / "03_公开开发集" / "references" / "audit_gold.jsonl"
OUT = ROOT / ".m3_check"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")

EXACT_RULES = ["R005", "R010", "R014", "R021", "R026", "R035", "R041", "R048", "R050"]
KNOWN_DELTA_RULES = ["R060"]                            # documented rule-semantics gap (see docs/M3_coverage.md)
WAITING_RULES: list = []                                # every sampled rule is now scored
NO_SAMPLE_RULES = ["R059"]                              # compiled, but the dev set has no unit for it


def run(args, env=None):
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env=env)
    if proc.returncode not in (0, 2):
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(args)}\n{proc.stdout}\n{proc.stderr}")
    return proc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true", help="skip the build step and reuse artifacts")
    args = parser.parse_args()

    OUT.mkdir(exist_ok=True)
    combined = OUT / "all_rules.jsonl"
    combined.write_text(
        BASE_RULES.read_text(encoding="utf-8").rstrip() + "\n" + EXT_RULES.read_text(encoding="utf-8"),
        encoding="utf-8")

    checks, report = [], {}

    if not args.rebuild:
        run([PY, "scripts/m3_gen_specs.py"])
        run([PY, "app.py", "build", "--rules", str(combined),
             "--config", "configs/config.json", "--out", str(OUT / "artifacts")])
    build_report = json.loads((OUT / "artifacts" / "build_report.json").read_text(encoding="utf-8"))
    counts = build_report["counts"]
    checks.append(("build_no_lint_errors", counts["error"] == 0, counts))
    checks.append(("specs_compiled", counts["compiled"] >= 38, counts))

    env = dict(**__import__("os").environ)
    env["O2_MATERIALS_DIR"] = str(PACK / "03_公开开发集" / "inputs")
    pred_path = OUT / "pred_all.jsonl"
    run([PY, "app.py", "infer", "--input", str(DEV_INPUTS),
         "--artifacts", str(OUT / "artifacts"), "--out", str(pred_path)], env=env)

    validation = json.loads((OUT / "pred_all.jsonl.validation.json").read_text(encoding="utf-8"))
    checks.append(("contract_valid", not validation["invalid"], len(validation["invalid"])))

    rows = {row["audit_unit_id"]: row for row in
            (json.loads(line) for line in pred_path.read_text(encoding="utf-8").splitlines() if line.strip())}
    gold = {row["audit_unit_id"]: row for row in
            (json.loads(line) for line in DEV_GOLD.read_text(encoding="utf-8").splitlines() if line.strip())}

    per_rule = {}
    for uid, row in rows.items():
        ref = gold.get(uid)
        if ref is None:
            continue
        bucket = per_rule.setdefault(row["rule_id"], {"total": 0, "match": 0, "deltas": []})
        bucket["total"] += 1
        if row["execution_status"] == "error":
            bucket["deltas"].append([uid, ref["label"], "error:" + (row.get("error_code") or "")])
            continue
        if row["label"] == ref["label"] and row["applicability"] == ref["applicability"]:
            bucket["match"] += 1
        else:
            bucket["deltas"].append([uid, ref["label"], row["label"], row["reason_code"]])
    report["per_rule"] = per_rule

    b001 = per_rule.get("B001", {"total": 0, "match": 0})
    checks.append(("B001_20_of_20", b001["total"] == 20 and b001["match"] == 20, b001))
    for rule_id in EXACT_RULES:
        bucket = per_rule.get(rule_id, {"total": 0, "match": 0})
        checks.append((f"{rule_id}_exact", bucket["total"] > 0 and bucket["match"] == bucket["total"], bucket))

    authored = sum(1 for r in per_rule if r not in ("B001",))
    report["authored_rules_scored"] = authored

    # Every rule that has public gold must be exact unless its gap is on record.
    unexplained = []
    for rule_id, bucket in per_rule.items():
        if rule_id == "B001" or rule_id in KNOWN_DELTA_RULES:
            continue
        if bucket["match"] != bucket["total"]:
            unexplained.append((rule_id, bucket["deltas"]))
    checks.append(("no_unexplained_deltas", not unexplained, unexplained or "all sampled rules exact"))

    missing_artifacts = []
    for rule_id in EXACT_RULES + KNOWN_DELTA_RULES:
        rule_row = next((s for s in build_report["statuses"] if s.get("rule_id") == rule_id), None)
        if not rule_row or not rule_row.get("compiled"):
            missing_artifacts.append(rule_id)
    checks.append(("sampled_rules_compiled", not missing_artifacts, missing_artifacts or "ok"))

    report["checks"] = [{"id": cid, "ok": bool(ok), "detail": detail} for cid, ok, detail in checks]
    report["ok"] = all(ok for _cid, ok, _detail in checks)
    (OUT / "m3_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8")

    for cid, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {cid}: {json.dumps(detail, ensure_ascii=False)[:180]}")
    print(f"authored rules scored: {authored}; waiting on M3-③: {WAITING_RULES or 'none'}; "
          f"known deltas: {KNOWN_DELTA_RULES}; no public sample yet: {NO_SAMPLE_RULES}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
