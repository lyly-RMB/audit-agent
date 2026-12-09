"""Build directory contract: manifest layout, entry lookup, integrity checks.

Entry paths are relative to the build root and never point at the root itself
(no self-reference). Digests are computed with the official `artifact_hash.py`:
relative path -> file sha256 dict -> canonical JSON -> sha256.
"""

from pathlib import Path

from . import files
from .official import artifact_hash

MANIFEST_NAME = "artifact_manifest.json"
MANIFEST_SCHEMA = "artifact-manifest-1.0"


class ArtifactError(ValueError):
    pass


def entry_key(rule_id: str, rule_version: str) -> str:
    return f"{rule_id}@{rule_version}"


def build_manifest(entries: list, engine: dict, spec_version: str = "v1") -> dict:
    return {
        "manifest_schema": MANIFEST_SCHEMA,
        "protocol_version": "1.3.1",
        "generator_spec": spec_version,
        "engine": engine,
        "entries": entries,
    }


def read_manifest(build_dir) -> dict:
    path = Path(build_dir) / MANIFEST_NAME
    if not path.exists():
        raise ArtifactError(f"artifact manifest missing: {path}")
    manifest = files.read_json(path)
    if not isinstance(manifest.get("entries"), list):
        raise ArtifactError("manifest.entries must be an array")
    return manifest


def index_entries(manifest: dict) -> dict:
    index = {}
    for entry in manifest.get("entries", []):
        key = entry_key(entry["rule_id"], entry["rule_version"])
        if key in index:
            raise ArtifactError(f"manifest duplicates {key}")
        index[key] = entry
    return index


def entry_for(manifest: dict, rule_id: str, rule_version: str):
    for entry in manifest.get("entries", []):
        if entry.get("rule_id") == rule_id and entry.get("rule_version") == rule_version:
            return entry
    return None


def payload_digest(build_dir) -> str:
    """Canonical digest of the whole deterministic build directory."""
    return artifact_hash.path_digest(build_dir)


def load_rule_spec(build_dir, rule_id: str, rule_version: str):
    """Return (RuleSpec, spec_digest, artifact_version) or None if not compiled."""
    from core import files, rulespec
    rule_dir = Path(build_dir) / "rules" / rule_id / rule_version
    spec_path = rule_dir / "rulespec.json"
    if not spec_path.exists():
        return None
    spec = rulespec.load(spec_path)
    meta = files.read_json(rule_dir / "meta.json", missing_ok=True)
    return spec, meta.get("spec_digest", spec.digest()), meta.get("artifact_version")


def verify_manifest(build_dir) -> list:
    """Recompute every entry digest; returns a list of problems."""
    problems = []
    build = Path(build_dir)
    manifest = read_manifest(build)
    entries = manifest.get("entries", [])
    seen = set()
    for entry in entries:
        for key in ("rule_id", "rule_version", "artifact_version", "path", "sha256"):
            if not isinstance(entry.get(key), str) or not entry[key]:
                problems.append(f"entry missing {key}: {entry!r}")
                continue
        key = entry_key(entry.get("rule_id", ""), entry.get("rule_version", ""))
        if key in seen:
            problems.append(f"duplicate entry: {key}")
        seen.add(key)
        rel = entry.get("path", "")
        if not rel or rel in (".", MANIFEST_NAME):
            problems.append(f"entry path must point below the root: {rel!r}")
            continue
        target = build / rel
        if not target.exists():
            problems.append(f"entry path missing on disk: {rel}")
            continue
        actual = artifact_hash.path_digest(target)
        if actual != entry.get("sha256"):
            problems.append(f"sha256 mismatch for {rel}: {actual} != {entry.get('sha256')}")
    engine = manifest.get("engine") or {}
    if engine.get("path"):
        target = build / engine["path"]
        if target.exists() and artifact_hash.path_digest(target) != engine.get("sha256"):
            problems.append("engine digest mismatch")
    return problems
