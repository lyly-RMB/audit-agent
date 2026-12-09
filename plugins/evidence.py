"""Evidence plugin (FR-EVAL-02): citation validity and content support, apart.

Two questions, never merged:

  structure  does the citation point at a real place? material id present in the
             unit, page index matching that material, file resolvable on disk,
             bbox inside [0,1] and non-degenerate.
  content    does the cited fact actually hold there? We rebuild the facts for
             that unit with the same offline pipeline and look for the identical
             projected fact at an overlapping bbox. A file merely existing never
             makes a citation grounded.

Reporting is intentionally split: `structure_issues` and `content_issues` are
separate arrays, and metrics keep the two rates apart. Nothing is silently
repaired — a wrong bbox stays wrong and is counted.
"""

import os
from pathlib import Path

PLUGIN_ID = "evidence"
PLUGIN_VERSION = "0.1.0"
IOU_MIN = 0.5


def _iou(a, b) -> float:
    if not (isinstance(a, list) and isinstance(b, list)) or len(a) != 4 or len(b) != 4:
        return 0.0
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    inter_w = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    inter_h = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = inter_w * inter_h
    union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
    return inter / union if union > 0 else 0.0


def _bbox_ok(box) -> bool:
    if not (isinstance(box, list) and len(box) == 4):
        return False
    if not all(isinstance(v, (int, float)) for v in box):
        return False
    x0, y0, x1, y1 = box
    return 0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0


def _materials_root(context) -> Path | None:
    root = (context or {}).get("materials_root") or os.environ.get("O2_MATERIALS_DIR")
    if not root:
        return None
    path = Path(root)
    return path if path.is_dir() else None


def _facts(task, materials_root: Path, cache_dir):
    from core.extractors import pipeline
    return pipeline.build(task, materials_root, cache_dir)


def _project(item) -> dict:
    return item.as_output_evidence(allow_unreadable=True)


