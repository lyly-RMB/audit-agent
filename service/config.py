"""Config resolution shared by commands (protocol-fixed CLI keeps no --config).

Order: explicit argument -> `O2_CONFIG` env var -> repo `configs/config.json`.
Model *name* and key *variable names* come from config; the key value itself is
never read from config.
"""

import os
from pathlib import Path

from core import files
from core.official import contracts

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "configs" / "config.json"


def resolve(config_path=None) -> Path:
    candidate = config_path or os.environ.get("O2_CONFIG") or str(DEFAULT)
    path = Path(candidate)
    if not path.exists():
        raise contracts.ContractError(f"config file not found: {path}")
    return path


def load(config_path=None) -> dict:
    return files.read_json(resolve(config_path))


def cache_dir(config: dict, config_path) -> Path:
    runtime = config.get("runtime") or {}
    cache_cfg = runtime.get("cache") or {}
    if not cache_cfg.get("enabled"):
        return None
    path = (Path(config_path).resolve().parent / cache_cfg.get("dir", "../.cache")).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path
