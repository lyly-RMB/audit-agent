"""Check registry.

`parts.py` holds the B001-era parts; `parts_m3.py` adds the rest of the 35-part
vocabulary. Both are registered into one table so the linter and the decider see
a single namespace.
"""

from .parts import PARTS, PARTS_VERSION, Context, Result, run_part  # noqa: F401
from .parts_m3 import M3_PARTS  # noqa: F401
from .view import EvidenceView  # noqa: F401

PARTS.update(M3_PARTS)
