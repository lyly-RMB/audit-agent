"""`iterate` command: a diagnosis-driven rule-repair agent.

M4 replaced the M1 "defer everything" stub with a rule-grounded adjudicator.
M6-③ widens that adjudicator from a *threshold tuner* into an agent that
diagnoses a rule-semantics gap and applies a bounded, grounded repair:

  observe   read the unit's prediction trace (when --predictions is given) and
            the compiled spec, and compare them with the rule text
  diagnose  every decision carries a structured `diagnosis` (what the spec
            encodes, what was observed, the gap, the hypothesis)
  act       a small catalog of lint-verified patch builders, tried in order:
              threshold     a number the text states verbatim -> threshold_mm
              op            a registered op the text's degree words support
                            (e.g. gt -> gt_positive_int when the text says 正整数)
              applicability a declared metadata field + a value the text states
                            (e.g. language_mode eq 双语 for a 双语版 rule)
  verify    the patched spec must re-lint clean; the baseline stays read-only;
            a separate promotion gate decides whether the candidate may activate

Invariants (03 §M4, unchanged):
  * the baseline is read-only: any change to its digest aborts the run
  * a candidate directory is never an overwrite; it must not exist beforehand
  * every decision cites rule text, never a constant borrowed from elsewhere
  * an invented numeric criterion is still rejected before any patch is tried
"""

import re
import shutil
import time
from pathlib import Path

from core import artifacts, dependency, files, rulespec
from core.official import artifact_hash
from core.rulespec import APPLICABILITY_OPS

from . import validate
from .errors import CommandError

COMMAND = "iterate"
REPORT_NAME = "iteration_report.json"
GRAPH_NAME = "dependency_graph.json"
POINTER_NAME = "active_pointer.json"

# Units recognised in a teacher proposal. Deliberately narrow: we only adjudicate
# parameters the rule text itself can support.
UNIT_ALIASES = {"mm": "mm", "毫米": "mm", "cm": "cm", "厘米": "cm",
                "kg": "kg", "千克": "kg", "g": "g", "克": "g",
                "%": "%", "倍": "x", "天": "day", "个": "count"}
NUMBER_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(mm|毫米|cm|厘米|kg|千克|g|克|%|倍|天|个)")
LABEL_RE = re.compile(r"(?<![a-z])(pass|reject|ambiguous|通过|不通过|拒绝|驳回|无法判定)(?![a-z])",
                      re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"[。；;！!？?\n]")

# --- the repair catalog ------------------------------------------------------
# Declared metadata fields (元数据字段字典 §2/§3). An applicability patch may only
# gate on a field the protocol actually declares — never an invented condition.
DECLARED_FIELDS = (
    "market", "category", "power_mode", "declared_model", "old_model",
    "declared_bundle_model", "declared_component_models", "declared_host_model",
    "declared_generation", "declared_color_name", "declared_sizes",
    "declared_detachable", "declared_quantity", "declared_min_age",
    "declared_capacity_ml", "declared_height_cm", "declared_length_mm",
    "declared_width_mm", "declared_height_mm", "package_longest_edge_mm",
    "declared_use", "required_document_version", "language_mode",
    "required_faces", "opening_face", "is_accessory", "sold_separately",
    "reusable_case", "target_field", "image_color_mode",
)
# Enum-valued declared fields whose values the rule text can state verbatim.
FIELD_VALUES = {
    "language_mode": ("中文", "英文", "双语"),
    "power_mode": ("可充电",),
    "image_color_mode": ("grayscale",),
}
# An op swap is grounded only when the rule text carries the matching degree word.
OP_TEXT_ANCHORS = {
    "gt_positive_int": ("正整数",),
    "ge": ("不小于", "大于或等于", "至少"),
    "le": ("不大于", "小于或等于", "至多"),
    "gt": ("大于", "超过"),
    "lt": ("小于", "低于"),
    "eq": ("等于", "一致"),
}
# Longest first so gt_positive_int is not shadowed by gt.
_OP_ALTS = "|".join(sorted((op for op in APPLICABILITY_OPS if op in OP_TEXT_ANCHORS),
                           key=len, reverse=True))
OP_TOKEN_RE = re.compile(rf"(?<![A-Za-z_])({_OP_ALTS})(?![A-Za-z_])")


def _sentences(text: str) -> list:
    return [part.strip() for part in SENTENCE_SPLIT.split(text) if part.strip()]


