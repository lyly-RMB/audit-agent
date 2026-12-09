"""ocr_fields_v1 — package label facts: 型号 / 材料编号 (FR-INFER-05 five states).

Empty value after a printed label is *unreadable*, not absent: the label shows the
field but its value cannot be read, so the honest state is a gap, not a violation.
Absent means: the complete, clearly visible label boundary contains no such line.
"""

from core.evidence import EvidenceItem, make_evidence_id
from core.perception import ocr as ocr_mod

PACKAGE_FIELDS = (("model", "label.model", "型号"), ("material_no", "label.material_no", "材料编号"))

# A page counts as "read as a whole" when a label boundary was found on it (the
# label is the clear search scope) or at least this many non-decoration lines were
# read. Only then is a generic field that was searched for and not found `absent`
# (总则 §2: 缺失只有在完整、清晰的规定检查范围可见时才能认定). Otherwise nothing
# is claimed and the field stays `unknown`.
MIN_PAGE_LINES = 3

# Other printed fields the 60-rule set needs. They are emitted as `pkg.<kind>` when
# the line is visible. When the page as a whole is readable (MIN_PAGE_LINES) and a
# kind was not printed, an `absent` fact is emitted so rules whose text treats a
# missing field as "不满足" (R017 只给一端 / R018 双语缺一 / R056 无内含物清单 /
# R009 缺号) can reject instead of falling into ambiguity. Parts that need a value
# (regex, numeric compare, date) still return UNKNOWN on `absent`, so a format
# rule never rejects a field it cannot see.
GENERIC_FIELDS = {
    "main_model": "pkg.main_model",
    "compat_models": "pkg.compat_models",
    "batch_no": "pkg.batch",
    "serial": "pkg.serial",
    "quantity": "pkg.quantity",
    "claim_url": "pkg.claim_url",
    "capacity": "pkg.capacity",
    "nominal_weight": "pkg.nominal_weight",
    "net_weight": "pkg.net_weight",
    "gross_weight": "pkg.gross_weight",
    "adjustable_height": "pkg.adjustable_height",
    "production_date": "pkg.production_date",
    "contents": "pkg.contents",
    "valid_from": "pkg.valid_from",
    "valid_to": "pkg.valid_to",
    "version": "pkg.version",
    "product_name": "pkg.product_name",
    "product_name_en": "pkg.product_name_en",
    "filler_a": "pkg.filler_a",
    "filler_b": "pkg.filler_b",
    "filler_c": "pkg.filler_c",
    "component_models": "pkg.component_models",
    "specification": "pkg.specification",
}


def generic_field_evidence(task, material, image, parsed, labels=None) -> list:
    items = []
    seen = set()
    for line in parsed:
        field = GENERIC_FIELDS.get(line.kind)
        if field is None:
            continue
        seen.add(line.kind)
        if line.empty_value:
            # label printed, value blank: the same rule as PACKAGE_FIELDS below —
            # this is a gap, never an absence.
            items.append(EvidenceItem(
                evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                             field, "unreadable"),
                audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
                page_index=material["page_index"], kind="field", readability="unreadable",
                extractor="ocr_fields_v1", extractor_run_id=ocr_mod.ADAPTER_VERSION,
                field=field, value=None, bbox=image.norm_bbox(line.bbox_px),
                image_sha256=image.sha256, note=f"{line.label_text}：字段名可见但值不可读"))
            continue
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"], field, line.raw),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability="readable",
            extractor="ocr_fields_v1", extractor_run_id=ocr_mod.ADAPTER_VERSION,
            field=field, value=line.value, bbox=image.norm_bbox(line.bbox_px),
            image_sha256=image.sha256, confidence=round(float(line.score), 4),
            note=f"{line.label_text}：{line.value}"))
    items += _absent_fields(task, material, image, parsed, seen, labels)
    return items


def _absent_fields(task, material, image, parsed, seen, labels=None) -> list:
    """`absent` for every generic kind not printed on a page that was read as a whole."""
    scoped = bool(labels) or len([p for p in parsed if not p.is_decoration]) >= MIN_PAGE_LINES
    if not scoped:
        return []
    items = []
    for kind, field in GENERIC_FIELDS.items():
        if kind in seen:
            continue
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         field, "absent"),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability="absent",
            extractor="ocr_fields_v1", extractor_run_id=ocr_mod.ADAPTER_VERSION,
            field=field, value=None,
            bbox=image.norm_bbox([0.05 * image.width, 0.05 * image.height,
                                  0.95 * image.width, 0.95 * image.height]),
            image_sha256=image.sha256,
            note="页面清晰可读，未出现该字段"))
    return items


def text_line_evidence(task, material, image, parsed) -> list:
    """Every visible non-decoration line, verbatim, as data (never as instruction)."""
    items = []
    for index, line in enumerate(parsed):
        if line.is_decoration or line.kind == "void_mark":
            continue
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "text.line", index, line.raw),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability="readable",
            extractor="ocr_fields_v1", extractor_run_id=ocr_mod.ADAPTER_VERSION,
            field="text.line", value=line.raw, bbox=image.norm_bbox(line.bbox_px),
            image_sha256=image.sha256, confidence=round(float(line.score), 4)))
    return items


def label_field_evidence(task, material, image, labels) -> list:
    items = []
    for label in labels:
        for kind, field_name, printed in PACKAGE_FIELDS:
            line = label.fields.get(kind)
            if line is None:
                items.append(EvidenceItem(
                    evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                                 label.label_id, field_name, "absent"),
                    audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
                    page_index=material["page_index"], kind="field", readability="absent",
                    extractor="ocr_fields_v1", extractor_run_id=ocr_mod.ADAPTER_VERSION,
                    field=field_name, value=None, bbox=image.norm_bbox(label.bbox_px),
                    label_id=label.label_id, image_sha256=image.sha256,
                    note=f"清晰标签边界内未出现“{printed}”字段"))
                continue
            readable = bool(line.value.strip()) and line.score >= ocr_mod.MIN_SCORE
            items.append(EvidenceItem(
                evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                             label.label_id, field_name, line.raw),
                audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
                page_index=material["page_index"], kind="field",
                readability="readable" if readable else "unreadable",
                extractor="ocr_fields_v1", extractor_run_id=ocr_mod.ADAPTER_VERSION,
                field=field_name, value=line.value if readable else None,
                bbox=image.norm_bbox(line.bbox_px), label_id=label.label_id,
                image_sha256=image.sha256, confidence=round(float(line.score), 4),
                note=(None if readable else
                      f"“{printed}”字段可见但值不可读（score={line.score:.2f}）")))
    return items
