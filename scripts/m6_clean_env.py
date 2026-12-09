"""M6-⑥ 干净环境复现：新建 venv → 按 requirements.lock 装依赖 → 五命令真跑。

只做“能不能从零跑起来”，不复用仓库里已有的 .venv：新环境里没有 rapidocr、
没有 onnxruntime、没有任何缓存，能跑通才算依赖锁定有效。

用法：
  .\\.venv\\Scripts\\python.exe scripts/m6_clean_env.py
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORK = ROOT / ".m6_check" / "clean"
VENV = WORK / "venv"
PY = str(VENV / "Scripts" / "python.exe")
DEV = data_pack() / "03_公开开发集"
SAMPLE = DEV / "标注样例"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def run(args, env=None, timeout=300):
    started = time.monotonic()
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, timeout=timeout)
    return proc, round(time.monotonic() - started, 2)


def main() -> int:
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    started = time.monotonic()

    proc, seconds = run([sys.executable, "-m", "venv", str(VENV)], timeout=180)
    check("新建空 venv", proc.returncode == 0 and Path(PY).exists(), f"{seconds}s")

    proc, seconds = run([PY, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                         "-r", str(ROOT / "requirements.lock")], timeout=900)
    check("按 requirements.lock 安装依赖", proc.returncode == 0,
          f"{seconds}s {proc.stderr[-160:]}")

    proc, _ = run([PY, "-c", "import rapidocr_onnxruntime, onnxruntime, jsonschema;"
                             "print('ok')"], timeout=120)
    check("干净环境能导入 OCR 依赖", proc.returncode == 0 and "ok" in proc.stdout,
          proc.stderr[-120:])

    artifacts = WORK / "artifacts"
    proc, seconds = run([PY, "app.py", "build", "--rules", str(ROOT / ".m3_check" / "all_rules.jsonl"),
                         "--config", str(ROOT / "configs" / "config.json"),
                         "--out", str(artifacts)], timeout=300)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    check("五命令 build 在干净环境通过", proc.returncode == 0
          and payload.get("counts", {}).get("compiled") == 62,
          f"{seconds}s counts={payload.get('counts')}")

    from core.official import artifact_hash
    canonical = json.loads((ROOT / ".m4_check" / "v1" / "artifact_manifest.json")
                           .read_text(encoding="utf-8"))
    fresh = json.loads((artifacts / "artifact_manifest.json").read_text(encoding="utf-8"))
    same = {f"{e['rule_id']}@{e['rule_version']}": e["sha256"] for e in canonical["entries"]} == \
           {f"{e['rule_id']}@{e['rule_version']}": e["sha256"] for e in fresh["entries"]}
    check("干净环境产物与主产物逐条同 sha256", same,
          f"digest={artifact_hash.path_digest(artifacts)[:12]}")

    predictions = WORK / "predictions.jsonl"
    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["runtime"]["cache"] = {"enabled": False, "dir": "../.m6_check/clean/cache_disabled"}
    no_cache = WORK / "config_nocache.json"
    no_cache.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    proc, seconds = run([PY, "app.py", "infer", "--input", str(DEV / "inputs" / "audit_inputs.jsonl"),
                         "--artifacts", str(artifacts), "--out", str(predictions),
                         "--config", str(no_cache)],
                        env={"O2_MATERIALS_DIR": str(DEV / "inputs")}, timeout=600)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    check("五命令 infer 在干净环境通过（禁用缓存，无旧结论可用）",
          proc.returncode == 0 and payload.get("tasks") == 64
          and payload.get("errors") == 0
          and ("cache" not in payload or (payload.get("cache") or {}).get("hits") == 0),
          f"{seconds}s tasks={payload.get('tasks')} errors={payload.get('errors')} "
          f"cache={payload.get('cache')}")

    annotations = WORK / "annotations.jsonl"
    proc, _ = run([PY, "app.py", "annotate", "--input", str(SAMPLE / "inputs" / "tasks.jsonl"),
                   "--targets", str(SAMPLE / "inputs" / "targets.jsonl"),
                   "--artifacts", str(artifacts), "--out", str(annotations)], timeout=180)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    check("五命令 annotate 在干净环境通过", proc.returncode == 0 and payload.get("rows") == 3,
          f"rows={payload.get('rows')}")

    evaluate_out = WORK / "evaluate.json"
    proc, _ = run([PY, "app.py", "evaluate", "--plugin", "plugins.conclusion:evaluate",
                   "--inputs", str(DEV / "inputs" / "audit_inputs.jsonl"),
                   "--outputs", str(predictions),
                   "--references", str(DEV / "references" / "audit_gold.jsonl"),
                   "--out", str(evaluate_out)], timeout=180)
    report = json.loads(evaluate_out.read_text(encoding="utf-8")) if evaluate_out.exists() else {}
    check("五命令 evaluate 在干净环境通过",
          proc.returncode == 0 and report.get("plugin_id") == "conclusion"
          and "accuracy" in (report.get("metrics") or {}),
          f"metrics keys={list((report.get('metrics') or {}))[:6]}")

    summary = {"venv": str(VENV), "python": PY,
               "elapsed_seconds": round(time.monotonic() - started, 1),
               "artifacts_digest": artifact_hash.path_digest(artifacts),
               "canonical_digest": artifact_hash.path_digest(ROOT / ".m4_check" / "v1"),
               "cases": sum(CASES), "total": len(CASES)}
    (WORK / "clean_env.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")

    print(f"\n干净环境复现：{summary['cases']}/{summary['total']}，"
          f"耗时 {summary['elapsed_seconds']}s")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
