"""color_v1 — colour of the marks on a page (R028, R059).

Only saturated pixels count as "a colour": printing on these pages is near-grey,
so a page whose saturated pixels are negligible is reported as grayscale and any
colour rule must fall back to ambiguous instead of guessing.
"""

import cv2
import numpy as np

from core.evidence import EvidenceItem, make_evidence_id

SATURATED = 90          # HSV saturation floor for "printed in colour"
MIN_BLOB_AREA = 60

HUE_NAMES = ((8, "red"), (38, "yellow"), (88, "green"), (140, "blue"),
             (172, "purple"), (181, "red"))


def hue_name(hue: float) -> str:
    for upper, name in HUE_NAMES:
        if hue <= upper:
            return name
    return "red"


def _color_blobs(image):
    hsv = cv2.cvtColor(image.rgb, cv2.COLOR_RGB2HSV)
    saturation = hsv[:, :, 1]
    ratio = float((saturation > SATURATED).mean())
    mask = ((saturation > SATURATED) & (hsv[:, :, 2] > 40)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    blobs = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < MIN_BLOB_AREA:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        patch = hsv[y:y + h, x:x + w]
        sel = patch[:, :, 1] > SATURATED
        if not sel.any():
            continue
        hue = float(np.median(patch[:, :, 0][sel])) * 2.0   # OpenCV hue is 0..180
        blobs.append({"color": hue_name(hue), "bbox": (x, y, x + w, y + h),
                      "area": float(area)})
    return ratio, blobs


def color_evidence(task, material, image, parsed) -> list:
    ratio, blobs = _color_blobs(image)
    items = []

    def add(field, value, bbox_px=None, kind="field", tag=""):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "color", tag or field),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind=kind, readability="readable",
            extractor="color_v1", field=field, value=value,
            bbox=image.norm_bbox(bbox_px) if bbox_px else None,
            image_sha256=image.sha256, note=f"{field}={value}"))

    add("color.mode", "color" if ratio >= 0.0005 else "grayscale", None, "status")
    add("color.saturated_ratio", round(ratio, 6), None, "status")
    add("color.blob_count", len(blobs), None, "status")
    for index, blob in enumerate(blobs):
        add("color.blob", {k: blob[k] for k in ("color", "area")}, blob["bbox"],
            "geometry", tag=f"blob{index}")
    return items


__all__ = ["color_evidence", "hue_name"]
