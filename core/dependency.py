"""Dependency graph for selective rebuild (02 §6.2, M4).

Nodes are things whose change can invalidate a compiled rule:

  rule:<RID>@<VER>      the RuleSpec digest — the leaf a rule author edits
  check:<type>          a check part (version from capabilities)
  extract:<name>        an extractor
  norm:<name> / date:<name>
  module:<path>         the source file that implements a group of parts/extractors

Edges point from a node to the things it depends on. Therefore a change set is
propagated *backwards*: anything that (transitively) depends on a changed node is
affected. The affected-rule set is exactly the reverse closure of the change set,
never a hand-maintained list.

Implementation nodes carry the file's sha256, so editing code without bumping a
version still invalidates the rules that use it — the graph is the source of truth,
not the version string.
"""

import hashlib
from pathlib import Path

from core import capabilities
from core.checks import PARTS
from core.checks.parts_m3 import M3_PARTS

ROOT = Path(__file__).resolve().parent.parent

# Which source file implements which parts / extractors. A part lives in exactly
# one module, so a module hash change fans out to every part declared there.
MODULES = {
    "module:checks:parts": ["core/checks/parts.py", "core/checks/__init__.py",
                            "core/checks/view.py"],
    "module:checks:parts_m3": ["core/checks/parts_m3.py"],
    "module:perception": ["core/perception/fields.py", "core/perception/ocr.py",
                          "core/perception/rects.py", "core/perception/image.py"],
    "module:rulespec": ["core/rulespec.py"],
    "module:decider": ["core/decider.py", "core/evidence.py", "core/normalizers.py"],
} 
MODULE_FOR_PART = {**{name: "module:checks:parts" for name in PARTS},
                   **{name: "module:checks:parts_m3" for name in M3_PARTS}}
MODULE_FOR_EXTRACTOR = {
    name: f"module:extractors:{name}" for name in capabilities.EXTRACTORS}
for _name in capabilities.EXTRACTORS:
    MODULES[f"module:extractors:{_name}"] = [f"core/extractors/{_name}.py"]


def file_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def module_hash(paths: list) -> str:
    """One digest per module: sorted (relative path, file sha) pairs."""
    pairs = []
    for rel in sorted(paths):
        path = ROOT / rel
        pairs.append([rel, file_sha(path) if path.exists() else "missing"])
    return artifact_like(pairs)


def artifact_like(obj) -> str:
    import json
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def capability_hash(kind: str, name: str, version: str) -> str:
    return artifact_like([kind, name, version])


def build_graph(rule_entries: list) -> dict:
    """rule_entries: [{rule_id, rule_version, spec_digest|None, checks[], needs[], caps[]}]."""
    nodes, edges = {}, []

    def node(node_id: str, kind: str, sha: str, version=None) -> None:
        nodes[node_id] = {"id": node_id, "kind": kind, "hash": sha, "version": version}

    def edge(src: str, dst: str, kind: str) -> None:
        if [src, dst, kind] not in edges:
            edges.append([src, dst, kind])

    for module_id, paths in MODULES.items():
        node(module_id, "module", module_hash(paths))

    for name, version in capabilities.CHECK_TYPES.items():
        node(f"check:{name}", "check", capability_hash("check", name, version), version)
        module = MODULE_FOR_PART.get(name)
        if module:
            edge(f"check:{name}", module, "implemented_by")
    for name, version in capabilities.EXTRACTORS.items():
        node(f"extract:{name}", "extract", capability_hash("extract", name, version), version)
        edge(f"extract:{name}", MODULE_FOR_EXTRACTOR[name], "implemented_by")
        edge(f"extract:{name}", "module:perception", "reads")
    for name, version in capabilities.NORMALIZERS.items():
        node(f"norm:{name}", "norm", capability_hash("norm", name, version), version)
        edge(f"norm:{name}", "module:decider", "implemented_by")
    for name, version in capabilities.DATE_CAPABILITIES.items():
        node(f"date:{name}", "date", capability_hash("date", name, version), version)
        edge(f"date:{name}", "module:decider", "implemented_by")

    for entry in rule_entries:
        rule_id = f"rule:{entry['rule_id']}@{entry['rule_version']}"
        node(rule_id, "rule", entry.get("spec_digest") or "uncompiled",
             entry["rule_version"])
        for check in entry.get("checks") or []:
            if f"check:{check}" in nodes:
                edge(rule_id, f"check:{check}", "uses")
        for need in entry.get("needs") or []:
            if need in nodes:
                edge(rule_id, need, "needs")
        for cap in entry.get("caps") or []:
            if cap in nodes:
                edge(rule_id, cap, "requires")

    return {"nodes": nodes, "edges": edges}


def reverse_closure(graph: dict, changed_ids: list) -> set:
    """All nodes that transitively depend on any changed node."""
    parents = {}
    for src, dst, _kind in graph["edges"]:
        parents.setdefault(dst, set()).add(src)
    seen, stack = set(), list(changed_ids)
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        stack.extend(parents.get(current, ()))
    return seen


def affected_rules(graph: dict, changed_ids: list) -> list:
    closure = reverse_closure(graph, changed_ids)
    return sorted(node_id for node_id in closure
                  if graph["nodes"].get(node_id, {}).get("kind") == "rule")


def changed_nodes(previous: dict, current: dict) -> list:
    """Node ids whose hash differs, plus nodes that appeared or disappeared."""
    old = previous.get("nodes", {})
    new = current["nodes"]
    changed = []
    for node_id, info in new.items():
        if node_id not in old or old[node_id].get("hash") != info.get("hash"):
            changed.append(node_id)
    for node_id in old:
        if node_id not in new:
            changed.append(node_id)
    return sorted(changed)


def graph_digest(graph: dict) -> str:
    return artifact_like({"nodes": graph["nodes"], "edges": graph["edges"]})
