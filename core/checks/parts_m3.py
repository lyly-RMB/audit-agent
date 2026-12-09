"""M3 check parts: the pure, OCR/metadata-only half of the vocabulary.

Every part stays rule-agnostic; a rule's whole character lives in its params.
Text parts read `ev.text.line` facts (all visible lines of a material page),
which is the only fact channel allowed to carry free text — and even it is data,
never an instruction.

Status vocabulary is shared with parts.py: SAT / VIOLATED / UNKNOWN, and
`decisive=False` marks a result that must not by itself force reject.
"""

import re
from datetime import timedelta

from core import normalizers

from .parts import SAT, VIOLATED, UNKNOWN, Result, _gate, _ids


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------
def _norm_text(text: str, drop_space: bool = True, case_exact: bool = False) -> str:
    text = normalizers.nfkc_strip(text)
    if case_exact is False:
        text = text.lower()
    if drop_space:
        text = re.sub(r"\s+", "", text)
    return text


def _text_corpus(ctx, material_id=None) -> str:
    values = []
    for item in ctx.view.items("ev.text.line", material_id=material_id):
        if item.is_readable and item.value is not None:
            values.append(str(item.value))
    return "\n".join(values)


def _readable(ctx, path, material_id=None):
    status, value, item = ctx.lookup(path, material_id=material_id)
    return (value, item) if status == "readable" else (None, item)


def _parse_number(text, units: dict, target: str):
    """`1.5L` / `750 mL` / `12 件` -> (value_in_target, ok)."""
    if text is None:
        return None, False
    raw = normalizers.nfkc_strip(str(text)).replace(" ", "")
    match = re.match(r"^(-?\d+(?:\.\d+)?)([A-Za-z%件个]*)$", raw)
    if not match:
        return None, False
    number = float(match.group(1))
    unit = match.group(2)
    if not unit:
        return number, True
    if unit not in (units or {}):
        return None, False
    return number * float(units[unit]) / float((units or {}).get(target, 1.0)), True


def _condition(metadata: dict, field_path: str):
    """Resolve `meta.x`, `metadata.x.x` or `x.x` against metadata; (known, value)."""
    path = field_path
    for prefix in ("metadata.", "meta."):
        if path.startswith(prefix):
            path = path[len(prefix):]
            break
    node = metadata
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return False, None
        node = node[key]
    if node is None:
        return False, None
    return True, node


def _apply(value, op: str, expected):
    if op in ("exists", "is_true"):
        return value is True if op == "is_true" else value is not None
    if op == "is_false":
        return value is False
    if op == "eq":
        return value == expected
    if op == "ne":
        return value != expected
    if op == "in":
        return value in (expected or [])
    if op == "not_in":
        return value not in (expected or [])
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
    raise ValueError(f"unsupported condition op: {op}")


# ---------------------------------------------------------------------------
# free text
# ---------------------------------------------------------------------------
def exact_text_present(ctx, params: dict) -> Result:
    gate = _gate(ctx, params)
    if gate is None:
        return Result(UNKNOWN, "gate_undecidable", [], detail="branch condition unknown")
    if gate is False:
        return Result(SAT, "gate_not_met", [])
    texts = list(params.get("texts") or ([params["text"]] if params.get("text") else []))
    if not texts:
        return Result(UNKNOWN, "part_misconfigured", [])
    material_id = params.get("material_id")
    corpus = _text_corpus(ctx, material_id)
    used = _ids([item for item in ctx.view.items("ev.text.line", material_id=material_id)
                 if item.is_readable])
    if not corpus.strip():
        return Result(UNKNOWN, params.get("unreadable_reason_code", "text_unreadable"), used,
                      decisive=params.get("decisive", True), detail="no readable lines")
    haystack = _norm_text(corpus, drop_space=params.get("allow_linebreak", True),
                          case_exact=params.get("case_exact", False))
    missing = [t for t in texts
               if _norm_text(t, drop_space=params.get("allow_linebreak", True),
                             case_exact=params.get("case_exact", False)) not in haystack]
    if missing:
        return Result(VIOLATED, params.get("reason_code", "required_text_missing"), used,
                      decisive=params.get("decisive", True), detail="missing: " + ",".join(missing))
    return Result(SAT, "required_text_ok", used)


def text_conflict(ctx, params: dict) -> Result:
    pairs = list(params.get("pairs") or [])
    corpus = _norm_text(_text_corpus(ctx), drop_space=True)
    used = _ids([item for item in ctx.view.items("ev.text.line") if item.is_readable])
    if not corpus:
        return Result(UNKNOWN, "text_unreadable", used, detail="no readable lines")
    hits = []
    for pair in pairs:
        if all(_norm_text(t, drop_space=True) in corpus for t in pair):
            hits.append(pair)
    if hits:
        return Result(VIOLATED, params.get("reason_code", "contradictory_text"), used, detail=str(hits))
    return Result(SAT, "no_conflict", used)


def ordered_steps(ctx, params: dict) -> Result:
    texts = list(params.get("texts") or [])
    corpus = _norm_text(_text_corpus(ctx), drop_space=True)
    used = _ids([item for item in ctx.view.items("ev.text.line") if item.is_readable])
    if not texts:
        return Result(UNKNOWN, "part_misconfigured", [])
    if not corpus:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "text_unreadable"), used)
    positions, missing = [], []
    for text in texts:
        needle = _norm_text(text, drop_space=True)
        index = corpus.find(needle)
        if index < 0:
            missing.append(text)
        positions.append(index)
    if missing:
        return Result(VIOLATED, params.get("reason_code", "required_step_missing"), used,
                      detail="missing: " + ",".join(missing))
    if params.get("no_duplicates", True):
        duplicates = [t for t in texts
                      if corpus.count(_norm_text(t, drop_space=True)) > 1]
        if duplicates:
            return Result(VIOLATED, params.get("duplicate_reason_code", "step_duplicated"), used,
                          detail="duplicated: " + ",".join(duplicates))
    for left, right in zip(positions, positions[1:]):
        if left >= right:
            return Result(VIOLATED, params.get("order_reason_code", "step_order_violated"), used,
                          detail=str(positions))
    return Result(SAT, "step_order_ok", used)


