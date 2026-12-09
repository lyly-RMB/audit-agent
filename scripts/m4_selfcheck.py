"""M4 self-check: the five exit criteria of 03 §M4, as assertions.

  1  incremental rebuild: >=1 rule rebuilt, >=1 reused, impact list == closure
  2  a wrong teacher proposal is rejected *and* cites the rule text
  3  the candidate never overwrites the baseline
  4  rollback restores the original hash
  5  contrast self-score >= 90%

It also runs the resource metering end to end (build + infer) and writes the
repo-level resource_report.json required by 02 §10.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.official import artifact_hash  # noqa: E402

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m4_check"
DEV_INPUTS = data_pack() / "03_公开开发集" / "inputs" / "audit_inputs.jsonl"

CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def run_script(name) -> int:
    proc = subprocess.run([PY, str(ROOT / "scripts" / name)], cwd=ROOT,
                          capture_output=True, text=True)
    tail = "\n".join(line for line in proc.stdout.splitlines()[-4:])
    print(f"--- {name} (exit {proc.returncode})\n{tail}")
    return proc.returncode


def run_app(args, env=None):
    import os
    proc = subprocess.run([PY, "app.py"] + args, cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    return proc.returncode, payload, proc.stderr


def main() -> int:
    started = time.monotonic()
    # 1 / 4 / closure  -------------------------------------------------------
    check("incremental + rollback acceptance", run_script("m4_incremental.py") == 0, "")
    report = json.loads((WORK / "v2" / "build_report.json").read_text(encoding="utf-8"))
    inc = report["incremental"]
    check("exit 1: one rule rebuilt", len(inc["rebuilt"]) >= 1, str(inc["rebuilt"]))
    check("exit 1: one rule reused", len(inc["reused"]) >= 1, f"{len(inc['reused'])} reused")
    check("exit 1: impact == closure", inc["affected_rules"] == inc["changed_nodes"],
          f"{inc['affected_rules']} vs {inc['changed_nodes']}")
    v1_ptr = json.loads((WORK / "v1" / "active_pointer.json").read_text(encoding="utf-8"))
    v3_ptr = json.loads((WORK / "v3" / "active_pointer.json").read_text(encoding="utf-8"))
    check("exit 4: rollback restores the hash",
          [e["sha256"] for e in v1_ptr["entries"]] == [e["sha256"] for e in v3_ptr["entries"]]
          and v1_ptr["graph_digest"] == v3_ptr["graph_digest"],
          f"{len(v1_ptr['entries'])} pointer entries + graph digest")

    # 2 / 3 ------------------------------------------------------------------
    check("iterate adjudicator acceptance", run_script("m4_iterate.py") == 0, "")
    it_report = json.loads((WORK / "it_candidate" / "iteration_report.json").read_text(encoding="utf-8"))
    rejected = [d for d in it_report["decisions"] if d["decision"] == "reject"]
    check("exit 2: wrong suggestion rejected", bool(rejected), "")
    rule_text = (WORK / "it_base" / "rules" / "B001" / "3.0" / "rule_text.md").read_text(encoding="utf-8")
    check("exit 2: rejection quotes the rule",
          all(d["rule_citations"] and d["rule_citations"][0] in rule_text for d in rejected), "")
    check("exit 3: baseline not overwritten",
          it_report["base_artifact_sha256"] == artifact_hash.path_digest(WORK / "it_base"),
          it_report["base_artifact_sha256"][:10])

    # 5 ----------------------------------------------------------------------
    check("contrast generator >= 90%", run_script("contrast_gen.py") == 0, "")
    contrast = json.loads((WORK / "contrast" / "contrast_report.json").read_text(encoding="utf-8"))
    check("exit 5: contrast self-score >= 0.90", contrast["full_accuracy"] >= 0.90,
          f"{contrast['correct']}/{contrast['cases']} = {contrast['full_accuracy']}")

    # resource metering ------------------------------------------------------
    code, build, err = run_app(["build", "--rules", str(WORK / "all_rules.jsonl"),
                                "--config", str(ROOT / "configs" / "config.json"),
                                "--out", str(WORK / "final_artifacts"),
                                "--resource-report", str(WORK / "build_resources.json")])
    check("build with metering", code == 0, err[-100:])
    # metering must observe real extraction, so run this batch cache-free
    meter_config = ROOT / "configs" / "m4_meter.config.json"
    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["runtime"]["cache"]["enabled"] = False
    meter_config.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    code, infer, err = run_app(["infer", "--input", str(DEV_INPUTS),
                                "--artifacts", str(WORK / "final_artifacts"),
                                "--out", str(WORK / "final_predictions.jsonl"),
                                "--config", str(meter_config),
                                "--resource-report", str(WORK / "infer_resources.json")],
                               env={"O2_MATERIALS_DIR": str(DEV_INPUTS.parent)})
    check("infer with metering", code == 0, err[-100:])
    infer_res = json.loads((WORK / "infer_resources.json").read_text(encoding="utf-8"))
    check("metering counts extractor runs", infer_res["calls"]["extractor_total"] > 0,
          str(infer_res["calls"]["extractor_total"]))
    check("metering reports zero model calls honestly",
          infer_res["calls"]["model_total"] == 0, str(infer_res["calls"]["model_total"]))
    check("metering uses a monotonic clock", isinstance(infer_res["monotonic_seconds"], (int, float)),
          str(infer_res["monotonic_seconds"]))
    check("metering names the price version",
          infer_res["price_version"] == "price-2026.11", str(infer_res["price_version"]))
    check("unknown price stays null", infer_res["price_table_units"] is None,
          str(infer_res["price_table_units"]))

    build_res = json.loads((WORK / "build_resources.json").read_text(encoding="utf-8"))
    report_root = {
        "schema_version": "1.3.1",
        "generated_by": "scripts/m4_selfcheck.py",
        "price_version": infer_res["price_version"],
        "batches": {
            "build": {k: build_res[k] for k in ("monotonic_seconds", "calls", "price_version")},
            "infer": {k: infer_res[k] for k in ("monotonic_seconds", "calls", "price_version",
                                                "cache", "units")},
        },
        "unmeasured": build_res.get("unmeasured", 0) + infer_res.get("unmeasured", 0),
        "notes": ["本地 OCR/几何全部离线，模型调用数为 0",
                  "未配置单价时 price_table_units 与 cost_units 一律为 null，不估算"],
    }
    (ROOT / "resource_report.json").write_text(
        json.dumps(report_root, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    elapsed = round(time.monotonic() - started, 1)
    summary = {"cases": len(CASES), "passed": sum(CASES), "failed": len(FAILS), "seconds": elapsed}
    print(json.dumps(summary, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