def evaluate(inputs, outputs, references, context):
    context = context or {}
    tasks = {row["audit_unit_id"]: row for row in inputs}
    root = _materials_root(context)
    cache_dir = Path(context["cache_dir"]) if context.get("cache_dir") else None

    structure_issues, content_issues = [], []
    counts = {"rows": 0, "rows_with_evidence": 0, "evidence_items": 0,
              "structure_ok": 0, "missing_material": 0, "page_mismatch": 0,
              "file_missing": 0, "bad_bbox": 0,
              "content_checked": 0, "content_supported": 0, "content_unsupported": 0,
              "content_bbox_mismatch": 0, "content_unverifiable": 0, "grounded_rows": 0}
    fact_cache = {}

    for row in outputs:
        uid = row.get("audit_unit_id")
        task = tasks.get(uid)
        counts["rows"] += 1
        if task is None:
            structure_issues.append({"audit_unit_id": uid, "code": "unit_not_in_inputs"})
            continue
        pages = {(m["material_id"], m["page_index"]): m for m in task["materials"]}
        items = row.get("evidence") or []
        if items:
            counts["rows_with_evidence"] += 1

        row_structural_ok = True
        row_content_ok = True
        row_content_checked = False

        for index, item in enumerate(items):
            counts["evidence_items"] += 1
            material_id = item.get("material_id")
            page_index = item.get("page_index")
            fact = item.get("fact")
            bbox = item.get("bbox")
            issue_base = {"audit_unit_id": uid, "index": index,
                          "material_id": material_id, "page_index": page_index,
                          "fact": fact}

            material = pages.get((material_id, page_index))
            local = []
            if material is None:
                if any(key[0] == material_id for key in pages):
                    counts["page_mismatch"] += 1
                    local.append({**issue_base, "code": "page_index_mismatch",
                                  "detail": "material exists but not on this page"})
                else:
                    counts["missing_material"] += 1
                    local.append({**issue_base, "code": "material_not_in_input",
                                  "detail": "material_id is not part of this audit unit"})
            elif root is not None and not (root / material["relative_path"]).exists():
                counts["file_missing"] += 1
                local.append({**issue_base, "code": "material_file_missing",
                              "detail": str(material["relative_path"])})
            if "bbox" in item and not _bbox_ok(bbox):
                counts["bad_bbox"] += 1
                local.append({**issue_base, "code": "bbox_invalid",
                              "detail": "bbox must satisfy 0<=x0<x1<=1 and 0<=y0<y1<=1"})

            if local:
                row_structural_ok = False
                structure_issues.extend(local)
                continue
            counts["structure_ok"] += 1

            if root is None or material is None:
                continue
            if uid not in fact_cache:
                try:
                    fact_cache[uid] = _facts(task, root, cache_dir)
                except Exception as exc:
                    fact_cache[uid] = exc
            facts = fact_cache[uid]
            if isinstance(facts, Exception):
                counts["content_unverifiable"] += 1
                content_issues.append({**issue_base, "code": "content_unverifiable",
                                       "detail": str(facts)[:200]})
                continue
            projections = [_project(item_) for item_ in facts.store.items]
            same_fact = [p for p in projections
                         if p.get("fact") == fact and p.get("material_id") == material_id
                         and p.get("page_index") == page_index]
            counts["content_checked"] += 1
            row_content_checked = True
            if not same_fact:
                counts["content_unsupported"] += 1
                row_content_ok = False
                content_issues.append({**issue_base, "code": "content_not_supported",
                                       "detail": "no extracted fact with this text on this material"})
            elif not any(_iou(bbox, p.get("bbox")) >= IOU_MIN for p in same_fact if p.get("bbox")):
                counts["content_bbox_mismatch"] += 1
                row_content_ok = False
                content_issues.append({**issue_base, "code": "bbox_mismatch",
                                       "detail": "the fact exists, but not inside the cited region"})
            else:
                counts["content_supported"] += 1

        if items and row_structural_ok and row_content_ok and row_content_checked:
            counts["grounded_rows"] += 1

    n_items = counts["evidence_items"]
    n_rows = counts["rows"]
    metrics = {
        "rows": n_rows,
        "evidence_items": n_items,
        "rows_with_evidence": counts["rows_with_evidence"],
        "citation_valid_rate": counts["structure_ok"] / n_items if n_items else None,
        "material_exists_rate": ((n_items - counts["missing_material"] - counts["file_missing"]) / n_items
                                 if n_items else None),
        "page_ok_rate": ((n_items - counts["page_mismatch"]) / n_items if n_items else None),
        "bbox_ok_rate": ((n_items - counts["bad_bbox"]) / n_items if n_items else None),
        "content_supported_rate": (counts["content_supported"] / counts["content_checked"]
                                   if counts["content_checked"] else None),
        "grounded_row_rate": counts["grounded_rows"] / n_rows if n_rows and root else None,
        "grounded_rows": counts["grounded_rows"],
    }
    metrics.update({key: counts[key] for key in (
        "missing_material", "page_mismatch", "file_missing", "bad_bbox",
        "content_checked", "content_supported", "content_unsupported",
        "content_bbox_mismatch", "content_unverifiable")})

    diagnostics = [{"code": "structure_summary", "detail": {
        "items": n_items, "invalid": len(structure_issues)}},
        {"code": "content_summary", "detail": {
            "checked": counts["content_checked"], "supported": counts["content_supported"]}},
        {"code": "content_verification",
         "detail": "verified against re-extracted facts" if root
         else "skipped: no materials_root in context, structure-only report"}]
    return {
        "plugin_id": PLUGIN_ID,
        "plugin_version": PLUGIN_VERSION,
        "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
        "metrics": metrics,
        "diagnostics": diagnostics,
        "structure_issues": structure_issues,
        "content_issues": content_issues,
        "errors": [],
    }