def paired_conditions(ctx, params: dict) -> Result:
    texts = list(params.get("texts") or [])
    field = params.get("condition_field")
    used = []
    if field:
        known, value = _condition(ctx.task.get("metadata") or {}, field)
        if not known:
            return Result(UNKNOWN, params.get("condition_unknown_code", "condition_unknown"), [])
        if value is not True:
            return Result(SAT, "condition_not_met", [])
    corpus = _norm_text(_text_corpus(ctx), drop_space=True)
    used = _ids([item for item in ctx.view.items("ev.text.line") if item.is_readable])
    if not corpus:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "text_unreadable"), used)
    missing = [t for t in texts if _norm_text(t, drop_space=True) not in corpus]
    if missing:
        return Result(VIOLATED, params.get("reason_code", "paired_condition_missing"), used,
                      detail="missing: " + ",".join(missing))
    return Result(SAT, "paired_conditions_ok", used)


def source_type_gate(ctx, params: dict) -> Result:
    roles = params.get("roles") or ["package_photos"]
    allowed = list(params.get("allowed") or ["photo"])
    context = ctx.task.get("metadata", {}).get("material_context") or {}
    used, bad, unknown = [], [], []
    for material in ctx.task.get("materials", []):
        if material.get("role") not in roles:
            continue
        entry = context.get(material["material_id"]) or {}
        source = entry.get("source_type")
        if source in (None, "unknown"):
            unknown.append(material["material_id"])
        elif source not in allowed:
            bad.append((material["material_id"], source))
    if bad:
        return Result(VIOLATED, params.get("reason_code", "source_type_not_allowed"), used,
                      detail=str(bad))
    if unknown:
        return Result(UNKNOWN, params.get("unknown_reason_code", "source_type_unknown"), used,
                      detail=str(unknown))
    return Result(SAT, "source_type_ok", used)


# ---------------------------------------------------------------------------
# numbers, units, dates
# ---------------------------------------------------------------------------
def unit_convert_compare(ctx, params: dict) -> Result:
    units = params.get("units") or {}
    target = params.get("target_unit") or params.get("target") or "g"
    left, left_item = _readable(ctx, params["left"])
    right, right_item = _readable(ctx, params["right"])
    used = _ids([left_item, right_item])
    if left is None or right is None:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "value_unreadable"), used,
                      detail=f"left={params['left']}:{left is not None} right={params['right']}:{right is not None}")
    left_value, left_ok = _parse_number(left, units, target)
    right_value, right_ok = _parse_number(right, units, target)
    if not left_ok or not right_ok:
        return Result(VIOLATED, params.get("format_reason_code", "unit_not_convertible"), used,
                      detail=f"{left!r} vs {right!r}")
    relations = list(params.get("relations") or ["le"])
    tolerance = float(params.get("tolerance") or 0.0)
    rel_tolerance = params.get("relative_tolerance")
    if rel_tolerance is not None:
        base = max(abs(left_value), abs(right_value))
        tolerance = float(rel_tolerance) * base
        relations = ["near_equal"]
    for relation in relations:
        if relation == "positive" and not (left_value > 0 and right_value > 0):
            return Result(VIOLATED, params.get("positive_reason_code", "value_not_positive"), used,
                          detail=f"{left_value},{right_value}")
        if relation == "le" and not left_value <= right_value + tolerance:
            return Result(VIOLATED, params.get("reason_code", "left_exceeds_right"), used,
                          detail=f"{left_value}>{right_value}")
        if relation == "ge" and not left_value >= right_value - tolerance:
            return Result(VIOLATED, params.get("reason_code", "left_below_right"), used)
        if relation == "eq" and abs(left_value - right_value) > tolerance:
            return Result(VIOLATED, params.get("reason_code", "value_mismatch"), used,
                          detail=f"{left_value}!={right_value}")
        if relation == "near_equal" and abs(left_value - right_value) > tolerance:
            return Result(VIOLATED, params.get("reason_code", "difference_over_tolerance"), used,
                          detail=f"|{left_value}-{right_value}|>{tolerance}")
        if relation == "within_percent":
            # R041: the gap may not exceed p% of the *larger* value; exactly p% passes.
            limit = float(params.get("max_diff_percent", 1.0))
            base = max(abs(left_value), abs(right_value))
            if base > 0 and (abs(left_value - right_value) / base) * 100.0 > limit + 1e-9:
                return Result(VIOLATED, params.get("reason_code", "difference_over_tolerance"),
                              used, detail=f"|{left_value}-{right_value}|>{limit}% of {base}")
            if base == 0:
                return Result(VIOLATED, params.get("positive_reason_code", "value_not_positive"), used)
    return Result(SAT, "values_consistent", used, detail=f"{left_value},{right_value}")


def _split_range(text: str):
    """`30-60cm` / `30 ~ 60 cm` -> [(30,'cm'), (60,'cm')]."""
    raw = normalizers.nfkc_strip(str(text)).replace(" ", "")
    match = re.match(r"^(\d+(?:\.\d+)?)([A-Za-z]*)[-~–至](\d+(?:\.\d+)?)([A-Za-z]*)$", raw)
    if not match:
        return None
    unit = match.group(2) or match.group(4)
    return (float(match.group(1)), unit), (float(match.group(3)), unit)


