"""label_boundary_v1 — one label = one visible outlined boundary.

A page can hold several independent labels; a 作废 mark belongs to the label whose
border encloses it and never spreads to the whole page (04 §1.5).
"""

from dataclasses import dataclass, field

from core.perception import fields as field_parser
from core.perception.rects import Rect, label_rects, rule_bands


@dataclass
class Label:
    label_id: str
    rect: Rect
    void: bool = False
    boundary_ok: bool = True                    # a closed outline, not just a band
    lines: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)   # kind -> ParsedLine (first readable)

    @property
    def bbox_px(self) -> list:
        return self.rect.as_list()


def _union(lines) -> Rect:
    xs1 = min(line.bbox_px[0] for line in lines)
    ys1 = min(line.bbox_px[1] for line in lines)
    xs2 = max(line.bbox_px[2] for line in lines)
    ys2 = max(line.bbox_px[3] for line in lines)
    return Rect(xs1 - 6, ys1 - 8, xs2 + 6, ys2 + 8)


def package_body_rect(rects, parsed) -> object:
    """Rect that visibly carries the '外包装' caption, i.e. the carton itself."""
    caption = next((p for p in parsed if p.raw == "外包装"), None)
    if caption is None:
        return None
    cx = (caption.bbox_px[0] + caption.bbox_px[2]) / 2
    cy = (caption.bbox_px[1] + caption.bbox_px[3]) / 2
    for rect in rects:
        if rect.contains_point(cx, cy):
            return rect
    return None


def build_labels(material_id: str, image, rects, parsed) -> tuple:
    """Return (labels, package_rect). Labels are ordered top-left first."""
    body = package_body_rect(rects, parsed)
    candidates = [r for r in label_rects(rects, image.width, image.height)
                  if body is None or r is not body]
    bands = []
    if not candidates:
        # No closed box: two stacked labels usually share an edge and vanish together.
        # Fall back to rule-delimited bands, and remember whether their outline is closed.
        bands = rule_bands(image.gray)
        bands = [b for b in bands
                 if any(b["rect"].contains_point((p.bbox_px[0] + p.bbox_px[2]) / 2,
                                                (p.bbox_px[1] + p.bbox_px[3]) / 2, margin=4)
                        and p.kind not in ("decoration", "text", "void_mark", "void_unclear", "unknown_field")
                        for p in parsed)
                 and (body is None or b["rect"] != body)]
        candidates = [b["rect"] for b in bands]
    if not candidates:
        field_lines = [p for p in parsed if p.kind not in ("decoration", "text", "void_mark", "void_unclear")]
        if not field_lines:
            return [], body
        candidates = [_union(field_lines)]
        # A union of text boxes is not a drawn boundary: "同一张标签" is unprovable here.
        bands = [{"rect": candidates[0], "closed": False}]

    labels = []
    for index, rect in enumerate(sorted(candidates, key=lambda r: (r.y1, r.x1)), 1):
        band = next((b for b in bands if b["rect"] == rect), None)
        label = Label(label_id=f"{material_id}#L{index}", rect=rect,
                      boundary_ok=True if band is None else bool(band["closed"]))
        label.lines = [p for p in parsed
                       if rect.contains_point((p.bbox_px[0] + p.bbox_px[2]) / 2,
                                              (p.bbox_px[1] + p.bbox_px[3]) / 2, margin=4)]
        for line in label.lines:
            if line.kind in ("decoration", "text", "unknown_field"):
                continue
            label.fields.setdefault(line.kind, line)
        label.void = field_parser.is_void_near(label.lines, label.bbox_px)
        labels.append(label)
    return labels, body
