"""M6-② 源码基线：本机没有 git，用 sha256 清单替代 diff 依据。

A-REUSE-02 要求“声明的手工修改次数与实际 diff 一致”。没有 git 时，同样可以
拿出可核对的东西：对每个源码/配置/Spec 文件记一条 sha256，之后任何改动都能
用 `--compare` 精确列出“新增/删除/修改”了哪些文件、改了几个。

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_baseline.py            # 建立/更新基线
  .\\.venv\\Scripts\\python.exe scripts/m6_baseline.py --compare  # 与基线比对
"""

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "baseline"
MANIFEST = BASELINE / "source_manifest.csv"
INCLUDE = ["app.py", "core", "service", "plugins", "web", "scripts", "specs",
           "configs", "schemas", "docs", "ledger"]
EXCLUDE_PARTS = {".venv", "__pycache__", ".cache", "data", ".m1_check", ".m2_check",
                 ".m3_check", ".m4_check", ".m5_check", ".git"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def walk() -> dict:
    files = {}
    for item in INCLUDE:
        path = ROOT / item
        if path.is_file():
            files[str(path.relative_to(ROOT)).replace("\\", "/")] = path
        elif path.is_dir():
            for file in sorted(path.rglob("*")):
                if not file.is_file():
                    continue
                relative = file.relative_to(ROOT)
                if EXCLUDE_PARTS & set(relative.parts):
                    continue
                if file.suffix in (".pyc", ".log"):
                    continue
                files[str(relative).replace("\\", "/")] = file
    return files


def build() -> int:
    files = walk()
    BASELINE.mkdir(exist_ok=True)
    with MANIFEST.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["path", "bytes", "sha256"])
        for relative, path in files.items():
            writer.writerow([relative, path.stat().st_size, sha256(path)])
    summary = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "files": len(files),
               "bytes": sum(path.stat().st_size for path in files.values()),
               "manifest": str(MANIFEST.relative_to(ROOT)).replace("\\", "/"),
               "note": "本机未安装 git；这份清单就是 diff 依据，改动数=与清单不同的文件数"}
    (BASELINE / "baseline_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"基线：{len(files)} 个文件，{summary['bytes'] / 1024:.1f} KB → {MANIFEST}")
    return 0


def compare() -> int:
    if not MANIFEST.exists():
        print("还没有基线，先运行不带 --compare 的命令")
        return 2
    recorded = {}
    with MANIFEST.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            recorded[row["path"]] = row["sha256"]
    current = {relative: sha256(path) for relative, path in walk().items()}
    added = sorted(set(current) - set(recorded))
    removed = sorted(set(recorded) - set(current))
    changed = sorted(path for path in set(current) & set(recorded) if current[path] != recorded[path])
    print(f"新增 {len(added)} · 删除 {len(removed)} · 修改 {len(changed)}")
    for label, items in (("新增", added), ("删除", removed), ("修改", changed)):
        for item in items:
            print(f"  [{label}] {item}")
    report = {"added": added, "removed": removed, "changed": changed,
              "manual_change_count": len(added) + len(removed) + len(changed)}
    (BASELINE / "last_diff.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    return compare() if args.compare else build()


if __name__ == "__main__":
    raise SystemExit(main())
