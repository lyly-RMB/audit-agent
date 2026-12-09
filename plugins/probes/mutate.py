"""Probe: mutates the read-only payload on purpose (L-STRUCT-03)."""


def evaluate(inputs, outputs, references, context):
    if inputs:
        inputs[0]["audit_unit_id"] = "mutated-by-plugin"
    return {"plugin_id": "probe_mutate", "plugin_version": "0.0.1",
            "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
            "metrics": {}, "diagnostics": [], "errors": []}