def range_contains(ctx, params: dict) -> Result:
    units = params.get("units") or {}
    target = params.get("target_unit") or params.get("target") or ""
    if params.get("range_field"):
        raw, item = _readable(ctx, params["range_field"])
        value, value_item = _readable(ctx, params["value"])
        used = _ids([item, value_item])
        if raw is None or value is None:
            return Result(UNKNOWN, params.get("unreadable_reason_code", "value_unreadable"), used)
        bounds = _split_range(raw)
        if bounds is None:
            return Result(VIOLATED, params.get("format_reason_code", "range_not_numeric"), used,
                          detail=str(raw))
        unit = bounds[0][1]
        low, high = bounds[0][0], bounds[1][0]
        originals = [value]
        # The declared value is parsed in the *target* unit (a bare
        # `declared_height_cm` number means cm), then the printed bounds are
        # converted into that unit. Parsing the point in the range's printed
        # unit would read `55` (cm) as 55 mm when the range says `300-600mm`.
        point, point_ok = _parse_number(value, units, target or unit)
        if point_ok and unit and target and unit in units and target in units:
            factor = float(units[unit]) / float(units[target])
            low, high = low * factor, high * factor
        if not point_ok:
            return Result(VIOLATED, params.get("format_reason_code", "value_not_numeric"), used,
                          detail=str(value))
    else:
        low, low_item = _readable(ctx, params.get("min_field", params.get("min")))
        high, high_item = _readable(ctx, params.get("max_field", params.get("max")))
        value, value_item = _readable(ctx, params["value"])
        used = _ids([low_item, high_item, value_item])
        if None in (low, high, value):
            return Result(UNKNOWN, params.get("unreadable_reason_code", "value_unreadable"), used)
        low_value, low_ok = _parse_number(low, units, target)
        high_value, high_ok = _parse_number(high, units, target)
        point, point_ok = _parse_number(value, units, target)
        if not (low_ok and high_ok and point_ok):
            return Result(VIOLATED, params.get("format_reason_code", "range_not_numeric"), used,
                          detail=f"{low!r},{high!r},{value!r}")
        originals = [low, high, value]
        low, high = low_value, high_value
    if params.get("integer"):
        # Validate the text as printed: "000150" is 150, "150.5" is not an integer.
        for raw in originals:
            if not re.fullmatch(r"[0-9]+", str(raw).strip()):
                return Result(VIOLATED, params.get("format_reason_code", "not_an_integer"), used,
                              detail=str(raw))
    if params.get("non_negative", True) and any(v < 0 for v in (low, high, point)):
        return Result(VIOLATED, params.get("format_reason_code", "negative_value"), used)
    inclusive = params.get("inclusive", True)
    inside = (low <= point <= high) if inclusive else (low < point < high)
    if not inside:
        return Result(VIOLATED, params.get("reason_code", "value_out_of_range"), used,
                      detail=f"{point} not in [{low},{high}]")
    return Result(SAT, "value_in_range", used)


def percent_sum(ctx, params: dict) -> Result:
    fields = list(params.get("fields") or [])
    total = float(params.get("total", 100))
    tolerance = float(params.get("tolerance") or 0.0)
    used, values, gaps = [], [], []
    for path in fields:
        value, item = _readable(ctx, path)
        used += _ids([item])
        if value is None:
            gaps.append(path)
            continue
        number, ok = _parse_number(value, {"%": 1.0}, "")
        if not ok:
            gaps.append(path)
            continue
        if not 0 <= number <= 100:
            return Result(VIOLATED, params.get("reason_code", "percent_out_of_range"), used,
                          detail=f"{path}={number}")
        values.append(number)
    if gaps:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "value_unreadable"), used,
                      detail=str(gaps))
    if abs(sum(values) - total) > tolerance:
        return Result(VIOLATED, params.get("reason_code", "percent_total_mismatch"), used,
                      detail=f"sum={sum(values)}")
    return Result(SAT, "percent_sum_ok", used, detail=str(values))


def date_plus_days(ctx, params: dict) -> Result:
    base, base_item = _readable(ctx, params["base"])
    at, at_item = _readable(ctx, params["at"])
    used = _ids([base_item, at_item])
    if base is None or at is None:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "date_unreadable"), used)
    base_date, base_code = normalizers.gregorian_date_v1(str(base))
    at_date, at_code = normalizers.gregorian_date_v1(str(at))
    if base_date is None or at_date is None:
        return Result(VIOLATED, params.get("reason_code", "date_invalid"), used,
                      detail=f"{base!r}:{base_code},{at!r}:{at_code}")
    days = int(params.get("days", 0))
    deadline = base_date + timedelta(days=days)
    inclusive = params.get("inclusive", True)
    inside = (base_date <= at_date <= deadline) if inclusive else (base_date <= at_date < deadline)
    if not inside:
        return Result(VIOLATED, params.get("reason_code", "date_out_of_window"), used,
                      detail=f"{at_date} not in [{base_date},{deadline}]")
    return Result(SAT, "date_in_window", used)


# ---------------------------------------------------------------------------
# cross-material structure
# ---------------------------------------------------------------------------
def uniqueness_check(ctx, params: dict) -> Result:
    field = params.get("field", "ev.pkg.serial")
    roles = params.get("roles") or ["package_photos"]
    material_ids = [m["material_id"] for m in ctx.task.get("materials", [])
                    if m.get("role") in roles]
    used, values, gaps, absent = [], [], [], []
    for material_id in material_ids:
        status, value, item = ctx.lookup(field, material_id=material_id)
        used += _ids([item])
        if status == "readable":
            values.append(str(value))
        elif status == "absent":
            absent.append(material_id)
        else:
            gaps.append(material_id)
    if gaps:
        # one item's number cannot be read: "缺号" is not proven for the set
        return Result(UNKNOWN, params.get("unreadable_reason_code", "identifier_unreadable"), used,
                      detail=str(gaps))
    if absent:
        return Result(VIOLATED, params.get("absent_reason_code", "identifier_absent"), used,
                      detail=str(absent))
    duplicates = sorted({v for v in values if values.count(v) > 1})
    if duplicates:
        return Result(VIOLATED, params.get("reason_code", "identifier_duplicated"), used,
                      detail=str(duplicates))
    return Result(SAT, "identifiers_unique", used, detail=str(values))


