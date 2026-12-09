"""Author RuleSpecs for the M3 rules whose parts + perception already exist.

Quotes are taken verbatim from the rule text (the linter re-checks that), and the
sha256 is the digest of the rule text, so every spec is traceable to its sentence.
Nothing here invents a rule: each check maps to a clause, and clauses that need
perception we do not have yet are deliberately absent from `RULES`.
"""

import hashlib
import json
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
PACK = data_pack()
RULES_FILE = PACK / "01_规则包" / "进阶规则60条.jsonl"
SPECS = ROOT / "specs"

NEEDS = {
    "ocr": {"need": "ocr_fields_v1"},
    "label": {"need": "label_boundary_v1"},
    "conn": {"need": "connection_v1"},
    "doc": {"need": "doc_structure_v1"},
    "face": {"need": "face_view_v1"},
    "matrix": {"need": "matrix_v1"},
    "shape": {"need": "shape_v1"},
    "occ": {"need": "occlusion_v1"},
    "color": {"need": "color_v1"},
    "geo": {"need": "geometry_v1"},
    "page": {"need": "printed_page_v1"},
}


def check(cid, ctype, **params):
    # RuleSpec stores check params flat alongside id/type (see rulespec.from_dict).
    return {"id": cid, "type": ctype, **params}


RULES = {
    "R004": dict(needs=["conn"], checks=[
        check("tag_connection", "connection_evidence", trigger="meta.scenario.uses_tag",
              reason_code="connection_not_evidenced", unknown_code="connection_undecidable")]),
    "R006": dict(needs=["ocr"], checks=[
        check("source_type", "source_type_gate", roles=["package_photos", "tag_photos"],
              allowed=["photo"], reason_code="variable_info_not_photo",
              unknown_reason_code="source_type_unknown")]),
    "R007": dict(needs=["label", "ocr"], checks=[
        check("label_fields", "field_present", fields=["ev.label.model"],
              reason_code="required_field_absent", unreadable_reason_code="required_field_unreadable"),
        check("model_match", "normalized_equal", left="ev.label.model", right="meta.declared_model",
              normalizer="model_v1", reason_code="model_mismatch")]),
    "R009": dict(needs=["ocr"], applicability=[
        {"field": "metadata.scenario.independent_sale", "op": "is_true"}], checks=[
        check("serial_unique", "uniqueness_check", field="ev.pkg.serial", roles=["package_photos"],
              reason_code="serial_not_unique", absent_reason_code="serial_missing",
              unreadable_reason_code="serial_unreadable")]),
    "R010": dict(needs=["label", "ocr"], checks=[
        check("main_model", "normalized_equal", left="ev.pkg.main_model",
              right="meta.declared_model", normalizer="model_v1",
              reason_code="model_only_in_compat_list")]),
    "R012": dict(needs=["label", "ocr"], checks=[
        check("strict_chars", "normalized_equal", left="ev.label.model",
              right="meta.declared_model", normalizer="model_v1",
              reason_code="similar_char_substitution")]),
    "R013": dict(needs=["label", "ocr"], checks=[
        check("matno_format", "regex_match", target="ev.label.material_no",
              pattern="^QLAB-[0-9]{6}$", reason_code="material_no_format")]),
    "R014": dict(needs=["ocr"], checks=[
        check("batch_format", "regex_match", target="ev.pkg.batch", pattern="^\\d{8}-\\d{3}$",
              reason_code="batch_format_invalid"),
        check("batch_date", "date_valid", targets=["ev.pkg.batch"], compact=True,
              reason_code="batch_date_invalid")]),
    "R015": dict(needs=["ocr"], checks=[
        check("quantity_format", "regex_match", target="ev.pkg.quantity", pattern="^[1-9]\\d*件$",
              reason_code="quantity_format_invalid")]),
    "R016": dict(needs=["ocr"], checks=[
        check("claim_url", "regex_match", target="ev.pkg.claim_url",
              pattern="^https://[^\\s/?#]+", reason_code="claim_url_invalid")]),
    "R017": dict(needs=["ocr"], checks=[
        check("valid_fields", "field_present", fields=["ev.pkg.valid_from", "ev.pkg.valid_to"],
              reason_code="valid_date_missing", unreadable_reason_code="valid_date_unreadable"),
        check("valid_dates", "date_valid", targets=["ev.pkg.valid_from", "ev.pkg.valid_to"],
              reason_code="valid_date_invalid"),
        check("valid_order", "date_order", start="ev.pkg.valid_from", end="ev.pkg.valid_to",
              reason_code="valid_date_order_invalid")]),
    "R018": dict(needs=["ocr"], applicability=[
        {"field": "metadata.language_mode", "op": "eq", "value": "双语"}], checks=[
        check("bilingual", "field_present",
              fields=["ev.pkg.product_name", "ev.pkg.product_name_en"],
              reason_code="bilingual_field_missing",
              unreadable_reason_code="bilingual_field_unreadable")]),
    "R021": dict(needs=["label"], checks=[
        check("same_label", "same_label_fields", fields=["ev.label.model", "ev.label.material_no"],
              missing_policy="violated", missing_reason_code="counterpart_field_absent",
              reason_code="fields_on_different_labels")]),
    "R022": dict(needs=["conn"], checks=[
        check("carrier", "carrier_by_edge", edge_field="meta.package_longest_edge_mm",
              threshold_mm=80, lt_branch="hangtag_with_connection", ge_branch="on_outer_package",
              ge_reason_code="tag_used_above_threshold", lt_reason_code="tag_not_connected",
              detached_reason_code="tag_without_carrier")]),
    "R005": dict(needs=["ocr", "occ"], checks=[
        check("occlusion", "occlusion_recheck", target_kind="model", identity="material_no",
              roles=["package_photos", "tag_photos"],
              reason_code="supplement_identity_mismatch",
              identity_code="supplement_identity_unclear",
              unknown_code="occlusion_undecidable")]),
    "R026": dict(needs=["shape"], checks=[
        check("triangle_dot", "shape_check",
              expect={"triangle": True, "dot_inside": 1, "dot_outside": 0},
              reason_code="triangle_dot_structure",
              unreadable_reason_code="shape_unreadable")]),
    "R008": dict(needs=["ocr"], checks=[
        check("component_set", "set_coverage", source="ev.pkg.component_models",
              contains="meta.declared_component_models", normalizer="model_v1",
              mode="equal", reject_wildcards=True,
              reason_code="component_model_set_mismatch",
              empty_reason_code="component_list_missing",
              wildcard_reason_code="component_list_wildcard")]),
    "R011": dict(needs=["doc"], checks=[
        check("old_side", "cross_source_match", left="ev.cert.replacement_source",
              right="meta.old_model", normalizer="model_v1",
              reason_code="replacement_relation_missing"),
        check("new_side", "cross_source_match", left="ev.cert.replacement_target",
              right="meta.declared_model", normalizer="model_v1",
              reason_code="replacement_relation_missing")]),
    "R052": dict(needs=["doc", "ocr"], checks=[
        check("declared_spec", "cross_source_match", left="ev.cert.spec_for_declared",
              right="ev.pkg.specification", normalizer="nfkc_strip_v1",
              reason_code="specification_mismatch")]),
    "R054": dict(needs=["doc"], checks=[
        check("party_conflict", "conflict_priority", mode="same_no_party_conflict",
              reason_code="same_no_different_party", unknown_code="party_unreadable")]),
    "R031": dict(needs=["ocr"], checks=[
        check("practice_warning", "exact_text_present", texts=["仅供练习使用"],
              allow_linebreak=True, reason_code="practice_warning_missing",
              unreadable_reason_code="text_unreadable")]),
    "R032": dict(needs=["ocr"], checks=[
        check("contradiction", "text_conflict", pairs=[["仅供室内使用", "适合室外长期放置"]],
              reason_code="contradictory_text")]),
    "R033": dict(needs=["ocr"], checks=[
        check("steps", "ordered_steps", texts=["1连接底座", "2固定主体", "3检查连接"],
              reason_code="step_missing", duplicate_reason_code="step_duplicated",
              order_reason_code="step_order_violated")]),
    "R034": dict(needs=["ocr"], checks=[
        check("paired", "paired_conditions", texts=["使用时不可拆卸", "收纳时可拆卸"],
              condition_field="meta.scenario.can_disassemble_in_storage",
              reason_code="paired_condition_missing", condition_unknown_code="condition_unknown")]),
    "R035": dict(needs=["ocr"], checks=[
        check("dry_zh", "exact_text_present", texts=["保持干燥"],
              gate={"field": "meta.language_mode", "op": "eq", "value": "中文"},
              reason_code="language_text_missing"),
        check("dry_en", "exact_text_present", texts=["Keep dry"], case_exact=True,
              gate={"field": "meta.language_mode", "op": "eq", "value": "英文"},
              reason_code="language_text_missing"),
        check("dry_bilingual", "exact_text_present", texts=["保持干燥", "Keep dry"],
              gate={"field": "meta.language_mode", "op": "eq", "value": "双语"},
              reason_code="language_text_missing")]),
    "R037": dict(needs=["ocr"], checks=[
        check("capacity", "unit_convert_compare", left="ev.pkg.capacity",
              right="meta.declared_capacity_ml", units={"mL": 1, "L": 1000, "ml": 1, "l": 1000},
              target_unit="mL", relations=["eq"], reason_code="capacity_mismatch",
              format_reason_code="capacity_unit_invalid")]),
    "R038": dict(needs=["ocr"], checks=[
        check("net_gross", "unit_convert_compare", left="ev.pkg.net_weight",
              right="ev.pkg.gross_weight", units={"g": 1, "kg": 1000}, target_unit="g",
              relations=["positive", "le"], reason_code="net_exceeds_gross",
              positive_reason_code="value_not_positive", format_reason_code="weight_unit_invalid")]),
    "R039": dict(needs=["ocr"], checks=[
        check("height", "range_contains", range_field="ev.pkg.adjustable_height",
              value="meta.declared_height_cm", units={"cm": 1, "mm": 0.1}, target_unit="cm",
              reason_code="height_out_of_range", format_reason_code="range_not_numeric")]),
    "R040": dict(needs=["ocr"], checks=[
        check("filler_percent", "percent_sum",
              fields=["ev.pkg.filler_a", "ev.pkg.filler_b", "ev.pkg.filler_c"], total=100,
              reason_code="percent_total_mismatch", unreadable_reason_code="value_unreadable")]),
    "R041": dict(needs=["ocr", "face"], checks=[
        check("two_faces", "unit_convert_compare", left="ev.face.front.nominal_weight",
              right="ev.face.back.nominal_weight", units={"g": 1, "kg": 1000},
              target_unit="g", relations=["positive", "within_percent"], max_diff_percent=1,
              reason_code="difference_over_tolerance", positive_reason_code="value_not_positive",
              format_reason_code="weight_unit_invalid")]),
    "R042": dict(needs=["ocr"], checks=[
        check("production_window", "date_plus_days", base="ev.pkg.production_date",
              at="task.review_date", days=30, inclusive=True,
              reason_code="production_window_out_of_range",
              unreadable_reason_code="date_unreadable")]),
    "R043": dict(needs=["doc"], checks=[
        check("cert_no", "field_present", fields=["ev.cert.material_no"],
              reason_code="cert_material_no_missing",
              unreadable_reason_code="cert_material_no_unreadable")]),
    "R044": dict(needs=["doc"], checks=[
        check("cert_dates", "date_valid", targets=["ev.cert.start", "ev.cert.end"],
              reason_code="cert_date_invalid"),
        check("cert_order", "date_order", start="ev.cert.start", end="ev.cert.end",
              reason_code="cert_date_order_invalid"),
        check("cert_period", "date_interval_contains", start="ev.cert.start", end="ev.cert.end",
              at="task.review_date", inclusive=True,
              reason_code="certificate_period_not_covering")]),
    "R045": dict(needs=["doc"], checks=[
        check("coverage", "set_coverage", source="ev.cert.covered_model",
              contains="meta.declared_model", normalizer="model_v1", reject_wildcards=True,
              reason_code="declared_model_not_covered", wildcard_reason_code="coverage_wildcard",
              empty_reason_code="coverage_empty")]),
    "R046": dict(needs=["doc", "label"], checks=[
        check("void_gate", "void_status_gate", scope="label+cert", reason_code="material_void")]),
    "R047": dict(needs=["doc"], checks=[
        check("version", "normalized_equal", left="ev.cert.version",
              right="meta.required_document_version", normalizer="exact_v1",
              reason_code="document_version_mismatch")]),
    "R048": dict(needs=["doc"], applicability=[
        {"field": "metadata.withdrawal_date", "op": "exists"}], checks=[
        check("withdraw_before_issue", "conditional_trigger", field="meta.withdrawal_date",
              op="date_lt", value="ev.cert.start", then="unknown",
              reason_code="withdrawal_before_issue", unknown_code="date_unreadable",
              cite=["ev.cert.start", "ev.cert.end"]),
        check("withdrawn", "conditional_trigger", field="meta.withdrawal_date",
              op="date_le", value="task.review_date", then="violate",
              gate={"field": "ev.cert.start", "op": "date_le", "value": "meta.withdrawal_date"},
              reason_code="file_withdrawn", unknown_code="date_unreadable",
              cite=["ev.cert.start", "ev.cert.end"]),
        check("period", "date_interval_contains", start="ev.cert.start", end="ev.cert.end",
              at="task.review_date", reason_code="certificate_period_not_covering")]),
    "R049": dict(needs=["doc", "ocr"], checks=[
        check("label_vs_cert", "cross_source_match", left="ev.label.material_no",
              right="ev.cert.material_no", normalizer="nfkc_strip_v1",
              reason_code="material_no_mismatch"),
        check("label_vs_declared", "cross_source_match", left="ev.label.material_no",
              right="meta.declared_material_number", normalizer="nfkc_strip_v1",
              reason_code="material_no_mismatch")]),
    "R050": dict(needs=["doc", "matrix"], checks=[
        check("component_table", "mapping_table_match", table="ev.cert.component_table",
              declared="meta.declared_components",
              unreadable_field="ev.cert.component_table_unreadable",
              reason_code="component_mapping_mismatch",
              unreadable_reason_code="component_cell_unreadable")]),
    "R051": dict(needs=["doc", "ocr"], checks=[
        check("batch_range", "range_contains", min_field="ev.cert.batch_min",
              max_field="ev.cert.batch_max", value="ev.pkg.batch", integer=True,
              non_negative=True, reason_code="batch_out_of_range",
              format_reason_code="batch_not_integer")]),
    "R053": dict(needs=["doc", "ocr"], checks=[
        check("model_anchor", "cross_source_match", left="ev.label.model",
              right="ev.cert.covered_model", normalizer="model_v1",
              reason_code="appendix_model_mismatch"),
        check("no_anchor", "cross_source_match", left="ev.label.material_no",
              right="ev.cert.material_no", normalizer="nfkc_strip_v1",
              reason_code="appendix_no_mismatch")]),
    "R055": dict(needs=["ocr"], applicability=[
        {"field": "metadata.category", "op": "eq", "value": "桌面灯"},
        {"field": "metadata.power_mode", "op": "eq", "value": "可充电"}], checks=[
        check("charging_warning", "exact_text_present", texts=["充电前阅读说明"],
              reason_code="charging_warning_missing",
              unreadable_reason_code="text_unreadable")]),
    "R056": dict(needs=["ocr"], applicability=[
        {"field": "metadata.declared_quantity", "op": "gt_positive_int", "value": 1}], checks=[
        check("contents", "field_present", fields=["ev.pkg.contents"],
              reason_code="contents_list_missing", unreadable_reason_code="contents_unreadable")]),
    "R057": dict(needs=["ocr", "conn"], checks=[
        check("plan", "either_or_plan",
              plans=[{"kind": ["on_outer_package"]}, {"kind": ["hangtag"], "connection": True}],
              reason_code="no_complete_plan", unknown_code="plan_not_decidable")]),
    "R058": dict(needs=["ocr"], checks=[
        check("new_prefix", "regex_match", target="ev.label.model", pattern="^NEW-",
              gate={"field": "ev.pkg.production_date", "op": "date_ge", "value": "2026-01-01"},
              reason_code="version_prefix_mismatch"),
        check("old_prefix", "regex_match", target="ev.label.model", pattern="^OLD-",
              gate={"field": "ev.pkg.production_date", "op": "date_lt", "value": "2026-01-01"},
              reason_code="version_prefix_mismatch")]),
    "R060": dict(needs=["conn"], applicability=[
        {"field": "metadata.scenario.is_practice_box", "op": "is_true"}], checks=[
        check("gap", "clarification_gap", gap_type="undefined_threshold",
              decisive_when=[{"field": "ev.carrier.kind", "op": "ne", "value": "on_outer_package"}],
              decisive_when_unknown=True, cite=["ev.carrier.kind"],
              cite_texts=[], reason_code="rule_semantic_gap")]),
    "R001": dict(needs=["geo"], checks=[
        check("main_face", "face_coverage", mode="edges", edges=4,
              reason_code="main_face_boundary_cropped",
              missing_reason_code="main_view_not_submitted",
              unknown_code="no_main_view")]),
    "R002": dict(needs=["face"], checks=[
        check("required_faces", "face_coverage", mode="faces",
              reason_code="required_face_missing", unknown_code="required_faces_unspecified")]),
    "R003": dict(needs=["page"], checks=[
        check("pages", "page_completeness", reason_code="page_range_incomplete",
              unreadable_code="printed_page_unreadable",
              unknown_code="expected_page_count_unspecified")]),
    "R019": dict(needs=["face", "ocr"], checks=[
        check("main_model_on_front", "position_check", face="front", kind="model",
              reason_code="main_model_not_on_front", unknown_code="front_view_not_submitted",
              unreadable_code="field_position_unknown")]),
    "R020": dict(needs=["conn", "ocr"], checks=[
        check("on_package", "conditional_trigger", field="ev.carrier.kind", op="eq",
              value="on_outer_package", then="violate",
              gate={"field": "ev.pkg.serial", "op": "exists"},
              reason_code="serial_on_package_only", unknown_code="carrier_unknown",
              cite=["ev.carrier.kind", "ev.pkg.serial"]),
        check("on_free_tag", "conditional_trigger", field="ev.carrier.kind", op="eq",
              value="hangtag", then="violate",
              gate={"field": "ev.pkg.serial", "op": "exists"},
              reason_code="serial_on_detachable_tag", unknown_code="carrier_unknown",
              cite=["ev.carrier.kind", "ev.pkg.serial"])]),
    "R023": dict(needs=["ocr", "geo"], checks=[
        check("cut_line", "cut_line_cross", targets=["ev.label.model", "ev.label.material_no"],
              reason_code="field_crossed_by_cut_line", unknown_code="cut_line_undecidable")]),
    "R024": dict(needs=["shape", "geo"], checks=[
        check("upper_half", "position_check", field="ev.shape.triangle_present",
              region=[0.0, 0.0, 1.0, 0.5], require_standard=True,
              reason_code="mark_not_in_upper_half", unknown_code="mark_position_unknown",
              nonstandard_code="not_standard_front_view")]),
    "R025": dict(needs=["shape"], checks=[
        check("hollow_circle", "shape_check",
              expect={"circle_hollow": 1, "hollow_circle_empty": True},
              reason_code="hollow_circle_invalid", unreadable_reason_code="shape_unreadable")]),
    "R028": dict(needs=["color"], checks=[
        check("color_dot", "color_dot_match", declared="meta.scenario.color_version",
              reason_code="declared_color_absent", unreadable_code="grayscale_image",
              unknown_code="declared_color_unspecified")]),
    "R027": dict(needs=["shape", "geo"], checks=[
        check("mark_pair", "shape_check", expect={"circle_hollow": 1, "square_count": 1},
              reason_code="mark_pair_missing", unreadable_reason_code="shape_unreadable"),
        check("circle_left", "position_check", order="circle_left_of_square",
              reason_code="mark_order_violated", unknown_code="mark_pair_incomplete")]),
    "R029": dict(needs=["shape"], checks=[
        check("three_stars", "shape_check", expect={"solid_star_count": 3},
              reason_code="star_count_mismatch", unreadable_reason_code="shape_unreadable")]),
    "R030": dict(needs=["shape", "ocr", "geo"], checks=[
        check("mark_height", "ratio_check", mark="ev.shape.triangle_present",
              reference="ev.label.model", min=1.5, reason_code="height_ratio_too_small",
              unknown_code="measurement_unavailable",
              reason_code_nonstandard="not_standard_front_view")]),
    "R036": dict(needs=["ocr"], checks=[
        check("no_upside_down", "exact_text_present", texts=["请勿倒置"],
              reason_code="negation_word_missing", unreadable_reason_code="negation_unreadable")]),
    "R059": dict(needs=["shape", "color"], checks=[
        check("same_level_gap", "clarification_gap", gap_type="same_level_conflict",
              decisive_when=[{"field": "meta.scenario.color_version", "op": "contains",
                              "value": "蓝"}],
              cite_texts=["所有练习盒正面须空心圆", "蓝色练习盒正面不得空心圆"],
              reason_code="rule_semantic_gap"),
        check("hollow_circle", "shape_check", expect={"circle_hollow": 1},
              gate={"field": "meta.scenario.color_version", "op": "not_contains", "value": "蓝"},
              reason_code="hollow_circle_invalid", unreadable_reason_code="shape_unreadable")]),
}


