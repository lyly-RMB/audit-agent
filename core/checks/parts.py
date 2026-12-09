"""Check parts: versioned pure functions `(view, params) -> Result`.

They are rule-agnostic: every difference between rules lives in parameters
(FR-BUILD-09). A part only reads facts from the evidence view.
"""

import re
from dataclasses import dataclass, field

from core import normalizers

from . import view as _view

PARTS_VERSION = "checks-0.1.0"
SAT, VIOLATED, UNKNOWN = "SAT", "VIOLATED", "UNKNOWN"


@dataclass
class Result:
    status: str
    reason_code: str = ""
    used: list = field(default_factory=list)
    decisive: bool = True
    detail: str = ""


@dataclass
class Context:
    view: object
    spec: object
    task: dict

    def lookup(self, path, label_id=None, material_id=None):
        return self.view.lookup(path, label_id=label_id, material_id=material_id)


def _ids(items) -> list:
    return [item.evidence_id for item in items if item is not None]


def _gap_from(status: str, path: str) -> str:
    return "field_absent" if status == "absent" else "field_unreadable"


# ---------------------------------------------------------------------------
def field_present(ctx: Context, params: dict) -> Result:
    fields = list(params.get("fields") or [])
    label_id = None
    if params.get("scope") == "same_label":
        label_id = ctx.view.preferred_label(fields)
    used, gaps = [], []
    for path in fields:
        status, _value, item = ctx.lookup(path, label_id)
        used += _ids([item])
        if status == "readable":
            continue
        if status in ("absent", "unknown"):
            if status == "absent" and any(item.readability == "unreadable"
                                          for item in ctx.view.items(path, label_id)):
                # clear on one page, unreadable on another: the field may exist
                # where it cannot be read, so this is a gap, not a proven absence
                gaps.append((UNKNOWN, path))
            else:
                gaps.append((VIOLATED if status == "absent" else UNKNOWN, path))
        else:
            gaps.append((UNKNOWN, path))
    if any(status == VIOLATED for status, _ in gaps):
        return Result(VIOLATED, params.get("reason_code", "field_absent"), used,
                      detail="missing: " + ",".join(p for s, p in gaps if s == VIOLATED))
    if gaps:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "field_unreadable"), used,
                      detail="unreadable: " + ",".join(p for _, p in gaps))
    return Result(SAT, "field_present_ok", used)


def _gate(ctx, params: dict) -> object:
    """Optional `gate` param: a check applies only when its condition holds.

    Returns True/False/None (None = undecidable). Parts use it so a conditional
    rule keeps a single check instead of an implication the decider cannot express.
    """
    gate = params.get("gate")
    if not gate:
        return True
    status, value, _item = ctx.lookup(gate["field"])
    if status != "readable":
        return None
    op = gate.get("op", "eq")
    expected = gate.get("value")
    if isinstance(expected, str) and expected.startswith(("ev.", "meta.", "task.")):
        target_status, expected, _ = ctx.lookup(expected)
        if target_status != "readable":
            return None
    if op.startswith("date_"):
        from core import normalizers as _norm
        left, left_code = _norm.gregorian_date_v1(str(value))
        right, right_code = _norm.gregorian_date_v1(str(expected))
        if left is None or right is None:
            return None
        return {"date_lt": left < right, "date_le": left <= right,
                "date_gt": left > right, "date_ge": left >= right}[op]
    if op == "eq":
        return value == expected
    if op == "ne":
        return value != expected
    if op == "exists":
        return value is not None
    if op == "contains":
        try:
            return str(expected) in str(value)
        except (TypeError, ValueError):
            return None
    if op == "not_contains":
        try:
            return str(expected) not in str(value)
        except (TypeError, ValueError):
            return None
    if op == "in":
        return value in (expected or [])
    try:
        if op == "gt":
            return float(value) > float(expected)
        if op == "ge":
            return float(value) >= float(expected)
        if op == "lt":
            return float(value) < float(expected)
        if op == "le":
            return float(value) <= float(expected)
    except (TypeError, ValueError):
        return None


