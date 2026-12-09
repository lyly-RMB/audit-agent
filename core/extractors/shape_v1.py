"""shape_v1 — closed triangle outline + dots/circles (R026, and circles for R025/R029).

Synthetic pages draw shapes as thin dark strokes on a light page. We segment the
dark ink, approximate contours, and keep only shapes whose geometry matches what
the rule talks about:

  * triangle  -> closed 3-vertex outline of meaningful area
  * dot       -> small solid blob (near-circular, filled)
  * circle    -> ring (outer contour round, inner hole non-zero)

Counts are facts. Whether a count is acceptable is the rule's business.
"""

import cv2
import numpy as np

from core.evidence import EvidenceItem, make_evidence_id

DARK = 110
MIN_TRIANGLE_FRAC = 0.004          # of page area
DOT_AREA = (120, 4000)
CIRCLE_AREA = (200, 20000)


def _mask(gray):
    return (gray < DARK).astype(np.uint8) * 255


def _bbox(contour):
    x, y, w, h = cv2.boundingRect(contour)
    return (x, y, x + w, y + h)


def _triangle_polys(mask, page_area):
    # EXTERNAL only: the inner edge of a thick outline is a hole, not a second triangle.
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    found = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < page_area * MIN_TRIANGLE_FRAC:
            continue
        approx = cv2.approxPolyDP(contour, 0.04 * cv2.arcLength(contour, True), True)
        if len(approx) != 3:
            continue
        # Angle check: a triangle has one wide angle but never a degenerate sliver.
        points = approx.reshape(-1, 2).astype(float)
        sides = [np.linalg.norm(points[i] - points[(i + 1) % 3]) for i in range(3)]
        if min(sides) < 0.15 * max(sides):
            continue
        found.append(contour)
    return found


def _polygons(mask, page_area):
    """Squares and solid stars, both read from the same polygon approximation."""
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    squares, stars = [], []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 120 or area > 0.25 * page_area:
            continue
        approx = cv2.approxPolyDP(contour, 0.03 * cv2.arcLength(contour, True), True)
        hull_area = cv2.contourArea(cv2.convexHull(contour))
        solidity = area / hull_area if hull_area else 0.0
        x, y, w, h = cv2.boundingRect(contour)
        ratio = w / h if h else 0.0
        if len(approx) == 4 and 0.8 <= ratio <= 1.25 and solidity >= 0.85:
            squares.append((contour, x, y, w, h))
        # A solid star: ten vertices, no meaningful concavity (it is filled in).
        if 8 <= len(approx) <= 12 and solidity >= 0.80 and DOT_AREA[0] <= area <= CIRCLE_AREA[1]:
            stars.append((contour, x, y, w, h))
    return squares, stars


def _blobs(mask, gray, page_area):
    # LIST, not EXTERNAL: a dot drawn inside a triangle sits in that triangle's
    # interior and would be dropped as a nested contour. Filters below reject the
    # triangle's own inner hole (3 vertices, low circularity).
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    dots, circles = [], []
    for contour in contours:
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0:
            continue
        circularity = 4 * np.pi * area / (perimeter ** 2)
        if DOT_AREA[0] <= area <= DOT_AREA[1] and circularity >= 0.72:
            (cx, cy), radius = cv2.minEnclosingCircle(contour)
            fill = area / (np.pi * radius ** 2 + 1e-6)
            if fill >= 0.85:
                dots.append((contour, cx, cy, area))
            else:
                circles.append((contour, cx, cy, area, _interior_empty(contour, gray)))
        elif CIRCLE_AREA[0] <= area <= CIRCLE_AREA[1] and circularity >= 0.55:
            circles.append((contour, cx, cy, area, _interior_empty(contour, gray)))
    return dots, circles


def _interior_empty(contour, gray) -> bool:
    """A hollow mark must not contain text: ink inside the contour's own interior."""
    filled = np.zeros(gray.shape, np.uint8)
    cv2.drawContours(filled, [contour], -1, 255, -1)
    eroded = cv2.erode(filled, np.ones((7, 7), np.uint8))
    interior = eroded > 0
    if not interior.any():
        return True
    ink = (gray < 110) & interior
    return float(ink.sum()) / float(interior.sum()) < 0.04


def shape_evidence(task, material, image, parsed) -> list:
    gray = image.gray
    mask = _mask(gray)
    page_area = float(image.width * image.height)
    triangles = _triangle_polys(mask, page_area)
    dots, circles = _blobs(mask, gray, page_area)
    squares, stars = _polygons(mask, page_area)

    inside = outside = 0
    for _contour, cx, cy, _area in dots:
        if any(cv2.pointPolygonTest(tri, (float(cx), float(cy)), False) >= 0 for tri in triangles):
            inside += 1
        else:
            outside += 1

    items = []

    def add(field, value, bbox_px, kind="shape", tag=""):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "shape", tag or field),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind=kind, readability="readable",
            extractor="shape_v1", field=field, value=value,
            bbox=image.norm_bbox(bbox_px) if bbox_px else None, image_sha256=image.sha256,
            note=f"{field}={value}"))

    add("shape.triangle_present", bool(triangles),
        _bbox(triangles[0]) if triangles else None)
    add("shape.triangle_count", len(triangles), None)
    add("shape.dot_inside", inside, None)
    add("shape.dot_outside", outside, None)
    add("shape.circle_hollow", len(circles), None)
    add("shape.hollow_circle_empty", (all(empty for _c, _x, _y, _a, empty in circles)
                                      if circles else None), None)

    add("shape.square_count", len(squares), None)
    add("shape.solid_star_count", len(stars), None)
    for index, (_contour, x, y, w, h) in enumerate(squares):
        add("shape.square", {"cx": x + w / 2, "cy": y + h / 2}, (x, y, x + w, y + h),
            tag=f"square{index}")
    for index, (_contour, x, y, w, h) in enumerate(stars):
        add("shape.solid_star", {"cx": x + w / 2, "cy": y + h / 2}, (x, y, x + w, y + h),
            tag=f"star{index}")

    main_triangle = triangles[0] if triangles else None
    for index, (_contour, cx, cy, _area) in enumerate(dots):
        add("shape.dot", {"x": float(cx), "y": float(cy),
                          "inside": bool(main_triangle is not None and cv2.pointPolygonTest(
                              main_triangle, (float(cx), float(cy)), False) >= 0)},
            (cx - 10, cy - 10, cx + 10, cy + 10), tag=f"dot{index}")
    for index, (_contour, cx, cy, _area, empty) in enumerate(circles):
        add("shape.circle", {"x": float(cx), "y": float(cy), "empty": bool(empty)},
            (cx - 20, cy - 20, cx + 20, cy + 20), tag=f"circle{index}")
    return items
