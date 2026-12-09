"""Prove the official protocol code is reused verbatim, not re-implemented.

Compares every vendored file against the organizer pack when it is present, and
against the frozen sha256 baseline otherwise (clean environment / CI). Exits 1 on
any drift.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

from _paths import data_pack_optional

ROOT = Path(__file__).resolve().parent.parent

# 资料包在则逐字节比对；不在则退化为冻结 sha256 基线（干净环境 / CI 可跑）
DEFAULT_PACK = Path(os.environ.get("O2_PACK") or data_pack_optional() or "__no_pack__")

# repo-relative path -> (pack-relative path, expected sha256)
VENDORED = {
    "core/contracts.py": ("02_协议与评分/校验工具/contracts.py",
                          "125a3e2df13ff35984e2ef1bb48e8210b32069692366bf691e65f17c5866d391"),
    "core/artifact_hash.py": ("02_协议与评分/校验工具/artifact_hash.py",
                              "cd2d7b1a3671582a2cc48b2e1e6eeaa2b3977349ecaf36c92433775b52330b18"),
    "core/normalization.py": ("02_协议与评分/校验工具/normalization.py",
                              "0c17dbc7d73fdc0e8c7520273dcbd71940594690c2c0109c76ec8c9bc339e220"),
    "core/quality.py": ("02_协议与评分/校验工具/quality.py",
                        "8b55e99f32ac8c47952dbdcf3ecdad5c10b3f3ee2808f562e563089470ceeba4"),
    "plugins/plugin_runner.py": ("04_最小对接样例/plugin_runner.py",
                                 "6bc9ff55d4a1f4be1ba2f26b89359e795872b51545ac33089a35f9cd91fee85f"),
    "schemas/input.schema.json": ("02_协议与评分/input.schema.json",
                                  "eff205634e4da705885039c1f79ff470af853cfbce48026c3be26148f928e628"),
    "schemas/output.schema.json": ("02_协议与评分/output.schema.json",
                                   "993cbfcdbf813ff00bb2b4b2ba2940a4addd62bbd77abddfc5e25e417941e19b"),
    "schemas/annotation.schema.json": ("02_协议与评分/annotation.schema.json",
                                       "e4e30bdb18e97934cf55fd59fbccd14ed34a0de729b76a7297f2efd0f7b182e0"),
    "schemas/annotation_task.schema.json": ("02_协议与评分/annotation_task.schema.json",
                                            "0f9e9ba5dbd0cf6bcd70ae14aba144431a629892d067c0b291b9bd48f3fbdaa2"),
    "schemas/feedback.schema.json": ("02_协议与评分/feedback.schema.json",
                                     "ff2f891c83868fed34c5dcd41e3be89b24f67211ea442b36b16e899769431385"),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    pack = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PACK
    pack_available = pack.is_dir()
    problems = []
    results = []
    for rel, (pack_rel, expected) in VENDORED.items():
        repo_file = ROOT / rel
        if not repo_file.exists():
            problems.append(f"missing {rel}")
            continue
        actual = sha256(repo_file)
        status = "match" if actual == expected else "DRIFT"
        if actual != expected:
            problems.append(f"{rel}: {actual} != {expected}")
        if pack_available:
            source = pack / pack_rel
            if not source.exists():
                problems.append(f"pack file missing: {pack_rel}")
            elif sha256(source) != actual:
                status = "DRIFT_VS_PACK"
                problems.append(f"{rel}: differs from live pack {pack_rel}")
        results.append({"path": rel, "sha256": actual, "status": status})

    print(json.dumps({
        "ok": not problems,
        "pack_dir": str(pack),
        "pack_available": pack_available,
        "files": results,
        "problems": problems,
    }, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
