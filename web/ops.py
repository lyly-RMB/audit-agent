"""Operations layer of the local web product.

Every operation below runs the same service modules the CLI uses; the web layer
adds no judgement of its own (02 §9: 界面不另写一套逻辑). Builds and audits are
real child processes, and their task IDs map to the recorded pid + output dir.
"""

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA = ROOT / "web" / "data"
BUILD_ROOT = DATA / "builds"
AUDIT_ROOT = DATA / "audits"
EXPORT_ROOT = DATA / "exports"
PY = sys.executable if sys.executable else str(ROOT / ".venv" / "Scripts" / "python.exe")

PKG = Path(os.environ.get("O2_PACKAGE_DIR", r"C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包"))
DEV = PKG / "03_公开开发集"
RULE_FILES = [PKG / "01_规则包" / "基础规则版本.jsonl", PKG / "01_规则包" / "进阶规则60条.jsonl"]
ADVANCED_RE = re.compile(r"^R\d{3}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def short_hash(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def _read_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _rows_payload(store, rule_id, version):
    row = store.q1("SELECT * FROM rules WHERE rule_id=? AND rule_version=?", (rule_id, version))
    if row is None:
        return None
    return {"rule_id": row["rule_id"], "version": row["rule_version"],
            "rule_text": row["rule_text"],
            "source_type": "official_rules_pack", "title": ""}


# ---------------------------------------------------------------------------- rules
def import_rules(store, paths=None, content=None):
    """P-TASK-01/02/03: import everything, be idempotent, locate bad lines."""
    errors, imported, duplicates = [], 0, 0
    sources = [(Path(path), None) for path in (paths or [])] if paths else \
              [(path, None) for path in RULE_FILES if path.exists()]
    if content is not None:
        sources = [(None, content)]

    batch = []
    for path, text in sources:
        label = str(path) if path else "inline"
        raw_lines = (text if text is not None else path.read_text(encoding="utf-8")).splitlines()
        for number, line in enumerate(raw_lines, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append({"source": label, "line": number, "code": "invalid_json",
                               "detail": str(exc)[:120]})
                continue
            rid, ver = row.get("rule_id"), row.get("version") or row.get("rule_version")
            text_value = row.get("rule_text")
            if not isinstance(rid, str) or not rid.strip():
                errors.append({"source": label, "line": number, "code": "rule_id_missing",
                               "detail": "rule_id is required"})
                continue
            if not isinstance(ver, str) or not ver.strip():
                errors.append({"source": label, "line": number, "code": "rule_version_missing",
                               "detail": "version is required"})
                continue
            if not isinstance(text_value, str) or not text_value.strip():
                errors.append({"source": label, "line": number, "code": "rule_text_missing",
                               "detail": "rule_text is required"})
                continue
            item_id = f"{rid}@{ver}"
            existing = store.q1("SELECT id FROM rules WHERE id=?", (item_id,))
            if existing:
                duplicates += 1
                continue
            batch.append((item_id, rid, ver, text_value,
                          hashlib.sha256(text_value.encode("utf-8")).hexdigest(),
                          label, number, now()))
            imported += 1
    if batch:
        store.many("INSERT OR IGNORE INTO rules(id, rule_id, rule_version, rule_text,"
                   " text_sha256, source, source_line, imported_at) VALUES (?,?,?,?,?,?,?,?)",
                   batch)
    total = store.q1("SELECT COUNT(*) AS c FROM rules")["c"]
    unique_ids = store.q1("SELECT COUNT(DISTINCT rule_id) AS c FROM rules")["c"]
    response = {"imported": imported, "duplicates_ignored": duplicates,
                "unique_records": total, "unique_rule_ids": unique_ids,
                "errors": errors, "ok": not errors}
    if errors:
        store.event("rules_import_failed", {"errors": errors[:5]}, "rules")
    return response


def list_rules(store, prefix=None):
    rows = store.q("SELECT rule_id, rule_version, text_sha256, source, source_line, imported_at"
                   " FROM rules ORDER BY rule_id, rule_version")
    if prefix:
        rows = [row for row in rows if row["rule_id"].startswith(prefix)]
    return {"rules": rows, "count": len(rows),
            "advanced": sum(1 for row in rows if ADVANCED_RE.match(row["rule_id"])),
            "base": sum(1 for row in rows if row["rule_id"] == "B001")}


def rule_text(store, rule_id, version, match=None):
    row = store.q1("SELECT * FROM rules WHERE rule_id=? AND rule_version=?",
                   (rule_id, str(version)))
    if row is None:
        return None
    quote = None
    if match:
        for sentence in re.split(r"[。；;\n]", row["rule_text"]):
            if match in sentence:
                quote = sentence.strip()
                break
    return {"rule_id": row["rule_id"], "rule_version": row["rule_version"],
            "rule_text": row["rule_text"], "match": match, "quote": quote,
            "text_sha256": row["text_sha256"]}


# ---------------------------------------------------------------------------- builds
def _spawn_build(rule_rows, out_dir, previous=None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rules_file = out_dir / "rules.jsonl"
    rules_file.write_text("\n".join(json.dumps(row, ensure_ascii=False)
                                    for row in rule_rows) + "\n", encoding="utf-8")
    args = [PY, str(ROOT / "app.py"), "build", "--rules", str(rules_file),
            "--config", str(ROOT / "configs" / "config.json"), "--out", str(out_dir / "artifacts")]
    if previous:
        args += ["--previous", str(previous)]
    started = time.monotonic()
    proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8")
    stdout, stderr = proc.communicate()
    payload = json.loads(stdout) if stdout.strip().startswith("{") else {}
    report_path = out_dir / "artifacts" / "build_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    return {"pid": proc.pid, "command": " ".join(args), "returncode": proc.returncode,
            "payload": payload, "report": report,
            "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3),
            "artifacts": str(out_dir / "artifacts"), "stderr": stderr[-400:]}


def build_single(store, rule_id, version):
    """P-TASK-04: one task ID ↔ one real build process and its artifacts."""
    row = _rows_payload(store, rule_id, version)
    if row is None:
        return {"error_code": "rule_not_imported", "detail": f"{rule_id}@{version} not imported"}
    task_id = "b-" + short_hash("single", rule_id, version, now())
    out_dir = BUILD_ROOT / task_id
    store.exec("INSERT INTO builds(id, kind, rule_key, status, out_dir, created_at, updated_at)"
               " VALUES (?,?,?,?,?,?,?)",
               (task_id, "single", f"{rule_id}@{version}", "running", str(out_dir), now(), now()))
    result = _spawn_build([row], out_dir)
    status = "done" if result["returncode"] == 0 else "error"
    first = (result["report"].get("statuses") or [{}])[0]
    store.exec("UPDATE builds SET status=?, pid=?, command=?, error_code=?, error_detail=?,"
               " updated_at=? WHERE id=?",
               (status, result["pid"], result["command"],
                first.get("error_code"), first.get("reason"), now(), task_id))
    store.exec("INSERT OR REPLACE INTO build_items(id, build_id, rule_id, rule_version, status,"
               " pid, artifact_version, sha256, error_code, error_detail, updated_at)"
               " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (f"{task_id}:{rule_id}@{version}", task_id, rule_id, version,
                first.get("status", "error"), result["pid"],
                first.get("artifact_version"), first.get("sha256"),
                first.get("error_code"), first.get("reason"), now()))
    return {"task_id": task_id, "status": status, "pid": result["pid"],
            "artifacts": result["artifacts"], "counts": result["payload"].get("counts"),
            "error_code": first.get("error_code"), "detail": first.get("reason")}


def build_bundle(store):
    """Build every imported rule in one process: the version an audit binds to."""
    rules = store.q("SELECT rule_id, rule_version FROM rules ORDER BY rule_id, rule_version")
    if not rules:
        return {"error_code": "rules_not_imported", "detail": "import rules first"}
    task_id = "b-" + short_hash("bundle", len(rules), now())
    out_dir = BUILD_ROOT / task_id
    store.exec("INSERT INTO builds(id, kind, rule_key, status, out_dir, created_at, updated_at)"
               " VALUES (?,?,?,?,?,?,?)",
               (task_id, "bundle", f"all({len(rules)})", "running", str(out_dir), now(), now()))
    rule_rows = [_rows_payload(store, row["rule_id"], row["rule_version"]) for row in rules]
    result = _spawn_build(rule_rows, out_dir)
    status = "done" if result["returncode"] == 0 else "error"
    store.exec("UPDATE builds SET status=?, pid=?, command=?, updated_at=? WHERE id=?",
               (status, result["pid"], result["command"], now(), task_id))
    items = []
    for line in result["report"].get("statuses", []):
        items.append((f"{task_id}:{line['rule_id']}@{line['rule_version']}", task_id,
                      line["rule_id"], line["rule_version"],
                      "built" if line.get("status") in ("built", "reused") else "error",
                      result["pid"], line.get("artifact_version"), line.get("spec_digest"),
                      None if line.get("status") in ("built", "reused") else line.get("reason"),
                      None, now()))
    if items:
        store.many("INSERT OR REPLACE INTO build_items(id, build_id, rule_id, rule_version,"
                   " status, pid, artifact_version, sha256, error_code, error_detail,"
                   " updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)", items)
    store.event("build_bundle", {"build_id": task_id, "rules": len(rules),
                                 "built": result["report"].get("counts", {}).get("built")},
                task_id)
    return {"task_id": task_id, "status": status, "pid": result["pid"],
            "artifacts": result["artifacts"], "rules": len(rules),
            "counts": _status_counts(store, task_id)}


def _advanced_rules(store):
    return store.q("SELECT rule_id, rule_version FROM rules ORDER BY rule_id")


def start_batch(store, limit=None):
    """P-TASK-05/06/11: batch with per-rule statuses that can be resumed."""
    rules = [row for row in _advanced_rules(store) if ADVANCED_RE.match(row["rule_id"])]
    if not rules:
        return {"error_code": "rules_not_imported", "detail": "import rules first"}
    task_id = "b-" + short_hash("batch", len(rules), now())
    out_dir = BUILD_ROOT / task_id
    out_dir.mkdir(parents=True, exist_ok=True)
    store.exec("INSERT INTO builds(id, kind, rule_key, status, out_dir, created_at, updated_at)"
               " VALUES (?,?,?,?,?,?,?)",
               (task_id, "batch", "R001..R060", "running", str(out_dir), now(), now()))
    store.many("INSERT OR IGNORE INTO build_items(id, build_id, rule_id, rule_version, status,"
               " updated_at) VALUES (?,?,?,?,?,?)",
               [(f"{task_id}:{row['rule_id']}@{row['rule_version']}", task_id, row["rule_id"],
                 row["rule_version"], "pending", now()) for row in rules])
    return run_items(store, task_id, limit=limit)


def run_items(store, build_id, limit=None):
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,))
    if build is None:
        return {"error_code": "build_not_found", "detail": build_id}
    done = 0
    for item in store.q("SELECT * FROM build_items WHERE build_id=? AND status='pending'"
                        " ORDER BY rule_id", (build_id,)):
        if limit is not None and done >= limit:
            break
        payload = _rows_payload(store, item["rule_id"], item["rule_version"])
        out_dir = Path(build["out_dir"]) / item["rule_id"]
        result = _spawn_build([payload], out_dir)
        first = (result["report"].get("statuses") or [{}])[0]
        status = "built" if first.get("status") in ("built", "reused") else "error"
        store.exec("UPDATE build_items SET status=?, pid=?, artifact_version=?, sha256=?,"
                   " error_code=?, error_detail=?, updated_at=? WHERE id=?",
                   (status, result["pid"], first.get("artifact_version"), first.get("sha256"),
                    first.get("error_code"), first.get("reason"), now(), item["id"]))
        done += 1

    remaining = store.q1("SELECT COUNT(*) AS c FROM build_items WHERE build_id=? AND status='pending'",
                         (build_id,))["c"]
    counts = _status_counts(store, build_id)
    status = "done" if remaining == 0 else "interrupted"
    store.exec("UPDATE builds SET status=?, updated_at=? WHERE id=?", (status, now(), build_id))
    store.event("build_progress", {"build_id": build_id, "remaining": remaining}, build_id)
    return {"task_id": build_id, "status": status, "processed": done,
            "remaining": remaining, "counts": counts}


