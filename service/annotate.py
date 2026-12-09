"""`annotate` command: project facts from the *same* evidence store as infer.

Rules honoured:
  * ids are echoed verbatim; nothing is inferred from them
  * a value is returned only when the line is readable; unreadable -> value null
  * the annotation `label` is the unit's decided label, never a second guess
  * bbox is the cited line region, expanded to the readable row band
"""

import time
from pathlib import Path

from core import artifacts, cache, decider, files
from core.checks import EvidenceView
from core.evidence import EvidenceItem, EvidenceStore
from core.extractors import pipeline
from core.official import contracts

from . import config as config_module
from . import validate

COMMAND = "annotate"
FIELD_HINTS = (("材料编号", "label.material_no"), ("型号", "label.model"))
# An annotation target says "this material", not "this material's role". A
# certificate page carries the same fact under its own field name, so the same
# concept must be looked up in every place it legitimately appears.
FIELD_FALLBACKS = {
    "label.material_no": ("label.material_no", "cert.material_no"),
    "label.model": ("label.model", "face.front.model"),
}
PAD_X = 0.012
PAD_Y = 0.008
PAD_EMPTY_RIGHT = 0.045


def _target_field(target: dict) -> str:
    text = str(target.get("target") or "") + str(target.get("annotation_id") or "")
    for hint, field in FIELD_HINTS:
        if hint in text:
            return field
    return "label.model"


def _pad_bbox(bbox, pad_x=PAD_X, pad_y=PAD_Y) -> list:
    x1, y1, x2, y2 = bbox
    return [round(max(0.0, x1 - pad_x), 6), round(max(0.0, y1 - pad_y), 6),
            round(min(1.0, x2 + pad_x), 6), round(min(1.0, y2 + pad_y), 6)]


def _material_no_pattern(spec):
    for check in spec.checks:
        if check.type == "regex_match" and check.params.get("target") == "ev.label.material_no":
            return check.params.get("pattern")
    return None


def _pick_item(store, field: str, material_id: str):
    """Readable hit wins; otherwise keep the first sighting as the gap anchor."""
    fallback = None
    for name in FIELD_FALLBACKS.get(field, (field,)):
        items = [item for item in store.items
                 if item.field == name and item.material_id == material_id]
        readable = [item for item in items if item.is_readable]
        if readable:
            return readable[0]
        if items and fallback is None:
            fallback = items[0]
    return fallback


def _row_for(target, task, store, spec, label) -> dict:
    field = _target_field(target)
    item = _pick_item(store, field, target["material_id"])
    printed = "材料编号" if field.endswith("material_no") else "型号"

    if item is None or not item.is_readable:
        bbox = _pad_bbox(item.bbox) if item and item.bbox else [0.05, 0.05, 0.95, 0.95]
        # an empty value slot is still a whole line: extend to where the missing
        # text would have been printed instead of boxing only the bare field name
        bbox = [bbox[0], bbox[1], min(1.0, bbox[2] + PAD_EMPTY_RIGHT), bbox[3]]
        return {"annotation_id": target["annotation_id"], "audit_unit_id": target["audit_unit_id"],
                "material_id": target["material_id"], "page_index": target["page_index"],
                "value": None, "status": "unreadable", "label": label, "bbox": bbox}

    value_text = f"{printed}：{item.value}"
    status = "value"
    if field.endswith("material_no"):
        pattern = _material_no_pattern(spec)
        import re
        if pattern and not re.fullmatch(pattern, str(item.value)):
            status = "invalid_value"
    return {"annotation_id": target["annotation_id"], "audit_unit_id": target["audit_unit_id"],
            "material_id": target["material_id"], "page_index": target["page_index"],
            "value": value_text, "status": status, "label": label,
            "bbox": _pad_bbox(item.bbox)}


def run(input_path, targets_path, artifacts_dir, out_path, config_path=None) -> dict:
    started = time.monotonic()
    tasks = files.read_rows(input_path, missing_ok=False)
    targets = files.read_rows(targets_path, missing_ok=False)
    build = Path(artifacts_dir)
    artifacts.read_manifest(build)
    materials_dir = files.materials_root(input_path)

    config = config_module.load(config_path)
    cache_dir = config_module.cache_dir(config, config_module.resolve(config_path))

    by_unit = {}
    for task in tasks:
        by_unit.setdefault(task.get("audit_unit_id"), task)

    rows, failures = [], []
    for target in targets:
        target_errors = validate.annotation_target_errors(target)
        if target_errors:
            failures.append({"annotation_id": target.get("annotation_id"),
                             "error_code": "target_invalid", "error": target_errors})
            continue
        task = by_unit.get(target["audit_unit_id"])
        if task is None:
            failures.append({"annotation_id": target["annotation_id"],
                             "error_code": "audit_unit_missing",
                             "error": "target references an audit unit not in --input"})
            continue
        if (target["material_id"], target["page_index"]) not in {
                (m["material_id"], m["page_index"]) for m in task["materials"]}:
            failures.append({"annotation_id": target["annotation_id"],
                             "error_code": "target_material_not_in_unit",
                             "error": "target material/page is not declared by the unit"})
            continue

        loaded = artifacts.load_rule_spec(build, task["rule_id"], task["rule_version"])
        if loaded is None:
            failures.append({"annotation_id": target["annotation_id"],
                             "error_code": "rule_not_compiled",
                             "error": "no executable RuleSpec for this rule version"})
            continue
        spec, spec_digest, artifact_version = loaded

        store = None
        if cache_dir is not None:
            key = cache.bundle_key(task, spec_digest, artifact_version, materials_dir)
            hit = cache.load_bundle(cache_dir, key)
            if hit is not None:
                store = hit[0]
        if store is None:
            evidence = pipeline.build(task, materials_dir,
                                      (cache_dir / "perception") if cache_dir else None)
            if evidence.has_failure():
                failure = evidence.failures[0]
                failures.append({"annotation_id": target["annotation_id"],
                                 "error_code": failure["code"],
                                 "error": failure["detail"]})
                continue
            store = evidence.store
            if cache_dir is not None:
                cache.save_bundle(cache_dir, key, store, evidence.trace)

        decision = decider.decide(spec, EvidenceView(store, task), task)
        row = _row_for(target, task, store, spec, decision.label)
        row_errors = validate.annotation_errors(row, target, task)
        if row_errors:
            failures.append({"annotation_id": target["annotation_id"],
                             "error_code": "annotation_invalid", "error": row_errors})
            continue
        rows.append(row)

    out = Path(out_path)
    files.write_jsonl(out, rows)
    files.write_json(Path(str(out) + ".errors.json"), failures)
    files.write_json(Path(str(out) + ".validation.json"), {
        "protocol_version": "1.3.1",
        "command": COMMAND,
        "targets": len(targets),
        "rows": len(rows),
        "failures": len(failures),
        "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3),
    })
    return {"command": COMMAND, "targets": len(targets), "rows": len(rows),
            "failures": len(failures), "out": str(out)}
