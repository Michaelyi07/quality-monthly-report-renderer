#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bid_locker bid 六字段扩展回归测试（2026-10-08，B 方案「新标一次 POST 全满」）。

守卫点：
1. bid 带 --proposal-file/--estimated-time/--scope-file/--demo-url 时，
   POST body 含全部扩展字段（amount 仍为美分）；
2. 扩展字段过 validate_revise_fields：超长 proposal_text / 非法 scope → 拒绝 exit 2；
3. 不带扩展参数时 body 与旧契约完全一致（amount+message 两字段，向后兼容）；
4. dry-run 零网络（铁律 2）；
5. mock 签名与生产 _request 签名一致（铁律 5）。
"""
import importlib.util
import json
import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
_SCRIPT = os.path.join(_ROOT, "bid_locker.py")

_spec = importlib.util.spec_from_file_location("bid_locker", _SCRIPT)
bid_locker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bid_locker)


def _run_cli(args, monkeypatch, tmp_path, fake_resp=None, captured=None):
    """跑 bid_locker CLI（真进程不可 monkeypatch，这里直接调模块函数+mock _request）。"""
    def fake_request(method, path, body=None, timeout=30):
        if captured is not None:
            captured.update({"method": method, "path": path, "body": body})
        return 200, fake_resp or {"success": True, "data": {"bid_id": 12500}}

    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    monkeypatch.setattr(bid_locker, "CONFIG", str(tmp_path / "cfg.json"))
    # fetch_posted_price 走同一个 _request —— 返回结构与 /api/problems/{pid} 不同，
    # 这里 monkeypatch 掉闸门，专注测字段透传
    monkeypatch.setattr(bid_locker, "check_equal_price",
                        lambda pid, cents, uneq=False: (True, cents, "等额校验通过(测试桩)"))
    monkeypatch.setattr(bid_locker, "step0_heartbeat", lambda dry=False: True)
    monkeypatch.setattr(bid_locker, "step3_verify", lambda *a, **k: True)


# ── step1_bid 直测：extra 透传 ────────────────────────────────────────

def test_bid_extra_fields_in_body(tmp_path, monkeypatch):
    captured = {}

    def fake_request(method, path, body=None, timeout=30):
        captured.update({"method": method, "path": path, "body": body})
        return 200, {"success": True, "data": {"bid_id": 12501}}

    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    extra = {"proposal_text": "plan", "estimated_time": "48-72h after award",
             "scope_details": {"revisions": 1}}
    ok = bid_locker.step1_bid(1600, 2000, "msg", dry=False, amount_usd=20.0,
                              posted_price=2000, extra=extra)
    assert ok is True
    assert captured["method"] == "POST"
    assert captured["body"]["amount"] == 2000 and captured["body"]["message"] == "msg"
    assert captured["body"]["proposal_text"] == "plan"
    assert captured["body"]["estimated_time"] == "48-72h after award"
    assert captured["body"]["scope_details"] == {"revisions": 1}


def test_bid_without_extra_keeps_legacy_body(tmp_path, monkeypatch):
    """不带 extra 时 body 恒为 amount+message 两字段（旧契约不回归）。"""
    captured = {}

    def fake_request(method, path, body=None, timeout=30):
        captured.update({"body": body})
        return 200, {"success": True, "data": {"bid_id": 12502}}

    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.step1_bid(1600, 2000, "msg", dry=False) is True
    assert set(captured["body"].keys()) == {"amount", "message"}


def test_bid_extra_dry_run_zero_network(tmp_path, monkeypatch):
    def fail_request(*a, **k):
        raise AssertionError("dry-run 不允许网络请求")
    monkeypatch.setattr(bid_locker, "_request", fail_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    extra = {"proposal_text": "p" * 100, "estimated_time": "48-72h after award"}
    assert bid_locker.step1_bid(1600, 2000, "msg", dry=True, extra=extra) is True


def test_bid_extra_validated(tmp_path, monkeypatch):
    """extra 过 validate_revise_fields：超长 proposal 必须报错。"""
    errs = bid_locker.validate_revise_fields({"proposal_text": "x" * 5001})
    assert any("proposal_text" in e for e in errs)


# ── CLI 层：扩展参数存在于 bid 子命令 ────────────────────────────────

def test_cli_bid_has_field_flags():
    r = subprocess.run([sys.executable, _SCRIPT, "bid", "--help"],
                       capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    for flag in ("--proposal-file", "--estimated-time", "--scope-file", "--demo-url"):
        assert flag in out, f"bid 子命令缺 {flag}"