def _status_counts(store, build_id):
    rows = store.q("SELECT status, COUNT(*) AS c FROM build_items WHERE build_id=?"
                   " GROUP BY status", (build_id,))
    counts = {row["status"]: row["c"] for row in rows}
    for key in ("built", "error", "pending"):
        counts.setdefault(key, 0)
    counts["total"] = sum(counts[key] for key in ("built", "error", "pending"))
    return counts


def batch_status(store, build_id, error_code=None):
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,))
    if build is None:
        return None
    items = store.q("SELECT rule_id, rule_version, status, pid, artifact_version, sha256,"
                    " error_code, error_detail FROM build_items WHERE build_id=?"
                    " ORDER BY rule_id", (build_id,))
    if error_code:
        items = [item for item in items if item["error_code"] == error_code]
    return {"task_id": build_id, "status": build["status"], "kind": build["kind"],
            "pid": build["pid"], "out_dir": build["out_dir"],
            "counts": _status_counts(store, build_id), "items": items,
            "filtered_by": error_code}


def resume_build(store, build_id):
    """P-TASK-11: continue from where the previous run stopped."""
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,))
    if build is None:
        return {"error_code": "build_not_found", "detail": build_id}
    finished = _status_counts(store, build_id)
    result = run_items(store, build_id)
    result["preserved"] = finished["built"] + finished["error"]
    return result


