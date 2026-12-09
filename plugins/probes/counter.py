"""Probe: records one line per invocation, so 'disabled means zero calls' is provable."""

import os
from pathlib import Path


def evaluate(inputs, outputs, references, context):
    log = os.environ.get("O2_PROBE_LOG")
    if log:
        with Path(log).open("a", encoding="utf-8") as handle:
            handle.write("counter\n")
    return {"plugin_id": "probe_counter", "plugin_version": "0.0.1",
            "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
            "metrics": {"rows": len(outputs or [])}, "diagnostics": [], "errors": []}
