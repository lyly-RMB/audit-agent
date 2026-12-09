"""Collect every evidence field the perception layer really produces.

A RuleSpec that points at `ev.pkg.something` which no extractor ever emits is
undecidable on the hidden set, and no unit test would catch it: the check simply
returns "unknown" forever. This script runs the public dev tasks with the cache
off, hooks the pipeline, and records the actual (field, readability) inventory.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.extractors import pipeline  # noqa: E402

DEV = data_pack() / "03_公开开发集"
FIELDS: collections.Counter = collections.Counter()
READABILITY: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
_mat: dict[str, set] = collections.defaultdict(set)

_orig_build = pipeline.build


def _wrapped(task, materials_dir, cache_dir=None):
    evidence = _orig_build(task, materials_dir, None)  # always perceive for real
    for item in evidence.store.items:
        FIELDS[item.field] += 1
        READABILITY[item.field][item.readability] += 1
        _mat[f"{task['rule_id']}@{task['rule_version']}"].add(item.field)
    return evidence


pipeline.build = _wrapped

from service import infer  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(DEV / "inputs" / "audit_inputs.jsonl"))
    ap.add_argument("--artifacts", default=str(ROOT / ".m4_check" / "v1"))
    ap.add_argument("--out", default=str(ROOT / ".m6_check" / "field_inventory.json"))
    ap.add_argument("--pred", default=str(ROOT / ".m6_check" / "field_probe_pred.jsonl"))
    args = ap.parse_args()

    work = ROOT / ".m6_check"
    work.mkdir(parents=True, exist_ok=True)
    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["runtime"]["cache"] = {"enabled": False, "dir": "../.m6_check/probe_cache"}
    cfg_path = work / "field_probe.config.json"
    cfg_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = infer.run(args.input, args.artifacts, args.pred, str(cfg_path))
    payload = result.get("metrics", result) if isinstance(result, dict) else {}

    inventory = {
        "tasks": payload.get("all"),
        "fields": {
            k: {"count": v, "readability": dict(READABILITY[k])}
            for k, v in sorted(FIELDS.items())
        },
        "fields_by_rule": {k: sorted(v) for k, v in sorted(_mat.items())},
    }
    Path(args.out).write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"任务 {inventory['tasks']} 个，产出字段 {len(FIELDS)} 种")
    for field, count in FIELDS.most_common(15):
        print(f"  {field:<34} {count:>4}  {dict(READABILITY[field])}")
    print(f"→ {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
