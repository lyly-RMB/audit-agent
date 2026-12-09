"""M6-④ 候选激活闭环：iterate 的 candidate 经界面激活后，新推理真的绑定它。

M5 时“候选激活”只接受 builds/<id>；M6 把 iterate 产出的 candidate 目录也登记成
可选版本，本脚本验证：同一批审核单元，换成 candidate 版本后反馈集变好、保护集
不退化，且审核记录里记录的 build_id 就是 candidate。
"""

import json
import shutil
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEV = data_pack() / "03_公开开发集"
WORK = ROOT / ".m6_check" / "web"
DB = WORK / "app.db"
CASES, FAILS = [], []


def check(name, ok, detail=""):
    CASES.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


class Client:
    def __init__(self, base):
        self.base = base

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=240) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except json.JSONDecodeError:
                return exc.code, {}


def boot(db_path):
    from web import ops, server
    ops.DATA = WORK / "data"
    ops.BUILD_ROOT = ops.DATA / "builds"
    ops.AUDIT_ROOT = ops.DATA / "audits"
    ops.EXPORT_ROOT = ops.DATA / "exports"
    for path in (ops.BUILD_ROOT, ops.AUDIT_ROOT, ops.EXPORT_ROOT):
        path.mkdir(parents=True, exist_ok=True)
    httpd, store = server.create_server(db_path, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, store, Client(f"http://127.0.0.1:{httpd.server_address[1]}")


def main() -> int:
    if not (ROOT / "iteration" / "candidate" / "artifacts").exists():
        raise SystemExit("先跑 scripts/m6_iteration.py")
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    httpd, store, client = boot(DB)
    gold = {row["audit_unit_id"]: row for row in rows(DEV / "references" / "audit_gold.jsonl")}
    b001_30 = {uid for uid, row in gold.items()
               if row["rule_id"] == "B001" and row["rule_version"] == "3.0"}

    # 1. baseline 作为活动版本 → 审核
    status, base_version = client.call(
        "POST", "/api/versions/activate", {"path": str(ROOT / "iteration" / "baseline")})
    check("baseline 目录可直接激活", status == 200 and base_version.get("version_id")
          and base_version.get("entries") == 62,
          f"version={base_version.get('version_id')} entries={base_version.get('entries')}")
    status, audit_base = client.call("POST", "/api/audits", {})
    check("baseline 审核完成", audit_base.get("units") == 64, f"units={audit_base.get('units')}")

    # 2. candidate 作为活动版本 → 审核
    status, cand_version = client.call(
        "POST", "/api/versions/activate", {"path": str(ROOT / "iteration" / "candidate")})
    check("candidate 目录可直接激活", status == 200 and cand_version.get("version_id")
          and cand_version.get("entries") == 62,
          f"version={cand_version.get('version_id')} entries={cand_version.get('entries')}")
    status, audit_cand = client.call("POST", "/api/audits", {})
    check("candidate 审核完成", audit_cand.get("units") == 64, f"units={audit_cand.get('units')}")
    check("P-TASK-13 新推理绑定候选版本",
          audit_cand.get("build_id") == cand_version.get("build_id"),
          f"audit.build_id={audit_cand.get('build_id')} candidate={cand_version.get('build_id')}")

    # 3. 反馈集是不是真的变好
    status, units_base = client.call("GET", f"/api/audits/{audit_base['audit_id']}/units")
    status, units_cand = client.call("GET", f"/api/audits/{audit_cand['audit_id']}/units")
    verdict = {row["audit_unit_id"]: row for row in units_base["units"]}
    correct_base = sum(1 for uid in b001_30
                       if verdict[uid]["execution_status"] == "completed"
                       and verdict[uid]["label"] == gold[uid]["label"]
                       and verdict[uid]["applicability"] == gold[uid]["applicability"])
    correct_cand = sum(1 for row in units_cand["units"] if row["audit_unit_id"] in b001_30
                       and row["execution_status"] == "completed"
                       and row["label"] == gold[row["audit_unit_id"]]["label"]
                       and row["applicability"] == gold[row["audit_unit_id"]]["applicability"])
    check("反馈集（B001@3.0）由 9/10 提升到 10/10",
          correct_base == 9 and correct_cand == 10,
          f"{correct_base}/10 -> {correct_cand}/10")

    status, compare = client.call("POST", "/api/compare", {
        "baseline_audit_id": audit_base["audit_id"],
        "candidate_audit_id": audit_cand["audit_id"]})
    check("P-TASK-09 比较器给出 fixed=1 / new_error=0",
          compare["counts"]["fixed"] == 1 and compare["counts"]["new_error"] == 0
          and not compare["new_execution_failure_ids"],
          f"counts={compare.get('counts')} new_failures={compare.get('new_execution_failure_ids')}")
    check("整体 accuracy 提升", audit_cand["metrics"]["accuracy"] > audit_base["metrics"]["accuracy"],
          f"{audit_base['metrics']['accuracy']} -> {audit_cand['metrics']['accuracy']}")

    # 4. 坏路径要明确报错
    status, bad = client.call("POST", "/api/versions/activate", {"path": str(WORK)})
    check("P-UX-03 无产物目录报 candidate_missing_manifest",
          bad.get("error_code") == "candidate_missing_manifest",
          f"code={bad.get('error_code')}")

    # 5. 版本历史里同时留着 baseline 与 candidate
    status, versions = client.call("GET", "/api/versions")
    ids = [row["id"] for row in versions["history"]]
    check("baseline 与 candidate 同时留痕",
          base_version["version_id"] in ids and cand_version["version_id"] in ids,
          f"history={len(ids)}")

    # 6. B-ITER-04：评估、选择、活动指针一致 —— 未过门槛的候选不能被激活
    from core.official import artifact_hash
    status, gate_ok = client.call("GET", f"/api/versions/gate?build_id={cand_version['build_id']}")
    check("候选的门槛结论可查且为可晋升",
          gate_ok.get("gate") and gate_ok["gate"]["promotion_eligible"] is True
          and gate_ok["gate"]["feedback_set_accuracy"] == 1.0,
          f"gate={gate_ok.get('gate')}")
    check("通过门槛的激活响应携带门槛结论", cand_version.get("gate", {}).get("promotion_eligible") is True,
          f"gate={cand_version.get('gate')}")

    blocked_dir = WORK / "blocked_candidate"
    shutil.copytree(ROOT / "iteration" / "candidate", blocked_dir)
    # a genuinely different artifact set (same content would share the real digest)
    (blocked_dir / "artifacts" / "_gate_test_marker.txt").write_text("blocked\n", encoding="utf-8")
    blocked_digest = artifact_hash.path_digest(blocked_dir / "artifacts")
    gate_dir = ROOT / "iteration" / "_test_blocked_gate"
    gate_dir.mkdir(exist_ok=True)
    (gate_dir / "gate_report.json").write_text(json.dumps({
        "candidate_digest": blocked_digest, "promotion_eligible": False,
        "repair_set": {"units": 10, "baseline_accuracy": 0.9, "candidate_accuracy": 0.9},
        "protected_set": {"units": 54, "baseline_accuracy": 0.98, "candidate_accuracy": 0.96},
        "new_execution_failure_ids": ["u-x"]}), encoding="utf-8")
    try:
        status, before = client.call("GET", "/api/versions")
        active_before = next(r["id"] for r in before["history"] if r["active"])
        blocked_status, blocked = client.call("POST", "/api/versions/activate", {"path": str(blocked_dir)})
        status, after = client.call("GET", "/api/versions")
        active_after = next(r["id"] for r in after["history"] if r["active"])
        check("B-ITER-04 未过门槛的候选被拒绝激活",
              blocked_status == 409 and blocked.get("error_code") == "promotion_gate_failed"
              and blocked["gate"]["promotion_eligible"] is False
              and blocked["gate"]["new_execution_failures"] == 1,
              f"status={blocked_status} {blocked.get('error_code')} gate={blocked.get('gate')}")
        check("B-ITER-04 拒绝时活动指针不动", active_after == active_before,
              f"before={active_before} after={active_after}")
        blocked_events = [e for e in client.call("GET", "/api/events")[1]["events"]
                          if e["kind"] == "version_activate_blocked"]
        check("B-ITER-04 拒绝有事件留痕", len(blocked_events) == 1
              and blocked_events[0]["object_id"] == blocked["build_id"],
              f"events={len(blocked_events)}")
        status, forced = client.call("POST", "/api/versions/activate",
                                     {"build_id": blocked["build_id"], "force": True})
        check("显式强制可激活且标记 forced",
              status == 200 and forced.get("forced") is True
              and forced.get("gate", {}).get("promotion_eligible") is False,
              f"status={status} forced={forced.get('forced')}")
    finally:
        shutil.rmtree(blocked_dir, ignore_errors=True)
        shutil.rmtree(gate_dir, ignore_errors=True)

    httpd.shutdown()
    httpd.server_close()
    store.close()
    print(f"\n{sum(CASES)}/{len(CASES)} passed")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
