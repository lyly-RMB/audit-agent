"""Probe: hangs past the timeout on purpose (L-FUNC-14)."""

import time


def evaluate(inputs, outputs, references, context):
    time.sleep(5)
    return {"plugin_id": "probe_sleep", "plugin_version": "0.0.1",
            "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
            "metrics": {}, "diagnostics": [], "errors": []}
