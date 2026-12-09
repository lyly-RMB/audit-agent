"""`build` command: rules JSONL + authored RuleSpecs -> deterministic artifacts.

Responsibilities:
  * read rules with strict JSONL (duplicate keys / oversized lines rejected)
  * isolate per-rule failures instead of aborting the batch
  * link each rule to a hand-authored RuleSpec, lint it against the rule text,
    and refuse to publish a spec that fails the linter
  * write rules/<rule_id>/<version>/ (rule_text, rulespec, policy, sop, meta)
  * seal every rule entry with the official artifact_hash tree digest
  * be idempotent: two builds of the same input are byte identical
  * M4: publish dependency_graph.json, and with `previous` reuse entries the
    reverse closure proves unaffected (see 02 §6.2)
"""

import hashlib
import shutil
import time
from pathlib import Path

from core import artifacts, capabilities, dependency, files, rulespec
from core.official import artifact_hash, contracts

COMMAND = "build"
ENGINE_SPEC = "engine-1.0"
GRAPH_NAME = "dependency_graph.json"
POINTER_NAME = "active_pointer.json"


def _text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_policy_text(config: dict, config_dir: Path) -> dict:
    policy = config.get("policy") or {}
    out = {}
    for name, key in (("general", "general_file"), ("supplement", "supplement_file")):
        rel = policy.get(key) or ""
        if not rel:
            out[name] = None
            continue
        if Path(rel).is_absolute() or not files.safe_relative(Path(rel).as_posix()):
            raise contracts.ContractError(f"policy {key} must be a relative path: {rel!r}")
        out[name] = (config_dir / rel).read_text(encoding="utf-8")
    return out


def _model_public_config(config: dict) -> dict:
    model = dict(config.get("model") or {})
    # env-var *names* only; a key value never reaches the artifact
    return {k: model.get(k) for k in
            ("provider", "name", "name_env", "base_url_env", "api_key_env",
             "temperature", "max_tokens", "timeout_seconds")}


def _thresholds(spec) -> dict:
    return {check.id: check.params["threshold_mm"] for check in spec.checks
            if "threshold_mm" in check.params}


def _spec_path(specs_dir: Path, rule_id: str, version: str) -> Path:
    return specs_dir / rule_id / f"{version}.rulespec.json"


def _load_spec(specs_dir: Path, rid: str, ver: str):
    """Load the authored spec, or None when the rule has none (digest-only use)."""
    path = _spec_path(specs_dir, rid, ver)
    if not path.exists():
        return None
    spec = rulespec.load(path)
    if spec.rule_id != rid or spec.rule_version != ver:
        raise rulespec.RuleSpecError(f"spec identity {spec.key} does not match {rid}@{ver}")
    return spec


def _graph_entry(rid: str, ver: str, spec) -> dict:
    """Everything the dependency graph needs to know about one rule."""
    if spec is None:
        return {"rule_id": rid, "rule_version": ver, "spec_digest": None,
                "checks": [], "needs": [], "caps": []}
    caps = [cap for cap in spec.capabilities
            if cap.startswith(("check:", "norm:", "date:", "extract:"))]
    # extractors this rule consumes: declared evidence needs plus extract:* caps.
    needs = sorted({f"extract:{need.need}" for need in spec.evidence_needs
                    if getattr(need, "need", None)}
                   | {cap for cap in caps if cap.startswith("extract:")})
    return {
        "rule_id": rid,
        "rule_version": ver,
        "spec_digest": artifact_hash.digest_obj(spec.to_dict()),
        "checks": [check.type for check in spec.checks],
        "needs": needs,
        "caps": [cap for cap in caps if not cap.startswith("extract:")],
    }