def retry_build(store, build_id):
    """P-TASK-10: one valid retry, the old record only marked as superseded."""
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,))
    if build is None:
        return {"error_code": "build_not_found", "detail": build_id}
    if build["status"] == "superseded" and build["superseded_by"]:
        successor = store.q1("SELECT * FROM builds WHERE id=?", (build["superseded_by"],))
        return {"task_id": build["superseded_by"],
                "status": successor["status"] if successor else "superseded",
                "deduplicated": True}
    existing = store.q1("SELECT * FROM builds WHERE kind=? AND rule_key=? AND status='running'"
                        " AND id<>?", (build["kind"], build["rule_key"], build_id))
    if existing:
        return {"task_id": existing["id"], "status": existing["status"], "deduplicated": True}
    task_id = "b-" + short_hash("retry", build_id, now())
    out_dir = BUILD_ROOT / task_id
    out_dir.mkdir(parents=True, exist_ok=True)
    store.exec("INSERT INTO builds(id, kind, rule_key, status, out_dir, params, created_at,"
               " updated_at) VALUES (?,?,?,?,?,?,?,?)",
               (task_id, build["kind"], build["rule_key"], "running", str(out_dir),
                json.dumps({"retry_of": build_id}), now(), now()))
    store.exec("UPDATE builds SET superseded_by=?, status='superseded', updated_at=? WHERE id=?",
               (task_id, now(), build_id))
    if build["kind"] == "single" and build["rule_key"]:
        rule_id, _, version = build["rule_key"].partition("@")
        payload = _rows_payload(store, rule_id, version)
        result = _spawn_build([payload], out_dir)
        first = (result["report"].get("statuses") or [{}])[0]
        status = "built" if first.get("status") in ("built", "reused") else "error"
        store.exec("UPDATE builds SET status=?, pid=? WHERE id=?", (status, result["pid"], task_id))
        store.exec("INSERT OR REPLACE INTO build_items(id, build_id, rule_id, rule_version,"
                   " status, pid, artifact_version, sha256, error_code, error_detail, updated_at)"
                   " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (f"{task_id}:{rule_id}@{version}", task_id, rule_id, version, status,
                    result["pid"], first.get("artifact_version"), first.get("sha256"),
                    first.get("error_code"), first.get("reason"), now()))
        return {"task_id": task_id, "status": status, "pid": result["pid"], "deduplicated": False}
    for item in store.q("SELECT * FROM build_items WHERE build_id=?", (build_id,)):
        store.exec("INSERT OR IGNORE INTO build_items(id, build_id, rule_id, rule_version,"
                   " status, updated_at) VALUES (?,?,?,?,?,?)",
                   (f"{task_id}:{item['rule_id']}@{item['rule_version']}", task_id,
                    item["rule_id"], item["rule_version"], "pending", now()))
    result = run_items(store, task_id)
    result["deduplicated"] = False
    return result


