"""matrix_v1 — read a certificate's component/model mapping table.

Two presentations exist in the public set:
  * list form:   `a → EDU-753`, `b → <obscured block>`   (one row per line)
  * grid form:   component ids as rows, models as column headers, one dot per recorded pair

Both become the same facts: `cert.component_table` = [[component_id, model], ...] and
`cert.component_table_unreadable` when a row/cell exists but its content is not
readable. A cross-hatched grid cell is *unreadable*, not empty — the page itself
says it cannot be read (04 §1.5).
"""

import re

import numpy as np

from core.evidence import EvidenceItem, make_evidence_id

ARROW = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9\-_]*)\s*(?:→|->|⇒)\s*(.*)$")
ROW_ID = re.compile(r"^[A-Za-z]{1,3}\d{0,3}$")
MODEL = re.compile(r"^[A-Za-z]{1,4}-?\d{2,6}[A-Za-z0-9\-]*$")


def _fact(task, material, image, field, value, bbox_px, kind="field", note="", tag=""):
    return EvidenceItem(
        evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"], "matrix",
                                     tag or field),
        audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
        page_index=material["page_index"], kind=kind, readability="readable",
        extractor="matrix_v1", field=field, value=value,
        bbox=image.norm_bbox(bbox_px) if bbox_px else None,
        image_sha256=image.sha256, note=note)


def _list_form(parsed):
    rows, unreadable, boxes = [], False, []
    for line in parsed:
        match = ARROW.match(line.raw.strip())
        if not match:
            continue
        cid, model = match.group(1), match.group(2).strip()
        boxes.append(line.bbox_px)
        if not model or not re.search(r"[A-Za-z0-9]", model):
            unreadable = True
            continue
        rows.append([cid, model])
    return (rows, unreadable, boxes) if boxes else (None, False, [])


def _dark_patch(gray, x, y, radius=26):
    height, width = gray.shape
    xlo, xhi = max(0, int(x - radius)), min(width, int(x + radius))
    ylo, yhi = max(0, int(y - radius)), min(height, int(y + radius))
    patch = gray[ylo:yhi, xlo:xhi] < 100
    return patch


def _classify_cell(gray, x, y) -> str:
    """'dot' (a recorded pair), 'unreadable' (hatched/shaded cell), or 'empty'."""
    patch = _dark_patch(gray, x, y)
    if patch.size == 0:
        return "empty"
    count = int(patch.sum())
    if count < 60:
        # No ink at all — but a cross-hatched cell is printed in light grey, so look
        # for a filled/hatched texture before calling the cell empty.
        height, width = gray.shape
        xlo, xhi = max(0, int(x - 24)), min(width, int(x + 24))
        ylo, yhi = max(0, int(y - 24)), min(height, int(y + 24))
        region = gray[ylo:yhi, xlo:xhi]
        if region.size and float((region < 215).mean()) >= 0.55:
            return "unreadable"
        return "empty"
    rows = np.flatnonzero(patch.any(axis=1))
    cols = np.flatnonzero(patch.any(axis=0))
    height = rows[-1] - rows[0] + 1 if rows.size else 0
    width = cols[-1] - cols[0] + 1 if cols.size else 0
    if count >= 150 and (width >= 2.6 * max(height, 1) or height >= 2.6 * max(width, 1)):
        return "unreadable"
    if count >= 250 and width <= 40 and height <= 40:
        return "dot"
    if count >= 150:
        return "unreadable"
    return "empty"


def _bands(tokens, key, tolerance=20):
    """Group short tokens into bands by y (rows) — headers and row ids share lines."""
    bands = []
    for token in sorted(tokens, key=key):
        pos = key(token)
        if bands and pos - bands[-1]["max"] <= tolerance:
            bands[-1]["tokens"].append(token)
            bands[-1]["max"] = pos
        else:
            bands.append({"max": pos, "tokens": [token]})
    return bands


def _grid_form(image, parsed):
    short = [line for line in parsed
             if len(line.raw.strip()) <= 12 and re.search(r"[A-Za-z0-9]", line.raw)]
    y_bands = _bands(short, lambda line: (line.bbox_px[1] + line.bbox_px[3]) / 2)
    header_band = next((band for band in y_bands if len(band["tokens"]) >= 2), None)
    if header_band is None:
        return None, False, []
    columns = sorted(header_band["tokens"], key=lambda line: line.bbox_px[0])
    grid_left = min(line.bbox_px[0] for line in columns)
    header_center = (header_band["tokens"][0].bbox_px[1] + header_band["tokens"][0].bbox_px[3]) / 2
    rows = [line for line in short
            if line.bbox_px[2] < grid_left - 5
            and (line.bbox_px[1] + line.bbox_px[3]) / 2 > header_center
            and ROW_ID.match(line.raw.strip())]
    if len(rows) < 2:
        return None, False, []
    rows = sorted(rows, key=lambda line: line.bbox_px[1])

    pairs, unreadable, cells = [], False, []
    for row in rows:
        row_y = (row.bbox_px[1] + row.bbox_px[3]) / 2
        for column in columns:
            col_x = (column.bbox_px[0] + column.bbox_px[2]) / 2
            verdict = _classify_cell(image.gray, col_x, row_y)
            cells.append((verdict, column.raw.strip(), row.raw.strip(), col_x, row_y))
            if verdict == "dot":
                pairs.append([row.raw.strip(), column.raw.strip()])
            elif verdict == "unreadable":
                unreadable = True
    return pairs, unreadable, cells


def matrix_evidence(task, material, image, parsed) -> list:
    pairs, unreadable, boxes = _list_form(parsed)
    cells = []
    if pairs is None:
        pairs, unreadable, cells = _grid_form(image, parsed)
    if pairs is None:
        return []

    items = [_fact(task, material, image, "cert.component_table", pairs,
                   boxes[0] if boxes else None, note="组件表（列表形式）")]
    if unreadable:
        items.append(_fact(task, material, image, "cert.component_table_unreadable", True,
                           boxes[0] if boxes else None, note="存在不可读的组件行/单元格"))
    for index, (verdict, model, row_id, x, y) in enumerate(cells):
        items.append(_fact(task, material, image, "matrix.cell",
                           {"component_id": row_id, "model": model, "state": verdict},
                           (x - 20, y - 20, x + 20, y + 20), kind="geometry",
                           note=f"{row_id}/{model}={verdict}", tag=f"cell{index}"))
    return items
