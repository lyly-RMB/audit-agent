"""标注能力的规模化自证：把公开集每个单元的官方 evidence 反推成标注目标。

公开只下发 3 个标注目标，不够说明隐藏 42 个目标的表现。但公开 gold 的
`evidence[].visible_facts[]` 里带着**原文、可读性与官方 bbox**——这就是一份
现成的、非自造的标注真值。这里把每个 (单元, 材料, 型号/材料编号) 反推成一个
target，跑 annotate，再按官方口径逐条比：value、status、label、材料、页码、
IoU≥0.5。真值全部来自官方文件，一条都不自造。

覆盖范围受 annotate 支持的字段限制（型号、材料编号），这也是官方标注样例
实际用到的两个字段。

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_annotation_scale.py
"""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
DEV = data_pack() / "03_公开开发集"
WORK = ROOT / ".m6_check" / "annotation_scale"

MODEL_TARGET = ("提取指定材料中的型号完整文本行，包含字段名。不可读时value=null，"
                "框选该行或其遮挡区域。")
MATERIAL_TARGET = ("提取指定材料中的材料编号完整文本行，包含字段名。不可读时value=null，"
                   "框选该行或其遮挡区域。")
MATERIAL_NO = re.compile(r"^QLAB-\d{6}$")

CASES, FAILS = [], []


def check(name: str, ok: bool, detail: str = "") -> None:
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def rows(path: Path) -> list[dict]:
    with io.open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (area_a + area_b - inter)


