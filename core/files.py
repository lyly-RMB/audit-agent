"""Strict file I/O helpers shared by every command.

All JSON reading goes through the official `contracts.strict_loads`
(duplicate keys and NaN/Infinity are rejected), and every written JSON file is
UTF-8, `ensure_ascii=False`, `allow_nan=False` so the artifacts stay byte stable.
"""

import json
import os
import re
import shutil
import stat
from pathlib import Path

from .official import contracts

ROOT = Path(__file__).resolve().parent.parent
DRIVE_RE = re.compile(r"^[A-Za-z]+:")


class PathSafetyError(ValueError):
    """Raised when an input path escapes the allowed directory."""


def read_json(path, missing_ok=False) -> dict:
    p = Path(path)
    if not p.exists():
        if missing_ok:
            return {}
        raise contracts.ContractError(f"Required file missing: {p}")
    data = contracts.regular_bytes(p)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise contracts.ContractError(f"{p.name}: JSON must be UTF-8") from exc
    return contracts.strict_loads(text)


def read_rows(path, missing_ok=False) -> list:
    """JSONL rows via the official row reader (size/line/record limits enforced)."""
    return contracts.read_rows(path, missing_ok=missing_ok)


def _dump_json(obj, indent=None) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=indent,
                      separators=(",", ":") if indent is None else None,
                      allow_nan=False)


def write_json(path, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_dump_json(obj, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(_dump_json(row) + "\n" for row in rows)
    p.write_text(text, encoding="utf-8")


def safe_relative(rel) -> bool:
    """Public contract: no absolute path, no `..`, no backslash, no drive letter."""
    return contracts.safe_relative(rel)


def materials_root(input_path) -> Path:
    """Where `relative_path` is resolved from.

    Defaults to the JSONL's own directory (the official layout). `O2_MATERIALS_DIR`
    exists only so filtered dev subsets keep pointing at the untouched official
    assets tree; evaluation never needs it.
    """
    override = os.environ.get("O2_MATERIALS_DIR")
    if override:
        return Path(override).resolve()
    return Path(input_path).resolve().parent


def resolve_material(base_dir, rel) -> Path:
    """Resolve a task `relative_path` against the JSONL directory, refusing escapes.

    Rejects absolute paths, drive letters, `..`, backslashes and symlinks, then
    re-checks containment after resolution.
    """
    if not safe_relative(rel):
        raise PathSafetyError(f"unsafe relative_path: {rel!r}")
    base = Path(base_dir).resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base):
        raise PathSafetyError(f"relative_path escapes input directory: {rel!r}")
    if target.is_symlink():
        raise PathSafetyError(f"symlink material is not accepted: {rel!r}")
    return target


def is_regular_file(path) -> bool:
    p = Path(path)
    if p.is_symlink():
        return False
    try:
        return stat.S_ISREG(p.stat().st_mode)
    except OSError:
        return False


def ensure_new_dir(path) -> Path:
    p = Path(path)
    if p.exists():
        raise contracts.ContractError(f"Output directory already exists: {p}")
    p.mkdir(parents=True)
    return p


def prepare_owned_dir(path, marker=".o2build") -> Path:
    """Create or reset a build directory that this project owns.

    Refuses to delete a non-empty directory that lacks our marker so a typo in
    `--out` can never wipe unrelated user data.
    """
    p = Path(path)
    if p.exists():
        if not p.is_dir():
            raise contracts.ContractError(f"Output path is not a directory: {p}")
        entries = list(p.iterdir())
        if entries and not (p / marker).exists():
            raise contracts.ContractError(
                f"Refusing to reset non-owned directory (missing {marker}): {p}")
        for child in entries:
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        p.mkdir(parents=True)
    (p / marker).write_text("o2-audit-agent build root\n", encoding="utf-8")
    return p