def mapping_table_match(ctx, params: dict) -> Result:
    table_field = params.get("table", "ev.cert.component_table")
    declared_path = params.get("declared", "meta.declared_components")
    declared, declared_item = _readable(ctx, declared_path)
    status, table, table_item = ctx.lookup(table_field)
    used = _ids([declared_item, table_item])
    if declared is None:
        return Result(UNKNOWN, params.get("declared_unknown_code", "declared_components_missing"), used)
    if status != "readable" or not isinstance(table, (list, tuple)):
        return Result(UNKNOWN if status != "readable" else VIOLATED,
                      params.get("unreadable_reason_code", "component_table_unreadable"), used,
                      detail=status)
    rows = {str(row[0]): str(row[1]) for row in table if isinstance(row, (list, tuple)) and len(row) >= 2}
    expected = {}
    for entry in (declared if isinstance(declared, (list, tuple)) else [declared]):
        if isinstance(entry, dict):
            expected[str(entry.get("component_id"))] = str(entry.get("model"))
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            expected[str(entry[0])] = str(entry[1])
    wrong = {cid: (rows[cid], model) for cid, model in expected.items()
             if rows.get(cid) is not None
             and normalizers.model_v1(rows[cid]) != normalizers.model_v1(model)}
    missing = [cid for cid, model in expected.items() if rows.get(cid) is None]
    extra = sorted(set(rows) - set(expected))
    unreadable_field = params.get("unreadable_field")
    unreadable = False
    if unreadable_field:
        status, flag, item = ctx.lookup(unreadable_field)
        used += _ids([item])
        unreadable = status == "readable" and flag is True
    if wrong or extra:
        return Result(VIOLATED, params.get("reason_code", "component_mapping_mismatch"), used,
                      detail=f"wrong={wrong} extra={extra}")
    if missing and unreadable:
        # A blank row is "no record" (violation); an unreadable cell is "cannot tell".
        return Result(UNKNOWN, params.get("unreadable_reason_code", "component_cell_unreadable"),
                      used, detail=f"missing={missing}")
    if missing:
        return Result(VIOLATED, params.get("reason_code", "component_mapping_mismatch"), used,
                      detail=f"missing={missing}")
    return Result(SAT, "component_mapping_ok", used)


# ---------------------------------------------------------------------------
# conditions / plans / gaps
# ---------------------------------------------------------------------------
def conditional_trigger(ctx, params: dict) -> Result:
    """Evaluate a condition; optionally turn `true` into a violation.

    `then="violate"` exists for rules whose requirement is *the absence* of a
    state (R048: on/after the withdrawal date the file must not be used), which
    the decider otherwise cannot express without a bespoke part.
    """
    extra = _cites(ctx, params)
    gate = _gate(ctx, params)
    if gate is None:
        return Result(UNKNOWN, params.get("unknown_code", "condition_unknown"), extra,
                      detail="trigger condition is gated by an unknown fact")
    if gate is False:
        return Result(SAT, "gate_not_met", extra)
    field = params["field"]
    if field.startswith("ev."):
        status, value, item = ctx.lookup(field)
        if status != "readable":
            return Result(UNKNOWN, params.get("unknown_code", "condition_unknown"),
                          extra + _ids([item]), detail=f"{field}={status}")
    else:
        known, value = (True, ctx.task.get(field[len("task."):])) if field.startswith("task.") \
            else _condition(ctx.task.get("metadata") or {}, field)
        if not known:
            return Result(UNKNOWN, params.get("unknown_code", "condition_unknown"), extra)
        item = None
    op = params.get("op", "eq")
    expected = params.get("value")
    if isinstance(expected, str) and expected.startswith(("ev.", "meta.", "task.")):
        target_status, expected, target_item = ctx.lookup(expected)
        if target_status != "readable":
            return Result(UNKNOWN, params.get("unknown_code", "condition_unknown"),
                          extra + _ids([target_item]))
    if op.startswith("date_"):
        left, _ = normalizers.gregorian_date_v1(str(value))
        right, _ = normalizers.gregorian_date_v1(str(expected))
        if left is None or right is None:
            return Result(UNKNOWN, params.get("unknown_code", "date_unreadable"),
                          extra + _ids([item]))
        outcome = {"date_lt": left < right, "date_le": left <= right,
                   "date_gt": left > right, "date_ge": left >= right}[op]
    else:
        outcome = _apply(value, op, expected)
    if outcome is None:
        return Result(UNKNOWN, params.get("unknown_code", "condition_unknown"),
                      extra + _ids([item]))
    if params.get("then") == "violate":
        if outcome:
            return Result(VIOLATED, params.get("reason_code", "condition_violated"),
                          extra + _ids([item]), detail=f"{field}={value} {op} {expected}")
        return Result(SAT, "condition_not_met", extra + _ids([item]))
    if params.get("then") == "unknown":
        if outcome:
            return Result(UNKNOWN, params.get("reason_code", "condition_unknown"),
                          extra + _ids([item]), detail=f"{field}={value} {op} {expected}")
        return Result(SAT, "condition_not_met", extra + _ids([item]))
    if not outcome:
        return Result(SAT, "condition_not_met", extra + _ids([item]))
    return Result(SAT, "condition_met", extra + _ids([item]), detail=str(value))


