"""Registered plugins (registered via configs/plugins.json, never imported by the
core pipeline)."""

PLUGIN_REGISTRY = {
    "conclusion": "plugins.conclusion:evaluate",
    "evidence": "plugins.evidence:evaluate",
}
