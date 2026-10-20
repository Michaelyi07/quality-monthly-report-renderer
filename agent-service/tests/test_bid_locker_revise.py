#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bid_locker revise 回归测试（2026-10-06 丢标归因后契约升级）。

背景：丢标归因实测——等额挂价投标才进决胜；PATCH BidUpdateRequest 契约含 6 字段
（amount/message/estimated_time/proposal_text/scope_details/demo_video_url），
旧实现只发 amount+message，且压价投标结构性出局。

守卫点：
1. revise 提交体只含改动项、amount 必须是美分；
2. revise dry-run 零网络（铁律 2）；
3. proposal_text >5000 / message >1000 / scope 未知字段 / revisions 非法 → 校验拒绝；
4. 回执落盘含 amount_usd 与 amount_cents 双记；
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


# ── validate_revise_fields ────────────────────────────────────────────

def test_validate_ok_minimal():
    assert bid_locker.validate_revise_fields({"amount": 2000}) == []


def test_validate_rejects_oversized_proposal():
    errs = bid_locker.validate_revise_fields({"proposal_text": "x" * 5001})
    assert any("proposal_text" in e for e in errs)
    assert bid_locker.validate_revise_fields({"proposal_text": "x" * 5000}) == []


def test_validate_rejects_oversized_message_and_time():
    assert any("message" in e for e in
               bid_locker.validate_revise_fields({"message": "x" * 1001}))
    assert any("estimated_time" in e for e in
               bid_locker.validate_revise_fields({"estimated_time": "x" * 101}))


def test_validate_rejects_bad_scope():
    errs = bid_locker.validate_revise_fields({"scope_details": {"unknown_field": "x"}})
    assert any("未知字段" in e for e in errs)
    errs = bid_locker.validate_revise_fields({"scope_details": {"revisions": "3"}})
    assert any("revisions" in e for e in errs)
    errs = bid_locker.validate_revise_fields({"scope_details": {"revisions": 21}})
    assert any("revisions" in e for e in errs)
    errs = bid_locker.validate_revise_fields({"scope_details": {"deliverables": "x" * 1501}})
    assert any("deliverables" in e for e in errs)


def test_validate_rejects_amount_out_of_range():
    assert any("amount" in e for e in bid_locker.validate_revise_fields({"amount": 50}))
    assert any("amount" in e for e in bid_locker.validate_revise_fields({"amount": 60000}))


# ── revise_bid 提交体与回执（mock 签名与生产一致：铁律 5）─────────────

def test_revise_submits_only_provided_fields_cents(tmp_path, monkeypatch):
    captured = {}

    def fake_request(method, path, body=None, timeout=30):
        if method == "GET":  # 等额闸门（v2026-10-09 下沉到 revise_bid 内部）读挂价
            return 200, {"id": 1488, "status": "bidding", "price": 2000}
        captured["method"], captured["path"], captured["body"] = method, path, body
        return 200, {"success": True, "data": {"bid_id": 11618, "amount": 2000,
                                               "edit_count": 1, "edits_remaining": 1}}

    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))

    fields = {"amount": 2000, "estimated_time": "48-72h after award",
              "proposal_text": "detail plan", "scope_details": {"revisions": 1}}
    ok = bid_locker.revise_bid(1488, 11618, fields, dry=False)
    assert ok is True
    assert captured["method"] == "PATCH"
    assert captured["path"] == "/api/v1/problems/1488/bids/11618"
    assert captured["body"]["amount"] == 2000  # 美分
    assert "message" not in captured["body"]   # 只发改动项

    files = os.listdir(os.path.join(str(tmp_path), "bids"))
    assert len(files) == 1 and "_revise" in files[0]
    rec = json.load(open(os.path.join(str(tmp_path), "bids", files[0]), encoding="utf-8"))
    assert rec["amount_usd"] == 20.0 and rec["amount_cents"] == 2000  # 双记


def test_revise_dry_run_zero_network(tmp_path, monkeypatch):
    """dry-run 零网络零落盘（铁律 2：dry 判定必须在副作用之前）。"""
    def fail_request(*a, **k):
        raise AssertionError("dry-run 不允许发起网络请求")
    monkeypatch.setattr(bid_locker, "_request", fail_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    fields = {"amount": 2000, "proposal_text": "p" * 300}
    assert bid_locker.revise_bid(1488, 11618, fields, dry=True) is True
    assert not os.path.exists(os.path.join(str(tmp_path), "bids"))


def test_revise_failure_receipt_still_written(tmp_path, monkeypatch):
    """失败也必须留痕（日志前置纪律）。"""
    def fake_request(method, path, body=None, timeout=30):
        if method == "GET":  # 等额闸门读挂价：等额通过后 PATCH 才失败（400 场景）
            return 200, {"id": 1488, "status": "bidding", "price": 1800}
        return 400, {"success": False, "error": "edit limit reached"}

    monkeypatch.setattr(bid_locker, "_request", fake_request)
    monkeypatch.setattr(bid_locker, "OUTBOX", str(tmp_path))
    assert bid_locker.revise_bid(1488, 11618, {"amount": 1800}, dry=False) is False
    files = os.listdir(os.path.join(str(tmp_path), "bids"))
    assert len(files) == 1  # 失败回执在档


# ── CLI 层：超长 proposal 拒绝（exit 2），零网络 ─────────────────────

def test_cli_rejects_oversized_proposal():
    prop = os.path.join(_ROOT, "scratch", "_pytest_prop.txt")
    with open(prop, "w", encoding="utf-8") as f:
        f.write("x" * 5001)
    try:
        r = subprocess.run(
            [sys.executable, _SCRIPT, "revise", "--pid", "999999", "--bid-id", "1",
             "--proposal-file", prop, "--dry-run"],
            capture_output=True, text=True, timeout=60,
        )
        assert r.returncode == 2, f"超长 proposal 应被拒绝，实际 exit={r.returncode}"
        assert "proposal_text" in (r.stdout + r.stderr)
    finally:
        os.remove(prop)
