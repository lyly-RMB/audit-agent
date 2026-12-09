"""M5-② acceptance: evidence plugin (L-FUNC-10~12).

Citation validity and content support are asserted separately, because the whole
point of FR-EVAL-02 is that a resolvable file must never be reported as a
supported fact.
"""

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
WORK = ROOT / ".m5_check" / "evidence"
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


def evaluate(inputs, outputs, references, out, materials_root=None):
    env = dict(os.environ)
    if materials_root:
        env["O2_MATERIALS_DIR"] = str(materials_root)
    proc = subprocess.run([PY, "app.py", "evaluate", "--plugin", "evidence",
                           "--inputs", str(inputs), "--outputs", str(outputs),
                           "--references", str(references), "--out", str(out)],
                          cwd=ROOT, capture_output=True, text=True, env=env)
    report = json.loads(Path(out).read_text(encoding="utf-8")) if Path(out).exists() else {}
    return proc.returncode, report, proc.stderr


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    inputs = rows(DEV / "inputs" / "audit_inputs.jsonl")
    gold = rows(DEV / "references" / "audit_gold.jsonl")
    predictions = rows(ROOT / ".m3_check" / "pred_all.jsonl")
    write_rows(WORK / "inputs.jsonl", inputs)
    write_rows(WORK / "refs.jsonl", gold)

    # a unit with several citations from our own pipeline
    candidate_rows = [r for r in predictions if len(r.get("evidence") or []) >= 2
                      and r.get("execution_status") == "completed"]
    pick = candidate_rows[:3]
    write_rows(WORK / "outputs_good.jsonl", pick)

    code, report, err = evaluate(WORK / "inputs.jsonl", WORK / "outputs_good.jsonl",
                                 WORK / "refs.jsonl", WORK / "good.json", materials_root=DEV / "inputs")
    m = report.get("metrics", {})
    check("L-FUNC-10 runs", code == 0, str(report.get("errors")) or err[-100:])
    check("L-FUNC-10 citations resolve", m.get("citation_valid_rate") == 1.0,
          str(m.get("citation_valid_rate")))
    check("L-FUNC-10 materials exist", m.get("material_exists_rate") == 1.0,
          str(m.get("material_exists_rate")))
    check("L-FUNC-10 pages agree", m.get("page_ok_rate") == 1.0, str(m.get("page_ok_rate")))
    check("L-FUNC-10 content re-verified", m.get("content_supported_rate") == 1.0,
          str(m.get("content_supported_rate")))
    check("L-FUNC-10 grounded rows", m.get("grounded_row_rate") == 1.0,
          str(m.get("grounded_row_rate")))
    check("L-FUNC-10 structure and content are separate",
          "structure_issues" in report and "content_issues" in report
          and any(d.get("code") == "structure_summary" for d in report.get("diagnostics", []))
          and any(d.get("code") == "content_summary" for d in report.get("diagnostics", [])),
          str([d.get("code") for d in report.get("diagnostics", [])]))

    # L-FUNC-11: one citation at a missing material, one shifted, one out of range
    broken = json.loads(json.dumps(pick))
    row = broken[0]
    items = row["evidence"]
    ghost = dict(items[0])
    ghost["material_id"] = "m-does-not-exist"
    shifted = dict(items[0])
    box = shifted.get("bbox") or [0.0, 0.0, 0.0, 0.0]
    shifted["bbox"] = [min(box[0] + 0.4, 0.95), min(box[1] + 0.4, 0.95),
                       min(box[2] + 0.4, 0.99), min(box[3] + 0.4, 0.999)]
    out_of_range = dict(items[0])
    out_of_range["bbox"] = [0.9, 0.2, 1.4, 0.4]
    row["evidence"] = [ghost, shifted, out_of_range] + items[1:]
    write_rows(WORK / "outputs_broken.jsonl", broken)

    code, report, err = evaluate(WORK / "inputs.jsonl", WORK / "outputs_broken.jsonl",
                                 WORK / "refs.jsonl", WORK / "broken.json",
                                 materials_root=DEV / "inputs")
    m = report.get("metrics", {})
    issues = report.get("structure_issues", []) + report.get("content_issues", [])
    codes = {issue["code"] for issue in issues}
    check("L-FUNC-11 runs", code == 0, str(report.get("errors")) or err[-100:])
    check("L-FUNC-11 missing material counted", m.get("missing_material") == 1,
          str(m.get("missing_material")))
    check("L-FUNC-11 missing material reported separately",
          "material_not_in_input" in codes, str(sorted(codes)))
    check("L-FUNC-11 bad coordinates counted", m.get("bad_bbox") == 1, str(m.get("bad_bbox")))
    check("L-FUNC-11 bad coordinates reported as structure issue",
          "bbox_invalid" in codes, str(sorted(codes)))
    check("L-FUNC-11 wrong region is its own code",
          "bbox_mismatch" in codes, str(sorted(codes)))
    check("L-FUNC-11 nothing is silently repaired",
          m.get("content_bbox_mismatch") == 1 and m.get("citation_valid_rate") < 1.0,
          str(m.get("content_bbox_mismatch")))

    # L-FUNC-12: the file exists, the claim does not
    fabricated = json.loads(json.dumps(pick))
    fabricated[1]["evidence"] = [dict(fabricated[1]["evidence"][0],
                                      fact="型号：EDU-999-不存在")]
    write_rows(WORK / "outputs_fabricated.jsonl", fabricated)
    code, report, err = evaluate(WORK / "inputs.jsonl", WORK / "outputs_fabricated.jsonl",
                                 WORK / "refs.jsonl", WORK / "fabricated.json",
                                 materials_root=DEV / "inputs")
    m = report.get("metrics", {})
    check("L-FUNC-12 runs", code == 0, str(report.get("errors")) or err[-100:])
    check("L-FUNC-12 unsupported content is flagged",
          any(issue["code"] == "content_not_supported" for issue in report.get("content_issues", [])),
          str([i["code"] for i in report.get("content_issues", [])]))
    check("L-FUNC-12 file existence is not grounding",
          m.get("grounded_rows") == len(pick) - 1, f"{m.get('grounded_rows')} of {len(pick)}")
    check("L-FUNC-12 support rate reflects the gap",
          m.get("content_supported_rate") is not None and m["content_supported_rate"] < 1.0,
          str(m.get("content_supported_rate")))

    # structure-only mode (no materials root) must say so instead of guessing
    env = {k: v for k, v in os.environ.items() if k != "O2_MATERIALS_DIR"}
    proc = subprocess.run([PY, "app.py", "evaluate", "--plugin", "evidence",
                           "--inputs", str(WORK / "inputs.jsonl"),
                           "--outputs", str(WORK / "outputs_good.jsonl"),
                           "--references", str(WORK / "refs.jsonl"),
                           "--out", str(WORK / "structure_only.json")],
                          cwd=ROOT, capture_output=True, text=True, env=env)
    report = json.loads((WORK / "structure_only.json").read_text(encoding="utf-8"))
    m = report.get("metrics", {})
    check("structure-only mode leaves content null", m.get("content_supported_rate") is None,
          str(m.get("content_supported_rate")))
    check("structure-only mode explains itself",
          any(d.get("code") == "content_verification" and "skipped" in d.get("detail", "")
              for d in report.get("diagnostics", [])), "")

    summary = {"cases": len(CASES), "passed": sum(CASES), "failed": len(FAILS)}
    print(json.dumps(summary, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
