"""M5-④ acceptance: web product (P-TASK-01~16, P-UX-01~04).

Every assertion goes through the real HTTP server (`web/server.py`), backed by
its own SQLite file under `.m5_check/web`, and every build/audit below is a real
child process. Nothing here calls the ops layer directly -- otherwise the router
could rot without anyone noticing.
"""

import json
import shutil
import sys
import threading
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORK = ROOT / ".m5_check" / "web"
DB = WORK / "app.db"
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


class Client:
    def __init__(self, base):
        self.base = base

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except json.JSONDecodeError:
                return exc.code, {}

    def raw(self, path):
        with urllib.request.urlopen(self.base + path, timeout=60) as response:
            return response.status, response.read().decode("utf-8")


def boot(db_path):
    from web import ops, server
    ops.DATA = WORK / "data"
    ops.BUILD_ROOT = ops.DATA / "builds"
    ops.AUDIT_ROOT = ops.DATA / "audits"
    ops.EXPORT_ROOT = ops.DATA / "exports"
    for path in (ops.BUILD_ROOT, ops.AUDIT_ROOT, ops.EXPORT_ROOT):
        path.mkdir(parents=True, exist_ok=True)
    httpd, store = server.create_server(db_path, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    return httpd, store, Client(base)


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "data").mkdir(parents=True, exist_ok=True)

    httpd, store, client = boot(DB)

    # ---- P-TASK-01 / 02 / 03: import, idempotence, bad-line location ----------
    status, payload = client.call("POST", "/api/rules/import", {})
    check("P-TASK-01 import all rules", payload.get("unique_rule_ids") == 61
          and payload.get("unique_records") == 62,
          f"records={payload.get('unique_records')} ids={payload.get('unique_rule_ids')}")
    status, listing = client.call("GET", "/api/rules")
    check("P-TASK-01 rules visible with version", listing.get("advanced") == 60
          and listing.get("base") == 2,
          f"advanced={listing.get('advanced')} base={listing.get('base')}")

    status, again = client.call("POST", "/api/rules/import", {})
    check("P-TASK-02 duplicate import is idempotent", again.get("imported") == 0
          and again.get("unique_records") == 62,
          f"imported={again.get('imported')} records={again.get('unique_records')}")

    bad = ('{"rule_id":"B001","version":"3.0","rule_text":"重复，不新增"}\n'
           '{"rule_id":"B001","version":"3.0"\n'
           '{"rule_id":"B001","version":"3.0","rule_text":"  "}\n')
    status, broken = client.call("POST", "/api/rules/import", {"content": bad})
    codes = {(e["line"], e["code"]) for e in broken.get("errors", [])}
    check("P-TASK-03 bad lines located by line and code",
          (2, "invalid_json") in codes and (3, "rule_text_missing") in codes and broken["ok"] is False,
          f"errors={sorted(codes)}")
    check("P-TASK-03 valid duplicate line is not counted twice",
          broken.get("imported") == 0 and broken.get("duplicates_ignored") == 1,
          f"imported={broken.get('imported')} duplicates={broken.get('duplicates_ignored')}")

    # ---- P-TASK-08: rule text traceability -----------------------------------
    status, trace = client.call(
        "GET", "/api/rules/B001/3.0/text?match=" + urllib.parse.quote("100 毫米"))
    check("P-TASK-08 rule text with quote", status == 200 and "100 毫米" in (trace.get("quote") or "")
          and len(trace.get("text_sha256") or "") == 64,
          f"quote={(trace.get('quote') or '')[:40]}")

    # ---- P-TASK-04: one task == one real process + artifacts -----------------
    status, single = client.call("POST", "/api/builds",
                                 {"kind": "single", "rule_id": "B001", "rule_version": "3.0"})
    artifacts = Path(single["artifacts"])
    manifest = artifacts / "artifact_manifest.json"
    check("P-TASK-04 single build maps to process and artifacts",
          single["status"] == "done" and isinstance(single["pid"], int)
          and manifest.exists() and (artifacts / "active_pointer.json").exists(),
          f"pid={single.get('pid')} status={single.get('status')}")

    # ---- full bundle, then P-TASK-13 activation ------------------------------
    status, bundle = client.call("POST", "/api/builds", {"kind": "bundle"})
    check("build bundle covers all imported rules", bundle["status"] == "done"
          and bundle["counts"]["built"] == 62,
          f"built={bundle.get('counts')}")

    status, version = client.call("POST", "/api/versions/activate", {"build_id": bundle["task_id"]})
    check("P-TASK-13 candidate activation", status == 200 and version.get("version_id")
          and len(version.get("pointer_sha256") or "") == 64 and version.get("entries") == 62,
          f"version={version.get('version_id')} entries={version.get('entries')}")

    # ---- P-TASK-05 / 06 / 11: batch counting, filtering, resume --------------
    status, batch = client.call("POST", "/api/builds", {"kind": "batch", "limit": 3})
    check("P-TASK-05 batch total is 60", batch["counts"]["total"] == 60,
          f"counts={batch.get('counts')}")
    status, interrupted = client.call("GET", f"/api/builds/{batch['task_id']}")
    check("P-TASK-05 batch exposes per-rule status",
          interrupted["counts"]["built"] + interrupted["counts"]["error"] == 3
          and interrupted["counts"]["pending"] == 57 and interrupted["status"] == "interrupted",
          f"status={interrupted['status']} counts={interrupted['counts']}")

    status, filtered = client.call("GET", f"/api/builds/{batch['task_id']}?error_code=build_failed")
    check("P-TASK-06 failure filter returns only that code",
          all(item["error_code"] == "build_failed" for item in filtered["items"]),
          f"items={len(filtered['items'])}")

    status, resumed = client.call("POST", f"/api/builds/{batch['task_id']}/resume", {})
    check("P-TASK-11 resume keeps finished work",
          resumed["status"] == "done" and resumed["remaining"] == 0
          and resumed["preserved"] == 3 and resumed["processed"] == 57,
          f"processed={resumed.get('processed')} preserved={resumed.get('preserved')}")

    # ---- P-TASK-10: retry is idempotent --------------------------------------
    status, retry1 = client.call("POST", f"/api/builds/{single['task_id']}/retry", {})
    status, retry2 = client.call("POST", f"/api/builds/{single['task_id']}/retry", {})
    status, state1 = client.call("GET", "/api/state")
    retry_builds = [b for b in state1["builds"]
                    if b["kind"] == "single" and b["id"] not in (single["task_id"],)]
    check("P-TASK-10 retry yields exactly one new task",
          retry1["task_id"] == retry2["task_id"] and retry2["deduplicated"] is True
          and len([b for b in retry_builds if b["id"] == retry1["task_id"]]) == 1
          and retry1["status"] == "built",
          f"first={retry1['task_id']} second={retry2['task_id']} dedup={retry2.get('deduplicated')}")

    # ---- P-TASK-07 / P-UX-02: audit + evidence location ----------------------
    status, audit = client.call("POST", "/api/audits", {"refs_path": str(DEV / "references" / "audit_gold.jsonl")})
    check("audit runs on the active version", audit.get("units") == 64
          and audit["labels"]["pass"] + audit["labels"]["reject"] + audit["labels"]["ambiguous"]
          == 64 - audit["errors"],
          f"units={audit.get('units')} labels={audit.get('labels')} errors={audit.get('errors')}")
    check("audit metrics come from the official metric", isinstance(audit["metrics"].get("accuracy"), float)
          and audit["metrics"]["accuracy"] > 0.9,
          f"metrics={audit.get('metrics')}")

    status, units = client.call("GET", f"/api/audits/{audit['audit_id']}/units")
    check("audit unit list exposes label and version", units["count"] == 64
          and all(u["artifact_version"] for u in units["units"]),
          f"count={units.get('count')}")

    target = next(u for u in units["units"] if u["execution_status"] == "completed")
    status, detail = client.call("GET", f"/api/audits/{audit['audit_id']}/units/{target['audit_unit_id']}")
    evidence = detail.get("evidence") or []
    check("P-TASK-07 evidence locates material, page and regions",
          status == 200 and evidence
          and all(e["material_relative_path"] and e["page_matches"] for e in evidence)
          and any(e["bbox_ready"] for e in evidence),
          f"evidence={len(evidence)} unit={target['audit_unit_id']}")
    check("P-UX-02 five explanations all present", all(detail["explanations"].values()),
          f"explanations={detail.get('explanations')}")

    # P-UX-02 region shown on the page itself: the cited material is served as an
    # image and only through the unit's own input record (never a request path)
    cited = next((e for e in evidence if e["material_relative_path"]), None)
    image_url = (f"/api/audits/{audit['audit_id']}/units/{target['audit_unit_id']}"
                 f"/materials/{cited['material_id']}") if cited else "/api/audits/x/units/y/materials/z"
    with urllib.request.urlopen(client.base + image_url, timeout=60) as response:
        image_bytes = response.read()
        image_type = response.headers.get("Content-Type")
    check("cited material renders as an image with a bbox to draw",
          cited is not None and image_bytes[:8] == b"\x89PNG\r\n\x1a\n" and image_type == "image/png"
          and detail.get("materials") and any(e["bbox_ready"] for e in evidence),
          f"bytes={len(image_bytes)} type={image_type} materials={len(detail.get('materials') or [])}")
    status, foreign = client.call("GET", f"/api/audits/{audit['audit_id']}/units/{target['audit_unit_id']}"
                                         "/materials/not-a-material-of-this-unit")
    check("a material outside the unit is not served", status == 404 and foreign.get("error_code") == "material_not_in_unit",
          f"status={status} {foreign}")

    # ---- P-TASK-12: export agrees with the backend ---------------------------
    status, export = client.call("GET", f"/api/audits/{audit['audit_id']}/export?format=jsonl")
    exported = rows(export["path"])
    status, units2 = client.call("GET", f"/api/audits/{audit['audit_id']}/units")
    check("P-TASK-12 export row count / ids / versions match",
          len(exported) == units2["count"] == export["rows"]
          and len({r["audit_unit_id"] for r in exported}) == export["unique_ids"] == 64
          and len(export["versions"]) == len({r["rule_id"] + "@" + r["rule_version"] for r in exported}),
          f"rows={export['rows']} ids={export['unique_ids']} versions={len(export['versions'])}")

    # ---- P-TASK-09: comparison uses the same comparator ----------------------
    # A second audit is bound to the same version, so nothing may change.
    status, audit2 = client.call("POST", "/api/audits", {"refs_path": str(DEV / "references" / "audit_gold.jsonl")})
    status, compare = client.call("POST", "/api/compare",
                                  {"baseline_audit_id": audit["audit_id"],
                                   "candidate_audit_id": audit2["audit_id"]})
    check("P-TASK-09 compare with identical audits has no deltas",
          compare["counts"]["fixed"] == 0 and compare["counts"]["new_error"] == 0
          and compare["counts"]["still_wrong"] + compare["counts"]["unchanged"] == 64,
          f"counts={compare.get('counts')}")

    # ---- P-TASK-14: rollback restores the first pointer ----------------------
    status, version2 = client.call("POST", "/api/versions/activate", {"build_id": bundle["task_id"]})
    status, rollback = client.call("POST", "/api/versions/rollback", {})
    check("P-TASK-14 rollback returns the earlier pointer hash",
          status == 200 and rollback["version_id"] == version["version_id"]
          and rollback["pointer_sha256"] == version["pointer_sha256"],
          f"rolled={rollback.get('version_id')} hash_ok={rollback.get('pointer_sha256') == version.get('pointer_sha256')}")

    # ---- P-TASK-15: plugin config, disabled means zero calls -----------------
    status, plugins = client.call("GET", "/api/plugins")
    ids = [p["plugin_id"] for p in plugins["plugins"]]
    check("plugin config lists both plugins", ids == ["conclusion", "evidence"], f"ids={ids}")

    status, run_all = client.call("POST", "/api/plugins/run", {"audit_id": audit["audit_id"]})
    check("plugins run on a real audit", set(run_all["called"]) == {"conclusion", "evidence"}
          and run_all["reports"] and all("metrics" in r for r in run_all["reports"]),
          f"called={run_all.get('called')} failures={run_all.get('failures')}")

    status, toggled = client.call("POST", "/api/plugins/evidence/toggle", {"enabled": False})
    status, run_off = client.call("POST", "/api/plugins/run", {"audit_id": audit["audit_id"]})
    check("P-TASK-15 disabled plugin is never called",
          toggled["enabled"] is False and run_off["called"] == ["conclusion"]
          and [s["plugin_id"] for s in run_off["skipped"]] == ["evidence"],
          f"called={run_off.get('called')} skipped={[s['plugin_id'] for s in run_off.get('skipped', [])]}")

    status, toggled_back = client.call("POST", "/api/plugins/evidence/toggle", {"enabled": True})
    config = json.loads((ROOT / "configs" / "plugins.json").read_text(encoding="utf-8"))
    evidence_entry = next(p for p in config["plugins"] if p["plugin_id"] == "evidence")
    check("plugin toggle persists to the config file",
          toggled_back["enabled"] is True and evidence_entry["enabled"] is True, "")

    # ---- P-UX-03: three kinds of failures stay visible -----------------------
    status, missing = client.call("GET", "/api/audits/a-does-not-exist/units/u-1")
    check("P-UX-03 bad unit is a located error, not a crash",
          status == 404 and missing.get("error_code") == "unit_not_found",
          f"status={status} code={missing.get('error_code')}")
    status, no_build = client.call("POST", "/api/builds",
                                   {"kind": "single", "rule_id": "R999", "rule_version": "9.9"})
    check("P-UX-03 unimported rule is a named error", no_build.get("error_code") == "rule_not_imported",
          f"code={no_build.get('error_code')}")

    # ---- P-UX-04: five views discoverable in the shipped HTML ----------------
    status, html = client.raw("/")
    labels = ["规则管理", "构建状态", "审核证据", "版本比较", "插件配置"]
    check("P-UX-04 five views present in index.html", status == 200
          and all(label in html for label in labels), "")
    status, script = client.raw("/static/app.js")
    check("P-UX-01 five fixed entry points wired", status == 200
          and all(token in script for token in
                  ["btn-import", "btn-single", "btn-unit", "btn-activate", "btn-rollback"]), "")
    status, css = client.raw("/static/index.html")
    check("static assets are reachable", status == 200 and "<title>" in css, "")

    # ---- P-TASK-16: restart keeps the same object ids ------------------------
    state_before = client.call("GET", "/api/state")[1]
    httpd.shutdown()
    httpd.server_close()
    store.close()

    httpd2, store2, client2 = boot(DB)
    state_after = client2.call("GET", "/api/state")[1]
    same = {key: [item.get("id") or item.get("plugin_id") for item in state_before[key]]
            == [item.get("id") or item.get("plugin_id") for item in state_after[key]]
            for key in ("rules", "builds", "audits", "plugins")}
    check("P-TASK-16 restart keeps rules/builds/audits/plugins",
          all(same.values()) and state_after["rules"] and state_after["builds"]
          and state_after["audits"] and state_after["plugins"],
          f"diff={[k for k, v in same.items() if not v]}")
    check("P-TASK-16 active version survives restart",
          len(state_after["versions"]) >= 1
          and any(v["active"] for v in state_after["versions"]), "")

    # ---- the events trail is queryable (P-UX-03 evidence for operators) ------
    status, events = client2.call("GET", "/api/events")
    kinds = {e["kind"] for e in events["events"]}
    check("event trail records imports, builds, versions and plugins",
          {"build_bundle", "version_activated", "version_rollback", "plugins_run"} <= kinds,
          f"kinds={sorted(kinds)}")

    httpd2.shutdown()
    httpd2.server_close()
    store2.close()

    print(f"\n{sum(CASES)}/{len(CASES)} passed")
    for failure in FAILS:
        print("  " + failure)
    return 0 if all(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