def _quote(text: str, needles: list, fallback: int = 200) -> str:
    """Shortest sentence containing a needle, else the head of the rule."""
    for needle in needles:
        for sentence in _sentences(text):
            if needle and needle in sentence:
                return sentence
    return text.strip()[:fallback]


def _rule_ctx(base: Path, rule_id: str, version: str) -> dict | None:
    rule_dir = base / "rules" / rule_id / version
    if not rule_dir.is_dir():
        return None
    text_path = rule_dir / "rule_text.md"
    spec_path = rule_dir / "rulespec.json"
    return {
        "rule_id": rule_id,
        "rule_version": version,
        "dir": rule_dir,
        "text": text_path.read_text(encoding="utf-8") if text_path.exists() else "",
        "spec_path": spec_path if spec_path.exists() else None,
        "spec": files.read_json(spec_path) if spec_path.exists() else None,
    }


def _numeric_claims(proposal: str) -> list:
    claims = []
    for raw, unit in NUMBER_RE.findall(proposal):
        value = float(raw)
        claims.append({"value": value, "unit": UNIT_ALIASES[unit], "raw": raw, "raw_unit": unit})
    return claims


def _text_has_number(text: str, claim: dict) -> bool:
    """The rule text must state this number *with the same unit*, not a lookalike."""
    pattern = re.compile(rf"{re.escape(claim['raw'])}(?:\s*)(?:{re.escape(claim['raw_unit'])})")
    return bool(pattern.search(text))


# --- patch builders: each returns a grounded patch dict or None --------------

def _patch_threshold(spec: dict, claim: dict) -> dict | None:
    """Minimal diff: set threshold_mm on the check that already declares one."""
    for check in spec.get("checks") or []:
        if "threshold_mm" in check:
            if check["threshold_mm"] == claim["value"]:
                return None  # already satisfied: nothing to change
            return {"kind": "threshold", "check_id": check.get("id"), "field": "threshold_mm",
                    "from": check["threshold_mm"], "to": claim["value"]}
    return None


def _has_threshold_slot(spec: dict) -> bool:
    return any("threshold_mm" in check for check in spec.get("checks") or [])


def _patch_op(ctx: dict, proposal: str) -> dict | None:
    """Swap a registered op when the rule text's degree words support it.

    Grounded three ways: the op token is registered, the text carries the matching
    anchor phrase, and a real slot (applicability condition or check) currently
    uses a different op. The patched spec is re-linted before it is kept.
    """
    spec, text = ctx["spec"], ctx["text"]
    seen = []
    for token in OP_TOKEN_RE.findall(proposal):
        if token in seen:
            continue
        seen.append(token)
        anchors = OP_TEXT_ANCHORS.get(token) or ()
        if not any(anchor in text for anchor in anchors):
            continue
        for index, cond in enumerate((spec.get("applicability") or {}).get("all") or []):
            if cond.get("op") and cond["op"] != token:
                return {"kind": "op", "target": "applicability", "index": index,
                        "check_id": f"applicability.all[{index}]", "field": "op",
                        "from": cond["op"], "to": token}
        for check in spec.get("checks") or []:
            if check.get("op") and check["op"] != token:
                return {"kind": "op", "target": "check", "check_id": check.get("id"),
                        "field": "op", "from": check["op"], "to": token}
    return None


def _patch_applicability(ctx: dict, proposal: str) -> dict | None:
    """Insert a declared-field applicability gate the rule text states verbatim."""
    spec, text = ctx["spec"], ctx["text"]
    existing = {(c.get("field"), c.get("op"), c.get("value"))
                for c in (spec.get("applicability") or {}).get("all") or []}
    for field in DECLARED_FIELDS:
        if field not in proposal:
            continue
        for value in FIELD_VALUES.get(field, ()):
            if value in proposal and value in text:
                condition = {"field": "metadata." + field, "op": "eq", "value": value}
                key = (condition["field"], condition["op"], condition["value"])
                if key not in existing:
                    return {"kind": "applicability", **condition}
    return None


def _derive_views(rule_dir: Path, spec_dict: dict) -> None:
    """Keep policy.json / meta.json in step with the patched rulespec."""
    policy_path = rule_dir / "policy.json"
    if policy_path.exists():
        policy = files.read_json(policy_path)
        policy["thresholds"] = {
            check.get("id"): check["threshold_mm"]
            for check in spec_dict.get("checks") or []
            if "threshold_mm" in check}
        files.write_json(policy_path, policy)
    meta_path = rule_dir / "meta.json"
    if meta_path.exists():
        meta = files.read_json(meta_path)
        meta["spec_digest"] = artifact_hash.digest_obj(spec_dict)
        files.write_json(meta_path, meta)


