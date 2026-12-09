"""Contrast test generator (03 §M4): fact change / layout change / version change.

Three families, one expectation model:

  fact     same page, one *decisive* fact altered in metadata (申报型号), so the
           verdict must follow the fact  -> sensitivity probe
  layout   same facts, the page pixels are padded / shrunk, so the verdict must
           NOT move            -> decoration & geometry robustness
  version  same pixels, the rule version is swapped (B001 3.0 <-> 3.1): below
           100 mm the carrier clause itself changes, above it the verdict must
           be invariant to the version

Expected labels come from the public gold for the base unit (layout/fact) and
from gold + the version-anchor table in 04_规则实现文档 (version), never from
the new pixels. A mirrored page is excluded on purpose: mirrored glyphs are
unreadable, and "ambiguous" there would be correct, not a contrast failure.

Usage:  python scripts/contrast_gen.py [--work .m4_check/contrast]
Exit 1 when the self-scored 全对率 (label+applicability) is below 90%.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PKG = data_pack()
DEV = PKG / "03_公开开发集"
INPUTS = DEV / "inputs" / "audit_inputs.jsonl"
GOLD = DEV / "references" / "audit_gold.jsonl"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")

# 04 §版本对照锚点：B001 按包装最长边给出两版判定
B001_VERSION_ANCHORS = {
    (79, "3.0"): "pass", (79, "3.1"): "pass",
    (90, "3.0"): "pass", (90, "3.1"): "reject",
    (150, "3.0"): "pass", (150, "3.1"): "pass",
}


def run_app(args, env=None):
    proc = subprocess.run([PY, "app.py"] + args, cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})
    if proc.returncode != 0:
        raise SystemExit(f"{' '.join(args[:2])} failed: {proc.stdout}\n{proc.stderr}")
    return json.loads(proc.stdout)


def derive_image(src: Path, dst: Path, variant: str) -> None:
    from PIL import Image
    dst.parent.mkdir(parents=True, exist_ok=True)
    image = Image.open(src).convert("RGB")
    if variant == "pad":
        border = max(12, int(min(image.size) * 0.04))
        canvas = Image.new("RGB", (image.width + 2 * border, image.height + 2 * border), "white")
        canvas.paste(image, (border, border))
        image = canvas
    elif variant == "shrink":
        canvas = Image.new("RGB", image.size, "white")
        scaled = image.resize((int(image.width * 0.85), int(image.height * 0.85)))
        canvas.paste(scaled, ((image.width - scaled.width) // 2,
                             (image.height - scaled.height) // 2))
        image = canvas
    else:
        raise ValueError(variant)
    image.save(dst)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", default=str(ROOT / ".m4_check" / "contrast"))
    parser.add_argument("--artifacts", default=str(ROOT / ".m4_check" / "contrast_artifacts"))
    args = parser.parse_args()
    work, artifacts = Path(args.work), Path(args.artifacts)
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(artifacts, ignore_errors=True)
    (work / "assets").mkdir(parents=True)

    units = [json.loads(line) for line in INPUTS.read_text(encoding="utf-8").splitlines() if line.strip()]
    gold = {row["audit_unit_id"]: row
            for row in (json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip())}
    materials_root = DEV / "inputs"

    generated, expectations = [], {}

    def emit(unit, tag, expected_label, family):
        new = json.loads(json.dumps(unit))
        new["audit_unit_id"] = f"{unit['audit_unit_id']}-cx-{tag}"
        generated.append(new)
        expectations[new["audit_unit_id"]] = {"family": family, "label": expected_label,
                                             "base_unit": unit["audit_unit_id"], "tag": tag}
        return new

    # --- family B: layout ---------------------------------------------------
    eligible = [u for u in units
                if gold.get(u["audit_unit_id"], {}).get("applicability") == "applicable"
                and gold[u["audit_unit_id"]].get("label") in ("pass", "reject")]
    by_rule = {}
    for unit in eligible:
        by_rule.setdefault(unit["rule_id"], []).append(unit)
    picked = [unit for rule_units in by_rule.values() for unit in rule_units[:2]]
    variant_count = 0
    for unit in picked:
        for variant in ("pad", "shrink"):
            new = emit(unit, variant, gold[unit["audit_unit_id"]]["label"], "layout")
            for material in new["materials"]:
                src = materials_root / material["relative_path"]
                rel = f"assets/{new['audit_unit_id']}/{src.stem}-{variant}{src.suffix}"
                derive_image(src, work / rel, variant)
                material["relative_path"] = rel
                variant_count += 1

    # --- family A: fact ----------------------------------------------------
    fact_cases = []
    for unit in units:
        g = gold.get(unit["audit_unit_id"])
        if unit["rule_id"] != "B001" or not g or g.get("label") != "pass":
            continue
        if g.get("applicability") != "applicable":
            continue
        if unit["metadata"].get("package_longest_edge_mm") != 150:
            continue
        if unit["metadata"].get("declared_model") in (None, ""):
            continue
        fact_cases.append(unit)
    for unit in fact_cases[:2]:
        new = emit(unit, "fact", "reject", "fact")
        new["metadata"]["declared_model"] = "EDU-754"  # contradicts the printed 型号
        for material in new["materials"]:
            src = materials_root / material["relative_path"]
            rel = f"assets/{new['audit_unit_id']}/{src.stem}{src.suffix}"
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
            material["relative_path"] = rel

    # --- family C: version -------------------------------------------------
    for unit in units:
        if unit["rule_id"] != "B001":
            continue
        g = gold.get(unit["audit_unit_id"])
        if not g or g.get("applicability") != "applicable":
            continue
        edge = unit["metadata"].get("package_longest_edge_mm")
        current = str(unit["rule_version"])
        target = "3.1" if current == "3.0" else "3.0"
        if isinstance(edge, int) and edge >= 100:
            # Above both thresholds the carrier clause cannot move the verdict.
            expected = g["label"]
        else:
            anchor_source = B001_VERSION_ANCHORS.get((edge, current))
            anchor_target = B001_VERSION_ANCHORS.get((edge, target))
            if anchor_source is None or anchor_target is None or anchor_source != g["label"]:
                continue  # anchor does not describe this unit: no expectation available
            expected = anchor_target
        new = emit(unit, f"v{target.replace('.', '')}", expected, "version")
        new["rule_version"] = target
        for material in new["materials"]:
            src = materials_root / material["relative_path"]
            rel = f"assets/{new['audit_unit_id']}/{src.stem}{src.suffix}"
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
            material["relative_path"] = rel

    inputs_path = work / "contrast_inputs.jsonl"
    inputs_path.write_text("\n".join(json.dumps(u, ensure_ascii=False) for u in generated) + "\n",
                           encoding="utf-8")
    (work / "expected.json").write_text(json.dumps(expectations, ensure_ascii=False, indent=2),
                                        encoding="utf-8")

    # --- build once, infer everything -------------------------------------
    run_app(["build", "--rules", str(ROOT / ".m4_check" / "all_rules.jsonl"),
             "--config", str(ROOT / "configs" / "config.json"), "--out", str(artifacts)])
    pred_path = work / "contrast_predictions.jsonl"
    run_app(["infer", "--input", str(inputs_path), "--artifacts", str(artifacts),
             "--out", str(pred_path)], env={"O2_MATERIALS_DIR": str(work)})

    predictions = {}
    for line in pred_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            predictions[row["audit_unit_id"]] = row

    families, rows = {}, []
    for unit_id, expected in expectations.items():
        row = predictions.get(unit_id, {})
        actual = row.get("label")
        ok = actual == expected["label"] and row.get("applicability") != "unknown"
        family = families.setdefault(expected["family"], {"cases": 0, "correct": 0})
        family["cases"] += 1
        family["correct"] += int(ok)
        rows.append({"audit_unit_id": unit_id, "family": expected["family"],
                     "base_unit": expected["base_unit"], "tag": expected["tag"],
                     "expected": expected["label"], "actual": actual,
                     "applicability": row.get("applicability"), "ok": ok})

    total = len(rows)
    correct = sum(1 for row in rows if row["ok"])
    for family in families.values():
        family["rate"] = round(family["correct"] / family["cases"], 4) if family["cases"] else None
    report = {
        "cases": total,
        "correct": correct,
        "full_accuracy": round(correct / total, 4) if total else 0.0,
        "threshold": 0.90,
        "families": families,
        "failures": [row for row in rows if not row["ok"]],
        "artifacts": str(artifacts),
    }
    (work / "contrast_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("cases", "correct", "full_accuracy", "families")},
                     ensure_ascii=False, indent=2))
    if report["failures"]:
        print("failures:", json.dumps(report["failures"][:6], ensure_ascii=False, indent=2))
    return 0 if report["full_accuracy"] >= report["threshold"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
