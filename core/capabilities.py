"""Versioned capability inventory (RuleSpec vocabulary).

This is the single registry of check parts, extractors and normalizers that a
RuleSpec may cite. Parts are pure functions keyed by `type`; they never know a
rule_id. The registry also records which parts exist as code yet, so the linter
can tell "unknown" (error) from "declared but not implemented" (warning).
"""

SPEC_VERSION = "rulespec-1.0"

# Perception code version. Geometry/OCR behaviour changes must bump this so
# cached evidence bundles (keyed by it) are never reused across implementations.
PERCEPTION_VERSION = "perception-0.14.0"

# 35 check parts from 02_技术设计文档 §4.2 (type -> version string)
CHECK_TYPES = {
    "field_present": "checks-0.2.0",
    "regex_match": "checks-0.1.0",
    "normalized_equal": "checks-0.1.0",
    "set_coverage": "checks-0.1.0",
    "date_valid": "checks-0.1.0",
    "date_order": "checks-0.1.0",
    "date_interval_contains": "checks-0.1.0",
    "date_plus_days": "checks-0.2.0",
    "cross_source_match": "checks-0.1.0",
    "same_label_fields": "checks-0.1.0",
    "carrier_by_edge": "checks-0.1.0",
    "face_coverage": "checks-0.3.0",
    "page_completeness": "checks-0.3.0",
    "connection_evidence": "checks-0.2.0",
    "occlusion_recheck": "checks-0.3.0",
    "source_type_gate": "checks-0.2.0",
    "position_check": "checks-0.3.0",
    "cut_line_cross": "checks-0.3.0",
    "shape_check": "checks-0.3.0",
    "color_dot_match": "checks-0.3.0",
    "ratio_check": "checks-0.3.0",
    "exact_text_present": "checks-0.2.0",
    "text_conflict": "checks-0.2.0",
    "ordered_steps": "checks-0.2.0",
    "paired_conditions": "checks-0.2.0",
    "unit_convert_compare": "checks-0.2.0",
    "percent_sum": "checks-0.2.0",
    "range_contains": "checks-0.3.0",
    "void_status_gate": "checks-0.2.0",
    "uniqueness_check": "checks-0.3.0",
    "mapping_table_match": "checks-0.3.0",
    "conditional_trigger": "checks-0.2.0",
    "either_or_plan": "checks-0.2.0",
    "conflict_priority": "checks-0.1.0",
    "clarification_gap": "checks-0.2.0",
}

# 11 extractors from 02_技术设计文档 §5.2
EXTRACTORS = {
    "ocr_fields_v1": "extract-0.3.0",
    "label_boundary_v1": "extract-0.3.0",
    "connection_v1": "extract-0.2.0",
    "occlusion_v1": "extract-0.3.0",
    "face_view_v1": "extract-0.3.0",
    "printed_page_v1": "extract-0.3.0",
    "shape_v1": "extract-0.3.0",
    "geometry_v1": "extract-0.3.0",
    "color_v1": "extract-0.3.0",
    "matrix_v1": "extract-0.3.0",
    "doc_structure_v1": "extract-0.3.0",
}

NORMALIZERS = {
    "nfkc_strip_v1": "norm-0.1.0",
    "model_v1": "norm-0.1.0",
    "exact_v1": "norm-0.1.0",
    "number_v1": "norm-0.1.0",
    "date_v1": "norm-0.1.0",
}

DATE_CAPABILITIES = {"gregorian_v1": "date-0.1.0"}

CAPABILITY_PREFIXES = {
    "check:": CHECK_TYPES,
    "extract:": EXTRACTORS,
    "norm:": NORMALIZERS,
    "date:": DATE_CAPABILITIES,
}

# A part counts as implemented only when the version no longer ends with 0.0.0.
# Until M2/M3 land real code, the linter reports these as warnings, not errors.
def part_version_implemented(version: str) -> bool:
    return not version.endswith("0.0.0")


def registry_snapshot() -> dict:
    return {
        "spec_version": SPEC_VERSION,
        "checks": CHECK_TYPES,
        "extractors": EXTRACTORS,
        "normalizers": NORMALIZERS,
        "date": DATE_CAPABILITIES,
    }


def resolve_capability(token: str):
    """Map a capability token such as 'norm:model_v1' to (kind, name, version)."""
    for prefix, table in CAPABILITY_PREFIXES.items():
        if token.startswith(prefix):
            name = token[len(prefix):]
            if name in table:
                return prefix[:-1], name, table[name]
            return prefix[:-1], name, None
    return None, token, None
