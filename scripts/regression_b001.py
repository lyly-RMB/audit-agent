"""M2 exit the B001 vertical slice regression.

Green here means, on the public development set only:

  * both B001 versions build and compile
  * all 20 B001 units reproduce the gold label + applicability, Q = 1.0
  * the 90 mm contrast pair splits exactly as the threshold says (3.0 pass,
    3.1 reject `tag_used_above_threshold`), and both 79 mm units pass
  * the three official annotation targets reproduce value/status/label with
    box IoU >= 0.5
  * a second rule version reuses OCR facts but never reuses another version's
    evidence bundle (B-BUILD-03)
  * verdicts are deterministic cold vs warm cache

Nothing here reads gold while predicting: gold is only opened by this scorer.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import files  # noqa: E402

PACK = data_pack()
DEV = PACK / "03_公开开发集"
SAMPLE = DEV / "标注样例"
WORK = ROOT / ".m2_check"
BUILD = WORK / "build_m2"
CACHE = WORK / "cache"

checks = []


def record(name, ok, detail):
    checks.append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + " — " + str(detail)[:240])


def run(*args, expect=0, config=None):
    env = dict(__import__("os").environ, O2_MATERIALS_DIR=str(DEV / "inputs"))
    if config is not None:
        env["O2_CONFIG"] = str(config)
    proc = subprocess.run([sys.executable, "-B", str(ROOT / "app.py"), *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=env)
    if proc.returncode != expect:
        raise AssertionError(f"{args[0]} rc={proc.returncode}\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}")
    return json.loads(proc.stdout)


def config_with_cache() -> Path:
    """Cache-enabled copy of the repo config.

    It must live beside the real one: `policy` and `specs_dir` are relative to the
    config file's directory.
    """
    cfg = files.read_json(ROOT / "configs" / "config.json")
    cfg["runtime"]["cache"] = {"enabled": True, "dir": str(CACHE)}
    path = ROOT / "configs" / "_regression_cache.json"
    files.write_json(path, cfg)
    return path


def rows(path):
    return files.read_rows(path)


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union


def count_files(path: Path, suffix: str) -> int:
    return len(list(path.rglob(suffix))) if path.exists() else 0


def main() -> int:
    for path in (WORK, BUILD, CACHE):
        if path.exists():
            shutil.rmtree(path)
    WORK.mkdir(parents=True)

    cfg = config_with_cache()
    run("build", "--rules", PACK / "01_规则包" / "基础规则版本.jsonl",
        "--config", cfg, "--out", BUILD)
    meta30 = files.read_json(BUILD / "rules" / "B001" / "3.0" / "meta.json")
    meta31 = files.read_json(BUILD / "rules" / "B001" / "3.1" / "meta.json")
    record("B001 3.0/3.1 compiled",
           meta30.get("compiled") and meta31.get("compiled"),
           f"{meta30.get('artifact_version')} / {meta31.get('artifact_version')}")

    spec30 = files.read_json(BUILD / "rules/B001/3.0/rulespec.json")
    spec31 = files.read_json(BUILD / "rules/B001/3.1/rulespec.json")

    def without_threshold(spec):
        return [{k: v for k, v in check.items() if k != "threshold_mm"} for check in spec["checks"]]

    thresholds = [(a.get("threshold_mm"), b.get("threshold_mm"))
                  for a, b in zip(spec30["checks"], spec31["checks"])
                  if a.get("threshold_mm") != b.get("threshold_mm")]
    only_threshold = (without_threshold(spec30) == without_threshold(spec31)
                      and thresholds == [(100, 80)])
    record("version delta is the threshold alone", only_threshold, thresholds)

    tasks = [t for t in rows(DEV / "inputs" / "audit_inputs.jsonl") if t["rule_id"] == "B001"]
    unit_ids = {t["audit_unit_id"] for t in tasks}
    gold = {g["audit_unit_id"]: g for g in rows(DEV / "references" / "audit_gold.jsonl")
            if g["audit_unit_id"] in unit_ids}
    inputs = WORK / "inputs_b001.jsonl"
    gold_path = WORK / "gold_b001.jsonl"
    files.write_jsonl(inputs, tasks)
    files.write_jsonl(gold_path, [gold[uid] for uid in sorted(gold)])

    for version in ("3.0", "3.1"):
        files.write_jsonl(WORK / f"inputs_{version}.jsonl",
                          [t for t in tasks if t["rule_version"] == version])

    pred_path = WORK / "pred_b001.jsonl"
    infer1 = run("infer", "--input", inputs, "--artifacts", BUILD, "--out", pred_path, config=cfg)
    preds = {r["audit_unit_id"]: r for r in rows(pred_path)}
    record("B001 covers 20/20 units", len(preds) == 20 and infer1["errors"] == 0,
           f"{len(preds)} rows, {infer1['errors']} errors")

    wrong = [(uid, gold[uid]["label"], preds[uid]["label"])
             for uid in gold if uid in preds
             and (preds[uid]["label"], preds[uid]["applicability"])
             != (gold[uid]["label"], gold[uid]["applicability"])]
    record("labels + applicability match gold 20/20", len(gold) == 20 and not wrong, wrong[:3] or "all 20 match")

    eval_out = WORK / "eval_b001.json"
    report = run("evaluate", "--plugin", "conclusion", "--inputs", inputs,
                 "--outputs", pred_path, "--references", gold_path, "--out", eval_out)
    record("conclusion plugin Q=1.0", report["metrics"]["quality"] == 1.0,
           {k: report["metrics"][k] for k in ("all", "correct", "quality", "error")})

    by_sample = {}
    for task in tasks:
        by_sample.setdefault((task["metadata"]["package_longest_edge_mm"], task["rule_version"]),
                             []).append(task["audit_unit_id"])
    contrast = []
    for edge in (90, 79):
        for version, want in (("3.0", "pass"), ("3.1", "reject" if edge == 90 else "pass")):
            for uid in by_sample.get((edge, version), []):
                contrast.append((edge, version, uid, preds[uid]["label"],
                                 preds[uid]["reason_code"], want))
    ok_contrast = all(row[3] == row[5] for row in contrast)
    record("90 mm split / 79 mm pass", ok_contrast and len(contrast) == 4, contrast)

    ann = WORK / "ann.jsonl"
    run("annotate", "--input", SAMPLE / "inputs" / "tasks.jsonl",
        "--targets", SAMPLE / "inputs" / "targets.jsonl", "--artifacts", BUILD,
        "--out", ann, config=cfg)
    ann_rows = {r["annotation_id"]: r for r in rows(ann)}
    ann_gold = {g["annotation_id"]: g for g in rows(SAMPLE / "references" / "annotation_gold.jsonl")}
    scores = {}
    for aid, g in ann_gold.items():
        p = ann_rows.get(aid)
        scores[aid] = None if p is None else round(iou(p["bbox"], g["expected_bbox"]), 3)
    ann_ok = all(
        ann_rows.get(aid) and ann_rows[aid]["value"] == g["expected_value"]
        and ann_rows[aid]["status"] == g["expected_status"]
        and ann_rows[aid]["label"] == g["expected_label"]
        and scores[aid] >= 0.5
        for aid, g in ann_gold.items())
    record("annotate 3/3 (value/status/label + IoU>=0.5)", ann_ok and len(ann_rows) == 3, scores)

    # cache: cold run already filled OCR facts; run again warm and count
    ocr_after_cold = count_files(CACHE / "perception" / "ocr", "*.json")
    bundles_30 = count_files(CACHE / "units", "*.json")
    run("infer", "--input", inputs, "--artifacts", BUILD, "--out", WORK / "pred_warm.jsonl", config=cfg)
    warm = {r["audit_unit_id"]: r for r in rows(WORK / "pred_warm.jsonl")}
    stable = all((warm[uid]["label"], warm[uid]["applicability"], warm[uid]["reason_code"])
                 == (preds[uid]["label"], preds[uid]["applicability"], preds[uid]["reason_code"])
                 for uid in preds)
    same_facts = count_files(CACHE / "perception" / "ocr", "*.json") == ocr_after_cold
    record("warm cache reuses OCR facts, same verdicts", stable and same_facts,
           f"ocr_files={ocr_after_cold}, stable={stable}")

    # cross-version cache: drop bundles (keep OCR facts) and let each version
    # rebuild its own; the fact cache must be reused and the bundle files must
    # never overlap between 3.0 and 3.1 for the same sample
    ocr_before_versions = count_files(CACHE / "perception" / "ocr", "*.json")
    shutil.rmtree(CACHE / "units", ignore_errors=True)
    run("infer", "--input", WORK / "inputs_3.0.jsonl", "--artifacts", BUILD,
        "--out", WORK / "pred_30.jsonl", config=cfg)
    bundles_30_set = {p.name for p in (CACHE / "units").rglob("*.json")}
    shutil.rmtree(CACHE / "units", ignore_errors=True)
    run("infer", "--input", WORK / "inputs_3.1.jsonl", "--artifacts", BUILD,
        "--out", WORK / "pred_31.jsonl", config=cfg)
    bundles_31_set = {p.name for p in (CACHE / "units").rglob("*.json")}
    ocr_after_versions = count_files(CACHE / "perception" / "ocr", "*.json")
    shared_facts = ocr_after_versions == ocr_before_versions
    scoped = (len(bundles_30_set) == 10 and len(bundles_31_set) == 10
              and not (bundles_30_set & bundles_31_set))
    record("bundles are version-scoped, OCR facts shared", shared_facts and scoped,
           f"ocr={ocr_before_versions}->{ocr_after_versions}, "
           f"bundles 3.0={len(bundles_30_set)} 3.1={len(bundles_31_set)} overlap=0")

    files.write_json(WORK / "regression_report.json", {
        "passed": all(c["ok"] for c in checks), "checks": checks,
    })
    (ROOT / "configs" / "_regression_cache.json").unlink(missing_ok=True)
    print(json.dumps({"passed": all(c["ok"] for c in checks),
                      "failed": [c["check"] for c in checks if not c["ok"]]}, ensure_ascii=False))
    return 0 if all(c["ok"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
