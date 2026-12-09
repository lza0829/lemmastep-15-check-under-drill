# -*- coding: utf-8 -*-
"""导出摘要是否与门槛同快照。

摘要通过 = 本快照门槛全绿；不得只凭偷渡为 0 谎绿。
"""
from __future__ import annotations

from typing import Any


def 摘要是否通过(scan: dict[str, Any], gates: dict[str, Any]) -> bool | None:
    if not gates:
        return None
    return all(bool(g.get("通过")) for g in gates.values())


def 备注行(scan: dict[str, Any], window: dict[str, Any] | None = None) -> list[str]:
    rows: list[str] = []
    if scan.get("异常条目"):
        rows.append("异常条目：" + "、".join(str(x) for x in scan["异常条目"]))
    if window:
        rows.append(
            "窗内旁路扫描：{n} 次 · 成功 {m} 次 · 窗外补扫 {k} 次 · 窗 {a} → {b}".format(
                n=window.get("窗内旁路扫描数", 0),
                m=window.get("窗内旁路成功数", 0),
                k=window.get("窗外扫描数", 0),
                a=window.get("窗起时间戳"),
                b=window.get("窗止时间戳"),
            )
        )
        for note in window.get("结论冲突") or []:
            rows.append("叠压红态：" + str(note))
    return rows
