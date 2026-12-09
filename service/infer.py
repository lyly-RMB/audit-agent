"""`infer` command: RuleSpec + evidence -> three-value verdict per unit.

Only the pure decider writes `label`. A unit that cannot be perceived at all is
`execution_status=error` with `label=null`; ambiguity is reserved for gaps that
are genuinely undecidable, never for tool failures.
"""

import hashlib
import json
import time
from pathlib import Path

from core import artifacts, cache, decider, files, metering, rulespec
from core.checks import EvidenceView
from core.evidence import EvidenceItem, EvidenceStore
from core.extractors import pipeline
from core.official import contracts

from . import config as config_module
from . import validate

COMMAND = "infer"
ERROR_CODE_MATERIAL = "material_unreadable"


def _trace_id(task, artifact_version) -> str:
    seed = "|".join([task["audit_unit_id"], task["rule_id"], task["rule_version"], artifact_version])
    return "t-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _spec_loader(build_dir: Path):
    loaded = {}

    def get(rule_id: str, version: str):
        key = (rule_id, version)
        if key not in loaded:
            loaded[key] = artifacts.load_rule_spec(build_dir, rule_id, version)
        return loaded[key]

    return get


def _project_evidence(store, ids) -> list:
    resolved = [item for item in (store.get(eid) for eid in ids) if item is not None]
    readable = [item for item in resolved if item.is_readable]
    items, seen = [], set()
    for item in (readable or resolved):
        projected = item.as_output_evidence(allow_unreadable=True)
        encoded = json.dumps(projected, sort_keys=True, ensure_ascii=False)
        if encoded in seen:
            continue
        seen.add(encoded)
        items.append(projected)
    return items


def _row(task, artifact_version, trace_id) -> dict:
    return {
        "audit_unit_id": task["audit_unit_id"],
        "rule_id": task["rule_id"],
        "rule_version": task["rule_version"],
        "execution_status": "completed",
        "label": None,
        "applicability": None,
        "reason_code": "",
        "reason": "",
        "evidence": [],
        "artifact_version": artifact_version,
        "trace_id": trace_id,
        "latency_ms": 0.0,
        "cost_units": None,
    }


def _error_row(task, artifact_version, trace_id, code, reason) -> dict:
    row = _row(task, artifact_version, trace_id)
    row.update({"execution_status": "error", "label": None, "applicability": None,
                "reason_code": "execution_error", "reason": reason[:300],
                "evidence": [], "error_code": code})
    return row


