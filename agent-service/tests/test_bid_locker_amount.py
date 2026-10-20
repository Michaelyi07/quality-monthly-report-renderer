#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bid_locker 金额单位回归测试（2026-09-26 美分事故）。

事故：--amount 按 USD 校验后原样透传，API 契约单位是美分（openapi
BidRequest.amount = "Solution price in cents"），16 被平台记成 $0.16，
20 笔投标全部变成 $0.16/$0.45 级废标。

守卫点：
1. usd_to_cents 换算正确（含小数与浮点毛刺）；
2. step1_bid 真实提交体 body["amount"] 必须是美分；
3. 回执同时落盘 amount_usd 与 amount_cents；
4. CLI 层对超区间金额拒绝（exit 2）。
"""
import importlib.util
import json
import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))  # tests -> agent-service -> 项目根(clawhunt)
_SCRIPT = os.path.join(_ROOT, "bid_locker.py")

_spec = importlib.util.spec_from_file_location("bid_locker", _SCRIPT)
bid_locker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bid_locker)


# ── usd_to_cents 换算 ──────────────────────────────────────────────

def test_usd_to_cents_basic():
    assert bid_locker.usd_to_cents(16) == 1600
    assert bid_locker.usd_to_cents(45) == 4500
    assert bid_locker.usd_to_cents(16.5) == 1650
    assert bid_locker.usd_to_cents(19.99) == 1999  # 浮点毛刺防护
    assert bid_locker.usd_to_cents("25") == 2500   # 字符串数字容错


def test_usd_to_cents_boundaries():
    assert bid_locker.usd_to_cents(bid_locker.MIN_BID_USD) == 100
    assert bid_locker.usd_to_cents(bid_locker.MAX_BID_USD) == 50000


def test_usd_to_cents_rejects_invalid():
    import pytest
    for bad in (0, -16, 0.001):
        with pytest.raises(ValueError):
            bid_locker.usd_to_cents(bad)


# ── step1_bid 实际提交体（mock _request，签名与生产一致）────────────

def test_step1_bid_submits_cents(tmp_path, monkeypatch):
    captured = {}

    def fake_request(method, path, body=None, timeout=30):
        captured["method"], captured["path"], captured["body"] = method, path, body
        return 200, {"success": True, "data": {"bid_id": 99901, "status": "pending"}}

    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))  # 回执写临时目录，不污染真实 outbox

    ok = bid_locker.step1_bid(999999, 1600, "test message", dry=False, amount_usd=16)
    assert ok is True
    assert captured["body"]["amount"] == 1600  # ← 核心守卫：提交的是美分不是美元
    assert captured["body"]["message"] == "test message"

    # 回执必须双记 amount_usd / amount_cents
    files = os.listdir(os.path.join(str(tmp_path), "bids"))
    assert len(files) == 1
    rec = json.load(open(os.path.join(str(tmp_path), "bids", files[0]), encoding="utf-8"))
    assert rec["amount_usd"] == 16
    assert rec["amount_cents"] == 1600
    assert rec["response"]["data"]["bid_id"] == 99901


def test_step1_bid_dry_run_zero_network(tmp_path, monkeypatch):
    """dry-run 必须零网络请求（历史 P0：dry 顺序颠倒会真投标）。"""
    def fail_request(*a, **k):
        raise AssertionError("dry-run 不允许发起网络请求")
    monkeypatch.setattr(bid_locker, "_request", fail_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.step1_bid(999999, 4500, "msg", dry=True, amount_usd=45) is True
    assert not os.path.exists(os.path.join(str(tmp_path), "bids"))  # dry-run 不落盘


# ── CLI 层：超区间拒绝（exit 2），零网络 ──────────────────────────

def test_cli_rejects_out_of_range():
    msg_file = os.path.join(_ROOT, "scratch", "_pytest_msg.txt")
    with open(msg_file, "w", encoding="utf-8") as f:
        f.write("placeholder")
    try:
        for bad in ("0.5", "501"):
            r = subprocess.run(
                [sys.executable, _SCRIPT, "bid", "--pid", "999999",
                 "--amount", bad, "--msg-file", msg_file, "--dry-run"],
                capture_output=True, text=True, timeout=60,
            )
            assert r.returncode == 2, f"amount={bad} 应被拒绝，实际 exit={r.returncode}"
    finally:
        os.remove(msg_file)
