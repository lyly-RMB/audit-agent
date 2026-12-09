"""connection_v1 — where the label sits (carton vs hangtag) and whether a
connection line ties a hangtag to the carton.

A tag alone is not proof of compliance; the same photo must show tag + connector +
carrier (B001 §2 / R004). When geometry cannot be established the result is
UNKNOWN, never a guess.
"""

import numpy as np

from core.evidence import EvidenceItem, make_evidence_id
from core.perception.rects import Rect, caption_box

DARK = 120


def connection_line(mask: np.ndarray, package: Rect, tag: Rect):
    """True / False / None for a visible connector between carton and tag."""
    if package is None or tag is None:
        return None
    # horizontal gap when the tag sits beside the carton
    if tag.x1 >= package.x2 - 2:
        gap_x1, gap_x2 = package.x2 + 2, tag.x1 - 2
        y_lo = max(package.y1, tag.y1) - 0.15 * tag.height
        y_hi = min(package.y2, tag.y2) + 0.15 * tag.height
    elif tag.y2 <= package.y1 + 2:
        gap_x1, gap_x2 = max(package.x1, tag.x1), min(package.x2, tag.x2)
        y_lo, y_hi = tag.y2 + 2, package.y1 - 2
    else:
        return None
    if gap_x2 <= gap_x1:
        return True if tag.x1 >= package.x2 - 6 else None

    x1, x2 = int(max(0, gap_x1)), int(min(mask.shape[1], gap_x2))
    y1, y2 = int(max(0, y_lo)), int(min(mask.shape[0], y_hi))
    if x2 - x1 < 6 or y2 - y1 < 4:
        return None
    strip = mask[y1:y2, x1:x2]
    if strip.size == 0:
        return None
    gap = x2 - x1
    if not strip.any():
        return False
    # A connector is a dark stroke crossing the whole gap. It is often drawn
    # diagonally, so require the stroke to reach both ends rather than to fill
    # one row; the 5 % end bands tolerate its slope and anti-aliasing.
    cols = np.flatnonzero(strip.any(axis=0))
    band = max(2, int(gap * 0.05))
    left_hit = bool(strip[:, :band].any())
    right_hit = bool(strip[:, -band:].any())
    if left_hit and right_hit and (cols.max() - cols.min() + 1) >= 0.75 * gap:
        return True
    dark_ratio = float(strip.mean())
    if dark_ratio < 0.01:
        return False
    return None


def _carton_body(image, parsed, package_rect):
    """Carton body: detected rect first, else the box captioned `外包装`."""
    if package_rect is not None:
        return package_rect
    caption = next((p for p in parsed if p.raw.strip() == "外包装"), None)
    if caption is None:
        return None
    return caption_box(image.gray, caption.bbox_px)


def carrier_evidence(task, material, image, labels, package_rect, parsed) -> list:
    items = []
    if labels:
        primary = next((label for label in labels
                        if "material_no" in label.fields or "model" in label.fields), labels[0])
    else:
        primary = None

    body = _carton_body(image, parsed, package_rect)

    if primary is not None and body is not None:
        inside = body.contains_point(
            (primary.rect.x1 + primary.rect.x2) / 2, (primary.rect.y1 + primary.rect.y2) / 2)
        kind = "on_outer_package" if inside else "hangtag"
    elif material["role"] == "tag_photos":
        kind = "tag_only"
    elif primary is not None and body is None and len(labels) == 1:
        # one label, no carton caption, no separate tag geometry: the label is
        # printed/pasted on the package face itself (B001 3.1 `>= threshold` case)
        kind = "on_outer_package"
    else:
        kind = "unknown"

    anchor = body or (primary.rect if primary else None)
    body_bbox = image.norm_bbox(anchor.as_list()) if anchor else None
    items.append(EvidenceItem(
        evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"], "carrier.kind"),
        audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
        page_index=material["page_index"], kind="relation", readability="readable",
        extractor="connection_v1", field="carrier.kind", value=kind, bbox=body_bbox,
        image_sha256=image.sha256,
        note=("标签位于外包装本体上" if kind == "on_outer_package"
              else "标签为与外包装分离的附签" if kind == "hangtag"
              else "仅有附签、未见其载体" if kind == "tag_only"
              else "无法确认标签载体")))

    if kind == "hangtag" and primary is not None:
        mask = image.gray < DARK
        state = connection_line(mask, body, primary.rect)
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "carrier.connection"),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="relation",
            readability="readable" if state is not None else "unreadable",
            extractor="connection_v1", field="carrier.connection",
            value=state, bbox=image.norm_bbox(primary.rect.as_list()),
            image_sha256=image.sha256,
            note=("同图可见附签与包装之间的连接件" if state
                  else "同图未见附签与包装的连接件" if state is False
                  else "连接关系不可判定")))
    return items
