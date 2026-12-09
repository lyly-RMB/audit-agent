"""geometry_v1 — page-level geometry that other parts measure against.

Three things live here because they all come from the page frame rather than the
text: whether the photographed face is fully inside the frame (R001 needs all four
boundaries), whether the view is the declared standard front view (R024/R030 must
refuse to judge otherwise), and the task-declared opening cut lines (R023).
"""

from core.evidence import EvidenceItem, make_evidence_id
from core.perception import rects


def _standard_view(task, material):
    context = (task.get("metadata") or {}).get("material_context") or {}
    entry = context.get(material["material_id"]) if isinstance(context, dict) else None
    if not isinstance(entry, dict) or "is_standard_front_view" not in entry:
        return None
    return bool(entry.get("is_standard_front_view"))


def _cut_lines(task):
    raw = (task.get("metadata") or {}).get("opening_cut_lines")
    lines = []
    if not isinstance(raw, list):
        return lines
    for item in raw:
        if isinstance(item, dict):
            item = item.get("points") or item.get("line")
        if isinstance(item, (list, tuple)) and len(item) == 4:
            lines.append([float(v) for v in item])
    return lines


def geometry_evidence(task, material, image, parsed) -> list:
    items = []

    def add(field, value, bbox_px=None, kind="geometry", tag=""):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "geometry", tag or field),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind=kind, readability="readable",
            extractor="geometry_v1", field=field, value=value,
            bbox=image.norm_bbox(bbox_px) if bbox_px else None,
            image_sha256=image.sha256, note=f"{field}={value}"))

    rects_all = rects.detect_rects(image.gray)
    frame = rects.page_frame(rects_all, image.width, image.height)
    if frame is None:
        add("geometry.frame_present", False, None, "status")
        add("geometry.face_edges", 0, None, "status")
    else:
        margin = 2.0
        inside = [frame.x1 > margin, frame.y1 > margin,
                  frame.x2 < image.width - margin, frame.y2 < image.height - margin]
        add("geometry.frame_present", True, (frame.x1, frame.y1, frame.x2, frame.y2), "geometry")
        add("geometry.face_edges", sum(1 for ok in inside if ok),
            (frame.x1, frame.y1, frame.x2, frame.y2), "status")

    standard = _standard_view(task, material)
    add("geometry.standard_view", standard, None, "status")

    lines = _cut_lines(task)
    add("geometry.cut_line_count", len(lines), None, "status")
    for index, line in enumerate(lines):
        add("geometry.cut_line", line, None, "geometry", tag=f"cut{index}")
    return items


__all__ = ["geometry_evidence", "_cut_lines", "_standard_view"]