def run(rules_path, config_path, out_dir, previous_dir=None, resource_report=None) -> dict:
    started = time.monotonic()
    out = Path(out_dir)
    config = files.read_json(config_path)
    config_dir = Path(config_path).resolve().parent
    rules = files.read_rows(rules_path, missing_ok=False)

    specs_dir = (config_dir / (config.get("specs_dir") or "../specs")).resolve()

    files.prepare_owned_dir(out)
    build = out

    # --- dependency graph over the *intended* state -------------------------
    graph_entries, specs_cache = [], {}
    for rule in rules:
        rid = rule.get("rule_id") if isinstance(rule, dict) else None
        ver = rule.get("version") if isinstance(rule, dict) else None
        if not isinstance(rid, str) or not isinstance(ver, str):
            continue
        try:
            spec = _load_spec(specs_dir, rid, ver)
        except rulespec.RuleSpecError:
            spec = None
        specs_cache[(rid, ver)] = spec
        graph_entries.append(_graph_entry(rid, ver, spec))
    graph = dependency.build_graph(graph_entries)

    previous = Path(previous_dir) if previous_dir else None
    prev_manifest, prev_graph = None, None
    if previous and previous.is_dir():
        prev_manifest = artifacts.read_manifest(previous)
        graph_path = previous / GRAPH_NAME
        if graph_path.exists():
            prev_graph = files.read_json(graph_path)

    rebuilt, reused, changed = [], [], []
    if prev_manifest is not None and prev_graph is not None:
        changed = dependency.changed_nodes(prev_graph, graph)
        affected = set(dependency.affected_rules(graph, changed))
    else:
        affected = set()

    prev_entries = {}
    if prev_manifest is not None:
        for entry in prev_manifest.get("entries", []):
            prev_entries[artifacts.entry_key(entry["rule_id"], entry["rule_version"])] = entry

    statuses, kept = [], {}
    for index, rule in enumerate(rules, 1):
        rid = rule.get("rule_id") if isinstance(rule, dict) else None
        ver = rule.get("version") if isinstance(rule, dict) else None
        if not isinstance(rid, str) or not rid.strip() or not isinstance(ver, str) or not ver.strip():
            statuses.append({"line": index, "status": "error", "error_code": "rule_identity_missing",
                             "reason": "rule_id and version are required strings"})
            continue
        key = artifacts.entry_key(rid, ver)
        if key in kept:
            statuses.append({"line": index, "rule_id": rid, "rule_version": ver, "status": "error",
                             "error_code": "duplicate_rule_version",
                             "reason": f"{key} already built earlier in this file"})
            continue
        text = rule.get("rule_text")
        if not isinstance(text, str) or not text.strip():
            statuses.append({"line": index, "rule_id": rid, "rule_version": ver, "status": "error",
                             "error_code": "rule_text_missing",
                             "reason": "rule_text is required to compile a checkable artifact"})
            continue

        # Reuse: the reverse closure says nothing this rule depends on moved, and
        # the previous artifact still verifies. Reuse copies bytes, never recompiles.
        reuse_entry = prev_entries.get(key)
        rule_node = f"rule:{rid}@{ver}"
        if (reuse_entry is not None and rule_node not in affected
                and (previous / reuse_entry["path"]).is_dir()):
            src = previous / reuse_entry["path"]
            dst = build / reuse_entry["path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst)
            kept[key] = {"rule_id": rid, "rule_version": ver, "dir": dst,
                         "compiled": bool(reuse_entry.get("compiled")),
                         "sha256": reuse_entry["sha256"],
                         "artifact_version": reuse_entry["artifact_version"]}
            reused.append(rule_node)
            statuses.append({"line": index, "rule_id": rid, "rule_version": ver,
                             "status": "reused", "artifact_version": reuse_entry["artifact_version"],
                             "compiled": bool(reuse_entry.get("compiled")),
                             "sha256": reuse_entry["sha256"]})
            continue
        rebuilt.append(rule_node)

        spec, issues = None, []
        path = _spec_path(specs_dir, rid, ver)
        if path.exists():
            try:
                spec = rulespec.load(path)
                if spec.rule_id != rid or spec.rule_version != ver:
                    raise rulespec.RuleSpecError(
                        f"spec identity {spec.key} does not match {rid}@{ver}")
                issues = rulespec.lint(spec, rule_text=text, strict_parts=True)
            except rulespec.RuleSpecError as exc:
                statuses.append({"line": index, "rule_id": rid, "rule_version": ver,
                                 "status": "error", "error_code": "rulespec_load_failed",
                                 "reason": str(exc)[:200]})
                continue
            errors = [issue for issue in issues if issue.severity == "error"]
            if errors:
                statuses.append({"line": index, "rule_id": rid, "rule_version": ver,
                                 "status": "error", "error_code": "rulespec_lint_failed",
                                 "reason": "; ".join(f"{i.code}:{i.detail}" for i in errors)[:300]})
                continue

        rule_dir = build / "rules" / rid / ver
        rule_dir.mkdir(parents=True, exist_ok=True)
        (rule_dir / "rule_text.md").write_text(text, encoding="utf-8")
        files.write_json(rule_dir / "rule.json", rule)
        sop_src = specs_dir / rid / "sop.md"
        if sop_src.exists():
            (rule_dir / "sop.md").write_text(sop_src.read_text(encoding="utf-8"), encoding="utf-8")

        meta = {
            "rule_id": rid,
            "rule_version": ver,
            "artifact_version": rulespec.artifact_version_for(rid, ver),
            "title": rule.get("title"),
            "rule_text_sha256": _text_sha256(text),
            "source_type": rule.get("source_type"),
            "general_policy_ref": rule.get("general_policy_ref"),
            "general_policy_version": rule.get("general_policy_version"),
            "compiled": spec is not None,
            "compile_engine": "authored-rulespec" if spec else "none",
            "lint_warnings": [i.as_dict() for i in issues if i.severity == "warn"],
        }
        if spec is not None:
            spec_dict = spec.to_dict()
            files.write_json(rule_dir / "rulespec.json", spec_dict)
            files.write_json(rule_dir / "policy.json", {
                "rule_id": rid,
                "rule_version": ver,
                "general_policy_version": rule.get("general_policy_version"),
                "thresholds": _thresholds(spec),
                "capabilities": spec.capabilities,
                "clarifications": [c.__dict__ for c in spec.clarifications],
            })
            meta["spec_digest"] = artifact_hash.digest_obj(spec_dict)
        files.write_json(rule_dir / "meta.json", meta)

        kept[key] = {"rule_id": rid, "rule_version": ver, "dir": rule_dir,
                     "compiled": spec is not None}
        statuses.append({"line": index, "rule_id": rid, "rule_version": ver, "status": "built",
                         "artifact_version": rulespec.artifact_version_for(rid, ver),
                         "compiled": spec is not None,
                         "spec_digest": meta.get("spec_digest")})

    engine_dir = build / "engine"
    engine_dir.mkdir(parents=True, exist_ok=True)
    policy_text = _load_policy_text(config, config_dir)
    files.write_json(engine_dir / "policy.json", {
        "schema_version": "1.3.1",
        "general": policy_text["general"],
        "supplement": policy_text["supplement"],
        "model": _model_public_config(config),
        "compile": {"engine": "authored-rulespec", "spec_version": capabilities.SPEC_VERSION},
    })
    files.write_json(engine_dir / "capabilities.json", capabilities.registry_snapshot())
    files.write_json(engine_dir / "engine_version.json", {
        "engine_spec": ENGINE_SPEC,
        "protocol_version": "1.3.1",
        "spec_version": capabilities.SPEC_VERSION,
    })
    engine_digest = artifact_hash.path_digest(engine_dir)

    entries = []
    for key, item in kept.items():
        entries.append({
            "rule_id": item["rule_id"],
            "rule_version": item["rule_version"],
            "artifact_version": item.get("artifact_version")
            or rulespec.artifact_version_for(item["rule_id"], item["rule_version"]),
            "path": f"rules/{item['rule_id']}/{item['rule_version']}",
            "sha256": item.get("sha256") or artifact_hash.path_digest(item["dir"]),
            "compiled": item["compiled"],
        })
    entries.sort(key=lambda e: (e["rule_id"], e["rule_version"]))
    manifest = artifacts.build_manifest(entries, {"path": "engine", "sha256": engine_digest})
    files.write_json(build / artifacts.MANIFEST_NAME, manifest)

    files.write_json(build / GRAPH_NAME, graph)
    pointer = {
        "schema_version": "1.3.1",
        "graph_digest": dependency.graph_digest(graph),
        "engine": {"path": "engine", "sha256": engine_digest},
        "entries": [{"rule_id": e["rule_id"], "rule_version": e["rule_version"],
                     "artifact_version": e["artifact_version"], "sha256": e["sha256"]}
                    for e in entries],
    }
    files.write_json(build / POINTER_NAME, pointer)

    counts = {"rules": len(rules), "built": len(entries),
              "compiled": sum(1 for e in entries if e["compiled"]),
              "error": sum(1 for s in statuses if s["status"] == "error"),
              "rebuilt": len(rebuilt), "reused": len(reused)}
    report = {
        "schema_version": "1.3.1",
        "command": COMMAND,
        "counts": counts,
        "engine": {"path": "engine", "sha256": engine_digest},
        "specs_dir": str(specs_dir),
        "incremental": {
            "previous": str(previous) if previous else None,
            "changed_nodes": changed,
            "affected_rules": sorted(affected),
            "rebuilt": rebuilt,
            "reused": reused,
        },
        "statuses": statuses,
    }
    files.write_json(build / "build_report.json", report)

    if resource_report:
        elapsed = time.monotonic() - started
        files.write_json(Path(resource_report), {
            "schema_version": "1.3.1",
            "command": COMMAND,
            "monotonic_seconds": round(elapsed, 3),
            "calls": {"rules_built": len(rebuilt), "rules_reused": len(reused),
                      "model_calls": 0, "unknown_costs": None},
            "price_version": config.get("resources", {}).get("price_version"),
        })

    return {
        "command": COMMAND,
        "out": str(build),
        "counts": counts,
        "artifact_digest": artifact_hash.path_digest(build),
        "failures": [s for s in statuses if s["status"] == "error"],
    }
