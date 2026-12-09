"""M4-① acceptance: dependency graph, selective rebuild, rollback to the same hash.

Sequence, all inside .m4_check/ (the repo specs are never edited):

  v1  full build
  v2  build against v1 --previous, with B001 3.0's threshold edited in a *copy*
      of specs -> only rule:B001@3.0 may be rebuilt, everything else reused
  v3  build against v2 --previous, with the original specs back -> B001 rebuilt
      again and the whole tree must hash back to v1 (+ rollback pointer check)

Assertions (03 §M4 exit):
  * rebuilt set is exactly the reverse closure of the changed nodes (no more, no less)
  * at least one rule rebuilt and at least one reused in the same build
  * reused entries keep their original sha256
  * rollback restores the original artifact digest
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import artifacts, dependency  # noqa: E402
from core.official import artifact_hash  # noqa: E402

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
WORK = ROOT / ".m4_check"
RULES = WORK / "all_rules.jsonl"
RULES_SRC = [data_pack() / "01_规则包" / "基础规则版本.jsonl",
             data_pack() / "01_规则包" / "进阶规则60条.jsonl"]

CASE = []
FAILS = []


def check(name, ok, detail=""):
    CASE.append(bool(ok))
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def run_build(rules, config, out, previous=None):
    args = [PY, "app.py", "build", "--rules", str(rules), "--config", str(config), "--out", str(out)]
    if previous:
        args += ["--previous", str(previous)]
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"build failed: {proc.stdout}\n{proc.stderr}")
    return json.loads(proc.stdout)


def write_config(path, specs_dir):
    """Config must sit beside configs/policy: the loader rejects absolute policy paths."""
    config = json.loads((ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
    config["specs_dir"] = str(specs_dir)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    WORK.mkdir(exist_ok=True)
    RULES.write_text(
        RULES_SRC[0].read_text(encoding="utf-8").rstrip() + "\n"
        + RULES_SRC[1].read_text(encoding="utf-8"), encoding="utf-8")
    for name in ("v1", "v2", "v3"):
        shutil.rmtree(WORK / name, ignore_errors=True)

    # --- v1: full build ----------------------------------------------------
    v1 = run_build(RULES, ROOT / "configs" / "config.json", WORK / "v1")
    check("v1 full build", v1["counts"]["built"] == 62 and v1["counts"]["compiled"] == 62,
          str(v1["counts"]))
    graph = json.loads((WORK / "v1" / "dependency_graph.json").read_text(encoding="utf-8"))
    check("dependency graph published", len(graph["nodes"]) > 60 and len(graph["edges"]) > 60,
          f"nodes={len(graph['nodes'])} edges={len(graph['edges'])}")
    pointer = json.loads((WORK / "v1" / "active_pointer.json").read_text(encoding="utf-8"))
    check("active pointer has every entry", len(pointer["entries"]) == 62,
          str(len(pointer["entries"])))

    # --- specs copy with one threshold edited ------------------------------
    specs_v2 = WORK / "specs_v2"
    shutil.rmtree(specs_v2, ignore_errors=True)
    shutil.copytree(ROOT / "specs", specs_v2)
    b001 = specs_v2 / "B001" / "3.0.rulespec.json"
    spec = json.loads(b001.read_text(encoding="utf-8"))
    touched = False
    for check_obj in spec["checks"]:
        if check_obj.get("threshold_mm") == 100:
            check_obj["threshold_mm"] = 90
            touched = True
    if not touched:
        raise SystemExit("B001 3.0 has no threshold_mm=100 to edit")
    b001.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    config_v2 = ROOT / "configs" / "m4_v2.config.json"
    write_config(config_v2, specs_v2)

    # --- v2: incremental build -------------------------------------------
    v2 = run_build(RULES, config_v2, WORK / "v2", previous=WORK / "v1")
    report_v2 = json.loads((WORK / "v2" / "build_report.json").read_text(encoding="utf-8"))
    inc = report_v2["incremental"]
    expected_changed = ["rule:B001@3.0"]
    check("impact list is exactly the closure", inc["changed_nodes"] == expected_changed,
          str(inc["changed_nodes"]))
    check("affected rules equal closure", inc["affected_rules"] == expected_changed,
          str(inc["affected_rules"]))
    check("one rule rebuilt", inc["rebuilt"] == expected_changed, str(inc["rebuilt"]))
    check("at least one rule reused", len(inc["reused"]) >= 1, f"reused={len(inc['reused'])}")

    v1_entries = {artifacts.entry_key(e["rule_id"], e["rule_version"]): e
                  for e in json.loads((WORK / "v1" / artifacts.MANIFEST_NAME).read_text(encoding="utf-8"))["entries"]}
    v2_entries = {artifacts.entry_key(e["rule_id"], e["rule_version"]): e
                  for e in json.loads((WORK / "v2" / artifacts.MANIFEST_NAME).read_text(encoding="utf-8"))["entries"]}
    same_sha = [key for key, entry in v2_entries.items()
                if key != "B001@3.0" and entry["sha256"] == v1_entries[key]["sha256"]]
    check("reused rules keep their hash", len(same_sha) == len(v2_entries) - 1,
          f"{len(same_sha)}/{len(v2_entries) - 1}")
    check("rebuilt rule changed its hash",
          v2_entries["B001@3.0"]["sha256"] != v1_entries["B001@3.0"]["sha256"],
          f"{v1_entries['B001@3.0']['sha256'][:10]} -> {v2_entries['B001@3.0']['sha256'][:10]}")

    # --- v3: rollback by pristine specs ----------------------------------
    v3 = run_build(RULES, ROOT / "configs" / "config.json", WORK / "v3", previous=WORK / "v2")
    report_v3 = json.loads((WORK / "v3" / "build_report.json").read_text(encoding="utf-8"))
    check("rollback rebuilds only the drifted rule",
          report_v3["incremental"]["rebuilt"] == ["rule:B001@3.0"],
          str(report_v3["incremental"]["rebuilt"]))

    def identity(build_dir):
        """Version identity: per-rule hashes + engine + graph. build_report.json is
        run metadata (it records who was rebuilt), not part of the artifact."""
        manifest = json.loads((build_dir / artifacts.MANIFEST_NAME).read_text(encoding="utf-8"))
        graph = json.loads((build_dir / "dependency_graph.json").read_text(encoding="utf-8"))
        return artifact_hash.digest_obj({
            "entries": [[e["rule_id"], e["rule_version"], e["sha256"], e["compiled"]]
                        for e in manifest["entries"]],
            "engine": manifest["engine"]["sha256"],
            "graph": dependency.graph_digest(graph),
        })

    check("rollback restores the original version identity",
          identity(WORK / "v1") == identity(WORK / "v3"),
          f"{identity(WORK / 'v1')[:12]} vs {identity(WORK / 'v3')[:12]}")
    pointer_v1 = json.loads((WORK / "v1" / "active_pointer.json").read_text(encoding="utf-8"))
    pointer_v3 = json.loads((WORK / "v3" / "active_pointer.json").read_text(encoding="utf-8"))
    check("pointer hash restored", [e["sha256"] for e in pointer_v1["entries"]]
          == [e["sha256"] for e in pointer_v3["entries"]],
          f"{len(pointer_v1['entries'])} entries compared")
    check("pointer graph digest restored",
          pointer_v1["graph_digest"] == pointer_v3["graph_digest"],
          pointer_v1["graph_digest"][:12])

    # --- code-change closure: touching an extractor fans out correctly ----
    graph_v3 = json.loads((WORK / "v3" / "dependency_graph.json").read_text(encoding="utf-8"))
    closure = dependency.affected_rules(graph_v3, ["module:extractors:shape_v1"])
    shape_direct = {src for src, dst, _kind in graph_v3["edges"]
                    if dst in {"extract:shape_v1", "check:shape_check"}}
    check("code change closure hits the shape rules", bool(closure), f"closure={closure}")
    check("code change closure is the graph, not a list",
          set(closure) == shape_direct, f"{sorted(set(closure) ^ shape_direct)}")
    matrix_rules = {src for src, dst, _kind in graph_v3["edges"]
                    if dst in {"extract:matrix_v1", "check:matrix_v1"}} - shape_direct
    check("code change closure does not over-reach",
          not (matrix_rules & set(closure)), f"leak={sorted(matrix_rules & set(closure))}")
    print(f"shape_v1 closure: {len(closure)} rules (e.g. {closure[:4]})")

    print(json.dumps({"cases": len(CASE), "passed": sum(CASE), "failed": len(FAILS)}, ensure_ascii=False))
    for fail in FAILS:
        print("FAIL " + fail)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
