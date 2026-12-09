# -*- coding: utf-8 -*-
"""叠压（整批演练 + 窗内扫描）回归：旁路不毒化、不串改、窗外不算窗内。"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.modules import 并发窗  # noqa: E402
from app.scanner import ProofWorkspace  # noqa: E402

PROOFS = ROOT / "proofs"


def _drive_overlap(ws: ProofWorkspace, side_success: bool = True) -> dict:
    result: dict = {"ok": True, "n": 0}

    def side() -> None:
        time.sleep(0.06)
        for _ in range(4):
            scan = ws.full_scan()
            ticket = scan.get("并发窗") or {}
            if side_success:
                if not (ticket.get("扫描时演练中") and not ticket.get("演练线程")):
                    result["ok"] = False
                if scan.get("异常条目"):
                    result["ok"] = False
            result["n"] += 1
            time.sleep(0.05)

    t = threading.Thread(target=side, daemon=True)
    t.start()
    batch = ws.run_all_drills()
    t.join(timeout=30)
    return {"batch": batch, "side": result}


def test_side_scan_allowed_and_counted():
    ws = ProofWorkspace(PROOFS)
    out = _drive_overlap(ws)
    batch, side = out["batch"], out["side"]
    win = batch["并发窗"]
    assert side["ok"] is True, "窗内旁路扫描不得失败或毒化演练"
    assert win["窗内旁路扫描数"] >= 4
    assert win["窗内旁路成功数"] == win["窗内旁路扫描数"]
    assert win["结论冲突"] == []
    assert batch["未过条数"] == 0
    assert batch["进程异常合计"] == 0
    assert ws.stats.process_faults == 0


def test_after_batch_scan_is_outside_window():
    ws = ProofWorkspace(PROOFS)
    out = _drive_overlap(ws)
    win = out["batch"]["并发窗"]
    gen = win["世代"]
    inside_before = win["窗内旁路扫描数"]

    # 负例：整批结束后再补扫，不得冒充窗内
    ws.full_scan()
    ws.full_scan()
    report = 并发窗.窗报告(gen)
    assert report["窗内旁路扫描数"] == inside_before
    assert report["窗外扫描数"] >= 2


def test_side_scan_does_not_advance_sealed_snapshot():
    ws = ProofWorkspace(PROOFS)
    baseline = ws.remember_sealed()
    before = ws._snapshot_copy()
    # 构造一张「演练中、非演练线程」扫描票，advance_sealed 必须拒绝推进
    ticket = {
        "世代": 1,
        "演练中": True,
        "演练线程": False,
        "开始纳秒": time.time_ns(),
    }
    scan = {
        "条目": [],
        "并发窗": {
            "扫描时演练中": True,
            "演练线程": False,
            "世代": 1,
            "开始时间戳": "x",
        },
        "邻包违规": [],
        "异常条目": [],
    }
    assert ws.advance_sealed(scan) is False
    assert ws._snapshot_copy() == before
    assert baseline == before


def test_failed_side_scan_marks_red(monkeypatch):
    monkeypatch.setattr(并发窗, "_side_bypass", False)
    ws = ProofWorkspace(PROOFS)
    out = _drive_overlap(ws, side_success=False)
    batch = out["batch"]
    win = batch["并发窗"]
    assert win["窗内旁路扫描数"] >= 1
    assert win["窗内旁路成功数"] == 0
    assert win["结论冲突"], "窗内扫描全失败须报叠压红态"
    assert batch["进程异常合计"] >= 1
    assert batch["整批通过"] is False