def regex_match(ctx: Context, params: dict) -> Result:
    gate = _gate(ctx, params)
    if gate is None:
        return Result(UNKNOWN, "gate_undecidable", [], detail="condition for this branch is unknown")
    if gate is False:
        return Result(SAT, "gate_not_met", [])
    path = params["target"]
    status, value, item = ctx.lookup(path)
    used = _ids([item])
    if status in ("absent", "unreadable", "unknown"):
        return Result(UNKNOWN, _gap_from(status, path), used, detail=f"{path}={status}")
    if status == "conflict":
        return Result(UNKNOWN, "conflicting_values", used)
    if re.fullmatch(params["pattern"], str(value)):
        return Result(SAT, "format_ok", used)
    return Result(VIOLATED, params.get("reason_code", "format_mismatch"), used,
                  detail=f"{path}={value!r} !~ {params['pattern']}")


def normalized_equal(ctx: Context, params: dict) -> Result:
    norm = normalizers.get(params.get("normalizer", "nfkc_strip_v1"))
    left_status, left, left_item = ctx.lookup(params["left"])
    right_status, right, right_item = ctx.lookup(params["right"])
    used = _ids([left_item, right_item])
    for status in (left_status, right_status):
        if status in ("absent", "unreadable", "unknown", "conflict"):
            return Result(UNKNOWN, "equal_undecidable", used,
                          detail=f"left={left_status} right={right_status}")
    if norm(left) == norm(right):
        return Result(SAT, "equal_ok", used)
    return Result(VIOLATED, params.get("reason_code", "value_mismatch"), used,
                  detail=f"{left!r} != {right!r} ({params.get('normalizer')})")


def set_coverage(ctx: Context, params: dict) -> Result:
    source = params["source"]
    status, value, item = ctx.lookup(source)
    used = _ids([item])
    target_status, target, target_item = ctx.lookup(params["contains"])
    used += _ids([target_item])
    if status in ("absent", "unreadable", "unknown"):
        return Result(UNKNOWN, "coverage_undecidable", used, detail=f"{source}={status}")
    if target_status != "readable":
        return Result(UNKNOWN, "declared_model_unavailable", used)

    tokens = [token for token in re.split(r"[、,，;；/\s]+", str(value)) if token.strip()]
    if not tokens:
        return Result(VIOLATED, params.get("empty_reason_code", "coverage_empty"), used)
    wildcards = ("全部", "所有", "系列", "通用", "*")
    if params.get("reject_wildcards", True) and any(
            any(mark in token for mark in wildcards) for token in tokens):
        return Result(VIOLATED, params.get("wildcard_reason_code", "coverage_wildcard"), used,
                      detail=str(tokens))
    norm = normalizers.get(params.get("normalizer", "model_v1"))
    if params.get("mode") == "equal":
        expected = target if isinstance(target, (list, tuple)) else \
            [t for t in re.split(r"[、,，;；/\s]+", str(target)) if t.strip()]
        left_set = {norm(token) for token in tokens}
        right_set = {norm(token) for token in expected}
        if left_set == right_set:
            return Result(SAT, "coverage_equal_ok", used, detail=str(sorted(left_set)))
        return Result(VIOLATED, params.get("reason_code", "coverage_set_mismatch"), used,
                      detail=f"missing={sorted(right_set - left_set)} extra={sorted(left_set - right_set)}")
    if any(norm(token) == norm(target) for token in tokens):
        return Result(SAT, "coverage_ok", used)
    return Result(VIOLATED, params.get("reason_code", "model_not_covered"), used,
                  detail=f"{target!r} not in {tokens}")