def build_targets(gold: list[dict]) -> list[dict]:
    """One target per (unit, material, field), picking the fact annotate would pick."""
    targets = []
    for unit in gold:
        per_key: dict[tuple, dict] = {}
        for ev in unit.get("evidence") or []:
            for fact in ev.get("visible_facts") or []:
                text = str(fact.get("text") or "").strip()
                if text.startswith("型号："):
                    field, template = "label.model", MODEL_TARGET
                elif text.startswith("材料编号："):
                    field, template = "label.material_no", MATERIAL_TARGET
                else:
                    continue
                if not fact.get("bbox"):
                    continue
                key = (ev["material_id"], field)
                candidate = {
                    "field": field,
                    "material_id": ev["material_id"],
                    "page_index": ev.get("page_index", 1),
                    "template": template,
                    "value": text,
                    "readable": bool(fact.get("readable")),
                    "bbox": fact["bbox"],
                }
                # readable fact wins, mirroring the annotate pick order
                if key not in per_key or (candidate["readable"] and not per_key[key]["readable"]):
                    per_key[key] = candidate
        for (_, field), fact in sorted(per_key.items()):
            status = "value"
            value = fact["value"]
            if not fact["readable"]:
                status, value = "unreadable", None
            elif field == "label.material_no":
                printed = fact["value"].split("：", 1)[-1].strip()
                if not MATERIAL_NO.match(printed):
                    status = "invalid_value"
            targets.append({
                "annotation_id": (f"scale-{unit['audit_unit_id'][-8:]}-"
                                  f"{fact['material_id'][-6:]}-{field.split('.')[-1]}"),
                "audit_unit_id": unit["audit_unit_id"],
                "material_id": fact["material_id"],
                "page_index": fact["page_index"],
                "target": fact["template"],
                "value_type": "string_or_null",
                "normalization": "unicode_nfkc_strip",
                "bbox_format": "normalized_xyxy",
                # local expectations, never fed to annotate
                "_rule": f"{unit['rule_id']}@{unit['rule_version']}",
                "_expected_value": value,
                "_expected_status": status,
                "_expected_label": unit["label"],
                "_expected_bbox": fact["bbox"],
                "_bbox_iou_min": 0.5,
            })
    return targets


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    gold = rows(DEV / "references" / "audit_gold.jsonl")
    targets = build_targets(gold)
    check("能从官方 gold 反推出标注目标", len(targets) >= 40, f"targets={len(targets)}")

    sent = [{k: v for k, v in t.items() if not k.startswith("_")} for t in targets]
    tpath = WORK / "targets.jsonl"
    tpath.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in sent), encoding="utf-8")

    out = WORK / "predictions.jsonl"
    env = dict(os.environ)
    env["O2_MATERIALS_DIR"] = str(DEV / "inputs")
    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["runtime"]["cache"] = {"enabled": True, "dir": "../.cache"}
    cfg = WORK / "scale.config.json"
    cfg.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    proc = subprocess.run([PY, "app.py", "annotate",
                           "--input", str(DEV / "inputs" / "audit_inputs.jsonl"),
                           "--targets", str(tpath),
                           "--artifacts", str(ROOT / ".m4_check" / "v1"),
                           "--out", str(out)],
                          cwd=ROOT, capture_output=True, text=True, env=env)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    check("annotate 全量跑通", proc.returncode == 0 and payload.get("failures") == 0,
          f"rows={payload.get('rows')} failures={payload.get('failures')}")
    if proc.returncode != 0:
        print(proc.stdout[-2000:], proc.stderr[-2000:])
        return 1

    got = {row["annotation_id"]: row for row in rows(out)}
    fields = {"value": 0, "status": 0, "label": 0, "identity": 0, "bbox": 0}
    misses = []
    for target in targets:
        row = got.get(target["annotation_id"])
        if row is None:
            misses.append((target["_rule"], target["annotation_id"], "no row"))
            continue
        problems = []
        if row["value"] != target["_expected_value"]:
            fields["value"] += 1
            problems.append(f"value {row['value']!r} != {target['_expected_value']!r}")
        if row["status"] != target["_expected_status"]:
            fields["status"] += 1
            problems.append(f"status {row['status']} != {target['_expected_status']}")
        if row["label"] != target["_expected_label"]:
            fields["label"] += 1
            problems.append(f"label {row['label']} != {target['_expected_label']}")
        if (row["audit_unit_id"], row["material_id"], row["page_index"]) != (
                target["audit_unit_id"], target["material_id"], target["page_index"]):
            fields["identity"] += 1
            problems.append("identity changed")
        score = iou(row["bbox"], target["_expected_bbox"])
        if score < target["_bbox_iou_min"]:
            fields["bbox"] += 1
            problems.append(f"iou {score:.3f} < 0.5")
        if problems:
            misses.append((target["_rule"], target["annotation_id"], "; ".join(problems)))

    total = len(targets)
    exact = total - len(misses)
    check("每个目标都回传了记录", len(got) == total, f"{len(got)}/{total}")
    check("value 全对", fields["value"] == 0, f"错 {fields['value']} 条")
    check("status 全对", fields["status"] == 0, f"错 {fields['status']} 条")
    check("label 与官方 gold 一致", fields["label"] == 0, f"错 {fields['label']} 条")
    check("标识原样回传", fields["identity"] == 0, f"错 {fields['identity']} 条")
    check("IoU≥0.5 且六项全对", exact / total >= 0.95,
          f"{exact}/{total} = {exact / total:.4f}；bbox 未达标 {fields['bbox']} 条")

    by_rule: dict[str, list] = {}
    for rule, aid, why in misses:
        by_rule.setdefault(rule, []).append(f"{aid}: {why}")
    report = {
        "targets": total,
        "exact": exact,
        "rate": round(exact / total, 4),
        "field_errors": fields,
        "failures_by_rule": {k: v[:5] for k, v in sorted(by_rule.items())},
        "note": "真值来自官方 audit_gold.jsonl 的 visible_facts（原文/可读性/bbox），未自造",
    }
    (WORK / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")

    print(f"\n标注规模化：{exact}/{total} 六项全对（{exact / total:.2%}）")
    for rule, items in sorted(by_rule.items()):
        for line in items[:3]:
            print(f"  [{rule}] {line}")
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
