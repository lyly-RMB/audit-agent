"""Conclusion-quality plugin: protocol 1.3.1 metrics, delegated to official code.

The metric arithmetic lives in `core/quality.py` (verbatim official file). This
module only projects it into the plugin report shape required by FR-EVAL-04.
"""

from core.official import quality

PLUGIN_ID = "conclusion"
PLUGIN_VERSION = "0.1.0"

METRIC_KEYS = ("all", "correct", "accuracy", "machine_review_rate", "machine_accuracy",
               "correct_decisive_coverage", "quality", "error", "missing", "invalid",
               "extraneous", "label_only_accuracy", "applicability_accuracy")


def _null_metrics():
    return {key: None for key in METRIC_KEYS}


def evaluate(inputs, outputs, references, context):
    if not references:
        return {
            "plugin_id": PLUGIN_ID,
            "plugin_version": PLUGIN_VERSION,
            "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
            "metrics": _null_metrics(),
            "diagnostics": [{"code": "empty_reference_set",
                             "detail": "no frozen truth set supplied; core metrics are null"}],
            "errors": [],
        }
    try:
        raw = quality.metric(references, outputs, inputs)
    except Exception as exc:  # invalid inputs must be reported, not crash the run
        return {
            "plugin_id": PLUGIN_ID,
            "plugin_version": PLUGIN_VERSION,
            "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
            "metrics": _null_metrics(),
            "diagnostics": [{"code": "metric_unavailable",
                             "detail": (str(exc) or type(exc).__name__)[:200]}],
            "errors": [{"code": "plugin_data_error",
                        "detail": (str(exc) or type(exc).__name__)[:200]}],
        }
    metrics = {key: raw.get(key) for key in METRIC_KEYS}
    metrics["outcomes_breakdown"] = {
        key: sum(1 for value in raw["outcomes"].values() if value == key)
        for key in ("pass", "reject", "ambiguous", "error", "invalid", "missing")
    }
    return {
        "plugin_id": PLUGIN_ID,
        "plugin_version": PLUGIN_VERSION,
        "input_schema_version": (context or {}).get("schema_version", "1.3.1"),
        "metrics": metrics,
        "diagnostics": [{"code": "label_confusion_matrix",
                         "detail": raw["label_confusion_matrix"]},
                        {"code": "incorrect_ids",
                         "detail": sorted(set(raw["outcomes"]) - set(raw["correct_ids"]))}],
        "errors": [],
    }