def _apply_patch(ctx: dict, patch: dict) -> tuple:
    """Write any catalog patch to the candidate spec, then re-lint it from disk."""
    spec = ctx["spec"]
    kind = patch["kind"]
    if kind in ("threshold", "op") and patch.get("target") != "applicability":
        for check in spec.get("checks") or []:
            if check.get("id") == patch["check_id"]:
                check[patch["field"]] = patch["to"]
    elif kind == "op" and patch.get("target") == "applicability":
        spec["applicability"]["all"][patch["index"]]["op"] = patch["to"]
    elif kind == "applicability":
        spec.setdefault("applicability", {}).setdefault("all", []).append(
            {"field": patch["field"], "op": patch["op"], "value": patch["value"]})
    files.write_json(ctx["spec_path"], spec)
    try:
        reloaded = rulespec.load(ctx["spec_path"])
        issues = rulespec.lint(reloaded, rule_text=ctx["text"], strict_parts=True)
    except rulespec.RuleSpecError as exc:
        return False, f"patched spec does not load: {exc}"
    errors = [issue for issue in issues if issue.severity == "error"]
    if errors:
        return False, "patched spec fails lint: " + "; ".join(f"{i.code}:{i.detail}" for i in errors[:2])
    normalized = reloaded.to_dict()
    files.write_json(ctx["spec_path"], normalized)
    _derive_views(ctx["dir"], normalized)
    return True, artifact_hash.digest_obj(normalized)


def _revert(ctx: dict, original: dict) -> None:
    files.write_json(ctx["spec_path"], original)
    _derive_views(ctx["dir"], original)


def _patch_description(patch: dict) -> str:
    if patch["kind"] == "applicability":
        return f"applicability += {patch['field']} {patch['op']} {patch['value']}"
    return f"{patch['check_id']}.{patch['field']} {patch['from']} -> {patch['to']}"


def _diagnose(ctx: dict, pred: dict | None, decision: dict) -> dict:
    """Structured observe->hypothesis trace attached to every decision."""
    spec = (ctx["spec"] if ctx else None) or {}
    app = [{"field": c.get("field"), "op": c.get("op"), "value": c.get("value")}
           for c in (spec.get("applicability") or {}).get("all") or []]
    checks = [{"id": c.get("id"), "type": c.get("type"),
               **({"op": c["op"]} if "op" in c else {})}
              for c in spec.get("checks") or []]
    observed = None
    if pred:
        observed = {"conclusion": pred.get("conclusion") or pred.get("label"),
                    "reason_code": pred.get("reason_code"),
                    "applicability": pred.get("applicability")}
    verdict = decision["decision"]
    if verdict == "accept":
        gap = "spec 与正文一致的可落地参数差异：" + _patch_description(decision["patch"])
        hypothesis = f"应用 {decision['patch']['kind']} 补丁（正文支持，过 linter）"
    elif verdict == "reject":
        gap = decision["reason"]
        hypothesis = "拒绝：判据无正文支持或改动后 spec 不合法，引用原文"
    else:
        gap = decision["reason"]
        hypothesis = "defer：建议无法落到当前产物的可校验参数位"
    return {
        "rule_id": ctx["rule_id"] if ctx else None,
        "rule_version": ctx["rule_version"] if ctx else None,
        "spec_encodes": {"applicability": app, "checks": checks},
        "observed": observed,
        "gap": gap,
        "hypothesis": hypothesis,
    }


