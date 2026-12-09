"""`evaluate` command: run one registered plugin in an isolated process.

`references` (gold labels) only ever enter this process tree, never build/infer/
annotate/iterate. Input files are hashed before and after to prove read-only use.
"""

import hashlib
import time
from pathlib import Path

from core import files

from .errors import CommandError

COMMAND = "evaluate"


def _file_digest(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(plugin_id, inputs_path, outputs_path, references_path, out_path) -> dict:
    started = time.monotonic()
    from plugins import runner  # local import keeps CLI startup cheap

    paths = {"inputs": inputs_path, "outputs": outputs_path, "references": references_path}
    before = {name: _file_digest(p) for name, p in paths.items()}
    inputs = files.read_rows(inputs_path, missing_ok=False)
    outputs = files.read_rows(outputs_path, missing_ok=False)
    references = files.read_rows(references_path, missing_ok=False)

    context = {"schema_version": "1.3.1", "purpose": "public_development",
               "command": COMMAND}
    report = runner.run_plugin(plugin_id, inputs, outputs, references, context)

    after = {name: _file_digest(p) for name, p in paths.items()}
    if after != before:
        report.setdefault("errors", []).append({
            "code": "input_mutated",
            "detail": "plugin changed an input file; results are not trustworthy",
        })
    if not isinstance(report.get("metrics"), dict):
        raise CommandError("plugin_report_invalid", "plugin report has no metrics object")

    report.setdefault("plugin_id", plugin_id)
    report.setdefault("input_schema_version", "1.3.1")
    report["command"] = COMMAND
    report["inputs_unchanged"] = after == before
    files.write_json(out_path, report)

    return {"command": COMMAND, "plugin": plugin_id,
            "metrics": report.get("metrics", {}),
            "errors": report.get("errors", []),
            "inputs_unchanged": after == before,
            "out": str(out_path),
            "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3)}