# ---------------------------------------------------------------------------- audits
def active_build(store):
    row = store.q1("SELECT * FROM versions WHERE active=1 ORDER BY switched_at DESC")
    return row["build_id"] if row else None


def run_audit(store, build_id=None, inputs_path=None, refs_path=None):
    build_id = build_id or active_build(store)
    if build_id is None:
        return {"error_code": "no_active_version", "detail": "activate a build version first"}
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,))
    if build is None:
        return {"error_code": "build_not_found", "detail": build_id}
    artifacts = str(Path(build["out_dir"]) / "artifacts")
    if not Path(artifacts).is_dir():
        return {"error_code": "artifacts_missing", "detail": artifacts}
    inputs = Path(inputs_path) if inputs_path else DEV / "inputs" / "audit_inputs.jsonl"
    audit_id = "a-" + short_hash("audit", build_id, str(inputs), now())
    out_file = AUDIT_ROOT / f"{audit_id}.jsonl"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "O2_MATERIALS_DIR": str(inputs.parent)}
    proc = subprocess.run([PY, str(ROOT / "app.py"), "infer", "--input", str(inputs),
                           "--artifacts", artifacts, "--out", str(out_file)],
                          cwd=ROOT, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        store.exec("INSERT INTO audits(id, build_id, status, units, out_path, inputs_path,"
                   " created_at, error_detail) VALUES (?,?,?,?,?,?,?,?)",
                   (audit_id, build_id, "error", 0, str(out_file), str(inputs), now(),
                    (proc.stderr or proc.stdout)[-400:]))
        store.event("audit_failed", {"audit_id": audit_id, "stderr": proc.stderr[-300:]}, audit_id)
        return {"error_code": "audit_failed", "detail": (proc.stderr or proc.stdout)[-300:]}

    rows = _read_rows(out_file)
    for row in rows:
        store.exec("INSERT OR REPLACE INTO audit_units(id, audit_id, audit_unit_id, rule_id,"
                   " rule_version, execution_status, label, applicability, reason_code, reason,"
                   " artifact_version, trace_id, evidence) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (f"{audit_id}:{row['audit_unit_id']}", audit_id, row["audit_unit_id"],
                    row["rule_id"], row["rule_version"], row["execution_status"], row["label"],
                    row["applicability"], row["reason_code"], row["reason"],
                    row["artifact_version"], row["trace_id"],
                    json.dumps(row.get("evidence") or [], ensure_ascii=False)))
    metrics = {}
    gold = DEV / "references" / "audit_gold.jsonl"
    refs_path = Path(refs_path) if refs_path else (gold if gold.exists() else None)
    if refs_path and Path(refs_path).exists():
        from core.official import quality
        tasks = _read_rows(inputs)
        refs = _read_rows(refs_path)
        try:
            metrics = {key: quality.metric(refs, rows, tasks).get(key) for key in
                       ("all", "correct", "accuracy", "quality", "machine_review_rate")}
        except Exception as exc:
            metrics = {"error": str(exc)[:200]}
    store.exec("INSERT OR REPLACE INTO audits(id, build_id, status, units, out_path, inputs_path,"
               " created_at, error_detail) VALUES (?,?,?,?,?,?,?,?)",
               (audit_id, build_id, "completed", len(rows), str(out_file), str(inputs), now(),
                None))
    return {"audit_id": audit_id, "build_id": build_id, "units": len(rows),
            "artifacts": artifacts, "metrics": metrics,
            "labels": {label: sum(1 for r in rows if r["label"] == label)
                       for label in ("pass", "reject", "ambiguous")},
            "errors": sum(1 for r in rows if r["execution_status"] == "error")}


