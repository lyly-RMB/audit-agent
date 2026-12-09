"""M5-③ acceptance: plugin framework (L-FUNC-13~15, L-STRUCT-01~04).

The suite is driven through the real runner (separate processes), with probe
plugins standing in for misbehaving submissions: crash, hang, mutation, and a
counter that proves "disabled means zero calls".
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m5_check" / "framework"
DEV = data_pack() / "03_公开开发集"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def file_sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main() -> int:
    from plugins import suite
    WORK.mkdir(parents=True, exist_ok=True)
    inputs = rows(DEV / "inputs" / "audit_inputs.jsonl")
    predictions = rows(ROOT / ".m3_check" / "pred_all.jsonl")
    gold = rows(DEV / "references" / "audit_gold.jsonl")

    # L-FUNC-15 setup: a probe manifest with the counter plugin, toggled off/on
    manifest_all = WORK / "plugins_all.json"
    manifest_off = WORK / "plugins_off.json"
    probe_entry = {"plugin_id": "probe_counter", "entry": "plugins.probes.counter:evaluate",
                   "plugin_version": "0.0.1", "purpose": "call counter", "enabled": True}
    real = json.loads((ROOT / "configs" / "plugins.json").read_text(encoding="utf-8"))
    manifest_all.write_text(json.dumps({**real, "plugins": real["plugins"] + [probe_entry]},
                                       ensure_ascii=False), encoding="utf-8")
    manifest_off.write_text(json.dumps({**real, "plugins": real["plugins"] + [
        {**probe_entry, "enabled": False}]}, ensure_ascii=False), encoding="utf-8")

    # --- real plugins, one report each --------------------------------------
    got = suite.run_suite(inputs, predictions, gold,
                          context={"materials_root": str(DEV / "inputs")})
    ids = [report["plugin_id"] for report in got["reports"]]
    check("both registered plugins run", ids == ["conclusion", "evidence"], str(ids))
    check("L-STRUCT-02 versions come from the manifest",
          all(report["plugin_version"] == "0.1.0"
              and report["input_schema_version"] == "1.3.1"
              for report in got["reports"]),
          str([(r["plugin_id"], r["plugin_version"], r["input_schema_version"])
               for r in got["reports"]]))

    # --- L-FUNC-15: disabled means zero calls --------------------------------
    log = WORK / "probe_calls.log"
    if log.exists():
        log.unlink()
    env = {**os.environ, "O2_PROBE_LOG": str(log)}
    previous = os.environ.get("O2_PROBE_LOG")
    os.environ["O2_PROBE_LOG"] = str(log)
    try:
        suite.run_suite(inputs, predictions, gold, config_path=manifest_off,
                        plugin_ids=["probe_counter", "conclusion"])
        off_calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        check("L-FUNC-15 disabled plugin is never launched", off_calls == [], str(off_calls))
        suite.run_suite(inputs, predictions, gold, config_path=manifest_all,
                        plugin_ids=["probe_counter", "conclusion"])
        on_calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        check("L-FUNC-15 enabled plugin is called exactly once", len(on_calls) == 1,
              str(len(on_calls)))
    finally:
        if previous is None:
            os.environ.pop("O2_PROBE_LOG", None)
        else:
            os.environ["O2_PROBE_LOG"] = previous

    # --- L-FUNC-13 crash / L-FUNC-14 timeout --------------------------------
    crash_manifest = WORK / "plugins_crash.json"
    crash_manifest.write_text(json.dumps({"schema_version": "1.3.1", "plugins": [
        {"plugin_id": "probe_boom", "entry": "plugins.probes.boom:evaluate",
         "plugin_version": "0.0.1", "enabled": True},
        {"plugin_id": "conclusion", "entry": "plugins.conclusion:evaluate",
         "plugin_version": "0.1.0", "enabled": True}]}, ensure_ascii=False), encoding="utf-8")
    got = suite.run_suite(inputs, predictions, gold, config_path=crash_manifest)
    boom = next((report for report in got["reports"] if report["plugin_id"] == "probe_boom"), None)
    check("L-FUNC-13 crash is recorded", boom is not None
          and any(err.get("code") == "plugin_failed" for err in boom.get("errors", [])),
          str(boom and boom.get("errors")))
    check("L-FUNC-13 healthy plugin still reports",
          any(report["plugin_id"] == "conclusion" for report in got["reports"]),
          str(got["called"]))

    hang_manifest = WORK / "plugins_hang.json"
    hang_manifest.write_text(json.dumps({"schema_version": "1.3.1", "plugins": [
        {"plugin_id": "probe_sleep", "entry": "plugins.probes.sleep:evaluate",
         "plugin_version": "0.0.1", "enabled": True}]}, ensure_ascii=False), encoding="utf-8")
    got = suite.run_suite(inputs, predictions, gold, config_path=hang_manifest, timeout=2)
    sleep_report = got["reports"][0] if got["reports"] else {}
    check("L-FUNC-14 timeout is recorded", any(err.get("code") == "plugin_timeout"
                                               for err in sleep_report.get("errors", [])),
          str(sleep_report.get("errors")))
    check("L-FUNC-14 timeout does not fake a label",
          not sleep_report.get("metrics"), str(sleep_report.get("metrics")))

    # --- L-STRUCT-03 read-only inputs ---------------------------------------
    inputs_path = WORK / "inputs.jsonl"
    outputs_path = WORK / "outputs.jsonl"
    refs_path = WORK / "refs.jsonl"
    inputs_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in inputs) + "\n",
                           encoding="utf-8")
    outputs_path.write_text("\n".join(json.dumps(r, ensure_ascii=False)
                                      for r in predictions[:5]) + "\n", encoding="utf-8")
    refs_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in gold) + "\n",
                         encoding="utf-8")
    before = {p: file_sha(p) for p in (inputs_path, outputs_path, refs_path)}
    mutate_manifest = WORK / "plugins_mutate.json"
    mutate_manifest.write_text(json.dumps({"schema_version": "1.3.1", "plugins": [
        {"plugin_id": "probe_mutate", "entry": "plugins.probes.mutate:evaluate",
         "plugin_version": "0.0.1", "enabled": True}]}, ensure_ascii=False), encoding="utf-8")
    got = suite.run_suite(inputs, predictions, gold, config_path=mutate_manifest)
    check("L-STRUCT-03 mutation is caught",
          any(err.get("code") == "plugin_failed" for err in got["reports"][0].get("errors", []))
          or any(f.get("code") == "plugin_errors" for f in got["failures"]),
          str(got["failures"]))
    after = {p: file_sha(p) for p in before}
    check("L-STRUCT-03 input files unchanged", before == after, "")

    # CLI path also proves file hashes stay put
    proc = subprocess.run([PY, "app.py", "evaluate", "--plugin", "conclusion",
                           "--inputs", str(inputs_path), "--outputs", str(outputs_path),
                           "--references", str(refs_path), "--out", str(WORK / "cli.json")],
                          cwd=ROOT, capture_output=True, text=True)
    payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    check("L-STRUCT-03 CLI reports inputs unchanged", payload.get("inputs_unchanged") is True,
          str(payload.get("inputs_unchanged")))

    # --- L-STRUCT-01 main flow untouched -------------------------------------
    flow = [ROOT / "app.py"] + sorted((ROOT / "service").glob("*.py"))
    flow_before = {path: file_sha(path) for path in flow}
    suite.run_suite(inputs, predictions, gold)
    flow_after = {path: file_sha(path) for path in flow}
    check("L-STRUCT-01 main flow files unchanged", flow_before == flow_after, "")
    sources = "\n".join((ROOT / "service" / name).read_text(encoding="utf-8")
                        for name in ("build.py", "infer.py", "annotate.py", "iterate.py"))
    check("L-STRUCT-01 plugins are not wired into the pipeline",
          "plugins" not in sources and "runner" not in sources, "")

    # --- L-STRUCT-04 labels never enter build/infer -------------------------
    check("L-STRUCT-04 build has no references argument",
          "references" not in (ROOT / "app.py").read_text(encoding="utf-8").split(
              "def build_parser")[1].split("sub.choices")[0], "")
    check("L-STRUCT-04 pipeline never reads references",
          not any(token in sources for token in ("reference_predictions", "audit_gold",
                                                 "references_path")), "")

    summary = {"cases": len(CASES), "passed": sum(CASES), "failed": len(FAILS)}
    print(json.dumps(summary, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
