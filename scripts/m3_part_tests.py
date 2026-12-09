"""Part-level unit tests for the M3 vocabulary (no pixels, no files).

These pin the boundaries the rule text calls out — "明确", "恰", "等于允许",
"缺失不等于零", "未知不猜" — so a RuleSpec compiled later inherits them.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.checks import PARTS, Context, EvidenceView  # noqa: E402
from core.evidence import EvidenceItem, EvidenceStore, make_evidence_id  # noqa: E402

CASE = []
FAILS = []


def task(metadata=None, materials=None, review_date="2026-11-11", **extra):
    base = {"audit_unit_id": "u1", "sample_id": "s1", "rule_id": "R000", "rule_version": "3.0",
            "review_date": review_date, "metadata": metadata or {},
            "materials": materials or [{"material_id": "m1", "role": "package_photos",
                                        "relative_path": "a.png", "media_type": "image/png",
                                        "page_index": 1}]}
    base.update(extra)
    return base


def item(field, value, readability="readable", material_id="m1", page=1, label_id=None, bbox=None):
    return EvidenceItem(
        evidence_id=make_evidence_id("u1", material_id, field, str(value), readability),
        audit_unit_id="u1", material_id=material_id, page_index=page,
        kind="field" if field.startswith(("label.", "cert.", "pkg.", "text.")) else "relation",
        readability=readability, extractor="test", field=field, value=value,
        bbox=bbox or [0.1, 0.1, 0.5, 0.2], label_id=label_id)


def ctx_of(t, items):
    store = EvidenceStore.for_task(t)
    for it in items:
        store.add(it)
    return Context(view=EvidenceView(store, t), spec=None, task=t)


def part(name, params, t=None, items=None, expect=None, detail=""):
    context = ctx_of(t or task(), items or [])
    try:
        result = PARTS[name](context, params)
    except Exception as exc:  # a crashing part is a bug, not a verdict
        FAILS.append(f"{name}: raised {exc!r} ({detail})")
        return
    ok = result.status == expect
    CASE.append(ok)
    if not ok:
        FAILS.append(f"{name}: {result.status}/{result.reason_code} != {expect} ({detail})")


def text_lines(lines, material_id="m1"):
    """One fact per visible line; the line index keeps ids distinct on repeats."""
    return [EvidenceItem(
        evidence_id=make_evidence_id("u1", material_id, "text.line", index, line),
        audit_unit_id="u1", material_id=material_id, page_index=1, kind="field",
        readability="readable", extractor="test", field="text.line", value=line,
        bbox=[0.1, 0.1 + index * 0.02, 0.9, 0.11 + index * 0.02])
        for index, line in enumerate(lines)]


def main() -> int:
    # R031 fixed warning, allow char break
    part("exact_text_present", {"texts": ["仅供练习使用"], "reason_code": "missing"},
         items=text_lines(["仅供练", "习使用"]), expect="SAT", detail="linebreak allowed")
    part("exact_text_present", {"texts": ["仅供练习使用"]},
         items=text_lines(["练习用"]), expect="VIOLATED", detail="abbreviation rejected")
    part("exact_text_present", {"texts": ["仅供练习使用"]},
         items=[], expect="UNKNOWN", detail="no readable line is a gap, not a reject")

    # R032 contradiction, no font-size arbitration
    part("text_conflict", {"pairs": [["仅供室内使用", "适合室外长期放置"]]},
         items=text_lines(["仅供室内使用", "适合室外长期放置"]), expect="VIOLATED")
    part("text_conflict", {"pairs": [["仅供室内使用", "适合室外长期放置"]]},
         items=text_lines(["仅供室内使用"]), expect="SAT")

    # R033 ordered steps
    part("ordered_steps", {"texts": ["1连接底座", "2固定主体", "3检查连接"]},
         items=text_lines(["1连接底座", "2固定主体", "3检查连接"]), expect="SAT")
    part("ordered_steps", {"texts": ["1连接底座", "2固定主体", "3检查连接"]},
         items=text_lines(["2固定主体", "1连接底座", "3检查连接"]), expect="VIOLATED", detail="swapped")
    part("ordered_steps", {"texts": ["1连接底座", "2固定主体", "3检查连接"]},
         items=text_lines(["1连接底座", "1连接底座", "2固定主体", "3检查连接"]), expect="VIOLATED",
         detail="duplicated numbering")

    # R034 paired conditions, trigger gates them
    part("paired_conditions",
         {"texts": ["使用时不可拆卸", "收纳时可拆卸"],
          "condition_field": "meta.scenario.can_disassemble_in_storage"},
         t=task({"scenario": {"can_disassemble_in_storage": True}}),
         items=text_lines(["使用时不可拆卸", "收纳时可拆卸"]), expect="SAT")
    part("paired_conditions",
         {"texts": ["使用时不可拆卸", "收纳时可拆卸"],
          "condition_field": "meta.scenario.can_disassemble_in_storage"},
         t=task({"scenario": {"can_disassemble_in_storage": True}}),
         items=text_lines(["使用时不可拆卸"]), expect="VIOLATED")
    part("paired_conditions",
         {"texts": ["使用时不可拆卸", "收纳时可拆卸"],
          "condition_field": "meta.scenario.can_disassemble_in_storage"},
         t=task({"scenario": {"can_disassemble_in_storage": False}}),
         items=text_lines(["使用时不可拆卸"]), expect="SAT", detail="trigger false -> rule vacuous")

    # R006 photo-only, unknown source is a gap
    part("source_type_gate", {"roles": ["package_photos"], "allowed": ["photo"]},
         t=task({"material_context": {"m1": {"source_type": "photo"}}}), expect="SAT")
    part("source_type_gate", {"roles": ["package_photos"], "allowed": ["photo"]},
         t=task({"material_context": {"m1": {"source_type": "render"}}}), expect="VIOLATED")
    part("source_type_gate", {"roles": ["package_photos"], "allowed": ["photo"]},
         t=task({"material_context": {"m1": {}}}), expect="UNKNOWN")

    # R037 unit conversion with an explicit whitelist
    part("unit_convert_compare",
         {"left": "ev.pkg.capacity", "right": "meta.declared_capacity_ml",
          "units": {"mL": 1, "L": 1000}, "target": "mL", "relations": ["eq"]},
         t=task({"declared_capacity_ml": 1500}),
         items=[item("pkg.capacity", "1.5L")], expect="SAT")
    part("unit_convert_compare",
         {"left": "ev.pkg.capacity", "right": "meta.declared_capacity_ml",
          "units": {"mL": 1, "L": 1000}, "target": "mL", "relations": ["eq"]},
         t=task({"declared_capacity_ml": 1200}),
         items=[item("pkg.capacity", "1.5L")], expect="VIOLATED")
    part("unit_convert_compare",
         {"left": "ev.pkg.capacity", "right": "meta.declared_capacity_ml",
          "units": {"mL": 1, "L": 1000}, "target": "mL", "relations": ["eq"]},
         t=task({"declared_capacity_ml": 1200}),
         items=[item("pkg.capacity", "1.5oz")], expect="VIOLATED", detail="unit outside whitelist")

    # R038 gross >= net and positivity
    part("unit_convert_compare",
         {"left": "ev.pkg.net_weight", "right": "ev.pkg.gross_weight",
          "units": {"g": 1, "kg": 1000}, "target": "g", "relations": ["positive", "le"]},
         items=[item("pkg.net_weight", "800g"), item("pkg.gross_weight", "0.9kg")], expect="SAT")
    part("unit_convert_compare",
         {"left": "ev.pkg.net_weight", "right": "ev.pkg.gross_weight",
          "units": {"g": 1, "kg": 1000}, "target": "g", "relations": ["positive", "le"]},
         items=[item("pkg.net_weight", "1.1kg"), item("pkg.gross_weight", "900g")], expect="VIOLATED")

    # R041 exactly 1% relative tolerance, boundary allowed
    part("unit_convert_compare",
         {"left": "ev.face.front_weight", "right": "ev.face.back_weight",
          "units": {"g": 1, "kg": 1000}, "target": "g", "relations": ["near_equal"],
          "relative_tolerance": 0.01},
         items=[item("face.front_weight", "1000g"), item("face.back_weight", "1.01kg")],
         expect="SAT", detail="exactly 1% is allowed")
    part("unit_convert_compare",
         {"left": "ev.face.front_weight", "right": "ev.face.back_weight",
          "units": {"g": 1, "kg": 1000}, "target": "g", "relations": ["near_equal"],
          "relative_tolerance": 0.01},
         items=[item("face.front_weight", "1000g"), item("face.back_weight", "1.02kg")],
         expect="VIOLATED")

    # R039 adjustable range contains the declared height (endpoints allowed)
    part("range_contains",
         {"min": "ev.pkg.height_min", "max": "ev.pkg.height_max",
          "value": "meta.declared_height_cm", "units": {"cm": 1, "mm": 0.1}, "target": "cm"},
         t=task({"declared_height_cm": 45}),
         items=[item("pkg.height_min", "30cm"), item("pkg.height_max", "60cm")], expect="SAT")
    part("range_contains",
         {"min": "ev.pkg.height_min", "max": "ev.pkg.height_max",
          "value": "meta.declared_height_cm", "units": {"cm": 1, "mm": 0.1}, "target": "cm"},
         t=task({"declared_height_cm": 60}),
         items=[item("pkg.height_min", "30cm"), item("pkg.height_max", "60cm")],
         expect="SAT", detail="endpoint allowed")
    part("range_contains",
         {"min": "ev.pkg.height_min", "max": "ev.pkg.height_max",
          "value": "meta.declared_height_cm", "units": {"cm": 1, "mm": 0.1}, "target": "cm"},
         t=task({"declared_height_cm": 70}),
         items=[item("pkg.height_min", "30cm"), item("pkg.height_max", "60cm")], expect="VIOLATED")
    # the printed range may be in mm while the declared number means cm (R039:
    # 只允许 cm 与 mm 按 10 倍换算) — 55 cm must land inside 300-600 mm
    part("range_contains",
         {"range_field": "ev.pkg.adjustable_height", "value": "meta.declared_height_cm",
          "units": {"cm": 1, "mm": 0.1}, "target_unit": "cm"},
         t=task({"declared_height_cm": 55}),
         items=[item("pkg.adjustable_height", "300-600mm")], expect="SAT",
         detail="mm range converted to cm before comparison")
    part("range_contains",
         {"range_field": "ev.pkg.adjustable_height", "value": "meta.declared_height_cm",
          "units": {"cm": 1, "mm": 0.1}, "target_unit": "cm"},
         t=task({"declared_height_cm": 60}),
         items=[item("pkg.adjustable_height", "300-600mm")], expect="SAT",
         detail="endpoint allowed across units")
    part("range_contains",
         {"range_field": "ev.pkg.adjustable_height", "value": "meta.declared_height_cm",
          "units": {"cm": 1, "mm": 0.1}, "target_unit": "cm"},
         t=task({"declared_height_cm": 61}),
         items=[item("pkg.adjustable_height", "300-600mm")], expect="VIOLATED",
         detail="just outside the converted range")
    part("range_contains",
         {"range_field": "ev.pkg.adjustable_height", "value": "meta.declared_height_cm",
          "units": {"cm": 1, "mm": 0.1}, "target_unit": "cm"},
         t=task({"declared_height_cm": 45}),
         items=[item("pkg.adjustable_height", "30-60cm")], expect="SAT",
         detail="same-unit range unchanged")

    # R051 integer batch inside a numeric closed range, leading zeros ignored
    part("range_contains",
         {"min": "ev.cert.batch_min", "max": "ev.cert.batch_max", "value": "ev.pkg.batch",
          "integer": True, "target": ""},
         items=[item("cert.batch_min", "100"), item("cert.batch_max", "200"),
                item("pkg.batch", "000150")], expect="SAT")
    part("range_contains",
         {"min": "ev.cert.batch_min", "max": "ev.cert.batch_max", "value": "ev.pkg.batch",
          "integer": True, "target": ""},
         items=[item("cert.batch_min", "100"), item("cert.batch_max", "200"),
                item("pkg.batch", "150.5")], expect="VIOLATED")

    # R040 percentages sum to exactly 100, missing is not zero
    part("percent_sum",
         {"fields": ["ev.pkg.fill_a", "ev.pkg.fill_b", "ev.pkg.fill_c"], "total": 100},
         items=[item("pkg.fill_a", "30%"), item("pkg.fill_b", "30%"), item("pkg.fill_c", "40%")],
         expect="SAT")
    part("percent_sum",
         {"fields": ["ev.pkg.fill_a", "ev.pkg.fill_b", "ev.pkg.fill_c"], "total": 100},
         items=[item("pkg.fill_a", "30%"), item("pkg.fill_b", "30%"), item("pkg.fill_c", "30%")],
         expect="VIOLATED")
    part("percent_sum",
         {"fields": ["ev.pkg.fill_a", "ev.pkg.fill_b", "ev.pkg.fill_c"], "total": 100},
         items=[item("pkg.fill_a", "30%"), item("pkg.fill_b", "70%")], expect="UNKNOWN")

    # R042 production date + 30 natural days, inclusive
    part("date_plus_days",
         {"base": "ev.pkg.production_date", "at": "task.review_date", "days": 30, "inclusive": True},
         t=task(review_date="2026-12-01"), items=[item("pkg.production_date", "2026-11-01")],
         expect="SAT", detail="day 30 included")
    part("date_plus_days",
         {"base": "ev.pkg.production_date", "at": "task.review_date", "days": 30, "inclusive": True},
         t=task(review_date="2026-12-02"), items=[item("pkg.production_date", "2026-11-01")],
         expect="VIOLATED")
    part("date_plus_days",
         {"base": "ev.pkg.production_date", "at": "task.review_date", "days": 30},
         t=task(review_date="2026-12-02"), items=[item("pkg.production_date", "2026-11-31")],
         expect="VIOLATED", detail="impossible date")

    # R009 serial numbers distinct per independently sold unit
    part("uniqueness_check", {"field": "ev.pkg.serial"},
         items=[item("pkg.serial", "SN001"), item("pkg.serial", "SN002", material_id="m2")],
         t=task(materials=[{"material_id": "m1", "role": "package_photos", "relative_path": "a.png",
                            "media_type": "image/png", "page_index": 1},
                           {"material_id": "m2", "role": "package_photos", "relative_path": "b.png",
                            "media_type": "image/png", "page_index": 1}]),
         expect="SAT")
    part("uniqueness_check", {"field": "ev.pkg.serial"},
         items=[item("pkg.serial", "SN001"), item("pkg.serial", "SN001", material_id="m2")],
         t=task(materials=[{"material_id": "m1", "role": "package_photos", "relative_path": "a.png",
                            "media_type": "image/png", "page_index": 1},
                           {"material_id": "m2", "role": "package_photos", "relative_path": "b.png",
                            "media_type": "image/png", "page_index": 1}]),
         expect="VIOLATED")
    part("uniqueness_check", {"field": "ev.pkg.serial"},
         items=[item("pkg.serial", "SN001"), item("pkg.serial", None, readability="unreadable",
                                                  material_id="m2")],
         t=task(materials=[{"material_id": "m1", "role": "package_photos", "relative_path": "a.png",
                            "media_type": "image/png", "page_index": 1},
                           {"material_id": "m2", "role": "package_photos", "relative_path": "b.png",
                            "media_type": "image/png", "page_index": 1}]),
         expect="UNKNOWN")
    two_pages = task(materials=[{"material_id": "m1", "role": "package_photos", "relative_path": "a.png",
                                 "media_type": "image/png", "page_index": 1},
                                {"material_id": "m2", "role": "package_photos", "relative_path": "b.png",
                                 "media_type": "image/png", "page_index": 1}])
    # 缺号 on every readable page is a rejection; one unreadable page is a gap
    part("uniqueness_check", {"field": "ev.pkg.serial"},
         items=[item("pkg.serial", None, readability="absent"),
                item("pkg.serial", None, readability="absent", material_id="m2")],
         t=two_pages, expect="VIOLATED", detail="no serial printed on either page")
    part("uniqueness_check", {"field": "ev.pkg.serial"},
         items=[item("pkg.serial", None, readability="absent"),
                item("pkg.serial", None, readability="unreadable", material_id="m2")],
         t=two_pages, expect="UNKNOWN", detail="absent here, unreadable there: not proven")

    # R017 只给出一端不满足要求: `absent` (clear page, line not printed) rejects
    part("field_present", {"fields": ["ev.pkg.valid_from", "ev.pkg.valid_to"],
                           "reason_code": "valid_date_missing"},
         items=[item("pkg.valid_from", "2029-01-01"),
                item("pkg.valid_to", None, readability="absent")],
         expect="VIOLATED", detail="only one end printed")
    part("field_present", {"fields": ["ev.pkg.valid_from", "ev.pkg.valid_to"],
                           "reason_code": "valid_date_missing"},
         items=[item("pkg.valid_from", "2029-01-01")], expect="UNKNOWN",
         detail="no fact at all: the page may not have been searched")
    part("field_present", {"fields": ["ev.pkg.contents"], "reason_code": "contents_list_missing"},
         items=[item("pkg.contents", None, readability="absent"),
                item("pkg.contents", None, readability="unreadable", material_id="m2")],
         t=two_pages, expect="UNKNOWN", detail="absent on one page, unreadable on another")
    # a format rule never rejects a value it cannot see
    part("regex_match", {"target": "ev.pkg.quantity", "pattern": "^[1-9]\\d*件$",
                         "reason_code": "quantity_format_invalid"},
         items=[item("pkg.quantity", None, readability="absent")], expect="UNKNOWN",
         detail="absent is not a malformed value")

    # R046 void gate: clear void rejects, unclear stamp is ambiguous, clean passes
    part("void_status_gate", {"scope": "label+cert"},
         items=[item("label.void", True, label_id="m1#L1")], expect="VIOLATED")
    part("void_status_gate", {"scope": "label+cert"},
         items=[item("label.void", None, readability="unreadable", label_id="m1#L1")],
         expect="UNKNOWN", detail="unclear stamp near label")
    part("void_status_gate", {"scope": "label+cert"},
         items=[item("cert.void", None, readability="unreadable")],
         expect="UNKNOWN", detail="unclear stamp on certificate")
    part("void_status_gate", {"scope": "label+cert"},
         items=[item("label.void", False, label_id="m1#L1"), item("cert.void", False)],
         expect="SAT", detail="clean pages stay pass")
    part("void_status_gate", {"scope": "label+cert"},
         items=[item("label.void", None, readability="unreadable", label_id="m1#L1"),
                item("cert.void", True)],
         expect="VIOLATED", detail="a clear void outranks an unclear one")
    part("void_status_gate", {"scope": "label+cert"},
         items=[item("cert.void", True), item("cert.void", False, material_id="m2")],
         t=two_pages, expect="VIOLATED", detail="one void certificate among several is still void")

    # perception: what counts as an unclear void mark (R046)
    from core.perception import fields as pf
    for raw, score, kind in (("作废", 0.95, "void_mark"), ("作废", 0.3, "void_unclear"),
                             ("作", 0.8, "void_unclear"), ("废?", 0.8, "void_unclear"),
                             ("操作说明", 0.9, "text"), ("型号：EDU-753", 0.9, "model")):
        got = pf.parse_line(raw, [0, 0, 10, 10], score).kind
        CASE.append(got == kind)
        if got != kind:
            FAILS.append(f"parse_line({raw!r},{score}): {got} != {kind}")
    near = pf.is_void_near([pf.parse_line("作", [5, 5, 15, 15], 0.8)], [0, 0, 100, 100])
    CASE.append(near is None)
    if near is not None:
        FAILS.append(f"is_void_near unclear: {near!r} != None")

    # R056 applicability: invalid quantity is unknown, never not_applicable
    from core.decider import eval_applicability, APPLICABLE, NOT_APPLICABLE, APP_UNKNOWN
    from core.rulespec import Applicability, Condition
    app56 = Applicability(all=[Condition("metadata.declared_quantity", "gt_positive_int", 1)])
    for qty, state in ((3, APPLICABLE), (1, NOT_APPLICABLE), (0, APP_UNKNOWN),
                       (-2, APP_UNKNOWN), (1.5, APP_UNKNOWN), ("abc", APP_UNKNOWN),
                       (True, APP_UNKNOWN)):
        got, missing, failed = eval_applicability(app56, {"declared_quantity": qty})
        CASE.append(got == state)
        if got != state:
            FAILS.append(f"R056 applicability qty={qty!r}: {got} != {state}")
    got, missing, _ = eval_applicability(app56, {})
    CASE.append(bool(got == APP_UNKNOWN and missing))
    if got != APP_UNKNOWN:
        FAILS.append(f"R056 applicability missing qty: {got} != {APP_UNKNOWN}")
    # R018 applicability follows the declared language_mode, not the artwork
    app18 = Applicability(all=[Condition("metadata.language_mode", "eq", "双语")])
    for mode, state in (("双语", APPLICABLE), ("中文", NOT_APPLICABLE), ("英文", NOT_APPLICABLE)):
        got, _, _ = eval_applicability(app18, {"language_mode": mode})
        CASE.append(got == state)
        if got != state:
            FAILS.append(f"R018 applicability mode={mode!r}: {got} != {state}")
    got, _, _ = eval_applicability(app18, {})
    CASE.append(got == APP_UNKNOWN)
    if got != APP_UNKNOWN:
        FAILS.append(f"R018 applicability missing mode: {got} != {APP_UNKNOWN}")

    # R050 component table matched pairwise, same set but wrong pairing rejects
    declared = {"declared_components": [{"component_id": "C1", "model": "EDU-753"},
                                        {"component_id": "C2", "model": "EDU-754"}]}
    part("mapping_table_match",
         {"table": "ev.cert.component_table", "declared": "meta.declared_components"},
         t=task(declared), items=[item("cert.component_table", [["C1", "EDU-753"], ["C2", "EDU-754"]])],
         expect="SAT")
    part("mapping_table_match",
         {"table": "ev.cert.component_table", "declared": "meta.declared_components"},
         t=task(declared), items=[item("cert.component_table", [["C1", "EDU-754"], ["C2", "EDU-753"]])],
         expect="VIOLATED", detail="pairing swapped")
    part("mapping_table_match",
         {"table": "ev.cert.component_table", "declared": "meta.declared_components"},
         t=task(declared), items=[item("cert.component_table", [["C1", "EDU-753"]])], expect="VIOLATED")

    # R056 quantity trigger
    part("conditional_trigger", {"field": "meta.declared_quantity", "op": "gt", "value": 1},
         t=task({"declared_quantity": 3}), expect="SAT", detail="condition met")
    part("conditional_trigger", {"field": "meta.declared_quantity", "op": "gt", "value": 1},
         t=task({"declared_quantity": 1}), expect="SAT", detail="condition not met")
    part("conditional_trigger", {"field": "meta.declared_quantity", "op": "gt", "value": 1},
         t=task({}), expect="UNKNOWN", detail="missing condition is unknown")

    # R057 either plan, complete only
    plan = {"plans": [{"kind": ["on_outer_package"]}, {"kind": ["hangtag"], "connection": True}],
            "reason_code": "no_complete_plan"}
    part("either_or_plan", plan, items=[item("carrier.kind", "on_outer_package")], expect="SAT")
    part("either_or_plan", plan,
         items=[item("carrier.kind", "hangtag"), item("carrier.connection", True)], expect="SAT")
    part("either_or_plan", plan,
         items=[item("carrier.kind", "hangtag"), item("carrier.connection", False)], expect="VIOLATED")
    part("either_or_plan", plan,
         items=[item("carrier.kind", "hangtag"),
                item("carrier.connection", None, readability="unreadable")], expect="UNKNOWN")

    # R059 same-level conflict only bites for the declared blue version
    gap = {"gap_type": "same_level_conflict", "reason_code": "rule_semantic_gap",
           "decisive_when": [{"field": "metadata.color_version", "op": "eq", "value": "blue"}]}
    part("clarification_gap", gap, t=task({"color_version": "blue"}), expect="UNKNOWN")
    part("clarification_gap", gap, t=task({"color_version": "yellow"}), expect="SAT")
    part("clarification_gap", gap, t=task({}), expect="UNKNOWN",
         detail="undecidable trigger is a gap")

    # R060 un-defined "smaller" box: the gap only bites when the carrier is not the carton
    r060 = {"gap_type": "undefined_threshold", "reason_code": "rule_semantic_gap",
            "decisive_when_unknown": True,
            "decisive_when": [{"field": "ev.carrier.kind", "op": "ne", "value": "on_outer_package"}]}
    part("clarification_gap", r060, t=task({}), expect="UNKNOWN",
         detail="no carrier observed means the gap still decides")
    part("clarification_gap", r060, items=[item("carrier.kind", "on_outer_package")], expect="SAT",
         detail="carton carrier satisfies both branches")
    part("clarification_gap", r060, items=[item("carrier.kind", "hangtag")], expect="UNKNOWN",
         detail="hangtag branch hinges on the undefined threshold")

    # R004 tag + connector + carrier visible in one image
    conn = {"trigger": "meta.scenario.uses_tag", "reason_code": "connection_not_evidenced"}
    part("connection_evidence", conn, t=task({"scenario": {"uses_tag": True}}),
         items=[item("carrier.connection", True)], expect="SAT")
    part("connection_evidence", conn, t=task({"scenario": {"uses_tag": True}}),
         items=[item("carrier.connection", False)], expect="VIOLATED")
    part("connection_evidence", conn, t=task({"scenario": {"uses_tag": True}}),
         items=[item("carrier.connection", None, readability="unreadable")], expect="UNKNOWN")
    part("connection_evidence", conn, t=task({"scenario": {"uses_tag": False}}),
         items=[], expect="SAT", detail="tag scenario absent")

    # R001 four boundaries in one main-face photo
    part("face_coverage", {"mode": "edges", "edges": 4, "reason_code": "cropped"},
         items=[item("geometry.face_edges", 4)], expect="SAT")
    part("face_coverage", {"mode": "edges", "edges": 4, "reason_code": "cropped"},
         items=[item("geometry.face_edges", 3)], expect="VIOLATED", detail="one edge cropped")
    part("face_coverage", {"mode": "edges", "edges": 4, "reason_code": "cropped"},
         items=[item("geometry.face_edges", None, readability="unreadable")],
         expect="VIOLATED", detail="no edge count and no occlusion evidence = boundary not in frame")
    # R001: "未提交主视图" is a rejection, "遮挡" is the ambiguous one
    part("face_coverage", {"mode": "edges", "edges": 4, "reason_code": "cropped",
                           "missing_reason_code": "main_view_not_submitted"},
         t=task(materials=[]), items=[], expect="VIOLATED", detail="no main view submitted")
    part("face_coverage", {"mode": "edges", "edges": 4, "reason_code": "cropped"},
         items=[item("geometry.face_edges", None, readability="unreadable"),
                item("occlusion.block_count", 2)], expect="UNKNOWN",
         detail="visible occluder -> cannot confirm boundaries")
    # R002 required faces: one photo per declared face, a missing face is a violation
    part("face_coverage", {"mode": "faces", "reason_code": "face_missing"},
         t=task({"required_faces": ["front", "back"]}),
         items=[item("face.front.present", True), item("face.back.present", True)], expect="SAT")
    part("face_coverage", {"mode": "faces", "reason_code": "face_missing"},
         t=task({"required_faces": ["front", "back"]}),
         items=[item("face.front.present", True)], expect="VIOLATED")
    part("face_coverage", {"mode": "faces", "reason_code": "face_missing"},
         t=task({}), expect="UNKNOWN", detail="required_faces absent")

    # R003 printed pages 1..N, file page index must not be reused as the printed one
    cert = [{"material_id": "c1", "role": "certificate_pages", "relative_path": "c.png",
             "media_type": "image/png", "page_index": 1}]
    pages = [item("printed_page.number", 1, material_id="c1"),
             item("printed_page.number", 2, material_id="c1")]
    part("page_completeness", {"reason_code": "page_range_incomplete"},
         t=task({"expected_page_count": 2}, materials=cert), items=pages, expect="SAT")
    part("page_completeness", {"reason_code": "page_range_incomplete"},
         t=task({"expected_page_count": 3}, materials=cert), items=pages, expect="VIOLATED")
    part("page_completeness", {"reason_code": "page_range_incomplete"},
         t=task({"expected_page_count": 2}, materials=cert),
         items=[pages[0], item("printed_page.number", None, readability="unreadable",
                               material_id="c1")], expect="UNKNOWN")
    part("page_completeness", {"reason_code": "page_range_incomplete"},
         t=task({}, materials=cert), items=pages, expect="UNKNOWN",
         detail="no declared page count")

    # R023 a declared cut line must not pass through the carried fields
    cut = {"targets": ["ev.label.model"], "reason_code": "crossed"}
    part("cut_line_cross", cut, items=[item("geometry.cut_line", [0.0, 0.15, 1.0, 0.15]),
                                       item("label.model", "EDU-753", bbox=[0.1, 0.1, 0.5, 0.2])],
         expect="VIOLATED", detail="line crosses the text box")
    part("cut_line_cross", cut, items=[item("geometry.cut_line", [0.0, 0.9, 1.0, 0.9]),
                                       item("label.model", "EDU-753", bbox=[0.1, 0.1, 0.5, 0.2])],
         expect="SAT", detail="line only crosses blank margin")
    part("cut_line_cross", cut, items=[item("label.model", None, readability="absent")],
         expect="SAT", detail="no declared cut line means nothing crosses")

    # R019/R024 field placement: face mode refuses when the declared face has no photo
    face_pos = {"face": "front", "kind": "model", "reason_code": "not_on_front"}
    part("position_check", face_pos,
         items=[item("face.front.present", True), item("face.front.model", "EDU-753")], expect="SAT")
    part("position_check", face_pos,
         items=[item("face.back.present", True), item("face.back.model", "EDU-753")],
         expect="UNKNOWN", detail="no front view at all")
    part("position_check", face_pos,
         items=[item("face.front.present", True), item("face.back.model", "EDU-753")],
         expect="VIOLATED", detail="model only on the back")
    part("position_check",
         {"field": "ev.shape.triangle_present", "region": [0.0, 0.0, 1.0, 0.5],
          "require_standard": True},
         items=[item("geometry.standard_view", True),
                item("shape.triangle_present", True, bbox=[0.4, 0.1, 0.5, 0.3])], expect="SAT")
    part("position_check",
         {"field": "ev.shape.triangle_present", "region": [0.0, 0.0, 1.0, 0.5],
          "require_standard": True},
         items=[item("geometry.standard_view", False),
                item("shape.triangle_present", True, bbox=[0.4, 0.1, 0.5, 0.3])],
         expect="UNKNOWN")

    # R025/R026 shape vocabulary: counts come from facts, absence is never zero
    part("shape_check", {"expect": {"triangle": True, "dot_inside": 1, "dot_outside": 0}},
         items=[item("shape.triangle_present", True), item("shape.dot_inside", 1),
                item("shape.dot_outside", 0)], expect="SAT")
    part("shape_check", {"expect": {"triangle": True, "dot_inside": 1}},
         items=[item("shape.triangle_present", True), item("shape.dot_inside", 0)],
         expect="VIOLATED")
    part("shape_check", {"expect": {"circle_hollow": 1, "hollow_circle_empty": True}},
         items=[item("shape.circle_hollow", 1), item("shape.hollow_circle_empty", False)],
         expect="VIOLATED", detail="circle has text inside")
    part("shape_check", {"expect": {"circle_hollow": 1}},
         items=[item("shape.circle_hollow", None, readability="unreadable")], expect="UNKNOWN")

    # R027 pair order: stacked marks (same x) are a violation, not "close enough"
    order = {"order": "circle_left_of_square", "reason_code": "order_violated"}
    part("position_check", order,
         items=[item("shape.circle", {"x": 0.20, "y": 0.5, "empty": True}),
                item("shape.square", {"cx": 0.40, "cy": 0.5})], expect="SAT")
    part("position_check", order,
         items=[item("shape.circle", {"x": 0.40, "y": 0.4, "empty": True}),
                item("shape.square", {"cx": 0.40, "cy": 0.6})], expect="VIOLATED",
         detail="stacked, same x")
    part("position_check", order,
         items=[item("shape.circle", {"x": 0.20, "y": 0.5, "empty": True})], expect="UNKNOWN")

    # R029 exactly three stars: two or four both fail
    part("shape_check", {"expect": {"solid_star_count": 3}}, items=[item("shape.solid_star_count", 3)],
         expect="SAT")
    part("shape_check", {"expect": {"solid_star_count": 3}}, items=[item("shape.solid_star_count", 2)],
         expect="VIOLATED")

    # R028/R059 colour: grayscale can never prove the declared colour
    color = {"declared": "meta.color_version", "reason_code": "color_absent"}
    part("color_dot_match", color, t=task({"color_version": "蓝版"}),
         items=[item("color.mode", "color"), item("color.blob", {"color": "blue", "area": 400})],
         expect="SAT")
    part("color_dot_match", color, t=task({"color_version": "蓝版"}),
         items=[item("color.mode", "color"), item("color.blob", {"color": "yellow", "area": 400})],
         expect="VIOLATED")
    part("color_dot_match", color, t=task({"color_version": "蓝版"}),
         items=[item("color.mode", "grayscale")], expect="UNKNOWN")

    # R030 mark taller than 1.5x the model text, only in a declared standard view
    ratio = {"mark": "ev.shape.triangle_present", "reference": "ev.label.model", "min": 1.5,
             "reason_code": "too_small"}
    part("ratio_check", ratio,
         items=[item("geometry.standard_view", True),
                item("shape.triangle_present", True, bbox=[0.4, 0.1, 0.5, 0.26]),
                item("label.model", "EDU-753", bbox=[0.1, 0.3, 0.4, 0.33])], expect="SAT")
    part("ratio_check", ratio,
         items=[item("geometry.standard_view", True),
                item("shape.triangle_present", True, bbox=[0.4, 0.1, 0.5, 0.14]),
                item("label.model", "EDU-753", bbox=[0.1, 0.3, 0.4, 0.33])], expect="VIOLATED")
    part("ratio_check", ratio, items=[item("geometry.standard_view", None, readability="unreadable")],
         expect="UNKNOWN")

    # R005 occlusion: a supplement counts only when it shows the field with the same identity
    occl = {"target_kind": "model", "identity": "material_no", "reason_code": "identity_mismatch"}
    two = [{"material_id": "m1", "role": "package_photos", "relative_path": "a.png",
            "media_type": "image/png", "page_index": 1},
           {"material_id": "m2", "role": "package_photos", "relative_path": "b.png",
            "media_type": "image/png", "page_index": 1}]
    part("occlusion_recheck", occl, t=task({}, materials=two),
         items=[item("occlusion.model", {"value": None, "obscured": True}),
                item("occlusion.material_no", {"value": "QLAB-1", "obscured": False}),
                item("occlusion.model", {"value": "EDU-753", "obscured": False}, material_id="m2"),
                item("occlusion.material_no", {"value": "QLAB-1", "obscured": False},
                     material_id="m2")], expect="SAT")
    part("occlusion_recheck", occl, t=task({}, materials=two),
         items=[item("occlusion.model", {"value": None, "obscured": True}),
                item("occlusion.material_no", {"value": "QLAB-1", "obscured": False}),
                item("occlusion.model", {"value": "EDU-753", "obscured": False}, material_id="m2"),
                item("occlusion.material_no", {"value": "QLAB-2", "obscured": False},
                     material_id="m2")], expect="VIOLATED", detail="different item")
    part("occlusion_recheck", occl, t=task({}, materials=two),
         items=[item("occlusion.model", {"value": "EDU-753", "obscured": False}),
                item("occlusion.material_no", {"value": None, "obscured": True}),
                item("occlusion.model", {"value": None, "obscured": True}, material_id="m2"),
                item("occlusion.material_no", {"value": "QLAB-1", "obscured": False},
                     material_id="m2")], expect="UNKNOWN", detail="identity unclear")

    print(json.dumps({"cases": len(CASE), "passed": sum(CASE), "failed": len(FAILS)}, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    import json

    raise SystemExit(main())