def _material_index(inputs_path):
    if not inputs_path or not Path(inputs_path).exists():
        return {}
    index = {}
    for task in _read_rows(inputs_path):
        index[task["audit_unit_id"]] = {
            material["material_id"]: {"page_index": material["page_index"],
                                     "role": material["role"],
                                     "media_type": material.get("media_type"),
                                     "relative_path": material["relative_path"]}
            for material in task["materials"]}
    return index


def audit_units(store, audit_id):
    rows = store.q("SELECT audit_unit_id, rule_id, rule_version, execution_status, label,"
                   " applicability, reason_code, artifact_version FROM audit_units"
                   " WHERE audit_id=? ORDER BY audit_unit_id", (audit_id,))
    return {"audit_id": audit_id, "units": rows, "count": len(rows)}


def audit_unit_detail(store, audit_id, unit_id):
    """P-TASK-07 + P-UX-02: five explanations for one audit result."""
    row = store.q1("SELECT * FROM audit_units WHERE audit_id=? AND audit_unit_id=?",
                   (audit_id, unit_id))
    if row is None:
        return None
    audit = store.q1("SELECT * FROM audits WHERE id=?", (audit_id,))
    materials = _material_index(audit["inputs_path"]).get(unit_id, {})
    evidence = json.loads(row["evidence"] or "[]")
    located = []
    for item in evidence:
        material = materials.get(item.get("material_id"))
        located.append({**item,
                        "material_relative_path": material["relative_path"] if material else None,
                        "material_page_index": material["page_index"] if material else None,
                        "page_matches": bool(material and material["page_index"] == item.get("page_index")),
                        "bbox": item.get("bbox"),
                        "bbox_ready": bool(item.get("bbox"))})
    rule = store.q1("SELECT rule_text, text_sha256 FROM rules WHERE rule_id=? AND rule_version=?",
                    (row["rule_id"], row["rule_version"]))
    build = store.q1("SELECT * FROM builds WHERE id=?", (audit["build_id"],)) if audit else None
    return {
        "audit_id": audit_id, "audit_unit_id": unit_id,
        "rule": {"rule_id": row["rule_id"], "rule_version": row["rule_version"],
                 "rule_text": rule["rule_text"] if rule else None,
                 "text_sha256": rule["text_sha256"] if rule else None},
        "conclusion": {"execution_status": row["execution_status"], "label": row["label"],
                       "applicability": row["applicability"], "reason_code": row["reason_code"],
                       "reason": row["reason"]},
        "evidence": located,
        "materials": [{"material_id": mid, **info} for mid, info in materials.items()],
        "artifact": {"artifact_version": row["artifact_version"],
                     "build_id": audit["build_id"] if audit else None,
                     "build_pid": build["pid"] if build else None,
                     "out_dir": build["out_dir"] if build else None},
        "trace_id": row["trace_id"],
        "explanations": {
            "rule_id_version": f"{row['rule_id']}@{row['rule_version']}",
            "rule_text_present": bool(rule and rule["rule_text"]),
            "conclusion_reason": bool(row["reason"]),
            "material_region": bool(located) and all(item["material_relative_path"]
                                                    and item["page_matches"] for item in located)
            and any(item["bbox_ready"] for item in located),
            "artifact_hash": bool(row["artifact_version"]),
        },
    }


