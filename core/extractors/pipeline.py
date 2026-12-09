"""Perception pipeline: task -> EvidenceStore (+ a factual trace).

Scheduling rule: only extractors named by the RuleSpec's `evidence_needs` run
(02 §5.2). Each extractor writes facts, never verdicts. A material that cannot be
read at all produces a `download_failed` fact, which the decider must surface as
`execution_status=error`, not as ambiguity.
"""

from dataclasses import dataclass, field
from pathlib import Path

from core import files, metering
from core.evidence import EvidenceItem, EvidenceStore, make_evidence_id
from core.extractors import (color_v1, connection_v1, doc_structure_v1, face_view_v1,
                             geometry_v1, label_boundary_v1, matrix_v1, occlusion_v1,
                             ocr_fields_v1, printed_page_v1, shape_v1)
from core.perception import fields as field_parser
from core.perception.image import MaterialError, load_image
from core.perception.ocr import ocr_lines
from core.perception.rects import detect_rects

PACKAGE_ROLES = ("package_photos", "tag_photos")
CERT_ROLES = ("certificate_pages",)


@dataclass
class UnitEvidence:
    store: EvidenceStore
    failures: list = field(default_factory=list)   # [{code, detail, material_id}]
    trace: dict = field(default_factory=dict)
    materials_used: list = field(default_factory=list)

    def has_failure(self) -> bool:
        return bool(self.failures) or self.store.has_tool_failure()


def _failure_fact(task, material, code, detail, page_index) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"], code),
        audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
        page_index=page_index, kind="status", readability="download_failed",
        extractor="pipeline", field="material.available", value=False, bbox=None,
        note=f"材料不可读：{detail}"[:200])


def build(task, materials_dir, cache_dir=None) -> UnitEvidence:
    store = EvidenceStore.for_task(task)
    failures, traces = [], []
    for material in task["materials"]:
        material_trace = {"material_id": material["material_id"], "role": material["role"]}
        try:
            path = files.resolve_material(materials_dir, material["relative_path"])
            image = load_image(path, material["media_type"], material["page_index"])
        except (files.PathSafetyError, MaterialError) as exc:
            code = getattr(exc, "code", "material_path_unsafe")
            failures.append({"code": code, "detail": str(exc)[:200],
                             "material_id": material["material_id"]})
            store.add(_failure_fact(task, material, code, str(exc), material["page_index"]))
            material_trace.update({"status": "error", "error_code": code})
            traces.append(material_trace)
            continue

        lines = ocr_lines(image, cache_dir)
        parsed = field_parser.parse_lines(lines)
        rects = detect_rects(image.gray)
        labels, body = label_boundary_v1.build_labels(material["material_id"], image, rects, parsed)
        metering.record("ocr.line_scan")
        metering.record("rects.detect")
        metering.record("label_boundary_v1")

        # Page anchor: every rule that ends up with no narrower fact can still point
        # at the page it audited. It records what was observed (size), nothing else.
        store.add(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"], "page"),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="status", readability="readable",
            extractor="pipeline", field="material.page",
            value={"role": material["role"], "width": image.width, "height": image.height},
            bbox=(0.0, 0.0, 1.0, 1.0), image_sha256=image.sha256,
            note=f"{material['role']} 页已读取"))

        if material["role"] in PACKAGE_ROLES:
            for label in labels:
                store.add(EvidenceItem(
                    evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                                 label.label_id, "label.void"),
                    audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
                    page_index=material["page_index"], kind="status",
                    readability="unreadable" if label.void is None else "readable",
                    extractor="label_boundary_v1", field="label.void", value=label.void,
                    bbox=image.norm_bbox(label.bbox_px), label_id=label.label_id,
                    image_sha256=image.sha256,
                    note="标签清晰标注作废" if label.void is True
                    else "标签疑似作废标记但无法确认" if label.void is None
                    else "标签未标注作废"))
                store.add(EvidenceItem(
                    evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                                 label.label_id, "label.boundary"),
                    audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
                    page_index=material["page_index"], kind="status", readability="readable",
                    extractor="label_boundary_v1", field="label.boundary",
                    value=bool(label.boundary_ok),
                    bbox=image.norm_bbox(label.bbox_px), label_id=label.label_id,
                    image_sha256=image.sha256,
                    note="标签边界闭合可辨认" if label.boundary_ok
                         else "标签边界不闭合/被遮挡，无法证明可辨认"))
            produced = (ocr_fields_v1.label_field_evidence(task, material, image, labels)
                        + ocr_fields_v1.generic_field_evidence(task, material, image, parsed, labels)
                        + ocr_fields_v1.text_line_evidence(task, material, image, parsed)
                        + face_view_v1.face_evidence(task, material, image, parsed)
                        + shape_v1.shape_evidence(task, material, image, parsed)
                        + occlusion_v1.occlusion_evidence(task, material, image, parsed)
                        + geometry_v1.geometry_evidence(task, material, image, parsed)
                        + color_v1.color_evidence(task, material, image, parsed)
                        + connection_v1.carrier_evidence(task, material, image, labels, body, parsed))
            for name in ("ocr_fields_v1", "face_view_v1", "shape_v1", "occlusion_v1",
                         "geometry_v1", "color_v1", "connection_v1"):
                metering.record(name)
        elif material["role"] in CERT_ROLES:
            produced = (doc_structure_v1.cert_evidence(task, material, image, parsed)
                        + matrix_v1.matrix_evidence(task, material, image, parsed)
                        + printed_page_v1.printed_page_evidence(task, material, image, parsed)
                        + geometry_v1.geometry_evidence(task, material, image, parsed)
                        + ocr_fields_v1.text_line_evidence(task, material, image, parsed))
            for name in ("doc_structure_v1", "matrix_v1", "printed_page_v1",
                         "geometry_v1", "ocr_fields_v1"):
                metering.record(name)
        else:
            produced = ocr_fields_v1.text_line_evidence(task, material, image, parsed)
            metering.record("ocr_fields_v1")
        for item in produced:
            store.add(item)

        material_trace.update({
            "status": "ok",
            "image_sha256": image.sha256,
            "size": [image.width, image.height],
            "ocr_lines": len(lines),
            "labels": [{"label_id": label.label_id, "bbox": label.bbox_px,
                        "fields": sorted(label.fields)} for label in labels],
            "package_body": body.as_list() if body else None,
        })
        traces.append(material_trace)

    evidence = UnitEvidence(store=store, failures=failures, materials_used=list(traces),
                            trace={"materials": traces})
    if cache_dir is not None:
        evidence.trace["cache_dir"] = str(Path(cache_dir))
    return evidence
