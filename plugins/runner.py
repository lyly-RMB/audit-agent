"""Thin wrapper around the verbatim official `plugin_runner.py`.

Two additions only:
  * the repo root is exposed on PYTHONPATH so an entry like
    `plugins.conclusion:evaluate` resolves inside the child process;
  * plugin ids from configs/plugins.json are mapped to entry points.

Isolation (separate process, serialized copies, mutation detection, timeout) is
the official implementation, unchanged.
"""

import importlib.util
import os
import sys
from pathlib import Path

from plugins import PLUGIN_REGISTRY

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _load_official():
    spec = importlib.util.spec_from_file_location("o2_official_plugin_runner",
                                                  HERE / "plugin_runner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_OFFICIAL = _load_official()


def resolve_entry(plugin_id: str) -> str:
    if ":" in plugin_id:
        return plugin_id  # already module:function
    if plugin_id not in PLUGIN_REGISTRY:
        raise KeyError(f"unknown plugin id: {plugin_id}")
    return PLUGIN_REGISTRY[plugin_id]


def run_plugin(plugin_id, inputs, outputs, references, context, timeout=None):
    entry = resolve_entry(plugin_id)
    previous = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(ROOT) + (os.pathsep + previous if previous else "")
    try:
        result = _OFFICIAL.run_plugin(entry, inputs, outputs, references, context,
                                      timeout=timeout)
    finally:
        if previous is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = previous
    result.setdefault("plugin_id", plugin_id)
    result.setdefault("plugin_version", "0.0.0")
    result.setdefault("input_schema_version", context.get("schema_version", "1.3.1"))
    result.setdefault("metrics", {})
    result.setdefault("diagnostics", [])
    result.setdefault("errors", [])
    return result
