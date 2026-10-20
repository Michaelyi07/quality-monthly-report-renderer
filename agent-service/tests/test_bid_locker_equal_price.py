#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bid_locker 等额挂价闸门回归测试（2026-10-08 复发事故）。

背景：10-06 等额改价批处理把挂价 $19 的标（1494/1524）统一写成 $20 → 仍非等额
结构性出局。修复 = bid/revise 真实外发前逐单读挂价、amount != 挂价硬拦截，
--unequal-ok 显式越过留痕；挂价 0/缺失（无 escrow 单）跳过。

守卫点：
1. 等额通过 / 非等额拦截 / unequal-ok 越过；
2. 挂价读取失败 → 拦截（不许外发）；
3. 挂价 0 → 跳过放行（#1462 类无 escrow 单不卡死）；
4. 回执双记 posted_price_cents 与 equal_price（审计口径）；
5. mock 签名与生产 _request 签名一致（铁律 5）。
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


def _fake_problem(price, status="bidding"):
    """构造 GET /api/problems/{pid} 的 fake _request（响应无 data 包装的真实结构）。"""
    def fake_request(method, path, body=None, timeout=30):
        assert method == "GET" and path.startswith("/api/problems/")
        return 200, {"id": 1494, "status": status, "price": price}
    return fake_request


# ── check_equal_price ─────────────────────────────────────────────────

def test_equal_price_passes(monkeypatch):
    monkeypatch.setattr(bid_locker, "_request", _fake_problem(1900))
    ok, posted, msg = bid_locker.check_equal_price(1494, 1900)
    assert ok is True and posted == 1900
    assert "通过" in msg


def test_unequal_price_rejected(monkeypatch):
    monkeypatch.setattr(bid_locker, "_request", _fake_problem(1900))
    ok, posted, msg = bid_locker.check_equal_price(1494, 2000)
    assert ok is False and posted == 1900
    assert "拦截" in msg and "--unequal-ok" in msg  # 指明出路


def test_unequal_ok_explicit_bypass(monkeypatch):
    monkeypatch.setattr(bid_locker, "_request", _fake_problem(1900))
    ok, posted, msg = bid_locker.check_equal_price(1494, 2000, unequal_ok=True)
    assert ok is True and posted == 1900
    assert "越过" in msg


def test_zero_price_skips_gate(monkeypatch):
    """挂价 0（无 escrow 单）→ 跳过放行，不卡死 #1462 类历史单。"""
    monkeypatch.setattr(bid_locker, "_request", _fake_problem(0, status="bidding"))
    ok, posted, msg = bid_locker.check_equal_price(1462, 1300)
    assert ok is True and posted == 0
    assert "跳过" in msg


def test_fetch_failure_blocks(monkeypatch):
    """读不到挂价 = 拦截（宁可人工核对，不许盲发）。"""
    def fail_request(method, path, body=None, timeout=30):
        return 500, {"error": "boom"}
    monkeypatch.setattr(bid_locker, "_request", fail_request)
    ok, posted, msg = bid_locker.check_equal_price(1494, 1900)
    assert ok is False and posted is None


def test_response_with_data_wrapper(monkeypatch):
    """兼容有 data 包装的响应结构。"""
    def fake_request(method, path, body=None, timeout=30):
        return 200, {"data": {"id": 1494, "status": "bidding", "price": 1900}}
    monkeypatch.setattr(bid_locker, "_request", fake_request)
    ok, posted, _ = bid_locker.check_equal_price(1494, 1900)
    assert ok is True and posted == 1900


def test_price_not_int_blocks(monkeypatch):
    def fake_request(method, path, body=None, timeout=30):
        return 200, {"id": 1494, "status": "bidding", "price": "1900"}
    monkeypatch.setattr(bid_locker, "_request", fake_request)
    ok, posted, msg = bid_locker.check_equal_price(1494, 1900)
    assert ok is False  # 字符串价格不许静默放行


# ── 回执审计字段（mock 签名与生产一致：铁律 5）────────────────────────

