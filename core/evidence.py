"""Evidence store: the single source of facts for both the decider and annotate.

One `EvidenceItem` is one extracted fact tied to one material page, with a
normalized bbox and an explicit readability state. The five readability states
are protocol requirements (FR-INFER-05): they must never be collapsed into one:

  readable        fact value confirmed
  unreadable      material exists, value cannot be read      -> evidence gap
  absent          searched the complete clean scope, not there -> may reject
  not_submitted   material was never provided               -> per rule text
  download_failed tool/material fetch failed                -> unit error
"""

from dataclasses import dataclass, field, asdict
from typing import Optional

READABILITY = ("readable", "unreadable", "absent", "not_submitted", "download_failed")
KINDS = ("field", "relation", "shape", "geometry", "matrix", "status")
DEFAULT_KIND = "field"


class EvidenceError(ValueError):
    pass


def make_evidence_id(*parts) -> str:
    """Deterministic evidence id: identical facts get identical ids across runs."""
    import hashlib
    seed = "|".join("" if p is None else str(p) for p in parts)
    return "e-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]


def is_normalized_bbox(bbox) -> bool:
    """0..1 with x1<x2, y1<y2 — the same rule as contracts.bbox_ok, minus leniency."""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return False
    try:
        x1, y1, x2, y2 = (float(v) for v in bbox)
    except (TypeError, ValueError):
        return False
    return 0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0


@dataclass
class EvidenceItem:
    evidence_id: str
    audit_unit_id: str
    material_id: str
    page_index: int
    kind: str = DEFAULT_KIND
    readability: str = "readable"
    extractor: str = ""
    extractor_run_id: str = ""
    field: Optional[str] = None
    value: Optional[object] = None
    bbox: Optional[list] = None
    label_id: Optional[str] = None
    image_sha256: Optional[str] = None
    confidence: Optional[float] = None
    raw_ref: Optional[str] = None
    note: Optional[str] = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise EvidenceError(f"unknown evidence kind: {self.kind}")
        if self.readability not in READABILITY:
            raise EvidenceError(f"unknown readability state: {self.readability}")
        if not isinstance(self.page_index, int) or isinstance(self.page_index, bool) or self.page_index < 1:
            raise EvidenceError("page_index must be an integer >= 1 (source page)")
        if self.bbox is not None and not is_normalized_bbox(self.bbox):
            raise EvidenceError(f"bbox must be ordered normalized xyxy: {self.bbox!r}")
        if self.readability == "readable" and self.value is None and self.kind == "field":
            raise EvidenceError("readable field evidence requires a value")
        if self.readability != "readable" and self.value is None and self.kind == "field":
            # absent/unreadable field evidence carries no fabricated value
            pass

    # --- semantics used by checks -----------------------------------------
    @property
    def is_readable(self) -> bool:
        return self.readability == "readable"

    @property
    def is_evidence_gap(self) -> bool:
        """A gap that can only produce UNKNOWN, never VIOLATED."""
        return self.readability in ("unreadable",)

    @property
    def is_absent_confirmed(self) -> bool:
        """Confirmed absent inside a complete, clean review scope -> may reject."""
        return self.readability == "absent"

    @property
    def is_unsubmitted(self) -> bool:
        return self.readability == "not_submitted"

    @property
    def is_tool_failure(self) -> bool:
        return self.readability == "download_failed"

    def as_output_evidence(self, allow_unreadable: bool = False) -> dict:
        """Project to the protocol output shape (material_id/page_index/fact/bbox).

        Unreadable facts may be cited only when the caller explicitly asks for a
        gap citation: the fact then *describes the gap*, it never invents a value.
        """
        if not self.is_readable and not allow_unreadable:
            raise EvidenceError("only readable facts may be cited as output evidence")
        fact = self.note or self._fact_text()
        if not self.is_readable and not fact:
            fact = f"{self.field or self.kind} 不可读/缺失（{self.readability}）"
        item = {"material_id": self.material_id, "page_index": self.page_index, "fact": fact}
        if self.bbox is not None:
            item["bbox"] = [float(v) for v in self.bbox]
        return item

    def _fact_text(self) -> str:
        if self.kind == "field" and self.field:
            return f"{self.field}：{self.value}"
        if self.kind == "field":
            return str(self.value)
        return self.note or f"{self.kind}={self.value}"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "EvidenceItem":
        allowed = set(cls.__dataclass_fields__)
        unknown = set(data) - allowed
        if unknown:
            raise EvidenceError(f"unknown evidence fields: {sorted(unknown)}")
        return cls(**data)


@dataclass
class EvidenceStore:
    """Per audit unit collection; refuses facts from other units or materials."""

    audit_unit_id: str
    materials: dict = field(default_factory=dict)  # material_id -> page_index set
    items: list = field(default_factory=list)
    _ids: set = field(default_factory=set)

    @classmethod
    def for_task(cls, task: dict) -> "EvidenceStore":
        pages = {}
        for material in task.get("materials", []):
            pages.setdefault(material["material_id"], set()).add(material["page_index"])
        return cls(audit_unit_id=task["audit_unit_id"], materials=pages)

    def add(self, item: EvidenceItem) -> EvidenceItem:
        if item.audit_unit_id != self.audit_unit_id:
            raise EvidenceError(
                f"evidence from another audit unit: {item.audit_unit_id}")
        if item.material_id not in self.materials:
            raise EvidenceError(f"evidence cites material outside the unit: {item.material_id}")
        if item.page_index not in self.materials[item.material_id]:
            raise EvidenceError(
                f"evidence cites page not declared by the unit: "
                f"{item.material_id}#{item.page_index}")
        if item.evidence_id in self._ids:
            raise EvidenceError(f"duplicate evidence_id: {item.evidence_id}")
        self._ids.add(item.evidence_id)
        self.items.append(item)
        return item

    def by_field(self, name: str, material_id: Optional[str] = None) -> list:
        return [x for x in self.items
                if x.field == name and (material_id is None or x.material_id == material_id)]

    def by_kind(self, kind: str) -> list:
        return [x for x in self.items if x.kind == kind]

    def by_material(self, material_id: str) -> list:
        return [x for x in self.items if x.material_id == material_id]

    def get(self, evidence_id: str) -> Optional[EvidenceItem]:
        for item in self.items:
            if item.evidence_id == evidence_id:
                return item
        return None

    def tool_failures(self) -> list:
        return [x for x in self.items if x.is_tool_failure]

    def has_tool_failure(self) -> bool:
        return bool(self.tool_failures())

    def to_dicts(self) -> list:
        return [x.to_dict() for x in self.items]
