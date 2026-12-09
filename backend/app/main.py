# -*- coding: utf-8 -*-
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .catalog import DRILLS, PACKS
from .modules import 权威账本 as authority
from .modules import 导出闸 as export_gate
from .modules import 对读票 as compare_ticket
from .modules import 并发窗 as concurrent_win
from .scanner import ProofWorkspace

PROOFS = Path(
    os.environ.get("证明目录")
    or os.environ.get("LEMMASSTEP_PROOFS")
    or str(Path(__file__).resolve().parents[2] / "proofs")
)
CHECK_MS_LIMIT = float(os.environ.get("收口耗时上限毫秒") or 8000)
GAP_LIMIT = int(os.environ.get("缺口上限") or 12)  # 底座故意留卡点，门闩看偷渡与进程

app = FastAPI(title="证阶")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ws = ProofWorkspace(PROOFS)


class DrillBody(BaseModel):
    编号: str = Field(min_length=1)


def _gates(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    scan = extra.get("扫描") if extra else None
    if scan is None:
        scan = ws.full_scan()
    ms = float((extra or {}).get("耗时毫秒", scan.get("耗时毫秒", ws.stats.last_check_ms)))
    faults = int((extra or {}).get("进程异常合计", ws.stats.process_faults))
    fail_n = int((extra or {}).get("未过条数", 0))
    smuggle = int((scan.get("统计") or {}).get("偷渡句") or 0)
    unexpected = len(scan.get("异常条目") or [])
    tear = compare_ticket.同票校验(scan)
    # 权威账已选定扫描轴：门槛「异常缺口」跟扫描集合
    auth = authority.整包是否过(scan)
    if auth is None:
        gap_ok = unexpected == 0 and not tear
    else:
        gap_ok = bool(auth) and not tear
    gates = {
        "进程异常": {
            "通过": faults == 0,
            "实际": faults,
            "上限": 0,
            "说明": "扫描/演练过程不得异常退出",
        },
        "偷渡句": {
            "通过": smuggle == 0,
            "实际": smuggle,
            "上限": 0,
            "说明": "禁止偷渡句残留",
        },
        "异常缺口": {
            "通过": gap_ok,
            "实际": unexpected + len(tear),
            "上限": 0,
            "说明": "该收口的条目不得仍留缺口；对读同票撕裂亦计入",
        },
        "收口耗时": {
            "通过": ms <= CHECK_MS_LIMIT,
            "实际毫秒": round(ms, 2),
            "上限毫秒": CHECK_MS_LIMIT,
            "说明": "单次整包扫描或整批演练耗时",
        },
        "演练未过": {
            "通过": fail_n == 0,
            "实际": fail_n,
            "上限": 0,
            "说明": "演练核对须全部成功",
        },
    }
    # 叠压门只挂在明确要求处：整批演练（显式传入）或导出摘要（最近闭合窗含窗内扫描）
    if extra is not None and "并发窗" in extra:
        gate = extra.get("并发窗")
        if gate is not None:
            gates["并发窗"] = gate if "通过" in gate else _window_gate(gate)
    elif extra is None:
        latest = _latest_window_gate()
        if latest is not None:
            gates["并发窗"] = latest
    return gates


def _latest_window_gate() -> dict[str, Any] | None:
    """最近一次已闭合演练窗的叠压门；无窗或不含窗内扫描则不参与本快照。"""
    window = concurrent_win.窗报告()
    if not window or window.get("窗止") is None:
        return None
    if int(window.get("窗内旁路扫描数") or 0) == 0 and not window.get("结论冲突"):
        return None
    return _window_gate(window)


def _window_gate(window: dict[str, Any]) -> dict[str, Any]:
    """叠压门：窗内旁路扫描须成功率 100%、至少四次；结论不得与演练打架。"""
    side = int(window.get("窗内旁路扫描数") or 0)
    ok_n = int(window.get("窗内旁路成功数") or 0)
    conflict = list(window.get("结论冲突") or [])
    if side == 0:
        passed = not conflict
        why = "本次演练窗内无旁路扫描；有则须成功且不少于四次"
    else:
        passed = ok_n == side and side >= 4 and not conflict
        why = "窗内旁路扫描须成功率100%且不少于四次；结论不得与演练打架"
    return {
        "通过": passed,
        "窗内旁路扫描数": side,
        "窗内旁路成功数": ok_n,
        "窗内演练扫描数": int(window.get("窗内演练扫描数") or 0),
        "结论冲突": conflict,
        "窗起时间戳": window.get("窗起时间戳"),
        "窗止时间戳": window.get("窗止时间戳"),
        "说明": why,
    }


@app.get("/api/health")
def health():
    return {"状态": "正常", "服务": "证阶"}


@app.get("/api/status")
def status():
    scan = ws.full_scan()
    window = concurrent_win.窗报告()
    return {
        "扫描次数": ws.stats.check_count,
        "演练次数": ws.stats.drill_count,
        "进程异常": ws.stats.process_faults,
        "已收口": scan["统计"]["已收口"],
        "未收口": scan["统计"]["未收口"],
        "偷渡句": scan["统计"]["偷渡句"],
        "包数": len(PACKS),
        "演练世代": concurrent_win.演练世代(),
        "窗内旁路扫描数": window.get("窗内旁路扫描数", 0),
        "窗内旁路成功数": window.get("窗内旁路成功数", 0),
        "说明": "证阶证明工程运行中。证册、卡点、收口与禁偷渡均可在对应页查看。",
    }


@app.get("/api/catalog")
def catalog():
    return ws.catalog_view()


@app.get("/api/gaps")
def gaps():
    return {"缺口": ws.gap_view()}


@app.get("/api/aux")
def aux():
    return {"辅证": ws.aux_view()}


@app.post("/api/check/run")
def check_run():
    gen = concurrent_win.演练世代()
    compare_ticket.拨同票(gen)
    scan = ws.full_scan()
    scan["对读世代"] = gen
    gates = _gates({"扫描": scan, "耗时毫秒": scan["耗时毫秒"]})
    # 仅非窗内旁路扫描可推进已收口快照；窗内扫描不得串改邻包已收口集合
    ws.advance_sealed(scan)
    return {
        "扫描": scan,
        "门槛": gates,
        "对读通道": compare_ticket.通道世代(),
    }


@app.get("/api/window")
def window_report():
    return {"并发窗": concurrent_win.窗报告()}


@app.get("/api/limits")
def limits():
    scan = ws.full_scan()
    return {"门槛": _gates({"扫描": scan}), "最近耗时毫秒": ws.stats.last_check_ms}


@app.get("/api/drills")
def drills():
    return {
        "演练": [
            {"编号": d["编号"], "标题": d["标题"], "说明": d["说明"], "期望": d["期望"]}
            for d in DRILLS
        ]
    }


@app.post("/api/drill/run")
def drill_run(body: DrillBody):
    try:
        row = ws.run_drill(body.编号)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    scan = ws.full_scan()
    gates = _gates(
        {
            "扫描": scan,
            "耗时毫秒": row["耗时毫秒"],
            "进程异常合计": row["进程异常"],
            "未过条数": 0 if row["核对通过"] else 1,
        }
    )
    return {"结果": row, "门槛": gates}


@app.post("/api/drill/run-all")
def drill_all():
    batch = ws.run_all_drills()
    # 世代已推进；先把三通道拨到当前世代，再用同一快照算门槛，避免台对读导出撕裂
    compare_ticket.拨同票(concurrent_win.演练世代())
    scan = ws.full_scan()
    scan["对读世代"] = concurrent_win.演练世代()
    gates = _gates(
        {
            "扫描": scan,
            "耗时毫秒": batch["耗时毫秒"],
            "进程异常合计": batch["进程异常合计"],
            "未过条数": batch["未过条数"],
            "并发窗": batch.get("并发窗"),
        }
    )
    batch["门槛"] = gates
    batch["整批通过"] = all(g["通过"] for g in gates.values())
    return batch


@app.get("/api/history")
def history():
    return {"记录": ws.stats.history[-200:]}


@app.get("/api/export/summary")
def export_summary():
    compare_ticket.拨同票(concurrent_win.演练世代())
    scan = ws.full_scan()
    scan["对读世代"] = concurrent_win.演练世代()
    window = concurrent_win.窗报告()
    # 导出摘要须与整批同票：最近闭合窗含窗内扫描时，叠压门一并纳入
    gates = _gates({"扫描": scan, "并发窗": _latest_window_gate()})
    # 导出闸已接线：摘要通过 = 本快照门槛全绿，不得只凭偷渡为 0 谎绿
    export_pass = export_gate.摘要是否通过(scan, gates)
    if export_pass is None:
        export_pass = all(g["通过"] for g in gates.values())
    lines = [
        "证阶 · 收口摘要",
        f"时间：{time_str()}",
        f"已收口：{(scan.get('统计') or {}).get('已收口')}",
        f"未收口：{(scan.get('统计') or {}).get('未收口')}",
        f"偷渡句：{(scan.get('统计') or {}).get('偷渡句')}",
        f"耗时毫秒：{scan.get('耗时毫秒')}",
        f"快照指纹：{compare_ticket.快照指纹(scan)}",
        "门闩：",
    ]
    for name, g in gates.items():
        flag = "过" if g["通过"] else "未过"
        lines.append(f"- {name}：{flag}")
    if scan.get("异常条目"):
        lines.append("异常条目：" + "、".join(scan["异常条目"]))
    for note in export_gate.备注行(scan, window):
        lines.append(note)
    lines.append("条目对读：")
    for r in scan.get("条目") or []:
        lines.append(f"- 〔{r['包编号']}〕{r['标题']} · {r['状态']} · 期望{r['期望收口']}")
    text = "\n".join(lines)
    return {
        "标题": "收口摘要",
        "正文": text,
        "行": [{"内容": ln} for ln in lines],
        "整包通过": bool(export_pass),
        "门槛全绿": all(g["通过"] for g in gates.values()),
        "快照指纹": compare_ticket.快照指纹(scan),
    }


def time_str() -> str:
    return concurrent_win.时间戳()