def material_image(store, audit_id, unit_id, material_id):
    """Bytes of one cited material, resolved only through the unit's own inputs.

    The path is never taken from the request: it comes from the audit's input file
    and goes through the same safety check the CLI uses (no absolute paths, no
    `..`, no backslashes), so the browser can only fetch what this unit cites.
    """
    from core import files
    audit = store.q1("SELECT * FROM audits WHERE id=?", (audit_id,))
    if audit is None:
        return None, "audit_not_found"
    material = _material_index(audit["inputs_path"]).get(unit_id, {}).get(material_id)
    if material is None:
        return None, "material_not_in_unit"
    try:
        path = files.resolve_material(Path(audit["inputs_path"]).parent, material["relative_path"])
    except files.PathSafetyError as exc:
        return None, f"path_unsafe: {exc}"
    if not path.exists():
        return None, "material_file_missing"
    return (path.read_bytes(), material.get("media_type") or "image/png"), None


def compare_audits(store, baseline_audit_id, candidate_audit_id, refs_path=None):
    """P-TASK-09, delegated to the same comparator the CLI tests use."""
    baseline = store.q1("SELECT * FROM audits WHERE id=?", (baseline_audit_id,))
    candidate = store.q1("SELECT * FROM audits WHERE id=?", (candidate_audit_id,))
    if not baseline or not candidate:
        return {"error_code": "audit_not_found", "detail": "both audits are required"}
    from core import version_compare
    inputs = _read_rows(candidate["inputs_path"])
    refs = _read_rows(refs_path) if refs_path else _read_rows(DEV / "references" / "audit_gold.jsonl")
    base_rows = _read_rows(baseline["out_path"])
    cand_rows = _read_rows(candidate["out_path"])
    return version_compare.compare(refs, base_rows, cand_rows, inputs)


def export_audit(store, audit_id, fmt="jsonl"):
    """P-TASK-12: export must agree with the backend row count/IDs/versions."""
    audit = store.q1("SELECT * FROM audits WHERE id=?", (audit_id,))
    if audit is None:
        return None
    rows = store.q("SELECT audit_unit_id, rule_id, rule_version, execution_status, label,"
                   " applicability, reason_code, artifact_version FROM audit_units"
                   " WHERE audit_id=? ORDER BY audit_unit_id", (audit_id,))
    EXPORT_ROOT.mkdir(parents=True, exist_ok=True)
    path = EXPORT_ROOT / f"{audit_id}.{ 'csv' if fmt == 'csv' else 'jsonl'}"
    if fmt == "csv":
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    else:
        path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
                        encoding="utf-8")
    return {"format": fmt, "path": str(path), "rows": len(rows),
            "unique_ids": len({row["audit_unit_id"] for row in rows}),
            "versions": sorted({f"{row['rule_id']}@{row['rule_version']}" for row in rows}),
            "audit_id": audit_id, "build_id": audit["build_id"]}


# ---------------------------------------------------------------------------- versions
def register_candidate(store, path, label=None):
    """P-TASK-13 的补充路径：把 iterate 产出的 candidate 目录登记为一个可选版本。

    iterate 的候选不在 builds/<id> 下，但结构一样（out_dir/artifacts）。
    登记后 `activate` 只需 build_id，界面与接口不必知道它是构建还是候选。
    """
    out_dir = Path(path)
    artifacts = out_dir / "artifacts" if (out_dir / "artifacts").is_dir() else out_dir
    if not (artifacts / "artifact_manifest.json").exists():
        return {"error_code": "candidate_missing_manifest", "detail": str(artifacts)}
    manifest = json.loads((artifacts / "artifact_manifest.json").read_text(encoding="utf-8"))
    build_id = "b-" + short_hash("candidate", str(out_dir), now())
    store.exec("INSERT INTO builds(id, kind, rule_key, status, out_dir, params, created_at,"
               " updated_at) VALUES (?,?,?,?,?,?,?,?)",
               (build_id, "candidate", label or out_dir.name, "done", str(out_dir),
                json.dumps({"registered_from": str(out_dir)}), now(), now()))
    for entry in manifest.get("entries", []):
        store.exec("INSERT OR REPLACE INTO build_items(id, build_id, rule_id, rule_version,"
                   " status, artifact_version, sha256, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   (f"{build_id}:{entry['rule_id']}@{entry['rule_version']}", build_id,
                    entry["rule_id"], entry["rule_version"],
                    "built" if entry.get("compiled") else "error",
                    entry.get("artifact_version"), entry.get("sha256"), now()))
    store.event("candidate_registered", {"build_id": build_id, "path": str(out_dir)}, build_id)
    return {"task_id": build_id, "kind": "candidate", "out_dir": str(out_dir),
            "artifacts": str(artifacts), "entries": len(manifest.get("entries", []))}