def same_label_fields(ctx: Context, params: dict) -> Result:
    fields = list(params.get("fields") or [])
    label_ids = ctx.view.label_ids()
    if not label_ids:
        return Result(UNKNOWN, "label_boundary_unknown", [])
    used = []
    per_label = {}
    for label_id in label_ids:
        readable = {}
        for path in fields:
            status, value, item = ctx.lookup(path, label_id)
            if item is not None:
                used.append(item.evidence_id)
            if status == "readable":
                readable[path] = value
        per_label[label_id] = readable
    if any(len(values) == len(fields) for values in per_label.values()):
        for label_id, values in per_label.items():
            if len(values) != len(fields):
                continue
            status, boundary, _item = ctx.lookup("ev.label.boundary", label_id)
            if status == "readable" and boundary is False:
                # R021 requires a label whose boundary is *discernible*: text alone in a
                # broken/occluded outline does not prove "one label".
                return Result(UNKNOWN, params.get("boundary_reason_code",
                                                  "label_boundary_not_discernible"), used,
                              detail=label_id)
        return Result(SAT, "same_label_ok", used)
    carriers = {path: [lid for lid, values in per_label.items() if path in values] for path in fields}
    if all(carriers.values()):
        return Result(VIOLATED, params.get("reason_code", "fields_on_different_labels"), used,
                      detail=str(carriers))
    if params.get("missing_policy") == "violated":
        # One side never appeared on any label: the pairing requirement cannot hold
        # for a material that does not carry the counterpart at all (R021's reading).
        return Result(VIOLATED, params.get("missing_reason_code", "counterpart_field_absent"),
                      used, detail=str(carriers))
    return Result(UNKNOWN, "same_label_undecidable", used, detail=str(carriers))


def carrier_by_edge(ctx: Context, params: dict) -> Result:
    edge_status, edge, _ = ctx.lookup(params["edge_field"])
    if edge_status != "readable":
        return Result(UNKNOWN, "edge_value_unavailable", [], detail=f"edge={edge_status}")
    try:
        edge_mm = float(edge)
    except (TypeError, ValueError):
        return Result(UNKNOWN, "edge_value_invalid", [], detail=str(edge))

    kind_status, kind, kind_item = ctx.lookup("ev.carrier.kind")
    used = _ids([kind_item])
    if kind_status != "readable" or kind in (None, "unknown"):
        return Result(UNKNOWN, "carrier_unknown", used)

    threshold = float(params["threshold_mm"])
    if edge_mm >= threshold:
        if kind == "on_outer_package":
            return Result(SAT, "carrier_on_package", used, detail=f"edge={edge_mm}>= {threshold}")
        if kind in ("hangtag", "tag_only"):
            return Result(VIOLATED, params.get("ge_reason_code", "tag_used_above_threshold"), used,
                          detail=f"edge={edge_mm}>= {threshold}, carrier={kind}")
        return Result(UNKNOWN, "carrier_unknown", used)

    if kind == "on_outer_package":
        return Result(SAT, "carrier_on_package", used, detail=f"edge={edge_mm}< {threshold}")
    if kind == "tag_only":
        return Result(VIOLATED, params.get("detached_reason_code", "tag_without_carrier"), used)
    conn_status, conn, conn_item = ctx.lookup("ev.carrier.connection")
    used += _ids([conn_item])
    if conn_status == "readable" and conn is True:
        return Result(SAT, "tag_connected", used, detail=f"edge={edge_mm}< {threshold}")
    if conn_status == "readable" and conn is False:
        return Result(VIOLATED, params.get("lt_reason_code", "tag_not_connected"), used)
    return Result(UNKNOWN, "connection_unknown", used)


def _as_date(value, params: dict):
    """`compact` reads the leading YYYYMMDD inside a longer identifier (R014 批次号)."""
    text = normalizers.nfkc_strip(value)
    if params.get("compact"):
        digits = text[:8]
        if len(digits) == 8 and digits.isdigit():
            from datetime import date
            try:
                return date(int(digits[:4]), int(digits[4:6]), int(digits[6:])), "ok"
            except ValueError:
                return None, "date_not_real"
        return None, "date_format"
    return normalizers.gregorian_date_v1(text)


def date_valid(ctx: Context, params: dict) -> Result:
    used, bad, gaps = [], [], []
    for path in params.get("targets") or [params.get("target")]:
        status, value, item = ctx.lookup(path)
        used += _ids([item])
        if status != "readable":
            gaps.append((path, status))
            continue
        parsed, code = _as_date(value, params)
        if parsed is None:
            bad.append((path, value, code))
    if bad:
        return Result(VIOLATED, params.get("reason_code", "date_invalid"), used,
                      detail=str(bad))
    if gaps:
        return Result(UNKNOWN, "date_unreadable", used, detail=str(gaps))
    return Result(SAT, "date_valid_ok", used)


