"""Bridge to the verbatim official protocol modules.

The files `artifact_hash.py`, `contracts.py`, `normalization.py` and `quality.py`
in this directory are byte-identical copies of the organizer pack. They import
each other by top-level module name (`from contracts import *`), so this module
puts their directory on `sys.path` instead of rewriting them.
"""

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import artifact_hash  # noqa: E402
import contracts  # noqa: E402
import normalization  # noqa: E402
import quality  # noqa: E402

__all__ = ["artifact_hash", "contracts", "normalization", "quality"]


def official_hashes() -> dict:
    """sha256 of the vendored official modules, for drift detection."""
    return {name: artifact_hash.digest_bytes(path.read_bytes())
            for name, path in {
                "contracts": _HERE / "contracts.py",
                "artifact_hash": _HERE / "artifact_hash.py",
                "normalization": _HERE / "normalization.py",
                "quality": _HERE / "quality.py",
            }.items()}
