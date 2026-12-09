# -*- coding: utf-8 -*-
"""打包 O2 建设与评估产物包：只收成品与可复现代码，剔除中间检查产物。"""
import zipfile
from pathlib import Path

ROOT = Path(r"C:\Users\Administrator\Desktop\o2-audit-agent")
OUT = Path(r"C:\Users\Administrator\Desktop\O2_建设与评估产物包_艾枫欧队.zip")

ROOT_FILES = [
    "提交说明_包内导读.md",
    "README.md",
    "方案报告_O2_AI商品审核官.pdf",
    "AI协作记录_O2.docx",
    "演示视频_O2_AI商品审核官.mp4",
    "app.py", "run.sh", "Dockerfile", "requirements.lock",
    "resource_report.json", ".gitignore",
]
DIRS = ["core", "specs", "configs", "schemas", "plugins", "service",
        "web", "docs", "scripts", "baseline", "ledger",
        "deliverables", "iteration", "demo"]
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".ipynb_checkpoints"}
SKIP_SUFFIX = {".pyc", ".pyo", ".log"}
# demo 下的原始录像属中间产物，成片已在根目录
SKIP_FILES = {"demo/cli_raw.mp4", "demo/web_cast.mp4", "demo/ai_segB.mp4"}
# 录屏用的浏览器 profile 与一次性探针脚本，均不入包
SKIP_PREFIX = ("demo/edge_profile", "scripts/probe_")

if OUT.exists():
    OUT.unlink()

n = 0
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for name in ROOT_FILES:
        p = ROOT / name
        if not p.is_file():
            print(f"!! 缺失 {name}")
            continue
        z.write(p, name)
        n += 1
    for d in DIRS:
        base = ROOT / d
        if not base.is_dir():
            print(f"!! 缺失目录 {d}")
            continue
        for f in base.rglob("*"):
            if not f.is_file():
                continue
            rel = f.relative_to(ROOT).as_posix()
            if rel in SKIP_FILES or rel.startswith(SKIP_PREFIX):
                continue
            if any(part in SKIP_DIRS for part in f.relative_to(ROOT).parts):
                continue
            if f.suffix.lower() in SKIP_SUFFIX:
                continue
            z.write(f, rel)
            n += 1

print(f"files={n}")
print(f"size={OUT.stat().st_size/1024/1024:.2f} MB")
