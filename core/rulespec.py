"""RuleSpec DSL: load, structure, and lint.

A RuleSpec is the compiled, checkable form of one rule version. It is JSON so it
can be hashed, diffed and versioned; the decider only ever consumes this plus the
evidence store. The DSL never embeds a verdict — only parameters.
"""

from dataclasses import dataclass, field
from typing import Optional

from . import capabilities, files

MAX_QUOTE = 4096

APPLICABILITY_OPS = ("eq", "ne", "in", "not_in", "gt", "lt", "ge", "le", "exists",
                     "is_true", "is_false", "truthy", "falsy", "gt_positive_int")
UNKNOWN_POLICIES = ("ambiguous_with_missing_conditions", "ambiguous", "defer_to_check")
LABELS = ("pass", "reject", "ambiguous")
SEVERITY_ERROR = "error"
SEVERITY_WARN = "warn"


class RuleSpecError(ValueError):
    pass


@dataclass
class Issue:
    severity: str
    code: str
    detail: str

    def as_dict(self) -> dict:
        return {"severity": self.severity, "code": self.code, "detail": self.detail}


@dataclass
class Condition:
    field: str
    op: str
    value: object = None


@dataclass
class Applicability:
    all: list = field(default_factory=list)          # list[Condition]
    unknown_policy: str = "ambiguous_with_missing_conditions"
    short_circuit_false: bool = True


@dataclass
class EvidenceNeed:
    need: str
    fields: list = field(default_factory=list)
    when: Optional[str] = None
    scope: Optional[str] = None

    def as_dict(self) -> dict:
        out = {"need": self.need}
        if self.fields:
            out["fields"] = list(self.fields)
        if self.when:
            out["when"] = self.when
        if self.scope:
            out["scope"] = self.scope
        return out


@dataclass
class PriorityGroup:
    group: str
    checks: list
    on_violated: str
    reason_code: str
    note: Optional[str] = None


@dataclass
class CheckSpec:
    id: str
    type: str
    params: dict = field(default_factory=dict)
    decisive: bool = True

    def as_dict(self) -> dict:
        out = {"id": self.id, "type": self.type}
        out.update(self.params)
        out["decisive"] = self.decisive
        return out


@dataclass
class Clarification:
    gap_type: str
    rule_quotes: list
    affected_branches: list
    unaffected_branches: list
    runtime_policy: dict


@dataclass
class RuleSpec:
    rule_id: str
    rule_version: str
    spec_version: str = capabilities.SPEC_VERSION
    source: dict = field(default_factory=dict)
    applicability: Applicability = field(default_factory=Applicability)
    evidence_needs: list = field(default_factory=list)
    priority_groups: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    capabilities: list = field(default_factory=list)
    clarifications: list = field(default_factory=list)
    notes: Optional[str] = None

    # --- convenience -------------------------------------------------------
    @property
    def key(self) -> str:
        return f"{self.rule_id}@{self.rule_version}"

    @property
    def artifact_version(self) -> str:
        return artifact_version_for(self.rule_id, self.rule_version)

    def check_by_id(self, check_id: str) -> Optional[CheckSpec]:
        for check in self.checks:
            if check.id == check_id:
                return check
        return None

    def digest(self) -> str:
        return files_digest_of(self.to_dict())

    def to_dict(self) -> dict:
        out = {
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "spec_version": self.spec_version,
            "source": self.source,
            "applicability": {
                "all": [{"field": c.field, "op": c.op, "value": c.value}
                        for c in self.applicability.all],
                "unknown_policy": self.applicability.unknown_policy,
                "short_circuit_false": self.applicability.short_circuit_false,
            },
            "evidence_needs": [n.as_dict() for n in self.evidence_needs],
            "priority_groups": [
                {"group": g.group, "checks": list(g.checks),
                 "on_violated": g.on_violated, "reason_code": g.reason_code,
                 **({"note": g.note} if g.note else {})}
                for g in self.priority_groups
            ],
            "checks": [c.as_dict() for c in self.checks],
            "capabilities": list(self.capabilities),
            "clarifications": [c.__dict__ for c in self.clarifications],
        }
        if self.notes:
            out["notes"] = self.notes
        return out


