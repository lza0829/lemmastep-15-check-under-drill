# -*- coding: utf-8 -*-
"""演练与扫描并发窗。

整批演练持互斥世代时，演练线程自身照常扫描；**其它线程**也允许旁路单次扫描，
旁路结果独立记账，不得毒化演练回执或抬高进程异常。
每次扫描持有「票据」（世代、演练中、演练线程、纳秒时间戳），据此可区分
窗内扫描与窗口外补扫描。
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

_lock = threading.RLock()

_drill_generation = 0
_drill_active = False
# 并发的整批演练可能各自持有不同世代；所有活跃演练线程都算「演练线程」
_drill_owners: set[int] = set()
_owner_gen: dict[int, int] = {}
_windows: list[dict[str, Any]] = []
_scans: list[dict[str, Any]] = []
_MAX_KEEP = 4000
_side_bypass = True  # 已接线：演练窗内允许异线程旁路扫描

# 演练开始前给旁路探测留出的重叠窗口（毫秒）
_WINDOW_MS = 1000.0


def _stamp_ns(ns: int) -> str:
    sec, frac = divmod(ns, 1_000_000_000)
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(sec)) + f".{frac // 1000:06d}"


def 时间戳(ns: int | None = None) -> str:
    """毫秒级时间戳；红绿导出与多轮记录须可区分先后。"""
    return _stamp_ns(time.time_ns() if ns is None else ns)


def 演练世代() -> int:
    with _lock:
        return _drill_generation


def 演练进行中() -> bool:
    with _lock:
        return _drill_active


def 允许旁路扫描() -> bool:
    """演练进行中允许其它线程单次扫描；旁路不持演练互斥。"""
    return _side_bypass


def 当前票据() -> dict[str, Any]:
    """扫描开始时的并发现场：供记账区分窗内/演练线程/窗外。"""
    me = threading.get_ident()
    with _lock:
        active = _drill_active
        owner = me in _drill_owners
        # 演练线程归属自己的世代；旁路线程归属当前（最新）世代
        gen = _owner_gen.get(me, _drill_generation) if owner else _drill_generation
        start_ns = time.time_ns()
    return {
        "世代": gen,
        "演练中": active,
        "演练线程": owner,
        "开始纳秒": start_ns,
        "开始时间戳": _stamp_ns(start_ns),
    }


def 扫描前哨() -> dict[str, Any]:
    """扫描入口，返回本票。

    演练中且调用线程不是演练所有者时：允许旁路即放行（独立记账），
    否则抛错（保持旧底座的可观测红态）。
    """
    ticket = 当前票据()
    if ticket["演练中"] and not ticket["演练线程"] and not 允许旁路扫描():
        raise RuntimeError("演练互斥世代内异线程扫描被拒（并发窗未开旁路）")
    return ticket


def 记录扫描(
    ticket: dict[str, Any] | None,
    *,
    结果: str,
    耗时毫秒: float,
    动作: str = "整包扫描",
    成功: bool = True,
    异常: str | None = None,
) -> dict[str, Any]:
    """记录一次扫描；按开始纳秒归入所属演练窗。"""
    end_ns = time.time_ns()
    rec: dict[str, Any] = {
        "动作": 动作,
        "世代": (ticket or {}).get("世代"),
        "演练线程": bool((ticket or {}).get("演练线程")),
        "开始纳秒": (ticket or {}).get("开始纳秒", end_ns),
        "开始时间戳": (ticket or {}).get("开始时间戳", _stamp_ns(end_ns)),
        "结束时间戳": _stamp_ns(end_ns),
        "耗时毫秒": round(float(耗时毫秒), 2),
        "结果": 结果,
        "成功": bool(成功),
        "异常": 异常,
    }
    with _lock:
        _scans.append(rec)
        if len(_scans) > _MAX_KEEP:
            del _scans[: len(_scans) - _MAX_KEEP]
    return rec


@contextmanager
def 演练互斥(重叠毫秒: float | None = None) -> Iterator[int]:
    global _drill_generation, _drill_active
    me = threading.get_ident()
    with _lock:
        _drill_generation += 1
        _drill_active = True
        _drill_owners.add(me)
        gen = _drill_generation
        _owner_gen[me] = gen
        start_ns = time.time_ns()
        win = {
            "世代": gen,
            "窗起纳秒": start_ns,
            "窗起时间戳": _stamp_ns(start_ns),
            "窗止纳秒": None,
            "窗止时间戳": None,
        }
        _windows.append(win)
        if len(_windows) > 200:
            del _windows[: len(_windows) - 200]
    try:
        # 给异线程旁路探测留出重叠窗口；这不是串行化替代品
        time.sleep((_WINDOW_MS if 重叠毫秒 is None else 重叠毫秒) / 1000.0)
        yield gen
    finally:
        with _lock:
            win["窗止纳秒"] = time.time_ns()
            win["窗止时间戳"] = _stamp_ns(win["窗止纳秒"])
            _drill_owners.discard(me)
            _owner_gen.pop(me, None)
            if not _drill_owners:
                _drill_active = False


def 窗报告(世代: int | None = None) -> dict[str, Any]:
    """最近一次（或指定世代）演练窗的扫描记账。

    窗内判定按扫描**开始**的纳秒落在窗起/窗止之间：
    整批返回后再补的扫描开始晚于窗止 → 只进「窗外」，不算窗内。
    """
    with _lock:
        wins = list(_windows)
        scans = list(_scans)
    win = None
    if 世代 is not None:
        win = next((w for w in reversed(wins) if w["世代"] == 世代), None)
    elif wins:
        win = wins[-1]
    if not win or win.get("窗止纳秒") is None:
        return {
            "世代": (win or {}).get("世代"),
            "窗止": None,
            "窗内旁路扫描数": 0,
            "窗内旁路成功数": 0,
            "窗内演练扫描数": 0,
            "窗外扫描数": 0,
            "记录": [],
        }

    start, end = int(win["窗起纳秒"]), int(win["窗止纳秒"])
    gen = win["世代"]
    # 只认本世代票：并发整批时另一世代的扫描即使落在时间区间，也不得记入本窗
    inside = [r for r in scans if r.get("世代") == gen and start <= int(r["开始纳秒"]) <= end]
    side = [r for r in inside if not r["演练线程"]]
    drill = [r for r in inside if r["演练线程"]]
    after = [r for r in scans if r.get("世代") == gen and int(r["开始纳秒"]) > end]
    side_ok = [r for r in side if r["成功"]]
    # 结论打架：窗内旁路扫描与演练扫描结论不一致，或旁路扫描失败（毒化）
    conflicts: list[str] = []
    failed_side = [r for r in side if not r["成功"]]
    for r in failed_side:
        conflicts.append(
            f"窗内旁路扫描失败@{r.get('开始时间戳')}:{r.get('异常') or r.get('结果')}"
        )
    if side and drill:
        drill_ok = all(r["成功"] for r in drill)
        side_ok_all = all(r["成功"] for r in side)
        if drill_ok != side_ok_all:
            conflicts.append(f"演练结论与窗内扫描打架:演练{'过' if drill_ok else '未过'}")
    return {
        "世代": win["世代"],
        "窗起时间戳": win["窗起时间戳"],
        "窗止时间戳": win["窗止时间戳"],
        "窗止": win["窗止时间戳"],
        "窗起纳秒": start,
        "窗止纳秒": end,
        "窗内旁路扫描数": len(side),
        "窗内旁路成功数": len(side_ok),
        "窗内演练扫描数": len(drill),
        "窗外扫描数": len(after),
        "窗内旁路成功率": round(len(side_ok) / len(side), 4) if side else 0.0,
        "结论冲突": conflicts,
        "记录": (side + drill)[-200:],
        "窗内旁路记录": side[-100:],
        "窗外记录": after[-100:],
    }
