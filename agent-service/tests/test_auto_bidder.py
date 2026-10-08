#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_bidder 回归测试（2026-10-08 D 方案上线前门禁）。

守卫点：
1. 等额铁律：amount == 平台 escrow price；price 非法/<=0 → ValueError 拒绝；
2. 模板合规：message <1000 字符、proposal <=5000、无寒暄词、无中文；
3. 首句变体：3 个变体互不相同（防批内同构）；
4. bid_problem：mock 成功 → ok=True + bid_id + 回执落盘；HTTP 4xx → ok=False + 回执留痕；
   dry=True → 零网络（断言 _request 未被调用——这里用 urlopen mock）；
5. mock 签名与生产一致（铁律 5）。
"""
import importlib.util
import json
import os
import urllib.error

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "auto_bidder", os.path.join(os.path.dirname(_HERE), "auto_bidder.py"))
ab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ab)

DETAIL_AGENT = {
    "id": 1600, "title": "Enterprise Agent System 07/50 | Interview Agent",
    "price": 1900, "status": "bidding",
    "description": "Configure an interview preparation and evaluation assistance "
                   "Bot, while maintaining human decision-making boundaries.",
}
DETAIL_DATA = {
    "id": 1601, "title": "Clean and dedupe a scraped leads dataset",
    "price": 2000, "status": "bidding",
    "description": "We have a scraped CSV of 50k leads, needs cleaning, "
                   "deduplication and normalization before import.",
}


# ── build_payload ─────────────────────────────────────────────────────

def test_equal_amount():
    p = ab.build_payload(DETAIL_AGENT)
    assert p["amount"] == 1900  # 等额铁律：直接取 escrow price


def test_price_guard():
    for bad in (0, -5, None, "2000", 20.0):
        try:
            ab.build_payload({**DETAIL_DATA, "price": bad})
            assert False, f"price={bad!r} 应拒绝"
        except ValueError:
            pass


def test_message_length_and_clean():
    for detail in (DETAIL_AGENT, DETAIL_DATA):
        p = ab.build_payload(detail)
        assert len(p["message"]) < 1000
        assert len(p["proposal_text"]) <= 5000
        assert not ab.GREETING_RE.search(p["message"])
        assert not ab.GREETING_RE.search(p["proposal_text"])
        assert all(ord(c) < 128 for c in p["message"])  # 无中文


def test_six_fields_present():
    p = ab.build_payload(DETAIL_DATA)
    assert set(p.keys()) == {"amount", "message", "proposal_text", "estimated_time",
                             "scope_details", "demo_video_url"}
    assert p["estimated_time"] == "48-72h after award"
    assert p["scope_details"]["revisions"] == 1
    assert p["demo_video_url"].startswith("https://")


def test_opener_variants_differ():
    msgs = {ab.build_message(19.0, v).split(".")[0] for v in range(3)}
    assert len(msgs) == 3  # 三个首句变体互不相同


def test_template_selection():
    assert ab.pick_template(DETAIL_AGENT["title"], DETAIL_AGENT["description"]) == "agent-config"
    assert ab.pick_template(DETAIL_DATA["title"], DETAIL_DATA["description"]) == "data-pipeline"


def test_long_desc_scoped_and_bounded():
    detail = {**DETAIL_DATA, "description": "word " * 500}
    p = ab.build_payload(detail)
    assert len(p["proposal_text"]) <= 5000
    assert "Scope understood" in p["proposal_text"]


# ── bid_problem ───────────────────────────────────────────────────────

def _mock_urllib(monkeypatch, resp=None, http_error=None):
    calls = []

    def fake_urlopen(req, timeout=30):
        calls.append({"url": req.full_url, "data": json.loads(req.data.decode())})
        if http_error is not None:
            raise urllib.error.HTTPError(req.full_url, http_error, "err", None, None)
        import io
        return io.BytesIO(json.dumps(resp).encode())

    monkeypatch.setattr(ab.urllib.request, "urlopen", fake_urlopen)
    return calls


def test_bid_success_receipt(tmp_path, monkeypatch):
    calls = _mock_urllib(monkeypatch, {"success": True, "data": {"bid_id": 13001}})
    r = ab.bid_problem(DETAIL_AGENT, "cph_key", tmp_path, dry=False)
    assert r["ok"] is True and r["bid_id"] == 13001
    assert calls[0]["data"]["amount"] == 1900
    rec = json.load(open(next(iter(tmp_path.glob("*_autobid.json"))), encoding="utf-8"))
    assert rec["bid_id"] == 13001 and rec["equal_price"] is True


def test_bid_http_error_receipt(tmp_path, monkeypatch):
    _mock_urllib(monkeypatch, http_error=422)
    r = ab.bid_problem(DETAIL_DATA, "cph_key", tmp_path, dry=False)
    assert r["ok"] is False and "422" in r.get("error", "")
    assert len(list(tmp_path.glob("*_autobid.json"))) == 1  # 失败也留痕


def test_bid_dry_zero_network(tmp_path, monkeypatch):
    def fail(*a, **k):
        raise AssertionError("dry 不允许网络请求")
    monkeypatch.setattr(ab.urllib.request, "urlopen", fail)
    r = ab.bid_problem(DETAIL_AGENT, "cph_key", tmp_path, dry=True)
    assert r["ok"] is True and "payload" in r and r["note"].startswith("dry-run")


def test_bid_rejects_bad_price_no_network(tmp_path, monkeypatch):
    def fail(*a, **k):
        raise AssertionError("price 非法不允许网络请求")
    monkeypatch.setattr(ab.urllib.request, "urlopen", fail)
    r = ab.bid_problem({**DETAIL_DATA, "price": 0}, "cph_key", tmp_path, dry=False)
    assert r["ok"] is False
