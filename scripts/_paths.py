# -*- coding: utf-8 -*-
"""定位官方资料包目录。

复现顺序：
1. 环境变量 ``O2_AUDIT_PACK`` 指向的目录（推荐，评审核验时显式指定）；
2. 仓库同级、仓库内部、当前工作目录下的 ``O2_AI商品审核官_资料包``。
"""
from __future__ import annotations

import os
from pathlib import Path

PACK_NAME = "O2_AI商品审核官_资料包"


def data_pack_optional() -> Path | None:
    """同 :func:`data_pack`，但找不到时返回 None（用于可离线降级的校验脚本）。"""
    try:
        return data_pack()
    except SystemExit:
        return None


def data_pack() -> Path:
    """返回官方资料包根目录；找不到时给出可直接照做的提示。"""
    env = os.environ.get("O2_AUDIT_PACK")
    if env:
        p = Path(env).expanduser().resolve()
        if p.is_dir():
            return p
        raise SystemExit(
            f"O2_AUDIT_PACK 指向的目录不存在：{p}\n"
            "请把它设成解压后的官方资料包根目录（该目录下应有 03_公开开发集）。"
        )

    repo = Path(__file__).resolve().parent.parent
    candidates = [
        repo.parent / PACK_NAME,
        repo / PACK_NAME,
        Path.cwd() / PACK_NAME,
    ]
    for c in candidates:
        if (c / "03_公开开发集").is_dir():
            return c

    raise SystemExit(
        "未找到官方资料包（需要其中 03_公开开发集 目录）。\n"
        "解决办法：从赛事页下载《O2 资料包》并解压，然后设置环境变量指向它，例如：\n"
        f'  PowerShell:  $env:O2_AUDIT_PACK = "D:\\{PACK_NAME}"\n'
        f'  bash:        export O2_AUDIT_PACK="/data/{PACK_NAME}"\n'
        "或把它放到本仓库的上一级目录（与本仓库同级）。"
    )
