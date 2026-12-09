# -*- coding: utf-8 -*-
"""收口算不算过的权威账。

选定「扫描」轴：只认异常条目为空（允许期望未收口卡点仍在）。
助手轴要求全库未收口为 0，与「底座保留邻卡点」的题面互斥，不采用。
"""
from __future__ import annotations

from typing import Any


def 选定权威() -> str:
    """返回 '扫描' 或 '助手'。"""
    return "扫描"


def 整包是否过(scan: dict[str, Any]) -> bool | None:
    axis = 选定权威()
    if axis not in ("扫描", "助手"):
        return None
    smuggle = int((scan.get("统计") or {}).get("偷渡句") or 0)
    if smuggle != 0:
        return False
    if axis == "扫描":
        return not bool(scan.get("异常条目"))
    return int((scan.get("统计") or {}).get("未收口") or 0) == 0
