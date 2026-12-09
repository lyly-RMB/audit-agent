"""M6-⑤ 10 条规则抽样重建（A-INCR-02 最后一条：不需要组织方手动改源码）。

从官方规则包取规则原文，10 条互不相同、跨规则族，在全新的空目录里各建一次，
然后与主产物（.m4_check/v1）比对目录 sha256：一致才说明重建是确定性的，
且没有人在中途补文件。

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_rebuild_sample.py
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m6_check" / "rebuild"
CANONICAL = ROOT / ".m4_check" / "v1"
PACK = data_pack()
# 覆盖十个规则族，避免只挑同族简单规则
SAMPLE = ["R001", "R007", "R012", "R018", "R024", "R029", "R035", "R041", "R047", "R055"]
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def pack_rows():
    rows = {}
    for name in ("基础规则版本.jsonl", "进阶规则60条.jsonl"):
        path = PACK / "01_规则包" / name
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rows[f"{row['rule_id']}@{row['version']}"] = row
    return rows


def main() -> int:
    if not CANONICAL.exists():
        raise SystemExit("缺少 .m4_check/v1，先跑 scripts/m4_selfcheck.py")
    manifest = json.loads((CANONICAL / "artifact_manifest.json").read_text(encoding="utf-8"))
    canonical = {f"{entry['rule_id']}@{entry['rule_version']}": entry["sha256"]
                 for entry in manifest["entries"]}
    rows = pack_rows()

    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    built, matched = 0, 0
    for index, rule_id in enumerate(SAMPLE, 1):
        key = f"{rule_id}@3.0"
        if key not in rows:
            check(f"{rule_id} 存在于官方规则包", False, "missing rule text")
            continue
        rule_dir = WORK / rule_id
        rule_dir.mkdir()
        rules_file = rule_dir / "rules.jsonl"
        rules_file.write_text(json.dumps(rows[key], ensure_ascii=False) + "\n", encoding="utf-8")
        proc = subprocess.run([PY, "app.py", "build", "--rules", str(rules_file),
                               "--config", str(ROOT / "configs" / "config.json"),
                               "--out", str(rule_dir / "artifacts")],
                              cwd=ROOT, capture_output=True, text=True)
        payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
        out_manifest = rule_dir / "artifacts" / "artifact_manifest.json"
        if proc.returncode == 0 and out_manifest.exists():
            entry = json.loads(out_manifest.read_text(encoding="utf-8"))["entries"][0]
            built += 1
            same = entry["sha256"] == canonical.get(key)
            matched += 1 if same else 0
            check(f"{rule_id} 空目录重建且与主产物同 hash", same,
                  f"{entry['sha256'][:12]} vs {str(canonical.get(key))[:12]}")
        else:
            check(f"{rule_id} 空目录重建", False,
                  f"rc={proc.returncode} stderr={proc.stderr[-120:]}")

    check("A-INCR-02 10 条全部重建成功", built == len(SAMPLE), f"built={built}/{len(SAMPLE)}")
    check("A-INCR-02 10 条与主产物 hash 全部一致", matched == len(SAMPLE),
          f"matched={matched}/{len(SAMPLE)}")
    print(f"\n10 条抽样重建：{matched}/{len(SAMPLE)} 与主产物同 hash")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
