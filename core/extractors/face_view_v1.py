"""face_view_v1 — attach package facts to the declared face they were printed on.

A unit can hold the same packaging photographed from several faces (正面/背面). R041
and R019/R020 need "this value on which face", so the face id from
`metadata.material_context.<material_id>.face_id` becomes part of the fact path
(`face.front.nominal_weight`) instead of staying implicit in the material.
"""

from core.evidence import EvidenceItem, make_evidence_id

FACE_FIELDS = {
    "model": "model",
    "main_model": "model",
    "material_no": "material_no",
    "nominal_weight": "nominal_weight",
    "net_weight": "net_weight",
    "gross_weight": "gross_weight",
    "capacity": "capacity",
    "quantity": "quantity",
}


def face_of(task: dict, material: dict) -> str:
    context = (task.get("metadata") or {}).get("material_context") or {}
    entry = context.get(material["material_id"]) if isinstance(context, dict) else None
    face = entry.get("face_id") if isinstance(entry, dict) else None
    return face if isinstance(face, str) and face else "unspecified"


def face_evidence(task, material, image, parsed) -> list:
    face = face_of(task, material)
    items = []

    def add(field: str, value, bbox_px, note: str):
        items.append(EvidenceItem(
            evidence_id=make_evidence_id(task["audit_unit_id"], material["material_id"],
                                         "face", face, field),
            audit_unit_id=task["audit_unit_id"], material_id=material["material_id"],
            page_index=material["page_index"], kind="field", readability="readable",
            extractor="face_view_v1", field=field, value=value,
            bbox=image.norm_bbox(bbox_px), image_sha256=image.sha256, note=note))

    add(f"face.{face}.present", True, (0, 0, image.width, image.height),
        f"{face} 面已读取")

    seen = set()
    for line in parsed:
        kind = line.kind
        mapped = FACE_FIELDS.get(kind)
        if mapped is None or kind in seen:
            continue
        if line.value is None or not str(line.value).strip():
            continue
        seen.add(kind)
        add(f"face.{face}.{mapped}", line.value, line.bbox_px, f"{face} 面：{line.raw}")
    return items
