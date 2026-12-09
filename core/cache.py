"""Version-scoped evidence bundles + shared perception cache.

Two levels, on purpose:

* **facts cache** (`perception/ocr/...`): keyed by image sha + extractor version.
  Rule versions are absent because OCR facts are identical facts; the 90 mm
  contrast case must share them (02 §5.3 note).
* **unit bundle** (here): keyed by rule_id + rule_version + artifact_version +
  spec digest + material file hashes. This is the cache B-BUILD-03 talks about:
  a bundle produced under 3.0 is never reused as 3.1.

Bundles store facts only. The verdict is always recomputed by the pure decider
(02 §5.3: "判定不缓存").
"""

import hashlib
from pathlib import Path

from core import files
from core.capabilities import PERCEPTION_VERSION
from core.evidence import EvidenceItem, EvidenceStore
from core.official import artifact_hash

BUNDLE_VERSION = "bundle-1.0"


def materials_fingerprint(task, materials_dir) -> str:
    parts = []
    for material in task["materials"]:
        path = Path(materials_dir) / material["relative_path"]
        digest = ""
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            digest = "missing"
        parts.append(f"{material['material_id']}:{material['page_index']}:{digest}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def bundle_key(task, spec_digest: str, artifact_version: str, materials_dir) -> str:
    seed = "|".join([
        BUNDLE_VERSION, PERCEPTION_VERSION, task["audit_unit_id"], task["rule_id"],
        task["rule_version"], artifact_version, spec_digest,
        materials_fingerprint(task, materials_dir),
        artifact_hash.digest_obj(task.get("metadata") or {}),
        task.get("review_date", ""),
    ])
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def bundle_path(cache_dir, key: str) -> Path:
    return Path(cache_dir) / "units" / key[:2] / f"{key}.json"


def load_bundle(cache_dir, key: str):
    path = bundle_path(cache_dir, key)
    if not path.exists():
        return None
    data = files.read_json(path)
    if data.get("bundle_version") != BUNDLE_VERSION:
        return None
    store = EvidenceStore(audit_unit_id=data["audit_unit_id"],
                          materials={k: set(v) for k, v in data["materials"].items()})
    for raw in data["items"]:
        store.add(EvidenceItem.from_dict(raw))
    return store, data.get("trace") or {}


def save_bundle(cache_dir, key: str, store, trace) -> None:
    files.write_json(bundle_path(cache_dir, key), {
        "bundle_version": BUNDLE_VERSION,
        "audit_unit_id": store.audit_unit_id,
        "materials": {mid: sorted(pages) for mid, pages in store.materials.items()},
        "items": store.to_dicts(),
        "trace": trace,
    })
