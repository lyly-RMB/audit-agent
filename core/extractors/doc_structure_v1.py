"""doc_structure_v1 — certificate page facts: the four required fields + 作废.

Missing field (clearly visible page, no such line) -> `absent`, which may reject.
Unreadable page (too little text detected) -> `unreadable`, which must only
produce UNKNOWN. The two are never merged.
"""

import re

from core import normalizers
from core.evidence import EvidenceItem, make_evidence_id
from core.perception import ocr as ocr_mod

CERT_FIELDS = (
    ("material_no", "cert.material_no", "材料编号"),
    ("cert_covered_model", "cert.covered_model", "覆盖型号"),
    ("cert_valid_from", "cert.valid_from", "有效起始日"),
    ("cert_valid_to", "cert.valid_to", "有效截止日"),
    ("version", "cert.version", "版本"),
)

REPLACEMENT = re.compile(
    r"([A-Za-z]+-[0-9A-Za-z]+)\s*(?:替代|替换|取代|->|→)\s*([A-Za-z]+-[0-9A-Za-z]+)")

# R051: the certificate may state the admissible batch as a closed numeric range.
BATCH_RANGE = re.compile(r"(\d+)\s*(?:-|~|～|至|到)\s*(\d+)")

MIN_PAGE_LINES = 3


def cert_evidence(task, material, image, parsed) -> list:
    items = []
    readable_page = len([p for p in parsed if not p.is_decoration]) >= MIN_PAGE_LINES

    for kind, field_name, printed in CERT_FIELDS:
        line = next((p for p in parsed if p.kind == kind), None)
        if line is None:
            readability = "absent" if readable_page else "unreadable"
            items.append(EvidenceItem(
                evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                             field_name, readability),
                audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
                page_index=material["page_index"], kind="field", readability=readability,
                extractor="doc_structure_v1", field=field_name, value=None,
                bbox=image.norm_bbox([0.05 * image.width, 0.05 * image.height,
                                      0.95 * image.width, 0.95 * image.height]),
                image_sha256=image.sha256, note=f"证明文件未出现“{printed}”字段"))
            continue
        value = line.value
        readable = bool(value.strip()) and line.score >= ocr_mod.MIN_SCORE
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         field_name, line.raw),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field",
            readability="readable" if readable else "unreadable",
            extractor="doc_structure_v1", field=field_name,
            value=value if readable else None, bbox=image.norm_bbox(line.bbox_px),
            image_sha256=image.sha256, confidence=round(float(line.score), 4),
            note=(None if readable else f"证明文件“{printed}”不可读（score={line.score:.2f}）")))

    if any(p.kind == "void_mark" for p in parsed):
        void = True
    elif any(p.kind == "void_unclear" for p in parsed):
        void = None  # stamp-like line present but not confirmable (R046)
    else:
        void = False
    items.append(EvidenceItem(
        evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"], "cert.void"),
        audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
        page_index=material["page_index"], kind="status",
        readability="unreadable" if void is None else "readable",
        extractor="doc_structure_v1", field="cert.void", value=void, bbox=None,
        image_sha256=image.sha256,
        note="证明文件标注作废" if void is True
        else "证明文件疑似作废标记但无法确认" if void is None
        else "证明文件未标注作废"))

    items += _relation_and_party(task, material, image, parsed, readable_page)
    return items


def _relation_and_party(task, material, image, parsed, readable_page) -> list:
    """Facts the R011/R052/R054 family needs, kept as plain fields (no new part types).

    * 替代关系: an explicit "OLD-x 替代 NEW-y" line, never two models listed side by side
    * 联系方: the certifying party's name, used only to compare two certs of one number
    * 规格: the spec printed for the declared model on the same page
    """
    items = []

    def add(field, value, bbox_px, note, readability="readable"):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         field, str(value)),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability=readability,
            extractor="doc_structure_v1", field=field,
            value=value if readability == "readable" else None,
            bbox=image.norm_bbox(bbox_px) if bbox_px else None,
            image_sha256=image.sha256, note=note))

    for line in parsed:
        if line.is_decoration:
            continue
        if line.kind == "batch_no":
            span = BATCH_RANGE.search(line.value or "")
            if span and int(span.group(1)) <= int(span.group(2)):
                add("cert.batch_min", span.group(1), line.bbox_px,
                    f"证明给出的批次下界：{span.group(1)}")
                add("cert.batch_max", span.group(2), line.bbox_px,
                    f"证明给出的批次上界：{span.group(2)}")
        match = REPLACEMENT.search(line.raw)
        if match:
            add("cert.replacement_source", match.group(1), line.bbox_px,
                f"{match.group(1)} 替代 {match.group(2)}")
            add("cert.replacement_target", match.group(2), line.bbox_px,
                f"{match.group(1)} 替代 {match.group(2)}")

    party = next((p for p in parsed if p.kind == "cert_party"), None)
    if party is not None:
        add("cert.party", party.value, party.bbox_px, f"联系方：{party.value}")
    elif readable_page:
        add("cert.party", None, None, "证明文件未出现“联系方”字段", readability="absent")
    else:
        add("cert.party", None, None, "证明文件不可读，联系方未知", readability="unreadable")

    declared = (task.get("metadata") or {}).get("declared_model")
    if declared:
        # R052: pair the declared model with the spec printed *for it*. A cert may
        # list several models each with its own spec; taking the first spec line
        # would borrow another model's spec, which the rule explicitly forbids.
        target = normalizers.model_v1(str(declared))
        lines = [p for p in parsed if not p.is_decoration]
        model_kinds = ("model", "main_model", "cert_covered_model")
        for index, line in enumerate(lines):
            if line.kind not in model_kinds or not line.value:
                continue
            if normalizers.model_v1(str(line.value)) != target:
                continue
            spec = None
            for follower in lines[index + 1:]:
                if follower.kind in model_kinds:
                    break  # the next model starts its own block
                if follower.kind == "specification":
                    spec = follower
                    break
            if spec is not None:
                add("cert.spec_for_declared", spec.value, spec.bbox_px,
                    f"{declared} 的规格：{spec.value}")
            break
    return items
