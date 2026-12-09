# -*- coding: utf-8 -*-
"""对读栏与卡点台/导出同票。

三通道须同世代；同一次扫描快照驱动台/对读/导出。
"""
from __future__ import annotations

import threading
from typing import Any

_lock = threading.RLock()
_通道世代: dict[str, int] = {"卡点台": 1, "对读栏": 1, "导出": 1}


def 通道世代() -> dict[str, int]:
    with _lock:
        return dict(_通道世代)


def 拨同票(世代: int = 1) -> None:
    """把三通道拨到同一世代（每次成票扫描调用一次）。"""
    with _lock:
        for k in list(_通道世代):
            _通道世代[k] = int(世代)


def 同票校验(scan: dict[str, Any]) -> list[str]:
    with _lock:
        gens = set(_通道世代.values())
        snapshot = dict(_通道世代)
    if len(gens) > 1:
        return [f"台对读导出世代撕裂:{snapshot}"]
    stamped = scan.get("对读世代")
    if stamped is not None and int(stamped) not in gens:
        return [f"快照世代与通道不一致:{stamped} vs {sorted(gens)}"]
    # 已同世代时，再核对快照非空
    if not (scan.get("条目") or []):
        return ["同票快照空"]
    return []


def 快照指纹(scan: dict[str, Any]) -> str:
    rows = scan.get("条目") or []
    parts = [f"{r.get('标题')}={r.get('状态')}" for r in rows]
    return "|".join(parts)
