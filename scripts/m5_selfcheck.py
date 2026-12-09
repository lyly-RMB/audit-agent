"""M5 总自检：把四条验收线串成一条命令。

每条线都是独立脚本，都通过真实子进程跑真实产物；这里只负责按顺序执行、
汇总通过/失败，并在任一失败时以非零码退出。
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
SUITES = [
    ("M5-① 结论插件 + 版本比较", "scripts/m5_conclusion_tests.py"),
    ("M5-② 证据插件", "scripts/m5_evidence_tests.py"),
    ("M5-③ 插件框架", "scripts/m5_framework_tests.py"),
    ("M5-④ Web 五视图 + 16 项操作", "scripts/m5_web_tests.py"),
]


def main() -> int:
    failures = []
    for title, script in SUITES:
        proc = subprocess.run([PY, script], cwd=ROOT, capture_output=True, text=True)
        tail = [line for line in proc.stdout.strip().splitlines() if line.strip()][-1:]
        print(f"[{'PASS' if proc.returncode == 0 else 'FAIL'}] {title} -> {tail[0] if tail else ''}")
        if proc.returncode != 0:
            failures.append(script)
            print((proc.stdout or proc.stderr)[-1200:])
    print(f"\nM5 自检：{len(SUITES) - len(failures)}/{len(SUITES)} 条验收线通过")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