def run(input_path, artifacts_dir, out_path, config_path=None, resource_report=None) -> dict:
    started = time.monotonic()
    metering.reset()
    tasks = files.read_rows(input_path, missing_ok=False)
    build = Path(artifacts_dir)
    manifest = artifacts.read_manifest(build)
    index = artifacts.index_entries(manifest)
    get_spec = _spec_loader(build)
    materials_dir = files.materials_root(input_path)

    config = config_module.load(config_path)
    cache_dir = config_module.cache_dir(config, config_module.resolve(config_path))

    rows, traces, invalid = [], [], []
    for task in tasks:
        unit_started = time.monotonic()
        task_errors = validate.input_task_errors(task)
        if task_errors:
            invalid.append({"audit_unit_id": task.get("audit_unit_id"),
                            "stage": "input", "errors": task_errors})
            continue

        entry = index.get(artifacts.entry_key(task["rule_id"], task["rule_version"]))
        artifact_version = entry["artifact_version"] if entry else "rule_not_built"
        trace_id = _trace_id(task, artifact_version)
        row = _row(task, artifact_version, trace_id)
        trace = {"trace_id": trace_id, "audit_unit_id": task["audit_unit_id"],
                 "rule_id": task["rule_id"], "rule_version": task["rule_version"],
                 "artifact_version": artifact_version}

        try:
            if entry is None:
                row = _error_row(task, artifact_version, trace_id, "rule_artifact_not_built",
                                 f"构建目录中没有 {task['rule_id']}@{task['rule_version']} 的产物")
                trace["stage"] = "artifact_lookup"
            else:
                loaded = get_spec(task["rule_id"], task["rule_version"])
                if loaded is None:
                    row = _error_row(task, artifact_version, trace_id, "rule_not_compiled",
                                     "该版本没有可执行 RuleSpec（M3 待编译）")
                    trace["stage"] = "rulespec_lookup"
                else:
                    spec, spec_digest, spec_artifact = loaded
                    artifact_version = spec_artifact or artifact_version
                    row["artifact_version"] = artifact_version
                    trace.update({"spec_digest": spec_digest, "stage": "perception"})

                    store = None
                    bundle_key = cache.bundle_key(task, spec_digest, artifact_version, materials_dir)
                    if cache_dir is not None:
                        hit = cache.load_bundle(cache_dir, bundle_key)
                        if hit is not None:
                            store, cached_trace = hit
                            trace["cache"] = "hit"
                            trace["materials"] = cached_trace.get("materials", [])
                    if store is None:
                        evidence = pipeline.build(
                            task, materials_dir,
                            (cache_dir / "perception") if cache_dir else None)
                        store = evidence.store
                        trace["cache"] = "miss"
                        trace["materials"] = evidence.trace.get("materials", [])
                        if evidence.has_failure():
                            failure = (evidence.failures
                                       or [{"code": ERROR_CODE_MATERIAL, "detail": "material unreadable",
                                            "material_id": "unknown"}])[0]
                            row = _error_row(task, artifact_version, trace_id, failure["code"],
                                             f"材料不可读（{failure.get('material_id')}）：{failure['detail']}")
                            trace["stage"] = "perception_error"
                        elif cache_dir is not None:
                            cache.save_bundle(cache_dir, bundle_key, store, evidence.trace)

                    if row["execution_status"] != "error":
                        trace["stage"] = "decide"
                        decision = decider.decide(spec, EvidenceView(store, task), task)
                        evidence_ids = list(decision.evidence_ids)
                        if not evidence_ids:
                            # Contract needs >=1 evidence on every applicable row; the
                            # page anchor is the truthful minimum (see pipeline.page).
                            evidence_ids = [item.evidence_id for item in store.items
                                            if item.field == "material.page"][:2]
                        row.update({
                            "execution_status": "completed",
                            "label": decision.label,
                            "applicability": decision.applicability,
                            "reason_code": decision.reason_code,
                            "reason": decision.reason,
                            "evidence": _project_evidence(store, evidence_ids),
                        })
                        trace["decision"] = {
                            "label": decision.label,
                            "applicability": decision.applicability,
                            "results": {cid: {"status": r.status, "code": r.reason_code}
                                        for cid, r in decision.results.items()},
                            "evidence_ids": decision.evidence_ids,
                        }
        except Exception as exc:  # a single unit must never take down the batch
            row = _error_row(task, artifact_version, trace_id, type(exc).__name__,
                             (str(exc) or type(exc).__name__)[:200])
            trace["stage"] = "exception"

        row["latency_ms"] = round((time.monotonic() - unit_started) * 1000.0, 3)
        row_errors = validate.prediction_errors(
            row, task, entry["artifact_version"] if entry else None)
        if row_errors:
            invalid.append({"audit_unit_id": task["audit_unit_id"], "stage": "output",
                            "errors": row_errors, "row": row})
        traces.append(trace)
        rows.append(row)

    out = Path(out_path)
    files.write_jsonl(out, rows)
    files.write_jsonl(Path(str(out) + ".trace.jsonl"), traces)
    files.write_json(Path(str(out) + ".validation.json"), {
        "protocol_version": "1.3.1",
        "command": COMMAND,
        "tasks": len(tasks),
        "rows": len(rows),
        "invalid": [{k: v for k, v in item.items() if k != "row"} for item in invalid],
        "contracts_and_schema_ok": not invalid,
        "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3),
    })
    if invalid:
        raise contracts.ContractError(
            f"invalid output rows: {invalid[0]['audit_unit_id']}: {invalid[0]['errors'][:3]}"
            f" (see {out}.validation.json)")
    if resource_report:
        snapshot = metering.snapshot(
            price_version=(config.get("resources") or {}).get("price_version"),
            price_table=(config.get("resources") or {}).get("model_call_price_units"))
        snapshot.update({"command": COMMAND, "units": len(rows),
                         "cache": {"hits": sum(1 for t in traces if t.get("cache") == "hit"),
                                   "misses": sum(1 for t in traces if t.get("cache") == "miss")},
                         "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3)})
        files.write_json(Path(resource_report), snapshot)
    return {"command": COMMAND, "rows": len(rows), "tasks": len(tasks),
            "labels": {label: sum(1 for r in rows if r["label"] == label)
                       for label in ("pass", "reject", "ambiguous")},
            "errors": sum(1 for r in rows if r["execution_status"] == "error"),
            "out": str(out)}
