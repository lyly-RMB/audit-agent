"""M5-① acceptance: conclusion plugin metrics (L-FUNC-01~09) + version comparator (L-FUNC-16).

Every case runs the real CLI (`app.py evaluate --plugin conclusion`), so the
process isolation, the read-only input hashing and the report shape are all
exercised, not just the metric arithmetic.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import version_compare  # noqa: E402

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m5_check"
FIX = WORK / "fixtures"
DEV = data_pack() / "03_公开开发集"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_rows(path, items):
    Path(path).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in items) + "\n",
                          encoding="utf-8")


def evaluate(plugin, inputs, outputs, references, out, extra=()):
    args = [PY, "app.py", "evaluate", "--plugin", plugin, "--inputs", str(inputs),
            "--outputs", str(outputs), "--references", str(references), "--out", str(out)]
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    return proc.returncode, payload, proc.stderr


def close(a, b, tol=1e-12):
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tol


def build_fixtures():
    inputs = rows(DEV / "inputs" / "audit_inputs.jsonl")
    gold = rows(DEV / "references" / "audit_gold.jsonl")
    reference = rows(DEV / "reference_predictions.jsonl")
    by_unit = {row["audit_unit_id"]: row for row in reference}
    write_rows(FIX / "inputs.jsonl", inputs)
    write_rows(FIX / "gold.jsonl", gold)
    write_rows(FIX / "reference.jsonl", reference)

    # L-FUNC-01 fixture: 6 binary truth + 4 ambiguous truth, 10 units
    binary = [g for g in gold if g["label"] in ("pass", "reject")][:6]
    ambig = [g for g in gold if g["label"] == "ambiguous"][:4]
    pick = binary + ambig
    mini_refs = pick
    mini_inputs = [u for u in inputs if u["audit_unit_id"] in {g["audit_unit_id"] for g in pick}]
    mini_rows = []
    for idx, ref in enumerate(binary):
        row = dict(by_unit[ref["audit_unit_id"]])
        if idx == 5:  # one binary truth answered wrong, still legal
            row.update({"label": "pass" if ref["label"] == "reject" else "reject",
                        "applicability": ref["applicability"], "reason_code": "model_review"})
        else:
            row.update({"label": ref["label"], "applicability": ref["applicability"]})
        mini_rows.append(row)
    for idx, ref in enumerate(ambig):
        row = dict(by_unit[ref["audit_unit_id"]])
        if idx == 0:  # one ambiguous truth answered correctly
            row.update({"label": "ambiguous", "applicability": ref["applicability"],
                        "reason_code": "evidence_gap"})
        else:  # wrong applicability, still a legal ambiguous row
            row.update({"label": "ambiguous", "applicability": "unknown",
                        "reason_code": "evidence_gap"})
        mini_rows.append(row)
    write_rows(FIX / "lf01_inputs.jsonl", mini_inputs)
    write_rows(FIX / "lf01_refs.jsonl", mini_refs)
    write_rows(FIX / "lf01_outputs.jsonl", mini_rows)

    # L-FUNC-02 fixture: every label -> ambiguous, applicability -> applicable
    lf02 = []
    for row in reference:
        item = dict(row)
        item.update({"label": "ambiguous", "applicability": "applicable",
                     "reason_code": "model_review"})
        lf02.append(item)
    write_rows(FIX / "lf02_outputs.jsonl", lf02)

    # L-FUNC-04..08 perturbations on the full reference batch
    dup = list(reference) + [dict(reference[0])]
    write_rows(FIX / "lf04_outputs.jsonl", dup)

    err = list(reference)
    err[0] = {**err[0], "execution_status": "error", "label": None,
              "applicability": None, "reason_code": "execution_error",
              "reason": "material unreadable", "error_code": "material_unreadable",
              "evidence": []}
    write_rows(FIX / "lf05_outputs.jsonl", err)

    bad_label = list(reference)
    bad_label[1] = {**bad_label[1], "label": "maybe"}
    write_rows(FIX / "lf06_outputs.jsonl", bad_label)

    wrong_version = list(reference)
    wrong_version[2] = {**wrong_version[2],
                        "rule_version": "9.9" if wrong_version[2]["rule_version"] != "9.9" else "1.0"}
    write_rows(FIX / "lf07_outputs.jsonl", wrong_version)

    extra = list(reference) + [{**reference[3], "audit_unit_id": "u-not-in-references"}]
    write_rows(FIX / "lf08_outputs.jsonl", extra)

    write_rows(FIX / "empty_refs.jsonl", [])


def main() -> int:
    WORK.mkdir(exist_ok=True)
    FIX.mkdir(parents=True, exist_ok=True)
    build_fixtures()

    # --- L-FUNC-01 ---------------------------------------------------------
    code, out, _ = evaluate("conclusion", FIX / "lf01_inputs.jsonl", FIX / "lf01_outputs.jsonl",
                            FIX / "lf01_refs.jsonl", WORK / "lf01.json")
    m = out.get("metrics", {})
    check("L-FUNC-01 runs", code == 0, str(out.get("errors")))
    check("L-FUNC-01 accuracy=0.6", close(m.get("accuracy"), 0.6), str(m.get("accuracy")))
    check("L-FUNC-01 machine_review_rate=0.6", close(m.get("machine_review_rate"), 0.6),
          str(m.get("machine_review_rate")))
    check("L-FUNC-01 machine_accuracy=5/6", close(m.get("machine_accuracy"), 5 / 6),
          str(m.get("machine_accuracy")))
    check("L-FUNC-01 all=10", m.get("all") == 10, str(m.get("all")))

    # --- L-FUNC-02 ---------------------------------------------------------
    code, out, _ = evaluate("conclusion", FIX / "inputs.jsonl", FIX / "lf02_outputs.jsonl",
                            FIX / "gold.jsonl", WORK / "lf02.json")
    m = out.get("metrics", {})
    check("L-FUNC-02 runs", code == 0, str(out.get("errors")))
    check("L-FUNC-02 all=64", m.get("all") == 64, str(m.get("all")))
    check("L-FUNC-02 correct=12", m.get("correct") == 12, str(m.get("correct")))
    check("L-FUNC-02 invalid=0", m.get("invalid") == 0, str(m.get("invalid")))
    check("L-FUNC-02 accuracy=0.1875", close(m.get("accuracy"), 0.1875), str(m.get("accuracy")))
    check("L-FUNC-02 machine_review_rate=0", close(m.get("machine_review_rate"), 0.0),
          str(m.get("machine_review_rate")))
    check("L-FUNC-02 machine_accuracy=null", m.get("machine_accuracy") is None,
          str(m.get("machine_accuracy")))
    check("L-FUNC-02 coverage=0", close(m.get("correct_decisive_coverage"), 0.0),
          str(m.get("correct_decisive_coverage")))
    check("L-FUNC-02 quality=0.13125", close(m.get("quality"), 0.13125), str(m.get("quality")))

    # --- L-FUNC-03 ---------------------------------------------------------
    write_rows(FIX / "lf03_outputs.jsonl", [])
    code, out, _ = evaluate("conclusion", FIX / "inputs.jsonl", FIX / "lf03_outputs.jsonl",
                            FIX / "gold.jsonl", WORK / "lf03.json")
    m = out.get("metrics", {})
    check("L-FUNC-03 all unchanged", m.get("all") == 64, str(m.get("all")))
    check("L-FUNC-03 accuracy=0", close(m.get("accuracy"), 0.0), str(m.get("accuracy")))
    check("L-FUNC-03 machine_review_rate=0", close(m.get("machine_review_rate"), 0.0),
          str(m.get("machine_review_rate")))
    check("L-FUNC-03 all missing", m.get("missing") == 64, str(m.get("missing")))

    # --- L-FUNC-04 .. 08 ---------------------------------------------------
    for case, fixture, assertion in [
            ("L-FUNC-04", "lf04_outputs.jsonl", lambda m: m.get("invalid") == 1),
            ("L-FUNC-05", "lf05_outputs.jsonl", lambda m: m.get("error") == 1),
            ("L-FUNC-06", "lf06_outputs.jsonl", lambda m: m.get("invalid") == 1),
            ("L-FUNC-07", "lf07_outputs.jsonl", lambda m: m.get("invalid") == 1),
            ("L-FUNC-08", "lf08_outputs.jsonl", lambda m: m.get("extraneous") == 1)]:
        code, out, _ = evaluate("conclusion", FIX / "inputs.jsonl", FIX / fixture,
                                FIX / "gold.jsonl", WORK / f"{case.lower()}.json")
        m = out.get("metrics", {})
        check(f"{case} runs", code == 0, str(out.get("errors")))
        check(f"{case} counts", assertion(m), json.dumps({k: m.get(k) for k in
                                                          ("all", "invalid", "error", "extraneous")}))
        check(f"{case} keeps all=64", m.get("all") == 64, str(m.get("all")))

    # --- L-FUNC-09 ---------------------------------------------------------
    code, out, _ = evaluate("conclusion", FIX / "inputs.jsonl", FIX / "reference.jsonl",
                            FIX / "empty_refs.jsonl", WORK / "lf09.json")
    m = out.get("metrics", {})
    report = json.loads((WORK / "lf09.json").read_text(encoding="utf-8"))
    check("L-FUNC-09 does not crash", code == 0, str(out.get("errors")))
    check("L-FUNC-09 accuracy is null", m.get("accuracy") is None, str(m.get("accuracy")))
    check("L-FUNC-09 quality is null", m.get("quality") is None, str(m.get("quality")))
    check("L-FUNC-09 explains why", any(d.get("code") == "empty_reference_set"
                                        for d in report.get("diagnostics", [])),
          str(report.get("diagnostics"))[:120])

    # --- L-FUNC-16 ---------------------------------------------------------
    inputs = rows(FIX / "inputs.jsonl")
    gold = rows(FIX / "gold.jsonl")
    reference = rows(FIX / "reference.jsonl")
    from core.official import quality
    base_metric = quality.metric(gold, reference, inputs)
    fixed_a, failed_b, broken_c, fail_d = base_metric["correct_ids"][:4]

    # baseline: one legally wrong unit (ambiguous) + one execution error
    baseline = []
    for row in reference:
        item = dict(row)
        if item["audit_unit_id"] == fixed_a:
            item.update({"label": "ambiguous", "applicability": "unknown",
                         "reason_code": "evidence_gap", "reason": "baseline gave up"})
        elif item["audit_unit_id"] == failed_b:
            item.update({"execution_status": "error", "label": None, "applicability": None,
                         "reason_code": "execution_error", "reason": "baseline failed",
                         "error_code": "material_unreadable"})
        baseline.append(item)

    # candidate: recovers both, then loses one unit to ambiguity and one to error
    candidate = []
    for row in baseline:
        item = dict(row)
        if item["audit_unit_id"] in (fixed_a, failed_b):
            ref = next(g for g in gold if g["audit_unit_id"] == item["audit_unit_id"])
            item.update({"execution_status": "completed", "label": ref["label"],
                         "applicability": ref["applicability"], "reason_code": "recovered",
                         "reason": "candidate recovered the unit"})
            item.pop("error_code", None)
        elif item["audit_unit_id"] == broken_c:
            item.update({"execution_status": "completed", "label": "ambiguous",
                         "applicability": "unknown", "reason_code": "evidence_gap",
                         "reason": "candidate lost the decisive fact"})
        elif item["audit_unit_id"] == fail_d:
            item.update({"execution_status": "error", "label": None, "applicability": None,
                         "reason_code": "execution_error", "reason": "candidate failed",
                         "error_code": "material_unreadable"})
        candidate.append(item)

    result = version_compare.compare(gold, baseline, candidate, inputs)
    # independent recomputation straight from the official comparator
    base_out = quality.metric(gold, baseline, inputs)["outcomes"]
    cand_out = quality.metric(gold, candidate, inputs)["outcomes"]
    OK = ("pass", "reject", "ambiguous")
    expected = {"fixed": set(), "new_error": set(), "unchanged": set(), "still_wrong": set()}
    for ref in gold:
        uid = ref["audit_unit_id"]
        before, after = base_out[uid], cand_out[uid]
        b_ok = before in OK and before == ref["label"]
        c_ok = after in OK and after == ref["label"]
        expected["fixed" if c_ok and not b_ok else
                 "new_error" if b_ok and not c_ok else
                 "unchanged" if b_ok and c_ok else "still_wrong"].add(uid)
    check("L-FUNC-16 fixed set", set(result["sets"]["fixed"]) == expected["fixed"],
          f"{sorted(result['sets']['fixed'])} vs {sorted(expected['fixed'])}")
    check("L-FUNC-16 new_error set", set(result["sets"]["new_error"]) == expected["new_error"],
          f"{sorted(result['sets']['new_error'])} vs {sorted(expected['new_error'])}")
    check("L-FUNC-16 unchanged set", set(result["sets"]["unchanged"]) == expected["unchanged"],
          f"{len(result['sets']['unchanged'])} vs {len(expected['unchanged'])}")
    check("L-FUNC-16 no rule version mixed",
          result["rule_version_mismatch_ids"] == [], str(result["rule_version_mismatch_ids"]))
    check("L-FUNC-16 buckets partition the set",
          sum(result["counts"].values()) == len(gold), str(result["counts"]))
    check("L-FUNC-16 recovery is reported as a new execution failure",
          sorted(result["new_execution_failure_ids"]) == [fail_d],
          str(result["new_execution_failure_ids"]))
    check("L-FUNC-16 per-rule-version buckets sum to all",
          sum(sum(v.values()) for v in result["per_rule_version"].values()) == len(gold),
          str(len(result["per_rule_version"])))

    summary = {"cases": len(CASES), "passed": sum(CASES), "failed": len(FAILS)}
    print(json.dumps(summary, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