def files_digest_of(obj) -> str:
    from .official import artifact_hash
    return artifact_hash.digest_obj(obj)


def artifact_version_for(rule_id: str, rule_version: str, revision: int = 1) -> str:
    """Artifact version label, e.g. b001-3.1-v1. Deterministic, no timestamps."""
    return f"{rule_id.lower()}-{rule_version}-v{revision}"


TOP_KEYS = {"rule_id", "rule_version", "spec_version", "source", "applicability",
            "evidence_needs", "priority_groups", "checks", "capabilities",
            "clarifications", "notes"}
SOURCE_KEYS = {"file", "sha256", "quotes"}
APPLICABILITY_KEYS = {"all", "unknown_policy", "short_circuit_false"}
CONDITION_KEYS = {"field", "op", "value"}
NEED_KEYS = {"need", "fields", "when", "scope"}
GROUP_KEYS = {"group", "checks", "on_violated", "reason_code", "note"}
CHECK_KEYS = {"id", "type", "decisive"}
PARAM_ROOTS = ("ev", "meta", "task")


def load(path) -> RuleSpec:
    """Load and structurally validate a RuleSpec file."""
    data = files.read_json(path)
    return from_dict(data, path=path)


def from_dict(data: dict, path=None) -> RuleSpec:
    if not isinstance(data, dict):
        raise RuleSpecError("RuleSpec must be a JSON object")
    unknown = set(data) - TOP_KEYS
    if unknown:
        raise RuleSpecError(f"unknown RuleSpec keys: {sorted(unknown)}")
    for key in ("rule_id", "rule_version"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise RuleSpecError(f"missing or empty {key}")

    spec_version = data.get("spec_version", capabilities.SPEC_VERSION)
    if spec_version != capabilities.SPEC_VERSION:
        raise RuleSpecError(f"unsupported spec_version: {spec_version}")

    source = data.get("source") or {}
    unknown_source = set(source) - SOURCE_KEYS
    if unknown_source:
        raise RuleSpecError(f"unknown source keys: {sorted(unknown_source)}")

    applicability_raw = data.get("applicability") or {}
    unknown_app = set(applicability_raw) - APPLICABILITY_KEYS
    if unknown_app:
        raise RuleSpecError(f"unknown applicability keys: {sorted(unknown_app)}")
    conditions = []
    for raw in applicability_raw.get("all") or []:
        unknown_cond = set(raw) - CONDITION_KEYS
        if unknown_cond:
            raise RuleSpecError(f"unknown applicability condition keys: {sorted(unknown_cond)}")
        conditions.append(Condition(field=raw["field"], op=raw["op"], value=raw.get("value")))

    needs = []
    for raw in data.get("evidence_needs") or []:
        unknown_need = set(raw) - NEED_KEYS
        if unknown_need:
            raise RuleSpecError(f"unknown evidence_need keys: {sorted(unknown_need)}")
        needs.append(EvidenceNeed(need=raw["need"], fields=list(raw.get("fields") or []),
                                  when=raw.get("when"), scope=raw.get("scope")))

    groups = []
    for raw in data.get("priority_groups") or []:
        unknown_group = set(raw) - GROUP_KEYS
        if unknown_group:
            raise RuleSpecError(f"unknown priority_group keys: {sorted(unknown_group)}")
        groups.append(PriorityGroup(group=raw["group"], checks=list(raw["checks"]),
                                    on_violated=raw["on_violated"],
                                    reason_code=raw["reason_code"], note=raw.get("note")))

    checks = []
    seen_ids = set()
    for raw in data.get("checks") or []:
        if not isinstance(raw, dict) or "id" not in raw or "type" not in raw:
            raise RuleSpecError(f"check requires id and type: {raw!r}")
        if raw["id"] in seen_ids:
            raise RuleSpecError(f"duplicate check id: {raw['id']}")
        seen_ids.add(raw["id"])
        params = {k: v for k, v in raw.items() if k not in CHECK_KEYS}
        checks.append(CheckSpec(id=raw["id"], type=raw["type"], params=params,
                                decisive=bool(raw.get("decisive", True))))

    clarifications = []
    for raw in data.get("clarifications") or []:
        clarifications.append(Clarification(
            gap_type=raw.get("gap_type", ""),
            rule_quotes=list(raw.get("rule_quotes") or []),
            affected_branches=list(raw.get("affected_branches") or []),
            unaffected_branches=list(raw.get("unaffected_branches") or []),
            runtime_policy=dict(raw.get("runtime_policy") or {})))

    spec = RuleSpec(
        rule_id=data["rule_id"],
        rule_version=data["rule_version"],
        spec_version=spec_version,
        source=source,
        applicability=Applicability(
            all=conditions,
            unknown_policy=applicability_raw.get("unknown_policy", "ambiguous_with_missing_conditions"),
            short_circuit_false=bool(applicability_raw.get("short_circuit_false", True)),
        ),
        evidence_needs=needs,
        priority_groups=groups,
        checks=checks,
        capabilities=list(data.get("capabilities") or []),
        clarifications=clarifications,
        notes=data.get("notes"),
    )
    return spec


def lint(spec: RuleSpec, rule_text: Optional[str] = None,
         strict_parts=False) -> list:
    """Static checks before a RuleSpec may enter a build directory.

    `strict_parts` turns "part not implemented yet" into an error; the CLI keeps
    it as a warning until M2/M3 land the check parts.
    """
    issues: list = []

    def add(severity, code, detail):
        issues.append(Issue(severity, code, detail))

    source = spec.source or {}
    if not source.get("file"):
        add(SEVERITY_ERROR, "source_file_missing", "source.file must name the rule source")
    sha = source.get("sha256")
    if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        add(SEVERITY_ERROR, "source_sha256_invalid", "source.sha256 must be 64 lowercase hex chars")
    quotes = source.get("quotes") or []
    if not quotes:
        add(SEVERITY_ERROR, "source_quotes_missing", "at least one verbatim rule quote is required")
    for i, quote in enumerate(quotes):
        if not isinstance(quote, str) or not quote.strip() or len(quote) > MAX_QUOTE:
            add(SEVERITY_ERROR, "source_quote_invalid", f"quotes[{i}] must be non-empty text")
        elif rule_text and quote.strip() not in rule_text:
            add(SEVERITY_ERROR, "source_quote_not_verbatim",
                f"quotes[{i}] is not a substring of the rule text")

    if not spec.applicability.all:
        add(SEVERITY_WARN, "applicability_empty",
            "no applicability condition: rule is treated as always applicable")
    for i, cond in enumerate(spec.applicability.all):
        if not isinstance(cond.field, str) or not cond.field:
            add(SEVERITY_ERROR, "applicability_field_missing", f"all[{i}].field is empty")
        if not cond.field.startswith(("metadata.", "meta.", "task.")):
            add(SEVERITY_ERROR, "applicability_field_root",
                f"all[{i}].field must start with metadata./meta./task.: {cond.field!r}")
        if cond.op not in APPLICABILITY_OPS:
            add(SEVERITY_ERROR, "applicability_op_unknown", f"all[{i}].op unknown: {cond.op!r}")
        if cond.op in ("eq", "ne", "gt", "lt", "ge", "le", "in", "not_in") and cond.value is None:
            add(SEVERITY_ERROR, "applicability_value_missing",
                f"all[{i}] op {cond.op} requires a value")
    if spec.applicability.unknown_policy not in UNKNOWN_POLICIES:
        add(SEVERITY_ERROR, "applicability_unknown_policy",
            f"unknown_policy not recognised: {spec.applicability.unknown_policy!r}")

    for i, need in enumerate(spec.evidence_needs):
        if need.need not in capabilities.EXTRACTORS:
            add(SEVERITY_ERROR, "evidence_need_unknown", f"evidence_needs[{i}].need unknown: {need.need!r}")
        elif not capabilities.part_version_implemented(capabilities.EXTRACTORS[need.need]):
            add(SEVERITY_WARN, "extractor_not_implemented", f"{need.need} has no code yet")

    check_ids = {c.id for c in spec.checks}
    for i, group in enumerate(spec.priority_groups):
        if not group.checks:
            add(SEVERITY_ERROR, "priority_group_empty", f"priority_groups[{i}] has no checks")
        for check_id in group.checks:
            if check_id not in check_ids:
                add(SEVERITY_ERROR, "priority_group_unknown_check",
                    f"priority_groups[{i}] cites unknown check: {check_id}")
        if group.on_violated not in LABELS:
            add(SEVERITY_ERROR, "priority_group_label", f"priority_groups[{i}].on_violated invalid")
        if not group.reason_code:
            add(SEVERITY_ERROR, "priority_group_reason", f"priority_groups[{i}].reason_code empty")

    for check in spec.checks:
        if check.type not in capabilities.CHECK_TYPES:
            add(SEVERITY_ERROR, "check_type_unknown", f"check {check.id} has unknown type {check.type!r}")
        elif not capabilities.part_version_implemented(capabilities.CHECK_TYPES[check.type]):
            add(SEVERITY_WARN if not strict_parts else SEVERITY_ERROR,
                "check_not_implemented", f"check {check.id} type {check.type} has no code yet")
        _lint_params(check, spec, add)

    for token in spec.capabilities:
        kind, name, version = capabilities.resolve_capability(token)
        if kind is None:
            add(SEVERITY_ERROR, "capability_prefix", f"capability token malformed: {token!r}")
            continue
        if version is None:
            add(SEVERITY_ERROR, "capability_unresolved", f"capability not in registry: {token!r}")

    if spec.rule_id in str(spec.to_dict()["checks"]):
        add(SEVERITY_ERROR, "rule_id_hardcoded_in_checks",
            "check parameters must not contain the rule_id (parts are rule-agnostic)")

    return issues


def _lint_params(check, spec, add) -> None:
    """Per-check static parameters: DSL paths and minimum required keys."""
    def path_error(field_name: str, value) -> None:
        if value is None:
            return
        if not isinstance(value, str):
            add(SEVERITY_ERROR, "param_path_type", f"check {check.id}.{field_name} must be a string")
            return
        if not value.startswith(PARAM_ROOTS):
            add(SEVERITY_ERROR, "param_path_root",
                f"check {check.id}.{field_name} must reference ev./meta./task.: {value!r}")

    for key in ("left", "right", "target", "start", "end", "edge_field", "at",
                "min_field", "max_field", "range_field", "base", "trigger",
                "condition_field", "source", "contains", "field"):
        path_error(key, check.params.get(key))
    for key in ("fields", "targets"):
        for i, value in enumerate(check.params.get(key) or []):
            # Bare names ("型号") are label names resolved by the view; dotted names
            # must be DSL paths.
            if isinstance(value, str) and "." in value:
                path_error(f"{key}[{i}]", value)
    if check.type in ("normalized_equal", "date_interval_contains") and not check.params:
        add(SEVERITY_ERROR, "param_empty", f"check {check.id} of type {check.type} has no parameters")
    if check.type == "regex_match":
        pattern = check.params.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            add(SEVERITY_ERROR, "regex_pattern_missing", f"check {check.id} needs a pattern")
        else:
            import re
            try:
                re.compile(pattern)
            except re.error as exc:
                add(SEVERITY_ERROR, "regex_invalid", f"check {check.id} pattern invalid: {exc}")
    if check.type == "carrier_by_edge":
        if not isinstance(check.params.get("threshold_mm"), (int, float)):
            add(SEVERITY_ERROR, "threshold_missing",
                f"check {check.id} carrier_by_edge needs a numeric threshold_mm")
    if check.type == "exact_text_present":
        text = check.params.get("text")
        texts = check.params.get("texts")
        if isinstance(text, str) and text.strip():
            pass
        elif isinstance(texts, list) and texts and all(isinstance(t, str) and t.strip() for t in texts):
            pass
        else:
            add(SEVERITY_ERROR, "exact_text_missing",
                f"check {check.id} needs exact text (text or non-empty texts)")
    for key in ("threshold_mm", "min", "total", "count", "n", "days"):
        if key in check.params and not isinstance(check.params[key], (int, float)):
            add(SEVERITY_ERROR, "numeric_param", f"check {check.id}.{key} must be numeric")


def load_and_lint(path) -> tuple:
    spec = load(path)
    issues = lint(spec)
    return spec, issues
