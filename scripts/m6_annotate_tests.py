"""M6 标注输出自测：annotate 跑公开 3 目标，再用官方校验器算分。

标注评分是 7×正确目标数/42，值/类型/status/label/材料/页码/IoU≥0.5 必须同时正确。
公开样例只有 3 个目标，能证明的是口径与实现一致（官方脚本给 7.0），不能证明
隐藏 42 目标全对——这一点写进结论里，不含糊。

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_annotate_tests.py
"""

import json
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
PACK = data_pack()
SAMPLE = PACK / "03_公开开发集" / "标注样例"
VALIDATOR = PACK / "02_协议与评分" / "校验工具" / "validate_annotations.py"
WORK = ROOT / ".m6_check" / "annotations"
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
    WORK.mkdir(parents=True, exist_ok=True)
    out = WORK / "predictions.jsonl"
    proc = subprocess.run([PY, "app.py", "annotate", "--input", str(SAMPLE / "inputs" / "tasks.jsonl"),
                           "--targets", str(SAMPLE / "inputs" / "targets.jsonl"),
                           "--artifacts", str(ROOT / ".m4_check" / "v1"),
                           "--out", str(out)], cwd=ROOT, capture_output=True, text=True)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    check("annotate 跑通 3 个目标", proc.returncode == 0 and payload.get("rows") == 3
          and payload.get("failures") == 0,
          f"rows={payload.get('rows')} failures={payload.get('failures')}")

    predictions = rows(out)
    targets = rows(SAMPLE / "inputs" / "targets.jsonl")
    schema = json.loads((ROOT / "schemas" / "annotation.schema.json").read_text(encoding="utf-8"))
    fields = set(schema["required"])
    check("每行含 annotation.schema.json 的 8 个必填字段",
          all(fields <= set(row) for row in predictions),
          str([sorted(fields - set(row)) for row in predictions if not fields <= set(row)]))
    check("三个标识与页码原样回传",
          all(row["audit_unit_id"] == target["audit_unit_id"]
              and row["material_id"] == target["material_id"]
              and row["page_index"] == target["page_index"]
              for row, target in zip(predictions, targets)), "")
    check("unreadable 的 value 必须是 JSON null",
          all(row["value"] is None for row in predictions if row["status"] == "unreadable"), "")
    check("bbox 是有序归一化坐标",
          all(0 <= row["bbox"][0] < row["bbox"][2] <= 1 and 0 <= row["bbox"][1] < row["bbox"][3] <= 1
              for row in predictions if row.get("bbox")), "")

    official = subprocess.run([PY, str(VALIDATOR),
                               "--inputs", str(SAMPLE / "inputs" / "tasks.jsonl"),
                               "--targets", str(SAMPLE / "inputs" / "targets.jsonl"),
                               "--predictions", str(out),
                               "--references", str(SAMPLE / "references" / "annotation_gold.jsonl")],
                              cwd=ROOT, capture_output=True, text=True)
    report = json.loads(official.stdout) if official.stdout.strip().startswith("{") else {}
    check("官方校验器 3/3 正确（score7=7.0）", report.get("score7") == 7.0
          and all(detail["correct"] for detail in report.get("details", []))
          and report.get("missing") == [],
          f"score7={report.get('score7')} issues={len(report.get('issues', []))}")
    (WORK / "official_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\n{sum(CASES)}/{len(CASES)} passed；另有 scripts/m6_annotation_scale.py 用官方 gold "
          f"反推 82 个目标做规模化验证")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