def either_or_plan(ctx, params: dict) -> Result:
    plans = list(params.get("plans") or [])
    kind_status, kind, kind_item = ctx.lookup(params.get("kind_field", "ev.carrier.kind"))
    conn_status, conn, conn_item = ctx.lookup(params.get("connection_field", "ev.carrier.connection"))
    used = _ids([kind_item, conn_item])
    blocked = False
    for index, plan in enumerate(plans, 1):
        want_kind = plan.get("kind")
        want_conn = plan.get("connection")
        if kind_status != "readable":
            blocked = True
            continue
        if want_kind and kind not in want_kind:
            continue
        if want_conn is None:
            return Result(SAT, "plan_satisfied", used, detail=f"plan#{index}:carrier_only")
        if conn_status != "readable":
            blocked = True
            continue
        if bool(conn) == bool(want_conn):
            return Result(SAT, "plan_satisfied", used, detail=f"plan#{index}")
    if blocked:
        return Result(UNKNOWN, params.get("unknown_code", "plan_not_decidable"), used,
                      detail=f"kind={kind_status}:{kind} conn={conn_status}:{conn}")
    return Result(VIOLATED, params.get("reason_code", "no_plan_satisfied"), used,
                  detail=f"kind={kind} conn={conn}")


def _cites(ctx, params: dict):
    """Evidence a gap/trigger verdict can honestly point at.

    A semantic gap lives in the rule text, not in the pixels, so the row cites the
    page facts that were actually read (`cite` paths) or the OCR lines carrying the
    wording that exposes the gap (`cite_texts`).
    """
    items = []
    for phrase in params.get("cite_texts") or []:
        for item in ctx.view.items("ev.text.line"):
            if item.is_readable and phrase in str(item.value):
                items.append(item)
                break
    for path in params.get("cite") or []:
        _status, _value, item = ctx.lookup(path)
        if item is not None:
            items.append(item)
    return _ids(items)


def clarification_gap(ctx, params: dict) -> Result:
    """R059/R060: the rule text itself is incomplete.

    Never patched with a borrowed threshold and never turned into a tool error:
    when the gap is decisive the verdict is ambiguity with `rule_semantic_gap`.
    `decisive_when` lists the conditions under which the gap actually bites; an empty
    list means it always does. (The name avoids the reserved boolean `decisive` key.)
    """
    decisive = list(params.get("decisive_when") or [])
    decisive_when_unknown = bool(params.get("decisive_when_unknown", False))
    metadata = ctx.task.get("metadata") or {}
    reason = params.get("reason_code", "rule_semantic_gap")
    detail = params.get("gap_type", "")
    if not decisive:
        if decisive_when_unknown:
            return Result(UNKNOWN, reason, _cites(ctx, params), detail=detail)
        return Result(SAT, "gap_not_decisive", _cites(ctx, params))
    for cond in decisive:
        field = cond["field"]
        if field.startswith("ev."):
            status, value, _item = ctx.lookup(field)
            known = status == "readable"
        else:
            known, value = _condition(metadata, field)
        if not known:
            if decisive_when_unknown:
                return Result(UNKNOWN, reason, _cites(ctx, params), detail=detail)
            return Result(UNKNOWN, "gap_decisiveness_unknown", _cites(ctx, params))
        result = _apply(value, cond.get("op", "eq"), cond.get("value"))
        if result is None:
            return Result(UNKNOWN, "gap_decisiveness_unknown", _cites(ctx, params))
        if not result:
            return Result(SAT, "gap_not_decisive", _cites(ctx, params))
    return Result(UNKNOWN, reason, _cites(ctx, params), detail=detail)


def shape_check(ctx, params: dict) -> Result:
    """R025–R029: shapes are counted facts; this compares them with the rule's shape.

    `expect` keys: triangle (bool), dot_inside (int), dot_outside (int),
    circle_hollow (int). A fact that was never written is unknown, not zero.
    """
    expect = params.get("expect") or {}
    mapping = {
        "triangle": "ev.shape.triangle_present",
        "dot_inside": "ev.shape.dot_inside",
        "dot_outside": "ev.shape.dot_outside",
        "circle_hollow": "ev.shape.circle_hollow",
        "hollow_circle_empty": "ev.shape.hollow_circle_empty",
        "square_count": "ev.shape.square_count",
        "solid_star_count": "ev.shape.solid_star_count",
    }
    used, gaps, wrong = [], [], []
    for key, want in expect.items():
        path = mapping.get(key)
        if path is None:
            continue
        status, value, item = ctx.lookup(path)
        used += _ids([item])
        if status != "readable":
            gaps.append((key, status))
            continue
        if isinstance(want, bool):
            if bool(value) != want:
                wrong.append((key, value, want))
        elif isinstance(want, (int, float)):
            if float(value) != float(want):
                wrong.append((key, value, want))
    if wrong:
        return Result(VIOLATED, params.get("reason_code", "shape_structure_mismatch"), used,
                      detail=str(wrong))
    if gaps:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "shape_unreadable"), used,
                      detail=str(gaps))
    return Result(SAT, "shape_ok", used)


def _face_position(ctx, params: dict, used: list) -> Result:
    """`face` mode: the field must be carried by the declared face, not just any face."""
    face = params["face"]
    kind = params.get("kind", "model")
    faces = sorted({item.field.split(".")[1] for item in ctx.view.store.items
                    if (item.field or "").startswith("face.") and item.field.count(".") >= 2})
    face_present, elsewhere = False, []
    for candidate in faces:
        present = False
        for material in ctx.task.get("materials", []):
            status, value, item = ctx.lookup(f"ev.face.{candidate}.present",
                                             material_id=material["material_id"])
            used += _ids([item])
            if status == "readable" and value is True:
                present = True
                break
        if candidate == face and present:
            face_present = True
        if candidate != face:
            for material in ctx.task.get("materials", []):
                status, value, item = ctx.lookup(f"ev.face.{candidate}.{kind}",
                                                 material_id=material["material_id"])
                used += _ids([item])
                if status == "readable" and value:
                    elsewhere.append(candidate)
                    break
    for material in ctx.task.get("materials", []):
        status, value, item = ctx.lookup(f"ev.face.{face}.{kind}", material_id=material["material_id"])
        used += _ids([item])
        if status == "readable" and value:
            return Result(SAT, "field_on_declared_face", used, detail=f"{face}.{kind}")
    if not face_present:
        return Result(UNKNOWN, params.get("unknown_code", "declared_face_not_submitted"), used)
    if elsewhere:
        return Result(VIOLATED, params.get("reason_code", "field_only_on_other_face"), used,
                      detail=str(elsewhere))
    return Result(UNKNOWN, params.get("unreadable_code", "field_position_unknown"), used,
                  detail=f"{face}.{kind}")


