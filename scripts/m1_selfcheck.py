"""M1 exit-standard self check.

Green here means: official smoke passes, the five commands run end to end on the
public development set, every emitted row passes contracts.py + JSON Schema, the
build is idempotent and sealed, the baseline is immutable across iterate, the
reference predictions score Q=1 through our plugin, and the official hash vector
matches. Nothing here claims model performance.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import artifacts, files  # noqa: E402
from core.official import artifact_hash, contracts, quality  # noqa: E402
from service import validate  # noqa: E402

PACK = data_pack()
WORK = ROOT / ".m1_check"

checks = []


def record(name, ok, detail):
    checks.append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + " — " + str(detail)[:240])


def run(*args, expect=0):
    proc = subprocess.run([sys.executable, "-B", str(ROOT / "app.py"), *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != expect:
        raise AssertionError(f"{args[0]} rc={proc.returncode}\n{proc.stdout[-1200:]}\n{proc.stderr[-1200:]}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"raw": proc.stdout}


def digest(path) -> str:
    return artifact_hash.path_digest(path)


def merged_rules() -> Path:
    out = WORK / "rules.jsonl"
    lines = []
    for name in ("基础规则版本.jsonl", "进阶规则60条.jsonl"):
        lines += [x for x in (PACK / "01_规则包" / name).read_text(encoding="utf-8").splitlines() if x.strip()]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    # 1. vendored official copies
    verify = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/verify_official_copies.py")],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    record("official copies verbatim", verify.returncode == 0, verify.stdout.strip()[:160])

    # 1b. RuleSpec linter + EvidenceItem unit tests (negative controls included)
    spec_test = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/m1_spec_selftest.py")],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    spec_lines = [line for line in spec_test.stdout.splitlines() if line.startswith(("PASS", "FAIL"))]
    record("rulespec/evidence unit tests", spec_test.returncode == 0, f"{len(spec_lines)} tests")

    # 2. official smoke
    smoke_dir = PACK / "04_最小对接样例"
    if smoke_dir.is_dir():
        smoke = subprocess.run([sys.executable, "-B", "smoke.py"], cwd=smoke_dir,
                               capture_output=True, text=True, encoding="utf-8")
        ok = smoke.returncode == 0 and '"passed": true' in smoke.stdout
        record("official smoke.py", ok, "passed" if ok else (smoke.stdout + smoke.stderr)[-160:])
    else:
        record("official smoke.py", False, "pack not found")

    # 3. hash fixture vector
    fixture = PACK / "02_协议与评分/hash_fixture"
    expected = json.loads((PACK / "02_协议与评分/hash_fixture_expected.json").read_text(encoding="utf-8"))
    actual_fixture = digest(fixture)
    record("hash_fixture vector", actual_fixture == expected["tree_sha256"],
           actual_fixture[:16] + " vs " + expected["tree_sha256"][:16])

    # 4. build 62 rules, then rebuild to prove idempotence and seal
    rules = merged_rules()
    baseline = WORK / "baseline"
    build1 = run("build", "--rules", rules, "--config", ROOT / "configs/config.json", "--out", baseline)
    record("build 62 artifacts", build1["counts"]["built"] == 62, build1["counts"])
    d1 = build1["artifact_digest"]
    build2 = run("build", "--rules", rules, "--config", ROOT / "configs/config.json", "--out", baseline)
    record("build idempotent", d1 == build2["artifact_digest"], d1[:16] + " / " + build2["artifact_digest"][:16])
    problems = artifacts.verify_manifest(baseline)
    record("manifest entry digests recompute", not problems, problems[:3] or "all entries verified")

    # 5. infer on the 64 public units
    dev_inputs = PACK / "03_公开开发集/inputs/audit_inputs.jsonl"
    tasks = files.read_rows(dev_inputs)
    preds = WORK / "predictions.jsonl"
    infer1 = run("infer", "--input", dev_inputs, "--artifacts", baseline, "--out", preds)
    rows = files.read_rows(preds)
    record("infer covers 64/64 units", len(rows) == 64 and infer1["rows"] == 64, len(rows))
    bad = [(r["audit_unit_id"], contracts.prediction_errors(r, t))
           for r, t in zip(rows, tasks) if contracts.prediction_errors(r, t)]
    record("infer rows contract-clean", not bad, bad[:2] or "0 issues")
    record("infer never masks failure as ambiguous",
           all(r["execution_status"] == "completed" or (r["label"] is None and r.get("error_code"))
               for r in rows)
           and all(r["label"] is not None for r in rows if r["execution_status"] == "completed"),
           sorted({r.get("error_code") for r in rows if r["execution_status"] == "error"}))

    preds2 = WORK / "predictions_rerun.jsonl"
    run("infer", "--input", dev_inputs, "--artifacts", baseline, "--out", preds2)
    rows2 = files.read_rows(preds2)
    stable = all((a["label"], a["applicability"], a.get("error_code"), a["artifact_version"]) ==
                 (b["label"], b["applicability"], b.get("error_code"), b["artifact_version"])
                 for a, b in zip(rows, rows2))
    record("infer deterministic verdicts", stable, "labels/applicability/error codes identical")

    # 6. annotate: official sample targets -> contract-clean projected rows
    sample = PACK / "03_公开开发集/标注样例"
    ann = WORK / "annotations.jsonl"
    out = run("annotate", "--input", sample / "inputs/tasks.jsonl",
              "--targets", sample / "inputs/targets.jsonl",
              "--artifacts", baseline, "--out", ann)
    ann_rows = files.read_rows(ann)
    targets = files.read_rows(sample / "inputs/targets.jsonl")
    sample_tasks = {t["audit_unit_id"]: t for t in files.read_rows(sample / "inputs/tasks.jsonl")}
    ann_bad = [(r["annotation_id"], issues)
               for r, t in zip(ann_rows, targets)
               for issues in [validate.annotation_errors(r, t, sample_tasks[r["audit_unit_id"]])]
               if issues]
    record("annotate rows contract-clean", len(ann_rows) == len(targets) and not ann_bad,
           f"{len(ann_rows)}/{len(targets)} rows; issues={ann_bad[:2] or 0}")

    # 7. iterate: hash gate, immutable baseline, new candidate
    fb = json.loads((PACK / "04_最小对接样例/feedback.example.json").read_text(encoding="utf-8"))
    fb["base_artifact_sha256"] = d1
    fb_path = WORK / "feedback.json"
    files.write_json(fb_path, fb)
    before = digest(baseline)
    candidate = WORK / "candidate"
    run("iterate", "--base", baseline, "--feedback", fb_path, "--input", dev_inputs, "--out", candidate)
    record("iterate baseline immutable", digest(baseline) == before, before[:16])
    report = json.loads((candidate / "iteration_report.json").read_text(encoding="utf-8"))
    record("iterate decisions complete",
           len(report["decisions"]) == len(fb["items"])
           and all(d["decision"] in ("accept", "reject", "defer") and d["reason"] for d in report["decisions"]),
           report["action"])

    bad_fb = dict(fb, base_artifact_sha256="0" * 64)
    bad_fb_path = WORK / "feedback_bad.json"
    files.write_json(bad_fb_path, bad_fb)
    rejected = run("iterate", "--base", baseline, "--feedback", bad_fb_path,
                   "--input", dev_inputs, "--out", WORK / "candidate_bad", expect=2)
    record("iterate rejects wrong base hash",
           rejected.get("error_code") == "feedback_baseline_mismatch", rejected.get("error_code"))

    # 8. evaluate: reference predictions must score Q=1
    reference_preds = PACK / "03_公开开发集/reference_predictions.jsonl"
    report_path = WORK / "conclusion_report.json"
    ev = run("evaluate", "--plugin", "conclusion",
             "--inputs", dev_inputs, "--outputs", reference_preds,
             "--references", PACK / "03_公开开发集/references/audit_gold.jsonl",
             "--out", report_path)
    record("evaluate Q=1 on reference predictions",
           ev["metrics"]["quality"] == 1 and ev["metrics"]["all"] == 64,
           {"quality": ev["metrics"]["quality"], "all": ev["metrics"]["all"]})

    # 9. negative controls: the validator must reject tampering
    ref_rows = files.read_rows(reference_preds)
    by_unit = {t["audit_unit_id"]: t for t in tasks}
    with_evidence = next((r for r in ref_rows if r.get("evidence")), None)
    if with_evidence:
        bbox = list(with_evidence["evidence"][0].get("bbox") or [0.1, 0.1, 0.5, 0.5])
        (bbox[0], bbox[2]) = (bbox[2], bbox[0])
        tampered_bbox = dict(with_evidence, evidence=[dict(with_evidence["evidence"][0], bbox=bbox)])
        t2 = contracts.prediction_errors(tampered_bbox, by_unit[with_evidence["audit_unit_id"]])
        record("negative control: unordered bbox rejected", bool(t2), t2)
        tampered_version = dict(with_evidence, artifact_version="wrong-v9")
        t1 = contracts.prediction_errors(tampered_version, by_unit[with_evidence["audit_unit_id"]],
                                         expected_artifact_version="expected-v1")
        record("negative control: wrong artifact version rejected", t1 == ["artifact_version_not_executed"], t1)

    # 10. official quality helper agrees with the plugin path
    gold = files.read_rows(PACK / "03_公开开发集/references/audit_gold.jsonl")
    local = quality.metric(gold, ref_rows, tasks)
    record("official metric agrees", local["quality"] == 1 and local["all"] == 64, local["quality"])

    passed = all(c["ok"] for c in checks)
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
