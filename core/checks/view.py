"""Read-only view over the evidence store for check parts.

Check parts never touch pixels or files: they resolve DSL paths to facts, and a
fact is whatever the evidence store says it is.
"""

FIELD_ALIASES = {
    "ev.label.model": "label.model",
    "ev.label.material_no": "label.material_no",
    "ev.cert.material_no": "cert.material_no",
    "ev.cert.covered_model": "cert.covered_model",
    "ev.cert.start": "cert.valid_from",
    "ev.cert.end": "cert.valid_to",
    "ev.cert.void": "cert.void",
    "ev.label.void": "label.void",
    "ev.carrier.kind": "carrier.kind",
    "ev.carrier.connection": "carrier.connection",
}

MAX_VALUES = 20


class EvidenceView:
    def __init__(self, store, task):
        self.store = store
        self.task = task

    # --- raw access --------------------------------------------------------
    def items(self, field: str, label_id=None, material_id=None) -> list:
        real = FIELD_ALIASES.get(field, field[len("ev."):] if field.startswith("ev.") else field)
        return [item for item in self.store.items
                if item.field == real
                and (label_id is None or item.label_id == label_id)
                and (material_id is None or item.material_id == material_id)]

    def cert_material_ids(self) -> list:
        return sorted({item.material_id for item in self.store.items
                       if (item.field or "").startswith("cert.")})

    def label_ids(self) -> list:
        return sorted({item.label_id for item in self.store.items
                       if item.label_id and item.field in ("label.model", "label.material_no")})

    def metadata(self, key: str):
        return (self.task.get("metadata") or {}).get(key)

    # --- resolved access ---------------------------------------------------
    def lookup(self, path: str, label_id=None, material_id=None) -> tuple:
        """Return (status, value, item). status is a readability state or 'unknown'/'conflict'."""
        if path.startswith("meta."):
            key = path[len("meta."):]
            if key not in (self.task.get("metadata") or {}):
                return "unknown", None, None
            value = self.metadata(key)
            if value is None:
                return "unreadable", None, None
            return "readable", value, None
        if path.startswith("task."):
            key = path[len("task."):]
            value = self.task.get(key)
            if value is None:
                return "unknown", None, None
            return "readable", value, None
        if not path.startswith("ev."):
            raise ValueError(f"unsupported DSL path: {path}")

        items = self.items(path, label_id=label_id, material_id=material_id)
        if not items:
            return "unknown", None, None
        readable = [item for item in items if item.is_readable]
        if len({str(item.value) for item in readable}) > 1:
            return "conflict", None, readable[0]
        if readable:
            return "readable", readable[0].value, readable[0]
        worst = next((item for item in items if item.readability == "absent"), None) \
            or next((item for item in items if item.readability == "unreadable"), None) \
            or items[0]
        return worst.readability, None, worst

    def preferred_label(self, fields: list) -> object:
        """Label that carries the most of the given fields (readable wins)."""
        label_ids = self.label_ids()
        if not label_ids:
            return None
        scores = []
        for label_id in label_ids:
            readable = sum(1 for field in fields
                           if any(item.is_readable for item in self.items(field, label_id)))
            present = sum(1 for field in fields if self.items(field, label_id))
            scores.append((readable, present, label_id))
        best = sorted(scores, reverse=True)
        if not best or best[0][1] == 0:
            return None
        return best[0][2]