def _gate_for(out_dir):
    """The iteration gate report whose candidate digest is this artifact set.

    `gate_report.json` is produced by `iterate` and sealed with the candidate's
    path digest, so matching on the digest (not a path or label) is what ties a
    gate verdict to exactly the artifacts that are about to be activated.
    """
    from core.official import artifact_hash
    out_dir = Path(out_dir)
    # iterate seals the digest of the artifact set itself; predictions written
    # next to it are not part of the version identity (same rule as register_candidate)
    target = out_dir / "artifacts" if (out_dir / "artifacts").is_dir() else out_dir
    try:
        digest = artifact_hash.path_digest(target)
    except Exception:
        return None
    folder = ROOT / "iteration"
    matches = []
    for report in sorted(folder.rglob("gate_report.json")) if folder.exists() else []:
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("candidate_digest") == digest:
            data["_report"] = str(report)
            matches.append(data)
    if not matches:
        return None
    # several reports for one candidate: it is promotable only if none of them failed
    verdict = dict(matches[-1])
    verdict["promotion_eligible"] = all(m.get("promotion_eligible") is True for m in matches)
    verdict["report"] = ", ".join(str(m.get("_report", "")) for m in matches)
    return verdict


def _gate_summary(gate):
    if gate is None:
        return None
    return {"promotion_eligible": gate.get("promotion_eligible"),
            "feedback_set_accuracy": (gate.get("repair_set") or {}).get("candidate_accuracy"),
            "protected_set_accuracy": (gate.get("protected_set") or {}).get("candidate_accuracy"),
            "new_execution_failures": len(gate.get("new_execution_failure_ids") or []),
            "report": gate.get("report")}


def version_gate(store, build_id):
    """What the gate says about a build/candidate before anyone activates it."""
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,)) if build_id else None
    if build is None:
        return {"build_id": build_id, "error_code": "build_not_found"}
    return {"build_id": build_id, "kind": build["kind"], "gate": _gate_summary(_gate_for(build["out_dir"]))}


def activate(store, build_id, force=False):
    """P-TASK-13: the pointer moves; the next audit binds the candidate version.

    B-ITER-04 keeps evaluation, selection and the active pointer consistent: a
    candidate that failed its own gate (feedback set did not improve, protected
    set regressed, or new execution failures) cannot become active unless the
    operator explicitly forces it — and the force is recorded as an event.
    """
    build = store.q1("SELECT * FROM builds WHERE id=?", (build_id,))
    if build is None:
        return {"error_code": "build_not_found", "detail": build_id}
    gate = _gate_summary(_gate_for(build["out_dir"]))
    if gate and gate.get("promotion_eligible") is not True and not force:
        store.event("version_activate_blocked",
                    {"build_id": build_id, "gate": gate}, build_id)
        return {"error_code": "promotion_gate_failed", "build_id": build_id, "gate": gate}
    pointer_path = Path(build["out_dir"]) / "artifacts" / "active_pointer.json"
    if not pointer_path.exists():
        return {"error_code": "pointer_missing", "detail": str(pointer_path)}
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    pointer_sha = hashlib.sha256(json.dumps(pointer, sort_keys=True).encode("utf-8")).hexdigest()
    store.exec("UPDATE versions SET active=0")
    version_id = f"v-{short_hash(build_id, pointer['graph_digest'], now())}"
    store.exec("INSERT INTO versions(id, build_id, pointer, pointer_sha256, active, switched_at)"
               " VALUES (?,?,?,?,?,?)",
               (version_id, build_id, json.dumps(pointer, ensure_ascii=False), pointer_sha, 1, now()))
    store.event("version_activated", {"build_id": build_id, "pointer_sha256": pointer_sha,
                                      "gate": gate, "forced": bool(force)}, version_id)
    return {"version_id": version_id, "build_id": build_id, "pointer_sha256": pointer_sha,
            "graph_digest": pointer.get("graph_digest"),
            "entries": len(pointer.get("entries", [])),
            "gate": gate, "forced": bool(force)}


