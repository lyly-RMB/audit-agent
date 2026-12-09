"""JSON Schema validation (second, independent check after contracts.py).

The schemas in `schemas/` are byte-identical copies of the organizer pack.
`contracts.py` remains the semantic authority; the schema layer catches missing
or extra fields that the semantic checker does not enumerate.
"""

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schemas"

SCHEMAS = ("input", "output", "annotation", "annotation_task", "feedback")


class SchemaUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=None)
def _validator(name: str):
    try:
        import jsonschema
    except ImportError as exc:  # pragma: no cover - environment problem
        raise SchemaUnavailable(
            "jsonschema is required for the JSON Schema check; "
            "install it from requirements.lock"
        ) from exc
    path = SCHEMA_DIR / f"{name}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def validate(name: str, instance) -> list:
    """Return a list of human-readable schema violations (empty means valid)."""
    if name not in SCHEMAS:
        raise ValueError(f"unknown schema: {name}")
    errors = []
    for err in sorted(_validator(name).iter_errors(instance), key=lambda e: list(e.path)):
        location = "/".join(str(x) for x in err.path) or "<root>"
        errors.append(f"{location}: {err.message}")
    return errors