def position_check(ctx, params: dict) -> Result:
    """Where a fact sits: on a declared face, inside a region, or in a standard view.

    Two shapes of the same rule share this part because both answer "is this in the
    right place", and both must refuse when the view itself is not the declared one:
      * `region`  : normalized box (upper half, product body...) the fact must fall in
      * `face`    : the fact must be carried by `face_id`, not only by another face
    """
    used = []
    if params.get("require_standard"):
        view_status, standard, view_item = ctx.lookup("ev.geometry.standard_view")
        used += _ids([view_item])
        if view_status != "readable":
            return Result(UNKNOWN, params.get("unknown_code", "view_unspecified"), used)
        if standard is not True:
            return Result(UNKNOWN, params.get("nonstandard_code", "not_standard_front_view"), used)

    if params.get("face"):
        return _face_position(ctx, params, used)

    if params.get("order") == "circle_left_of_square":
        # R027: both marks present, the circle's centre left of the square's, and
        # stacked pairs (same x) are explicitly not acceptable.
        circles = ctx.view.items("ev.shape.circle")
        squares = ctx.view.items("ev.shape.square")
        used += _ids(circles + squares)
        if not circles or not squares:
            return Result(UNKNOWN, params.get("unknown_code", "mark_pair_incomplete"), used,
                          detail=f"circles={len(circles)} squares={len(squares)}")
        circle_x = circles[0].value["x"] if isinstance(circles[0].value, dict) else None
        square_x = squares[0].value["cx"] if isinstance(squares[0].value, dict) else None
        if circle_x is None or square_x is None:
            return Result(UNKNOWN, params.get("unknown_code", "mark_position_unknown"), used)
        if float(circle_x) < float(square_x):
            return Result(SAT, "circle_left_of_square", used, detail=f"{circle_x} < {square_x}")
        return Result(VIOLATED, params.get("reason_code", "mark_order_violated"), used,
                      detail=f"{circle_x} !< {square_x}")

    field_path = params["field"]
    region = params.get("region")
    status, _value, item = ctx.lookup(field_path)
    used = _ids([item])
    if status != "readable" or item is None or item.bbox is None:
        return Result(UNKNOWN, params.get("unreadable_reason_code", "field_position_unknown"), used,
                      detail=f"{field_path}={status}")
    x1, y1, x2, y2 = region if region else (0.0, 0.0, 1.0, 1.0)
    cx = (item.bbox[0] + item.bbox[2]) / 2
    cy = (item.bbox[1] + item.bbox[3]) / 2
    if x1 <= cx <= x2 and y1 <= cy <= y2:
        return Result(SAT, "field_in_region", used, detail=f"{cx:.3f},{cy:.3f}")
    return Result(VIOLATED, params.get("reason_code", "field_outside_region"), used,
                  detail=f"{cx:.3f},{cy:.3f} not in {region}")


def occlusion_recheck(ctx, params: dict) -> Result:
    """R005: an occluded field needs a supplement view of the same field, same item.

    Identity is carried by `identity` (e.g. the material number). A supplement
    proves the field only when it shows the field AND the same identity; a
    supplement whose identity differs is a different item, not a supplement.
    """
    target = params.get("target_kind", "model")
    identity = params.get("identity", "material_no")
    roles = tuple(params.get("roles", ("package_photos", "tag_photos")))
    target_path = f"ev.occlusion.{target}"
    identity_path = f"ev.occlusion.{identity}"

    seen, used = [], []
    for material in ctx.task.get("materials", []):
        if material.get("role") not in roles:
            continue
        status_t, value_t, item_t = ctx.lookup(target_path, material_id=material["material_id"])
        status_i, value_i, item_i = ctx.lookup(identity_path, material_id=material["material_id"])
        used += _ids([item_t, item_i])
        if status_t != "readable" or status_i != "readable":
            seen.append({"material_id": material["material_id"], "status": "unknown"})
            continue
        seen.append({
            "material_id": material["material_id"],
            "target_visible": not value_t["obscured"] and value_t["value"] is not None,
            "target_value": value_t["value"],
            "identity_visible": not value_i["obscured"] and value_i["value"] is not None,
            "identity_value": value_i["value"],
        })
    if not seen:
        return Result(UNKNOWN, params.get("unknown_code", "no_package_material"), used)

    # 1) Two views that read different identities are two different items: whatever
    #    the second photo shows, it is not a supplement for this one.
    identities = {row["identity_value"] for row in seen if row.get("identity_visible")}
    if len(identities) > 1:
        return Result(VIOLATED, params.get("reason_code", "supplement_identity_mismatch"), used,
                      detail=str(sorted(identities)))
    # 2) A view that shows the field together with the item's own identity settles it.
    for row in seen:
        if row.get("target_visible") and row.get("identity_visible"):
            return Result(SAT, "target_visible_in_main_view", used, detail=str(row))
    # 3) Field visible but the same view's identity is hidden -> cannot tie to the item.
    if any(row.get("target_visible") for row in seen):
        return Result(UNKNOWN, params.get("identity_code", "supplement_identity_unclear"), used,
                      detail=str(seen))
    if any(row.get("status") == "unknown" for row in seen):
        return Result(UNKNOWN, params.get("unknown_code", "occlusion_undecidable"), used, detail=str(seen))
    return Result(UNKNOWN, params.get("identity_code", "supplement_identity_unclear"), used,
                  detail=str(seen))


