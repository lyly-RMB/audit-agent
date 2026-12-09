"""Label boundary detection: axis-aligned dark rectangles -> label boxes.

Synthetic material pages draw labels as thin outlined rectangles; photographs of
real labels usually do too. Detection is deliberately geometric (no OCR), so a
label's boundary exists even when its text is unreadable.
"""

from dataclasses import dataclass

import numpy as np


@dataclass
class Rect:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return self.width * self.height

    def contains_point(self, x: float, y: float, margin: float = 0.0) -> bool:
        return (self.x1 - margin <= x <= self.x2 + margin
                and self.y1 - margin <= y <= self.y2 + margin)

    def as_list(self) -> list:
        return [self.x1, self.y1, self.x2, self.y2]


def _runs(flag_row: np.ndarray, min_len: float):
    padded = np.concatenate([[False], flag_row.astype(bool), [False]])
    edges = np.diff(padded.astype(np.int8))
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    return [(int(s), int(e)) for s, e in zip(starts, ends) if (e - s) >= min_len]


def _cluster_lines(segments: list, tolerance: int = 6) -> list:
    """Group per-row/col segments that share endpoints into thick stroke lines."""
    clusters = []
    for pos, a, b in sorted(segments):
        placed = False
        for cluster in clusters:
            if (abs(cluster["a"] - a) <= tolerance and abs(cluster["b"] - b) <= tolerance
                    and pos - cluster["pos_max"] <= 4):
                cluster["pos_max"] = max(cluster["pos_max"], pos)
                cluster["pos_min"] = min(cluster["pos_min"], pos)
                cluster["a"] = min(cluster["a"], a)
                cluster["b"] = max(cluster["b"], b)
                placed = True
                break
        if not placed:
            clusters.append({"pos_min": pos, "pos_max": pos, "a": a, "b": b})
    return clusters


def detect_rects(gray: np.ndarray, dark_below: int = 120,
                 min_h_frac: float = 0.04, min_v_frac: float = 0.02) -> list:
    """Return rectangles sorted by area desc; the photo frame is kept but flagged."""
    height, width = gray.shape
    mask = gray < dark_below

    hsegs, vsegs = [], []
    for y in range(height):
        for a, b in _runs(mask[y], min_h_frac * width):
            hsegs.append((y, a, b))
    for x in range(width):
        col = mask[:, x]
        for a, b in _runs(col, min_v_frac * height):
            vsegs.append((x, a, b))

    hlines = _cluster_lines(hsegs)
    vlines = _cluster_lines(vsegs)

    rects = []
    for i, top in enumerate(hlines):
        for bottom in hlines[i + 1:]:
            if bottom["pos_min"] - top["pos_max"] <= 1:
                continue
            if not (abs(top["a"] - bottom["a"]) <= 8 and abs(top["b"] - bottom["b"]) <= 8):
                continue
            y1, y2 = float(top["pos_min"]), float(bottom["pos_max"])
            if y2 - y1 < 0.015 * height:
                continue
            left = right = None
            for vline in vlines:
                if not (y1 - 3 <= vline["pos_min"] and vline["pos_max"] <= y2 + 3):
                    continue
                if abs(vline["a"] - top["a"]) <= 8 or abs(vline["b"] - top["a"]) <= 8:
                    left = float(vline["pos_min"]) if left is None else min(left, float(vline["pos_min"]))
                if abs(vline["a"] - top["b"]) <= 8 or abs(vline["b"] - top["b"]) <= 8:
                    right = float(vline["pos_max"]) if right is None else max(right, float(vline["pos_max"]))
            if left is None or right is None or right - left < 0.02 * width:
                continue
            rect = Rect(left, y1, right, y2)
            if not any(abs(rect.x1 - r.x1) < 6 and abs(rect.y1 - r.y1) < 6
                       and abs(rect.x2 - r.x2) < 6 and abs(rect.y2 - r.y2) < 6 for r in rects):
                rects.append(rect)
    return sorted(rects, key=lambda r: -r.area)