def sentences(text: str) -> list:
    parts, buf = [], ""
    for ch in text:
        buf += ch
        if ch in "。！？":
            parts.append(buf.strip())
            buf = ""
    if buf.strip():
        parts.append(buf.strip())
    return [p for p in parts if p]


def build_spec(rule_id: str, entry: dict, rule: dict) -> dict:
    text = rule["rule_text"]
    quotes = sentences(text)
    if len(quotes) > 4:
        quotes = quotes[:3] + [quotes[-1]]
    capabilities = []
    for item in entry["checks"]:
        token = f"check:{item['type']}"
        if token not in capabilities:
            capabilities.append(token)
        norm = item.get("normalizer")
        if norm and f"norm:{norm}" not in capabilities:
            capabilities.append(f"norm:{norm}")
        if item["type"].startswith("date") or item["type"] in ("date_plus_days",):
            if "date:gregorian_v1" not in capabilities:
                capabilities.append("date:gregorian_v1")
    return {
        "rule_id": rule_id,
        "rule_version": rule["version"],
        "spec_version": "rulespec-1.0",
        "source": {
            "file": f"01_规则包/进阶规则60条.jsonl#{rule_id}@{rule['version']}",
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "quotes": quotes,
        },
        "applicability": {
            "all": entry.get("applicability", []),
            "unknown_policy": "ambiguous_with_missing_conditions",
            "short_circuit_false": True,
        },
        "evidence_needs": [NEEDS[key] for key in entry["needs"]],
        "priority_groups": entry.get("priority_groups", []),
        "checks": entry["checks"],
        "capabilities": capabilities,
        "clarifications": entry.get("clarifications", []),
    }


def main() -> int:
    rules = {row["rule_id"]: row for row in
             (json.loads(line) for line in RULES_FILE.read_text(encoding="utf-8").splitlines() if line.strip())}
    written, skipped = 0, []
    for rule_id in sorted(rules):
        entry = RULES.get(rule_id)
        if entry is None:
            skipped.append(rule_id)
            continue
        folder = SPECS / rule_id
        folder.mkdir(parents=True, exist_ok=True)
        spec = build_spec(rule_id, entry, rules[rule_id])
        path = folder / f"{rules[rule_id]['version']}.rulespec.json"
        path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written += 1
    print(json.dumps({"written": written, "skipped": len(skipped), "skipped_ids": skipped},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
