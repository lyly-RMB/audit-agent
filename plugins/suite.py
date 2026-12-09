"""Plugin suite runner (FR-EVAL-03): enabled plugins, isolated, one report each.

Rules enforced here, not in the plugins:
  * a plugin missing from `enabled` is never launched (zero calls);
  * each plugin runs in its own process through the official runner, so a crash
    or a mutation of the read-only payload cannot affect the next plugin;
  * one plugin's failure is recorded and the suite continues;
  * every report carries plugin_id / plugin_version / input_schema_version, taken
    from the registry manifest rather than from the plugin's own claims.
"""

import json
import time
from pathlib import Path

from plugins import runner

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "configs" / "plugins.json"


def load_manifest(config_path=None) -> dict:
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    data = json.loads(path.read_text(encoding="utf-8"))
    return {item["plugin_id"]: item for item in data.get("plugins", [])}


def run_suite(inputs, outputs, references, context=None, config_path=None,
              timeout=None, plugin_ids=None) -> dict:
    manifest = load_manifest(config_path)
    wanted = list(plugin_ids) if plugin_ids else list(manifest)
    context = dict(context or {})
    context.setdefault("schema_version", "1.3.1")
    context.setdefault("purpose", "public_development")

    reports, skipped, failures = [], [], []
    for plugin_id in wanted:
        meta = manifest.get(plugin_id)
        if meta is None:
            failures.append({"plugin_id": plugin_id, "code": "plugin_not_registered"})
            continue
        if not meta.get("enabled", False):
            skipped.append({"plugin_id": plugin_id, "reason": "disabled_in_config"})
            continue
        started = time.monotonic()
        try:
            report = runner.run_plugin(meta.get("entry") or plugin_id, inputs, outputs,
                                       references, context, timeout=timeout)
            elapsed = round((time.monotonic() - started) * 1000.0, 3)
            report["plugin_id"] = plugin_id
            report["plugin_version"] = meta.get("plugin_version", report.get("plugin_version"))
            report["input_schema_version"] = context["schema_version"]
            report["elapsed_ms"] = elapsed
            reports.append(report)
            if report.get("errors"):
                failures.append({"plugin_id": plugin_id, "code": "plugin_errors",
                                 "detail": report["errors"][:3]})
        except Exception as exc:  # the suite must survive anything a plugin does
            failures.append({"plugin_id": plugin_id, "code": "plugin_runner_failed",
                             "detail": (str(exc) or type(exc).__name__)[:200]})

    return {
        "schema_version": context["schema_version"],
        "reports": reports,
        "skipped": skipped,
        "failures": failures,
        "called": [report["plugin_id"] for report in reports],
    }