def _segment_hits_box(segment, box) -> bool:
    """Liang–Barsky clip: does the segment enter the box at all?"""
    x1, y1, x2, y2 = box
    sx1, sy1, sx2, sy2 = segment
    dx, dy = sx2 - sx1, sy2 - sy1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, sx1 - x1), (dx, x2 - sx1), (-dy, sy1 - y1), (dy, y2 - sy1)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def cut_line_cross(ctx, params: dict) -> Result:
    """R023: a declared opening cut line must not pass through a carried field."""
    targets = params.get("targets") or []
    used, missing, crossed = [], [], []
    for material in ctx.task.get("materials", []):
        if material.get("role") not in ("package_photos", "tag_photos"):
            continue
        lines = ctx.view.items("ev.geometry.cut_line", material_id=material["material_id"])
        for target in targets:
            path = target if target.startswith("ev.") else f"ev.{target}"
            items = ctx.view.items(path, material_id=material["material_id"])
            used += _ids(items)
            if not items or items[0].bbox is None:
                missing.append(target)
                continue
            for item in items:
                for line in lines:
                    if _segment_hits_box(line.value, item.bbox):
                        crossed.append((target, line.value))
                        break
                if crossed:
                    break
    if crossed:
        return Result(VIOLATED, params.get("reason_code", "field_crossed_by_cut_line"), used,
                      detail=str(crossed[:3]))
    if missing and not any(ctx.view.items("ev.geometry.cut_line", material_id=m["material_id"])
                           for m in ctx.task.get("materials", [])):
        return Result(UNKNOWN, params.get("unknown_code", "cut_line_unspecified"), used, detail=str(missing))
    if missing:
        return Result(UNKNOWN, params.get("unknown_code", "cut_line_undecidable"), used, detail=str(missing))
    return Result(SAT, "no_cut_line_crossing", used)


def face_coverage(ctx, params: dict) -> Result:
    """R001/R002: is a whole face (four boundaries) or a declared face set covered?"""
    mode = params.get("mode", "edges")
    used = []
    materials = [m for m in ctx.task.get("materials", [])
                 if m.get("role") in ("package_photos", "tag_photos")]
    if mode == "edges":
        need = int(params.get("edges", 4))
        best = 0
        for material in materials:
            status, value, item = ctx.lookup("ev.geometry.face_edges", material_id=material["material_id"])
            used += _ids([item])
            if status == "readable":
                best = max(best, int(value))
        if not materials:
            # R001: "未提交主视图" is a rejection, not an absence of information.
            return Result(VIOLATED,
                          params.get("missing_reason_code", params.get("reason_code",
                                                                    "main_face_boundary_cropped")),
                          used, detail="未提交任何包装或附签照片")
        if best >= need:
            return Result(SAT, "main_face_boundaries_visible", used, detail=f"edges={best}")
        if best == 0:
            # Nothing visible. Only a visible occluder excuses it (ambiguous); a
            # photo that simply does not contain the face is "裁去/未拍到" -> reject.
            occluded = False
            for material in materials:
                status, value, item = ctx.lookup("ev.occlusion.block_count",
                                                 material_id=material["material_id"])
                used += _ids([item])
                if status == "readable" and value and int(value) > 0:
                    occluded = True
            if occluded:
                return Result(UNKNOWN, params.get("unknown_code", "no_main_view"), used,
                              detail="边界被遮挡，无法确认")
            return Result(VIOLATED, params.get("reason_code", "main_face_boundary_cropped"), used,
                          detail="画面内看不到包装边界")
        return Result(VIOLATED, params.get("reason_code", "main_face_boundary_cropped"), used,
                      detail=f"edges={best}")

    required = list(params.get("required_faces") or [])
    if not required:
        status, value, _item = ctx.lookup("meta.required_faces")
        if status != "readable" or not isinstance(value, list) or not value:
            return Result(UNKNOWN, params.get("unknown_code", "required_faces_unspecified"), used)
        required = value
    absent = []
    for face in required:
        present = False
        for material in materials:
            status, value, item = ctx.lookup(f"ev.face.{face}.present", material_id=material["material_id"])
            used += _ids([item])
            if status == "readable" and value is True:
                present = True
                break
        if not present:
            absent.append(face)
    if absent:
        return Result(VIOLATED, params.get("reason_code", "required_face_missing"), used,
                      detail=str(absent))
    return Result(SAT, "required_faces_covered", used)


def page_completeness(ctx, params: dict) -> Result:
    """R003: printed pages 1..N, read from the page itself, not the file page index."""
    status, expected, _item = ctx.lookup("meta.expected_page_count")
    if status != "readable" or not isinstance(expected, (int, float)):
        return Result(UNKNOWN, params.get("unknown_code", "expected_page_count_unspecified"), [])
    expected = int(expected)
    pages, used, unreadable = [], [], False
    for material in ctx.task.get("materials", []):
        if material.get("role") not in ("certificate_pages",):
            continue
        items = ctx.view.items("ev.printed_page.number", material_id=material["material_id"])
        used += _ids(items)
        if not items:
            unreadable = True
            continue
        for item in items:
            if item.is_readable and item.value is not None:
                pages.append(int(item.value))
            else:
                unreadable = True
    if unreadable or not pages:
        return Result(UNKNOWN, params.get("unreadable_code", "printed_page_unreadable"), used,
                      detail=f"pages={pages}")
    missing = [n for n in range(1, expected + 1) if n not in pages]
    extra = [n for n in pages if n < 1 or n > expected]
    if missing or extra:
        return Result(VIOLATED, params.get("reason_code", "page_range_incomplete"), used,
                      detail=f"missing={missing} extra={extra}")
    return Result(SAT, "pages_complete", used, detail=f"pages={sorted(pages)}")


