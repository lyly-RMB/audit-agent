"""occlusion_v1 — is a field's written value physically covered (R005 family).

An occluder here is a neutral grey block sitting where the value should be: the
label survives OCR ("型号："), the value does not, and a grey rectangle starts
right where the value would. We report both the reading and the coverage, so a
check can tell "value absent" apart from "value written but hidden".
"""

import cv2
import numpy as np

from core.evidence import EvidenceItem, make_evidence_id

GREY = (120, 206)          # neutral occluder grey; page cream is ~247
MIN_BLOCK_AREA = 600


def _blocks(gray):
    mask = ((gray > GREY[0]) & (gray < GREY[1])).astype(np.uint8) * 255
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    blocks = []
    for contour in contours:
        if cv2.contourArea(contour) < MIN_BLOCK_AREA:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if h > 0 and w / h < 1.2:      # occluders are bars, not thin strokes
            continue
        blocks.append((x, y, x + w, y + h))
    return blocks


def _covers(blocks, line, page_width):
    top, bottom = line.bbox_px[1], line.bbox_px[3]
    height = max(bottom - top, 1)
    right = line.bbox_px[2]
    for block in blocks:
        overlap = min(bottom, block[3]) - max(top, block[1])
        if overlap < 0.6 * height:
            continue
        if -5 <= block[0] - right <= 0.35 * page_width:
            return block
    return None


def occlusion_evidence(task, material, image, parsed) -> list:
    blocks = _blocks(image.gray)
    items = []

    def add(field, value, bbox_px, kind, tag=""):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "occlusion", tag or field),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind=kind, readability="readable",
            extractor="occlusion_v1", field=field, value=value,
            bbox=image.norm_bbox(bbox_px) if bbox_px else None,
            image_sha256=image.sha256, note=f"{field}={value}"))

    add("occlusion.block_count", len(blocks), None, "status")
    for index, block in enumerate(blocks):
        add("occlusion.block", list(block), block, "geometry", tag=f"block{index}")

    for index, line in enumerate(parsed):
        if line.is_decoration:
            continue
        block = _covers(blocks, line, image.width)
        add(f"occlusion.{line.kind}",
            {"value": line.value or None, "obscured": block is not None},
            block or line.bbox_px, "field", tag=f"{line.kind}{index}")
    return items


__all__ = ["occlusion_evidence", "_blocks"]