def caption_box(gray, caption_bbox, dark_below: int = 120, band: int = 6):
    """The carton body that carries an `外包装` caption.

    Pairing long horizontal/vertical segments misses this case: a hangtag drawn
    flush against the carton shares one edge, which merges the segments and drops
    both rectangles. The caption is printed on the carton, so cast a ray from it
    to the nearest dark border in all four directions instead.
    """
    height, width = gray.shape
    x1c, y1c, x2c, y2c = caption_bbox
    cx = int((x1c + x2c) / 2)
    cy = int((y1c + y2c) / 2)
    mask = gray < dark_below

    def hit(x, y) -> bool:
        ylo, yhi = max(0, y - band), min(height, y + band + 1)
        xlo, xhi = max(0, x - band), min(width, x + band + 1)
        return bool(mask[ylo:yhi, xlo:xhi].any())

    def scan_x(direction: int, start: int):
        idx = start
        while 0 <= idx < width:
            if hit(idx, cy):
                return idx
            idx += direction
        return None

    def scan_y(direction: int, start: int):
        idx = start
        while 0 <= idx < height:
            if hit(cx, idx):
                return idx
            idx += direction
        return None

    left = scan_x(-1, int(x1c) - band - 1)
    right = scan_x(1, int(x2c) + band + 1)
    top = scan_y(-1, int(y1c) - band - 1)
    bottom = scan_y(1, int(y2c) + band + 1)
    if None in (left, right, top, bottom):
        return None
    if right - left < 0.12 * width or bottom - top < 0.08 * height:
        return None
    return Rect(float(left), float(top), float(right), float(bottom))


def page_frame(rects: list, width: int, height: int, frac: float = 0.7):
    """The outer material frame (not a label): covers most of the page."""
    for rect in rects:
        if rect.width >= frac * width and rect.height >= frac * height:
            return rect
    return None


def rule_bands(gray, dark_below: int = 120, min_span_frac: float = 0.18,
               min_h_frac: float = 0.015, max_h_frac: float = 0.40) -> list:
    """Label bands delimited by horizontal rules — the fallback when no closed box exists.

    Two stacked labels often share one edge, which `detect_rects` merges into nothing.
    The rules themselves survive as separate rows, so pair consecutive rules with the
    same x-range into bands. `closed` records whether both vertical edges are visible:
    a band without verticals still separates fields, but its boundary is not provably
    "discernible" (R021 needs that distinction).
    """
    height, width = gray.shape
    mask = gray < dark_below

    rules = []
    for y in range(height):
        runs = [r for r in _runs(mask[y], min_span_frac * width)]
        if not runs:
            continue
        run = max(runs, key=lambda r: r[1] - r[0])
        if rules and y - rules[-1]["pos_max"] <= 2 \
                and abs(rules[-1]["a"] - run[0]) <= 8 and abs(rules[-1]["b"] - run[1]) <= 8:
            rules[-1]["pos_max"] = y
            continue
        rules.append({"pos_min": y, "pos_max": y, "a": run[0], "b": run[1]})

    bands = []
    for i, top in enumerate(rules):
        for bottom in rules[i + 1:]:
            if abs(bottom["a"] - top["a"]) > 8 or abs(bottom["b"] - top["b"]) > 8:
                continue
            h = bottom["pos_min"] - top["pos_max"]
            if h < min_h_frac * height or h > max_h_frac * height:
                continue
            a, b = top["a"], top["b"]
            if b - a < min_span_frac * width:
                continue
            closed = True
            for x in (a, b):
                col = mask[top["pos_max"]:bottom["pos_min"], max(0, x - 1):min(width, x + 2)].any(axis=1)
                if col.size == 0 or col.mean() < 0.8:
                    closed = False
                    break
            bands.append({"rect": Rect(float(a), float(top["pos_max"]),
                                       float(b), float(bottom["pos_min"])), "closed": closed})

    # Keep the innermost bands: outer candidates would swallow both stacked labels.
    kept = []
    for band in sorted(bands, key=lambda item: item["rect"].area):
        rect = band["rect"]
        if any(rect.y1 < other["rect"].y2 - 3 and other["rect"].y1 < rect.y2 - 3
               and rect.x1 < other["rect"].x2 - 3 and other["rect"].x1 < rect.x2 - 3
               for other in kept):
            continue
        kept.append(band)
    return kept


def label_rects(rects: list, width: int, height: int) -> list:
    """Candidate label boxes: not the page frame, big enough to hold two fields."""
    frame = page_frame(rects, width, height)
    out = []
    for rect in rects:
        if frame is not None and rect is frame:
            continue
        if rect.area < 0.004 * width * height:
            continue
        if rect.width < 0.10 * width or rect.height < 0.04 * height:
            continue
        out.append(rect)
    return out