def date_order(ctx: Context, params: dict) -> Result:
    start_status, start_raw, start_item = ctx.lookup(params["start"])
    end_status, end_raw, end_item = ctx.lookup(params["end"])
    used = _ids([start_item, end_item])
    if start_status != "readable" or end_status != "readable":
        return Result(UNKNOWN, "date_unreadable", used)
    start, start_code = normalizers.gregorian_date_v1(start_raw)
    end, end_code = normalizers.gregorian_date_v1(end_raw)
    if start is None or end is None:
        return Result(UNKNOWN, "date_invalid_input", used)
    if start <= end:
        return Result(SAT, "date_order_ok", used)
    return Result(VIOLATED, params.get("reason_code", "date_order_invalid"), used,
                  detail=f"{start} > {end}")


def date_interval_contains(ctx: Context, params: dict) -> Result:
    start_status, start_raw, start_item = ctx.lookup(params["start"])
    end_status, end_raw, end_item = ctx.lookup(params["end"])
    at_status, at_raw, _ = ctx.lookup(params.get("at", "task.review_date"))
    used = _ids([start_item, end_item])
    if at_status != "readable":
        return Result(UNKNOWN, "review_date_unavailable", used)
    if start_status != "readable" or end_status != "readable":
        return Result(UNKNOWN, "date_unreadable", used)
    start, _ = normalizers.gregorian_date_v1(start_raw)
    end, _ = normalizers.gregorian_date_v1(end_raw)
    at, _ = normalizers.gregorian_date_v1(at_raw)
    if start is None or end is None or at is None:
        return Result(UNKNOWN, "date_invalid_input", used)
    if start <= at <= end:
        return Result(SAT, "period_ok", used, detail=f"{start} <= {at} <= {end}")
    code = "period_not_started" if at < start else "period_expired"
    return Result(VIOLATED, params.get("reason_code", code), used,
                  detail=f"{at} not in [{start},{end}]")


def cross_source_match(ctx: Context, params: dict) -> Result:
    statuses = []
    values = []
    used = []
    for path in (params["left"], params["right"]):
        status, value, item = ctx.lookup(path)
        statuses.append(status)
        values.append(value)
        used += _ids([item])
    if any(status != "readable" for status in statuses):
        return Result(UNKNOWN, "cross_source_undecidable", used, detail=str(statuses))
    norm = normalizers.get(params.get("normalizer", "nfkc_strip_v1"))
    if norm(values[0]) == norm(values[1]):
        return Result(SAT, "cross_source_ok", used)
    return Result(VIOLATED, params.get("reason_code", "cross_source_mismatch"), used,
                  detail=f"{values[0]!r} != {values[1]!r}")


def conflict_priority(ctx: Context, params: dict) -> Result:
    mode = params.get("mode", "dup_label_conflict")
    if mode == "dup_label_conflict":
        return _dup_label_conflict(ctx, params)
    if mode == "same_no_cert_period_conflict":
        return _same_no_cert_period_conflict(ctx, params)
    if mode == "same_no_party_conflict":
        return _same_no_party_conflict(ctx, params)
    return Result(UNKNOWN, "conflict_mode_unknown", [])


def _same_no_party_conflict(ctx: Context, params: dict) -> Result:
    """R054: two non-void certificates with one material number but different parties.

    Same number + different party is a conflict to report, not a file to pick.
    """
    groups, used, unknown = {}, [], False
    for material in ctx.task.get("materials", []):
        if material.get("role") not in ("certificate_pages",):
            continue
        material_id = material["material_id"]
        void_status, void_value, void_item = ctx.lookup("ev.cert.void", material_id=material_id)
        used += _ids([void_item])
        if void_status == "readable" and void_value is True:
            continue
        no_status, no_value, no_item = ctx.lookup("ev.cert.material_no", material_id=material_id)
        party_status, party_value, party_item = ctx.lookup("ev.cert.party", material_id=material_id)
        used += _ids([no_item, party_item])
        if no_status != "readable" or party_status != "readable":
            unknown = True
            continue
        groups.setdefault(normalizers.nfkc_strip(no_value), set()).add(normalizers.nfkc_strip(party_value))
    for _no, parties in groups.items():
        if len(parties) > 1:
            return Result(UNKNOWN, params.get("reason_code", "same_no_different_party"), used,
                          detail=str(sorted(parties)))
    if unknown:
        return Result(UNKNOWN, params.get("unknown_code", "party_unreadable"), used)
    return Result(SAT, "no_party_conflict", used)


