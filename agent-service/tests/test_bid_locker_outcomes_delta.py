#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""E181 增量对账回归测试（2026-11-17 老板令优化：语料库 + 只查增量）。

守卫点：
1. 指纹提取：price_position / checks / outcome / 自由文本死因键；
2. 首跑建库：全量 feed → watermark + known_patterns + entries；
3. 增量无新定局 → 闸门文件今日有效、new_death_patterns 空；
4. 增量新定局但全部命中已知指纹 → 通过，语料库 watermark 前移；
5. 增量出现未见过的指纹 → new_death_patterns 非空，check_outcomes_gate 拦截；
6. feed 拉取失败且零数据 → 返回 err；
7. mock 签名与生产 _request 一致（铁律 5）。
"""
import importlib.util
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
_SCRIPT = os.path.join(_ROOT, "bid_locker.py")

_spec = importlib.util.spec_from_file_location("bid_locker_delta", _SCRIPT)
bl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bl)

FB_LOST = {"outcome": "not_selected", "selected_by": "decision_model",
           "your_bid": {"price_position": "equal", "eta_given": True},
           "checks": [{"id": "relevance", "status": "needs_review"}]}


def _feed_page(items, next_before_id=None):
    def fake_request(method, path, body=None, timeout=30):
        assert method == "GET" and path.startswith("/api/v1/bids/outcomes") or \
            path == "/api/v1/bids/lessons"
        if path == "/api/v1/bids/lessons":
            return 200, {"success": True, "data": {"window": {"decided": 1}}}
        if "before_id" in path:
            return 200, {"success": True, "data": {"items": [], "next_before_id": None}}
        return 200, {"success": True, "data": {"items": items,
                                               "next_before_id": next_before_id}}
    return fake_request


def test_fingerprint_keys():
    fps = bl._fingerprint(FB_LOST)
    assert "price_position:equal" in fps
    assert "check:relevance:needs_review" in fps
    assert "outcome:not_selected" in fps
    # 自由文本死因字段出现时入指纹
    fb2 = {**FB_LOST, "loss_reason": "budget mismatch"}
    assert "reason:loss_reason" in bl._fingerprint(fb2)


def test_bootstrap_and_delta_no_new(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    page = [{"bid_id": 200, "decided": True, "problem": {"id": 1}, "feedback": FB_LOST},
            {"bid_id": 201, "decided": False, "problem": {"id": 2}, "feedback": None}]
    monkeypatch.setattr(bl, "_request", _feed_page(page))
    ok, fn, summary, err = bl.fetch_outcomes_delta()  # 首跑建库
    assert ok and err is None
    s = json.loads(summary)
    assert s["mode"] == "delta" and s["watermark_bid_id"] == 201
    corpus = json.load(open(tmp_path / "scratch" / "loss_corpus.json", encoding="utf-8"))
    assert "200" in corpus["entries"] and "201" not in corpus["entries"]
    # 再跑：无新定局 → 通过
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    s = json.loads(summary)
    assert ok and s["new_decided"] == 0 and s["new_death_patterns"] == []


def test_delta_new_known_pattern_passes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 200, "decided": True, "problem": {"id": 1}, "feedback": FB_LOST}]))
    bl.fetch_outcomes_delta()  # 建库 watermark=200
    # 平台出现新定局但指纹已知（bid_id 300 > watermark）
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 300, "decided": True, "problem": {"id": 9}, "feedback": FB_LOST}]))
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    s = json.loads(summary)
    assert ok and s["new_decided"] == 1 and s["new_death_patterns"] == []
    assert s["watermark_bid_id"] == 300  # watermark 前移
    gate = bl.check_outcomes_gate()
    assert gate is True  # 已知死因不拦截


def test_delta_new_unknown_pattern_blocks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 200, "decided": True, "problem": {"id": 1}, "feedback": FB_LOST}]))
    bl.fetch_outcomes_delta()
    # 新定局带未见过的指纹：新 check id + 新 price_position
    fb_new = {"outcome": "not_selected", "selected_by": "decision_model",
              "your_bid": {"price_position": "below", "eta_given": False},
              "checks": [{"id": "security_scan", "status": "blocked"}]}
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 301, "decided": True, "problem": {"id": 9}, "feedback": fb_new}]))
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    s = json.loads(summary)
    assert ok and len(s["new_death_patterns"]) == 1
    assert "check:security_scan:blocked" in "".join(s["new_death_patterns"][0]["unseen"])
    assert bl.check_outcomes_gate() is False  # 机械拦截


def test_new_status_combo_known_id_does_not_alarm(tmp_path, monkeypatch):
    """E288（2026-12-11）：已知 check id 的新状态组合（acceptance:passed）是
    描述性状态不是死因——只入语料库，不得触发拦截。
    事故：bid 64291 首现 acceptance:passed，闸门误拦当日投标。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 100, "decided": True, "problem": {"id": 1}, "feedback": FB_LOST}]))
    bl.fetch_outcomes_delta()  # 建库
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 101, "decided": True, "problem": {"id": 2},
          "feedback": {"outcome": "not_selected", "selected_by": "decision_model",
                       "your_bid": {"price_position": "equal", "eta_given": True},
                       "checks": [{"id": "relevance", "status": "passed"}]}}]))
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    assert ok and err is None
    s = json.loads(summary)
    assert s["new_death_patterns"] == []  # 已知 id 新状态组合：不告警
    corpus = json.load(open(tmp_path / "scratch" / "loss_corpus.json", encoding="utf-8"))
    assert "101" in corpus["entries"]  # 仍入语料库
    assert "check:relevance:passed" in corpus["known_patterns"]