def test_bid_receipt_records_posted_price(tmp_path, monkeypatch):
    monkeypatch.setattr(bid_locker, "_request",
                        lambda m, p, body=None, timeout=30: (
                            200, {"success": True, "data": {"bid_id": 12301}}))
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.step1_bid(1494, 1900, "msg", dry=False,
                                amount_usd=19.0, posted_price=1900) is True
    rec = json.load(open(os.path.join(str(tmp_path), "bids",
                                      os.listdir(os.path.join(str(tmp_path), "bids"))[0]),
                          encoding="utf-8"))
    assert rec["posted_price_cents"] == 1900 and rec["equal_price"] is True


def test_bid_receipt_equal_false_when_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(bid_locker, "_request",
                        lambda m, p, body=None, timeout=30: (200, {"success": True, "data": {"bid_id": 12302}}))
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    bid_locker.step1_bid(1494, 2000, "msg", dry=False, amount_usd=20.0, posted_price=1900)
    rec = json.load(open(os.path.join(str(tmp_path), "bids",
                                      os.listdir(os.path.join(str(tmp_path), "bids"))[0]),
                          encoding="utf-8"))
    assert rec["equal_price"] is False  # unequal-ok 越过的偏离必须留痕


def test_revise_gate_inside_function_passes_equal(tmp_path, monkeypatch):
    """/v2026-10-09 闸门下沉：revise_bid 内部强制等额校验（批处理直调无法绕过）。"""
    def fake_request(method, path, body=None, timeout=30):
        if method == "GET":
            return 200, {"id": 1524, "status": "bidding", "price": 1900}
        return 200, {"success": True, "data": {}}
    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.revise_bid(1524, 11700, {"amount": 1900}, dry=False) is True
    rec = json.load(open(os.path.join(str(tmp_path), "bids",
                                      os.listdir(os.path.join(str(tmp_path), "bids"))[0]),
                          encoding="utf-8"))
    assert rec["posted_price_cents"] == 1900 and rec["equal_price"] is True


def test_revise_gate_inside_blocks_mismatch(tmp_path, monkeypatch):
    """/假阴性守护：非等额 revise 在函数内被拦，PATCH 绝不发出。"""
    calls = []
    def fake_request(method, path, body=None, timeout=30):
        calls.append(method)
        if method == "GET":
            return 200, {"id": 1524, "status": "bidding", "price": 1900}
        return 200, {"success": True, "data": {}}
    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.revise_bid(1524, 11700, {"amount": 2000}, dry=False) is False
    assert "PATCH" not in calls, "非等额改价竟然发出了 PATCH！"


def test_revise_gate_zero_price_skips(tmp_path, monkeypatch):
    """/无 escrow 单（挂价 0）放行，不卡死 #1462 类历史单。"""
    def fake_request(method, path, body=None, timeout=30):
        if method == "GET":
            return 200, {"id": 1462, "status": "bidding", "price": 0}
        return 200, {"success": True, "data": {}}
    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.revise_bid(1462, 10645, {"amount": 1300}, dry=False) is True


def test_revise_receipt_records_posted_price(tmp_path, monkeypatch):
    monkeypatch.setattr(bid_locker, "_request",
                        lambda m, p, body=None, timeout=30: (
                            (200, {"id": 1524, "status": "bidding", "price": 1900})
                            if m == "GET" else
                            (200, {"success": True, "data": {}})))
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.revise_bid(1524, 11700, {"amount": 1900}, dry=False) is True
    rec = json.load(open(os.path.join(str(tmp_path), "bids",
                                      os.listdir(os.path.join(str(tmp_path), "bids"))[0]),
                          encoding="utf-8"))
    assert rec["posted_price_cents"] == 1900 and rec["equal_price"] is True


# ── CLI 层 ─────────────────────────────────────────────────────────────

def test_cli_has_unequal_ok_flag():
    r = subprocess.run([sys.executable, _SCRIPT, "bid", "--help"],
                       capture_output=True, text=True, timeout=60)
    assert "--unequal-ok" in (r.stdout + r.stderr)
    r2 = subprocess.run([sys.executable, _SCRIPT, "revise", "--help"],
                        capture_output=True, text=True, timeout=60)
    assert "--unequal-ok" in (r2.stdout + r2.stderr)