def rollback(store, version_id=None):
    """P-TASK-14: roll back to the previous (or specified) version and its hash."""
    current = store.q1("SELECT * FROM versions WHERE active=1 ORDER BY switched_at DESC")
    history = store.q("SELECT * FROM versions WHERE active=0 ORDER BY switched_at DESC")
    target = store.q1("SELECT * FROM versions WHERE id=?", (version_id,)) if version_id else \
        (history[0] if history else None)
    if target is None:
        return {"error_code": "no_target_version", "detail": "nothing to roll back to"}
    store.exec("UPDATE versions SET active=0")
    store.exec("UPDATE versions SET active=1 WHERE id=?", (target["id"],))
    store.event("version_rollback", {"from": current["id"] if current else None,
                                     "to": target["id"]}, target["id"])
    earliest = store.q("SELECT * FROM versions ORDER BY switched_at ASC LIMIT 1")
    return {"version_id": target["id"], "build_id": target["build_id"],
            "pointer_sha256": target["pointer_sha256"],
            "matches_first_version": bool(earliest and target["pointer_sha256"]
                                          == earliest[0]["pointer_sha256"]),
            "history": len(history) + 1}


def versions_state(store):
    return {"active": store.q("SELECT * FROM versions WHERE active=1 ORDER BY switched_at DESC"),
            "history": store.q("SELECT id, build_id, pointer_sha256, active, switched_at"
                               " FROM versions ORDER BY switched_at DESC")}


# ---------------------------------------------------------------------------- plugins
def seed_plugins(store, config_path=None):
    path = Path(config_path) if config_path else ROOT / "configs" / "plugins.json"
    if store.q1("SELECT COUNT(*) AS c FROM plugin_config")["c"]:
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    store.many("INSERT OR REPLACE INTO plugin_config(plugin_id, enabled, plugin_version, entry,"
               " purpose) VALUES (?,?,?,?,?)",
               [(item["plugin_id"], int(bool(item.get("enabled"))), item.get("plugin_version"),
                 item.get("entry"), item.get("purpose")) for item in data["plugins"]])


def plugins_state(store):
    return {"plugins": store.q("SELECT plugin_id, enabled, plugin_version, entry, purpose"
                               " FROM plugin_config ORDER BY plugin_id")}


def toggle_plugin(store, plugin_id, enabled):
    """P-TASK-15: a disabled plugin is never launched; the record persists."""
    row = store.q1("SELECT * FROM plugin_config WHERE plugin_id=?", (plugin_id,))
    if row is None:
        return {"error_code": "plugin_not_registered", "detail": plugin_id}
    store.exec("UPDATE plugin_config SET enabled=? WHERE plugin_id=?",
               (1 if enabled else 0, plugin_id))
    _sync_plugin_config_file(store)
    store.event("plugin_toggled", {"plugin_id": plugin_id, "enabled": bool(enabled)}, plugin_id)
    return {"plugin_id": plugin_id, "enabled": bool(enabled)}


def _sync_plugin_config_file(store):
    rows = store.q("SELECT * FROM plugin_config ORDER BY plugin_id")
    payload = {"schema_version": "1.3.1",
               "plugins": [{"plugin_id": row["plugin_id"], "entry": row["entry"],
                            "plugin_version": row["plugin_version"],
                            "purpose": row["purpose"], "enabled": bool(row["enabled"])}
                           for row in rows]}
    (ROOT / "configs" / "plugins.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_plugins(store, audit_id):
    from plugins import suite
    audit = store.q1("SELECT * FROM audits WHERE id=?", (audit_id,))
    if audit is None:
        return {"error_code": "audit_not_found", "detail": audit_id}
    inputs = _read_rows(audit["inputs_path"])
    outputs = _read_rows(audit["out_path"])
    refs = _read_rows(DEV / "references" / "audit_gold.jsonl") if (DEV / "references" / "audit_gold.jsonl").exists() else []
    context = {"schema_version": "1.3.1", "purpose": "public_development",
               "materials_root": str(Path(audit["inputs_path"]).parent)}
    result = suite.run_suite(inputs, outputs, refs, context,
                             config_path=ROOT / "configs" / "plugins.json")
    store.event("plugins_run", {"audit_id": audit_id, "called": result["called"]}, audit_id)
    return {"audit_id": audit_id, "called": result["called"],
            "skipped": result["skipped"], "failures": result["failures"],
            "reports": [{key: report.get(key) for key in
                         ("plugin_id", "plugin_version", "input_schema_version",
                          "metrics", "errors")} for report in result["reports"]]}


# ---------------------------------------------------------------------------- state
def state(store):
    rules = store.q("SELECT id, rule_id, rule_version FROM rules ORDER BY id")
    builds = store.q("SELECT id, kind, status FROM builds ORDER BY created_at")
    audits = store.q("SELECT id, build_id, status FROM audits ORDER BY created_at")
    plugins = store.q("SELECT plugin_id, enabled FROM plugin_config ORDER BY plugin_id")
    return {"rules": rules, "builds": builds, "audits": audits, "plugins": plugins,
            "versions": versions_state(store)["history"]}


def events(store):
    return {"events": store.q("SELECT kind, object_id, detail, created_at FROM events"
                              " ORDER BY id DESC LIMIT 50")}
