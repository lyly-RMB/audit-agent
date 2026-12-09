"""Resource metering (02 §10): call counts, monotonic clock, price table version.

Counters are process-wide and cheap; every entry point that wants a report resets
them first and snapshots at the end. Nothing here estimates money: a price table
that is not configured yields null, never a guess (A-INCR-03).
"""

import time

_EXTRACTORS = {}
_MODELS = {}
_UNKNOWN = 0
_START = None


def reset() -> None:
    global _UNKNOWN, _START
    _EXTRACTORS.clear()
    _MODELS.clear()
    _UNKNOWN = 0
    _START = time.monotonic()


def record(name: str, kind: str = "extractor", cached: bool = False) -> None:
    bucket = _MODELS if kind == "model" else _EXTRACTORS
    slot = bucket.setdefault(name, {"runs": 0, "cached": 0})
    if cached:
        slot["cached"] += 1
    else:
        slot["runs"] += 1


def unknown(detail: str) -> None:
    """Record that something could not be measured; the report says null, not 0."""
    global _UNKNOWN
    _UNKNOWN += 1


def snapshot(price_version=None, price_table=None) -> dict:
    elapsed = None if _START is None else round(time.monotonic() - _START, 3)
    return {
        "schema_version": "1.3.1",
        "monotonic_seconds": elapsed,
        "calls": {
            "extractors": {name: dict(counts) for name, counts in sorted(_EXTRACTORS.items())},
            "models": {name: dict(counts) for name, counts in sorted(_MODELS.items())},
            "extractor_total": sum(counts["runs"] for counts in _EXTRACTORS.values()),
            "model_total": sum(counts["runs"] for counts in _MODELS.values()),
        },
        "price_version": price_version,
        "price_table_units": price_table,
        "unmeasured": _UNKNOWN,
    }