def run(base_dir, feedback_path, repair_input_path, out_dir, predictions_path=None) -> dict:
    started = time.monotonic()
    base = Path(base_dir)
    if not base.is_dir():
        raise CommandError("base_missing", f"baseline build directory not found: {base}")
    before = artifact_hash.path_digest(base)
    base_manifest = artifacts.read_manifest(base)
    problems = artifacts.verify_manifest(base)
    if problems:
        raise CommandError("base_manifest_invalid",
                           "baseline manifest does not verify: " + "; ".join(problems[:3]))

    packet = files.read_json(feedback_path)
    errors = validate.feedback_errors(packet)
    if errors:
        raise CommandError("feedback_schema_invalid", "; ".join(errors[:3]))
    if packet["base_artifact_sha256"] != before:
        raise CommandError(
            "feedback_baseline_mismatch",
            f"feedback.base_artifact_sha256={packet['base_artifact_sha256']} "
            f"does not match baseline digest={before}")

    units = {}
    for row in files.read_rows(repair_input_path, missing_ok=False):
        unit_id = row.get("audit_unit_id") if isinstance(row, dict) else None
        if isinstance(unit_id, str):
            units[unit_id] = row

    # Optional prediction trace: enriches the diagnosis, never required.
    predictions = {}
    if predictions_path:
        for row in files.read_rows(predictions_path, missing_ok=False):
            unit_id = row.get("audit_unit_id") if isinstance(row, dict) else None
            if isinstance(unit_id, str):
                predictions[unit_id] = row

    candidate = Path(out_dir)
    if candidate.exists():
        raise CommandError("candidate_exists",
                           f"candidate directory must not exist: {candidate}")
    shutil.copytree(base, candidate)

    decisions, changed_entries, applied = [], {}, []
    for item in packet["items"]:
        packet_id = item["packet_id"]
        unit_id = item["audit_unit_id"]
        proposal = (item.get("teacher_proposal") or "").strip()
        decision = {"packet_id": packet_id, "decision": "defer", "reason": "",
                    "rule_citations": [], "audit_unit_id": unit_id}
        pred = predictions.get(unit_id)

        unit = units.get(unit_id)
        if unit is None:
            decision["reason"] = "repair 输入中没有该 audit_unit_id，无法把建议落到任何产物上"
            decision["diagnosis"] = _diagnose(None, pred, decision)
            decisions.append(decision)
            continue
        rule_id = unit.get("rule_id")
        version = unit.get("rule_version")
        ctx = _rule_ctx(candidate, rule_id, version) if isinstance(rule_id, str) else None
        if ctx is None or not ctx["text"]:
            decision["reason"] = f"baseline 缺少 {rule_id}@{version} 的编译产物，建议无处落地"
            decision["diagnosis"] = _diagnose(ctx, pred, decision)
            decisions.append(decision)
            continue
        if not proposal:
            decision["reason"] = "教师建议为空，不构成可裁决主张"
            decision["diagnosis"] = _diagnose(ctx, pred, decision)
            decisions.append(decision)
            continue

        claims = _numeric_claims(proposal)
        unsupported = [claim for claim in claims if not _text_has_number(ctx["text"], claim)]

        # --- reject: an invented criterion (guard runs before any patch) -----
        if unsupported:
            cite = _quote(ctx["text"], [unsupported[0]["raw"]])
            decision.update({
                "decision": "reject",
                "reason": (f"建议以 {unsupported[0]['raw']}{unsupported[0]['raw_unit']} 为判据，"
                           f"但规则正文未出现该数值；不得借外部常量补齐规则口径"),
                "rule_citations": [cite],
            })
            decision["diagnosis"] = _diagnose(ctx, pred, decision)
            decisions.append(decision)
            continue

        # --- the repair catalog: first grounded patch wins -------------------
        patch = None
        if claims:
            patch = _patch_threshold(ctx["spec"], claims[0])
        if patch is None:
            patch = _patch_op(ctx, proposal)
        if patch is None:
            patch = _patch_applicability(ctx, proposal)

        if patch is not None:
            original = files.read_json(ctx["spec_path"])
            ok, detail = _apply_patch(ctx, patch)
            if not ok:
                _revert(ctx, original)
                decision.update({"decision": "reject",
                                 "reason": f"改动后 RuleSpec 不合法：{detail}",
                                 "rule_citations": [_quote(ctx["text"], [])]})
                decision["diagnosis"] = _diagnose(ctx, pred, decision)
                decisions.append(decision)
                continue
            anchor = patch.get("value") if patch["kind"] == "applicability" else \
                (claims[0]["raw"] if claims else patch["to"])
            decision.update({
                "decision": "accept",
                "reason": (_patch_description(patch) + f"（{patch['kind']} 补丁，规则正文支持）"),
                "rule_citations": [_quote(ctx["text"], [str(anchor)])],
                "patch": patch,
            })
            changed_entries[artifacts.entry_key(rule_id, version)] = ctx["dir"]
            applied.append({"rule_id": rule_id, "rule_version": version, **patch})
            decision["diagnosis"] = _diagnose(ctx, pred, decision)
            decisions.append(decision)
            continue

        # --- supported number but no writable slot: needs engineering --------
        if claims and not _has_threshold_slot(ctx["spec"]):
            decision.update({
                "decision": "defer",
                "reason": (f"规则正文确实提到 {claims[0]['raw']}{claims[0]['raw_unit']}，"
                           "但当前 RuleSpec 没有可写该数值的参数位，需人工改写规则实现"),
                "rule_citations": [_quote(ctx["text"], [claims[0]["raw"]])],
            })
            decision["diagnosis"] = _diagnose(ctx, pred, decision)
            decisions.append(decision)
            continue

        # --- label-only claims: no artifact change is justified --------------
        labels = LABEL_RE.findall(proposal)
        if labels:
            decision.update({
                "decision": "defer",
                "reason": (f"建议只改结论（{labels[0]}），没有给出可校验的规则依据；"
                           "单条教师结论不足以改写 RuleSpec"),
                "rule_citations": [_quote(ctx["text"], [])],
            })
            decision["diagnosis"] = _diagnose(ctx, pred, decision)
            decisions.append(decision)
            continue

        decision["reason"] = "建议没有可对照规则正文的结构化主张，无法裁决"
        decision["diagnosis"] = _diagnose(ctx, pred, decision)
        decisions.append(decision)

    # --- reseal the candidate so its manifest/pointer describe the patch ---
    if applied:
        entries = []
        for entry in base_manifest["entries"]:
            key = artifacts.entry_key(entry["rule_id"], entry["rule_version"])
            item = dict(entry)
            if key in changed_entries:
                item["sha256"] = artifact_hash.path_digest(changed_entries[key])
            entries.append(item)
        manifest = artifacts.build_manifest(entries, base_manifest["engine"])
        files.write_json(candidate / artifacts.MANIFEST_NAME, manifest)

        graph_path = candidate / GRAPH_NAME
        if graph_path.exists():
            graph = files.read_json(graph_path)
            for patch in applied:
                node = f"rule:{patch['rule_id']}@{patch['rule_version']}"
                spec = files.read_json(candidate / "rules" / patch["rule_id"]
                                       / patch["rule_version"] / "rulespec.json")
                if node in graph["nodes"]:
                    graph["nodes"][node]["hash"] = artifact_hash.digest_obj(spec)
            files.write_json(graph_path, graph)
        pointer_path = candidate / POINTER_NAME
        if pointer_path.exists():
            pointer = files.read_json(pointer_path)
            for entry in pointer["entries"]:
                key = artifacts.entry_key(entry["rule_id"], entry["rule_version"])
                if key in changed_entries:
                    entry["sha256"] = artifact_hash.path_digest(changed_entries[key])
            if graph_path.exists():
                pointer["graph_digest"] = dependency.graph_digest(files.read_json(graph_path))
            files.write_json(pointer_path, pointer)

    action = "changed" if applied else "no_change"
    patches_by_kind = {}
    for patch in applied:
        patches_by_kind[patch["kind"]] = patches_by_kind.get(patch["kind"], 0) + 1
    report = {
        "schema_version": "1.3.1",
        "command": COMMAND,
        "action": action,
        "base_artifact_sha256": before,
        "candidate_artifact_sha256": artifact_hash.path_digest(candidate),
        "feedback_id": packet["feedback_id"],
        "base_rules": len(base_manifest.get("entries", [])),
        "applied_patches": applied,
        "decisions": decisions,
        "agent": {
            "mode": "diagnosis-driven",
            "catalog": ["threshold", "op", "applicability"],
            "predictions_provided": bool(predictions_path),
            "patches_by_kind": patches_by_kind,
            "diagnosed": len(decisions),
        },
    }
    files.write_json(candidate / REPORT_NAME, report)

    after = artifact_hash.path_digest(base)
    if after != before:
        raise CommandError("baseline_mutated",
                           "baseline digest changed during iterate; candidate discarded")
    if artifact_hash.path_digest(candidate) == before:
        raise CommandError("candidate_not_distinct",
                           "candidate digest equals baseline: report was not written")

    return {"command": COMMAND, "candidate": str(candidate), "action": action,
            "base_artifact_sha256": before,
            "decisions": {"accept": sum(1 for d in decisions if d["decision"] == "accept"),
                          "reject": sum(1 for d in decisions if d["decision"] == "reject"),
                          "defer": sum(1 for d in decisions if d["decision"] == "defer")},
            "patches_by_kind": patches_by_kind,
            "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3)}