def _dup_label_conflict(ctx: Context, params: dict) -> Result:
    label_ids = ctx.view.label_ids()
    used, values, unreadable = [], set(), False
    for label_id in label_ids:
        void_status, void_value, _ = ctx.lookup("ev.label.void", label_id)
        if void_status == "readable" and void_value is True:
            continue  # a clearly void label is not valid evidence
        status, value, item = ctx.lookup("ev.label.material_no", label_id)
        used += _ids([item])
        if status == "readable":
            values.add(normalizers.nfkc_strip(value))
        elif status in ("unreadable", "conflict"):
            unreadable = True
    if len(values) > 1:
        return Result(VIOLATED, params.get("reason_code", "material_conflict"), used,
                      detail=sorted(values))
    if unreadable:
        return Result(UNKNOWN, "conflict_undecidable", used)
    return Result(SAT, "no_conflict", used)


def _same_no_cert_period_conflict(ctx: Context, params: dict) -> Result:
    numbers = [item for item in ctx.view.items("ev.cert.material_no") if item.is_readable]
    periods, used = {}, []
    for item in numbers:
        used.append(item.evidence_id)
        number = normalizers.nfkc_strip(item.value)
        start_status, start, start_item = ctx.lookup("ev.cert.start", material_id=item.material_id)
        end_status, end, end_item = ctx.lookup("ev.cert.end", material_id=item.material_id)
        used += _ids([start_item, end_item])
        if start_status == "readable" and end_status == "readable":
            periods.setdefault(number, set()).add((str(start), str(end)))
    if any(len(values) > 1 for values in periods.values()):
        return Result(VIOLATED, params.get("reason_code", "material_conflict"), used,
                      detail=str({k: sorted(v) for k, v in periods.items()}))
    return Result(SAT, "no_conflict", used)


def void_status_gate(ctx: Context, params: dict) -> Result:
    used, void_materials, unclear = [], [], False
    # iterate the void facts themselves: a stamp on a label with no readable
    # fields must still be seen (label_ids() only lists field-bearing labels)
    for item in ctx.view.items("ev.label.void"):
        used += _ids([item])
        if item.is_readable and item.value is True:
            void_materials.append(item.label_id or item.material_id)
        elif not item.is_readable:
            unclear = True
    # per-material iteration: with several certificates a True/False mix would
    # collapse into a "conflict" lookup and hide a clear void
    for item in ctx.view.items("ev.cert.void"):
        used += _ids([item])
        if item.is_readable and item.value is True:
            void_materials.append(item.material_id)
        elif not item.is_readable:
            unclear = True
    if void_materials:
        return Result(VIOLATED, params.get("reason_code", "material_void"), used,
                      detail=str(void_materials))
    if unclear:
        # R046: 模糊到无法确认是否为作废标记时判为 ambiguous
        return Result(UNKNOWN, params.get("unknown_code", "void_status_unclear"), used)
    return Result(SAT, "not_void", used)


def field_absent_if_no_text(ctx: Context, params: dict) -> Result:
    """Reserved for R043-style checks (首页字段). Not used by B001."""
    return field_present(ctx, params)


PARTS = {
    "field_present": field_present,
    "regex_match": regex_match,
    "normalized_equal": normalized_equal,
    "set_coverage": set_coverage,
    "same_label_fields": same_label_fields,
    "carrier_by_edge": carrier_by_edge,
    "date_valid": date_valid,
    "date_order": date_order,
    "date_interval_contains": date_interval_contains,
    "cross_source_match": cross_source_match,
    "conflict_priority": conflict_priority,
    "void_status_gate": void_status_gate,
}


def run_part(type_name: str, context: Context, params: dict) -> Result:
    if type_name not in PARTS:
        raise KeyError(f"check part not implemented: {type_name}")
    return PARTS[type_name](context, params)
