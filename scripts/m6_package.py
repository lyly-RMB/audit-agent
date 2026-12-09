"""M6-② 交付目录：把散在 .m*_check 里的证据收拢成一份可交付的目录。

只复制、不重算：复制完逐文件比 sha256，任何一个字节不同就失败。这样评委
看到的 deliverables/ 与自检产物完全一致，不存在“打包时重新生成一份漂亮版”。

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_package.py
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deliverables"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


PLAN = [
    ("artifacts", ROOT / ".m4_check" / "v1", None),
    ("traces", ROOT / ".m3_check" / "pred_all.jsonl.trace.jsonl", "public_dev_traces.jsonl"),
    ("annotations", ROOT / ".m6_check" / "annotations" / "predictions.jsonl",
     "public_sample_annotations.jsonl"),
    ("annotations", ROOT / ".m6_check" / "annotations" / "official_report.json",
     "official_validator_report.json"),
    ("eval", ROOT / ".m3_check" / "pred_all.jsonl", "public_dev_predictions.jsonl"),
    ("eval", ROOT / ".m3_check" / "m3_report.json", "public_dev_regression.json"),
    ("eval", ROOT / ".m4_check" / "contrast" / "contrast_report.json", "contrast_report.json"),
    ("eval", ROOT / ".m6_check" / "clean" / "clean_env.json", "clean_env.json"),
    ("iteration", ROOT / "iteration", None),
    ("resource", ROOT / "resource_report.json", "resource_report.json"),
    ("resource", ROOT / ".m4_check" / "build_resources.json", "build_resources.json"),
    ("resource", ROOT / ".m4_check" / "infer_resources.json", "infer_resources.json"),
    ("ledger", ROOT / "ledger" / "60_build_ledger.csv", "60_build_ledger.csv"),
    ("ledger", ROOT / "ledger" / "ledger_summary.json", "ledger_summary.json"),
    ("quality", ROOT / ".m6_check" / "rule_audit.json", "rule_audit.json"),
    ("quality", ROOT / ".m6_check" / "field_inventory.json", "field_inventory.json"),
    ("quality", ROOT / ".m6_check" / "rule_smoke.json", "rule_smoke.json"),
    ("quality", ROOT / ".m6_check" / "quality_audit.json", "quality_audit.json"),
    ("quality", ROOT / ".m6_check" / "annotation_scale" / "report.json", "annotation_scale.json"),
    ("quality", ROOT / "docs" / "M6_quality.md", "M6_quality.md"),
    ("quality", ROOT / "docs" / "M6_rule_review.md", "M6_rule_review.md"),
    ("quality", ROOT / ".m6_check" / "rule_review_dump.md", "rule_review_dump.md"),
]


def copy(source: Path, target: Path) -> list:
    copied = []
    if not source.exists():
        return copied
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
        for file in sorted(target.rglob("*")):
            if file.is_file():
                copied.append((file, source / file.relative_to(target)))
    else:
        shutil.copy2(source, target)
        copied.append((target, source))
    return copied


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    manifest = []
    for group, source, name in PLAN:
        if source.is_dir():
            target = OUT / group
        else:
            target = OUT / group / (name or source.name)
        copied = copy(source, target)
        if not copied:
            print(f"[SKIP] {source} 不存在")
            continue
        base = OUT / group
        for file, original in copied:
            manifest.append({
                "group": group,
                "path": str(file.relative_to(OUT)).replace("\\", "/"),
                "source": str(original.relative_to(ROOT)).replace("\\", "/"),
                "bytes": file.stat().st_size,
                "sha256": sha256(file),
                "sha256_matches_source": sha256(file) == sha256(original),
            })

    check("打包后每个文件与来源 sha256 一致",
          all(item["sha256_matches_source"] for item in manifest),
          f"mismatch={[item['path'] for item in manifest if not item['sha256_matches_source']]}")
    check("交付目录含 62 条产物",
          (OUT / "artifacts" / "artifact_manifest.json").exists()
          and len(json.loads((OUT / "artifacts" / "artifact_manifest.json")
                             .read_text(encoding="utf-8"))["entries"]) == 62, "")
    check("交付目录含公开集轨迹",
          (OUT / "traces" / "public_dev_traces.jsonl").exists()
          and len((OUT / "traces" / "public_dev_traces.jsonl").read_text(encoding="utf-8")
                  .strip().splitlines()) == 64, "")
    check("交付目录含标注输出与官方校验报告",
          (OUT / "annotations" / "public_sample_annotations.jsonl").exists()
          and (OUT / "annotations" / "official_validator_report.json").exists(), "")
    check("交付目录含迭代留档（baseline / candidate / gate）",
          (OUT / "iteration" / "report.md").exists()
          and (OUT / "iteration" / "gate_report.json").exists()
          and (OUT / "iteration" / "baseline" / "artifacts" / "artifact_manifest.json").exists()
          and (OUT / "iteration" / "candidate" / "artifacts" / "artifact_manifest.json").exists(), "")
    check("交付目录含资源报告与台账",
          (OUT / "resource" / "resource_report.json").exists()
          and (OUT / "ledger" / "60_build_ledger.csv").exists(), "")
    check("交付目录含规则质量证据（体检 / 字段清单 / 冒烟 / 分数账）",
          all((OUT / "quality" / name).exists() for name in
              ("rule_audit.json", "field_inventory.json", "rule_smoke.json",
               "quality_audit.json", "annotation_scale.json", "M6_quality.md",
               "M6_rule_review.md", "rule_review_dump.md")), "")

    bundle = {
        "schema_version": "1.0",
        "generated_from": "scripts/m6_package.py（只复制，不重算）",
        "files": manifest,
        "counts": {
            group: sum(1 for item in manifest if item["group"] == group)
            for group in sorted({item["group"] for item in manifest})},
        "total_bytes": sum(item["bytes"] for item in manifest),
    }
    (OUT / "MANIFEST.json").write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\n交付目录：{OUT}（{len(manifest)} 个文件，"
          f"{bundle['total_bytes'] / 1024 / 1024:.2f} MB）")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
