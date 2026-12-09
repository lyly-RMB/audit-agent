#!/usr/bin/env python3
"""O2 AI 商品审核官 — CLI entry point (protocol 1.3.1).

    build    --rules RULES_JSONL --config CONFIG_JSON --out BUILD_DIR
    infer    --input INPUT_JSONL --artifacts BUILD_DIR --out PREDICTIONS_JSONL
    annotate --input INPUT_JSONL --targets TARGETS_JSONL --artifacts BUILD_DIR --out ANNOTATIONS_JSONL
    iterate  --base BUILD_DIR --feedback FEEDBACK_JSON --input REPAIR_JSONL --out CANDIDATE_DIR
    evaluate --plugin PLUGIN_ID --inputs INPUT_JSONL --outputs PREDICTIONS_JSONL \
             --references REFERENCES_JSONL --out REPORT_JSON

Every subcommand delegates to service/*; the web product will call the same
service layer, so there is exactly one implementation.
"""

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.official import contracts  # noqa: E402
from service.errors import CommandError  # noqa: E402


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False))


def cmd_build(args):
    from service import build
    return build.run(args.rules, args.config, args.out,
                     previous_dir=getattr(args, "previous", None),
                     resource_report=getattr(args, "resource_report", None))


def cmd_infer(args):
    from service import infer
    return infer.run(args.input, args.artifacts, args.out,
                     config_path=getattr(args, "config", None),
                     resource_report=getattr(args, "resource_report", None))


def cmd_annotate(args):
    from service import annotate
    return annotate.run(args.input, args.targets, args.artifacts, args.out)


def cmd_iterate(args):
    from service import iterate
    return iterate.run(args.base, args.feedback, args.input, args.out,
                       predictions_path=getattr(args, "predictions", None))


def cmd_evaluate(args):
    from service import evaluate
    return evaluate.run(args.plugin, args.inputs, args.outputs, args.references, args.out)


COMMANDS = {
    "build": (cmd_build, ["rules", "config", "out"]),
    "infer": (cmd_infer, ["input", "artifacts", "out"]),
    "annotate": (cmd_annotate, ["input", "targets", "artifacts", "out"]),
    "iterate": (cmd_iterate, ["base", "feedback", "input", "out"]),
    "evaluate": (cmd_evaluate, ["plugin", "inputs", "outputs", "references", "out"]),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (_, params) in COMMANDS.items():
        child = sub.add_parser(name)
        for param in params:
            child.add_argument("--" + param.replace("_", "-"), dest=param, required=True)
    # Optional, protocol-neutral extensions (M4): incremental build against a
    # previous build directory, and a resource report path.
    sub.choices["build"].add_argument("--previous", dest="previous", required=False)
    sub.choices["build"].add_argument("--resource-report", dest="resource_report", required=False)
    sub.choices["infer"].add_argument("--config", dest="config", required=False)
    sub.choices["infer"].add_argument("--resource-report", dest="resource_report", required=False)
    # Optional prediction trace for the iterate agent's diagnosis (M6-③).
    sub.choices["iterate"].add_argument("--predictions", dest="predictions", required=False)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    handler = COMMANDS[args.command][0]
    try:
        result = handler(args)
    except CommandError as exc:
        _print(exc.as_dict())
        return exc.exit_code
    except contracts.ContractError as exc:
        _print({"ok": False, "error_code": "contract_error", "reason": str(exc)[:500]})
        return 2
    except FileNotFoundError as exc:
        _print({"ok": False, "error_code": "path_not_found", "reason": str(exc)[:500]})
        return 2
    except PermissionError as exc:
        _print({"ok": False, "error_code": "permission_denied", "reason": str(exc)[:500]})
        return 2
    except Exception as exc:  # unexpected: keep the batch observable, fail loud
        traceback.print_exc()
        _print({"ok": False, "error_code": "internal_error",
                "reason": (str(exc) or type(exc).__name__)[:500]})
        return 1
    _print({"ok": True, **result})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