def color_dot_match(ctx, params: dict) -> Result:
    """R028/R059: a declared colour version must show a dot of that colour."""
    declared = params.get("declared")
    status, value, _item = ctx.lookup(declared) if declared else ("unknown", None, None)
    if status != "readable" or not value:
        return Result(UNKNOWN, params.get("unknown_code", "declared_color_unspecified"), [])
    wanted = {"蓝": "blue", "黄": "yellow", "红": "red", "绿": "green"}.get(str(value)[0], str(value))
    used, modes, colors = [], [], []
    for material in ctx.task.get("materials", []):
        if material.get("role") not in ("package_photos", "tag_photos"):
            continue
        mode_status, mode_value, mode_item = ctx.lookup("ev.color.mode",
                                                        material_id=material["material_id"])
        used += _ids([mode_item])
        modes.append(mode_status == "readable" and mode_value == "color")
        blobs = ctx.view.items("ev.color.blob", material_id=material["material_id"])
        used += _ids(blobs)
        colors += [blob.value.get("color") for blob in blobs if isinstance(blob.value, dict)]
    if not modes or not any(modes):
        return Result(UNKNOWN, params.get("unreadable_code", "grayscale_image"), used)
    if wanted in colors:
        return Result(SAT, "declared_color_present", used, detail=f"{wanted} in {colors}")
    return Result(VIOLATED, params.get("reason_code", "declared_color_absent"), used,
                  detail=f"{wanted} not in {colors}")


def ratio_check(ctx, params: dict) -> Result:
    """R030: a mark's height against a reference text's character height."""
    mark = params.get("mark")
    reference = params.get("reference")
    minimum = float(params.get("min", 1.5))
    used = []
    status_view, standard, view_item = ctx.lookup("ev.geometry.standard_view")
    used += _ids([view_item])
    if status_view != "readable":
        return Result(UNKNOWN, params.get("unknown_code", "view_unspecified"), used)
    if standard is not True:
        return Result(UNKNOWN, params.get("reason_code_nonstandard", "not_standard_front_view"), used)

    best = None
    for material in ctx.task.get("materials", []):
        if material.get("role") not in ("package_photos", "tag_photos"):
            continue
        mark_status, _mv, mark_item = ctx.lookup(mark, material_id=material["material_id"])
        ref_status, _rv, ref_item = ctx.lookup(reference, material_id=material["material_id"])
        used += _ids([mark_item, ref_item])
        if mark_status != "readable" or ref_status != "readable":
            continue
        if mark_item.bbox is None or ref_item.bbox is None:
            continue
        mark_h = mark_item.bbox[3] - mark_item.bbox[1]
        ref_h = ref_item.bbox[3] - ref_item.bbox[1]
        if ref_h <= 0:
            continue
        ratio = mark_h / ref_h
        best = ratio if best is None else max(best, ratio)
    if best is None:
        return Result(UNKNOWN, params.get("unknown_code", "measurement_unavailable"), used)
    if best + 1e-9 >= minimum:
        return Result(SAT, "height_ratio_sufficient", used, detail=f"{best:.3f}")
    return Result(VIOLATED, params.get("reason_code", "height_ratio_too_small"), used,
                  detail=f"{best:.3f}")


def connection_evidence(ctx, params: dict) -> Result:
    trigger_field = params.get("trigger")
    metadata = ctx.task.get("metadata") or {}
    if trigger_field:
        known, value = _condition(metadata, trigger_field)
        if not known:
            return Result(UNKNOWN, params.get("unknown_code", "condition_unknown"), [])
        if value is not True:
            return Result(SAT, "condition_not_met", [])
    statuses, used = [], []
    for material in ctx.task.get("materials", []):
        if material.get("role") not in ("package_photos", "tag_photos"):
            continue
        conn_status, conn, item = ctx.lookup("ev.carrier.connection", material_id=material["material_id"])
        used += _ids([item])
        statuses.append((material["material_id"], conn_status, conn))
    if not statuses:
        return Result(UNKNOWN, "no_tag_material", used)
    if any(status == "readable" and value is True for _mid, status, value in statuses):
        return Result(SAT, "connection_visible", used)
    if any(status != "readable" for _mid, status, _value in statuses):
        return Result(UNKNOWN, params.get("unknown_code", "connection_undecidable"), used,
                      detail=str(statuses))
    return Result(VIOLATED, params.get("reason_code", "connection_not_evidenced"), used,
                  detail=str(statuses))


# ---------------------------------------------------------------------------
M3_PARTS = {
    "exact_text_present": exact_text_present,
    "text_conflict": text_conflict,
    "ordered_steps": ordered_steps,
    "paired_conditions": paired_conditions,
    "source_type_gate": source_type_gate,
    "unit_convert_compare": unit_convert_compare,
    "range_contains": range_contains,
    "percent_sum": percent_sum,
    "date_plus_days": date_plus_days,
    "uniqueness_check": uniqueness_check,
    "mapping_table_match": mapping_table_match,
    "conditional_trigger": conditional_trigger,
    "either_or_plan": either_or_plan,
    "clarification_gap": clarification_gap,
    "connection_evidence": connection_evidence,
    "shape_check": shape_check,
    "position_check": position_check,
    "occlusion_recheck": occlusion_recheck,
    "face_coverage": face_coverage,
    "page_completeness": page_completeness,
    "cut_line_cross": cut_line_cross,
    "color_dot_match": color_dot_match,
    "ratio_check": ratio_check,
}