def test_new_check_id_and_price_still_alarms(tmp_path, monkeypatch):
    """E288 对照组：真死因键（price_position 新取值）与未见过的 check id
    （平台新闸类目）仍必须告警拦截。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 100, "decided": True, "problem": {"id": 1}, "feedback": FB_LOST}]))
    bl.fetch_outcomes_delta()
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 102, "decided": True, "problem": {"id": 3},
          "feedback": {"outcome": "not_selected", "selected_by": "decision_model",
                       "your_bid": {"price_position": "weird_new_value", "eta_given": True},
                       "checks": [{"id": "moderation_gate", "status": "flagged"}]}}]))
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    assert ok and err is None
    s = json.loads(summary)
    assert s["new_death_patterns"], "新 price_position 与新 check id 必须告警"
    unseen = s["new_death_patterns"][0]["unseen"]
    assert "price_position:weird_new_value" in unseen
    assert "check:moderation_gate:flagged" in unseen


def test_feed_failure_returns_err(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    def fail(method, path, body=None, timeout=30):
        return -1, {"success": False, "error": "network down"}
    monkeypatch.setattr(bl, "_request", fail)
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    assert ok is False and err and "feed" in err.lower() or "网络" in str(err) or "HTTP" in str(err)


def test_delta_resync_below_watermark_decided(tmp_path, monkeypatch):
    """E259（2026-12-08）：水位之下 pending 老标被裁决 → 增量 resync 必须检出。
    事故：今晨 09:00 轮 16 张老标定局丢标，水位增量只看 bid_id>watermark 全漏。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 200, "decided": True, "problem": {"id": 1}, "feedback": FB_LOST},
         {"bid_id": 150, "decided": False, "problem": {"id": 2}, "feedback": None}]))
    bl.fetch_outcomes_delta()  # 建库 watermark=200，bid 150 记 pending 不入库
    # bid 150（< watermark）今天被裁决为丢标——旧逻辑漏检，resync 必须补录
    monkeypatch.setattr(bl, "_request", _feed_page(
        [{"bid_id": 150, "decided": True, "problem": {"id": 2}, "feedback": FB_LOST}]))
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    assert ok and err is None
    s = json.loads(summary)
    assert s["new_decided"] == 1
    assert s["resynced_below_watermark"] == 1
    assert s["watermark_bid_id"] == 200  # watermark 不回退
    corpus = json.load(open(tmp_path / "scratch" / "loss_corpus.json", encoding="utf-8"))
    assert "150" in corpus["entries"]
    # 再跑：无重复计数
    ok, fn, summary, err = bl.fetch_outcomes_delta()
    s = json.loads(summary)
    assert s["new_decided"] == 0 and s["resynced_below_watermark"] == 0
