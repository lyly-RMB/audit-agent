"""printed_page_v1 — the page number printed inside a document page (R003).

Proof documents print "第 3 页 / 共 5 页" (or a bare "3 / 5") in a header/footer.
The source `page_index` is the file page, which the rule says must not be confused
with the printed number, so they are reported as separate facts.
"""

import re

from core.evidence import EvidenceItem, make_evidence_id

PATTERNS = (
    re.compile(r"第\s*(\d+)\s*页(?:\s*[，,／/]?\s*共\s*(\d+)\s*页)?"),
    re.compile(r"(\d+)\s*/\s*(\d+)\s*页?"),
    re.compile(r"页码\s*[:：]?\s*(\d+)"),
)


def _parse(text: str):
    for pattern in PATTERNS:
        match = pattern.search(text or "")
        if match:
            page = int(match.group(1))
            total = int(match.group(2)) if match.lastindex and match.lastindex >= 2 and match.group(2) else None
            return page, total
    return None, None


def printed_page_evidence(task, material, image, parsed) -> list:
    items = []

    def add(field, value, bbox_px, note, tag=""):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "printed_page", tag or field),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability="readable",
            extractor="printed_page_v1", field=field, value=value,
            bbox=image.norm_bbox(bbox_px) if bbox_px else None,
            image_sha256=image.sha256, note=note))

    page = total = None
    box = None
    for line in parsed:
        parsed_page, parsed_total = _parse(line.raw)
        if parsed_page is None:
            continue
        page, total, box = parsed_page, parsed_total, line.bbox_px
        break

    if page is None:
        # A missing page number is unreadable evidence, not a value of None.
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "printed_page", "printed_page.number"),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability="unreadable",
            extractor="printed_page_v1", field="printed_page.number", value=None,
            bbox=None, image_sha256=image.sha256, note="页码不可读"))
        add("printed_page.readable", False, None, "no printed page number")
    else:
        add("printed_page.number", page, box, f"印刷页码 {page}")
        add("printed_page.readable", True, box, f"印刷页码 {page}")
        if total is not None:
            add("printed_page.total", total, box, f"共 {total} 页")
    return items


__all__ = ["printed_page_evidence", "_parse"]
