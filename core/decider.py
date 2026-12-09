"""Three-value decider (02 §4.3).

Order is fixed: applicability -> declared conflict groups -> proven violation ->
decisive unknown -> all satisfied. The decider never calls a model; it only reads
the evidence store and the RuleSpec.
"""

from dataclasses import dataclass, field

from core import checks
from core.checks.parts import SAT, UNKNOWN, VIOLATED

APPLICABLE = "applicable"
NOT_APPLICABLE = "not_applicable"
APP_UNKNOWN = "unknown"

TRUE_TEXT = ("true", "yes", "y", "1")
FALSE_TEXT = ("false", "no", "n", "0")


@dataclass
class Decision:
    label: str
    applicability: str
    reason_code: str
    reason: str
    evidence_ids: list = field(default_factory=list)
    missing_conditions: list = field(default_factory=list)
    results: dict = field(default_factory=dict)
    details: list = field(default_factory=list)


def _metadata_value(metadata: dict, field_path: str):
    """Walk nested metadata keys: `metadata.scenario.is_practice_box` -> metadata["scenario"]["is_practice_box"]."""
    key = field_path.split(".", 1)[-1] if field_path.startswith(("metadata.", "meta.")) else field_path
    node = metadata
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _compare(value, op: str, expected):
    if op == "exists":
        return value is not None
    if op == "is_true":
        return value is True or (isinstance(value, str) and value.strip().lower() in TRUE_TEXT)
    if op == "is_false":
        return value is False or (isinstance(value, str) and value.strip().lower() in FALSE_TEXT)
    if op == "truthy":
        return bool(value)
    if op == "falsy":
        return not value
    if op == "eq":
        return value == expected
    if op == "ne":
        return value != expected
    if op == "in":
        return value in (expected or [])
    if op == "not_in":
        return value not in (expected or [])
    try:
        number, target = float(value), float(expected)
    except (TypeError, ValueError):
        return False
    if op == "gt":
        return number > target
    if op == "lt":
        return number < target
    if op == "ge":
        return number >= target
    if op == "le":
        return number <= target
    raise ValueError(f"unsupported applicability op: {op}")


def eval_applicability(applicability, metadata: dict) -> tuple:
    """Return (state, missing_fields, failed_conditions)."""
    missing, failed = [], []
    for cond in applicability.all:
        if cond.op == "gt_positive_int":
            # R056: 数量缺失或不是正整数时判为 ambiguous —— an invalid operand is
            # "unknown", never a definite false (0 / -2 / 1.5 must not become
            # not_applicable, and 1.5 must not become applicable either)
            value = _metadata_value(metadata, cond.field)
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = None
            valid = (number is not None and not isinstance(value, bool)
                     and number > 0 and number.is_integer())
            if not valid:
                missing.append(cond.field)
                continue
            if not number > float(cond.value):
                failed.append(f"{cond.field}{cond.op}{cond.value!r}")
            continue
        if cond.op == "exists":
            value = _metadata_value(metadata, cond.field)
            if value is None:
                missing.append(cond.field)
            elif not _compare(value, "exists", cond.value):
                failed.append(cond.field)
            continue
        value = _metadata_value(metadata, cond.field)
        if value is None:
            missing.append(cond.field)
            if applicability.short_circuit_false:
                continue
            continue
        if not _compare(value, cond.op, cond.value):
            failed.append(f"{cond.field}{cond.op}{cond.value!r}")
    if failed and applicability.short_circuit_false:
        return NOT_APPLICABLE, [], failed
    if failed:
        return NOT_APPLICABLE, missing, failed
    if missing:
        return APP_UNKNOWN, missing, []
    return APPLICABLE, [], []


def decide(spec, view, task) -> Decision:
    metadata = task.get("metadata") or {}
    app, missing, _failed = eval_applicability(spec.applicability, metadata)
    if app == NOT_APPLICABLE:
        return Decision("pass", NOT_APPLICABLE, "rule_not_applicable",
                        "适用性条件明确不满足，本规则不适用于该商品，按通过处理。")
    if app == APP_UNKNOWN:
        return Decision("ambiguous", APP_UNKNOWN, "applicability_unknown",
                        "适用性所需的申报字段缺失：" + "、".join(missing)
                        + "；不得依据图片猜测。", missing_conditions=missing)

    context = checks.Context(view=view, spec=spec, task=task)
    results = {}
    for check in spec.checks:
        result = checks.run_part(check.type, context, check.params)
        result.decisive = check.decisive if result.status != VIOLATED else True
        results[check.id] = result

    for group in spec.priority_groups:
        if any(results[cid].status == VIOLATED for cid in group.checks if cid in results):
            used = [eid for cid in group.checks if cid in results
                    for eid in results[cid].used]
            return Decision(group.on_violated, APPLICABLE, group.reason_code,
                            group.note or "同一材料存在相互冲突的有效证据，按规则优先判为 ambiguous。",
                            evidence_ids=used, results=results)

    violations = [(cid, r) for cid, r in results.items() if r.status == VIOLATED]
    if violations:
        cid, first = violations[0]
        used = [eid for _cid, r in violations for eid in r.used]
        detail = "；".join(f"{c}:{r.detail}" for c, r in violations if r.detail)
        return Decision("reject", APPLICABLE, first.reason_code,
                        f"已证实不满足“{first.reason_code}”" + (f"（{detail}）" if detail else "") + "。",
                        evidence_ids=used, results=results, details=[first.detail])

    unknowns = [(cid, r) for cid, r in results.items() if r.status == UNKNOWN and r.decisive]
    if unknowns:
        used = [eid for _cid, r in unknowns for eid in r.used]
        detail = "；".join(f"{c}:{r.detail}" for c, r in unknowns if r.detail)
        return Decision("ambiguous", APPLICABLE, unknowns[0][1].reason_code or "insufficient_evidence",
                        "判定所需信息不可读或不可确认，按证据不足处理" + (f"（{detail}）" if detail else "") + "。",
                        evidence_ids=used, results=results)

    used = [eid for r in results.values() for eid in r.used]
    return Decision("pass", APPLICABLE, "all_satisfied",
                    "全部适用要求满足，未发现可证实的不符合或决定性未知。",
                    evidence_ids=used, results=results)
