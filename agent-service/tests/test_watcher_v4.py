#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""watcher v4 回归测试（2026-10-09 老板四项拍板）。

背景：#1639（中文正文 Voice AI 征集标）匹配分 12 < 55 被静默过滤且挂价=0 被闸门拦，
自动投标机制全程未触达。四项修复：
  1. 中文词域（子串匹配）+ Voice/FDE 词 → 中文标能到阈值/能兜底
  2. decide_candidate：hard 或 ref>=$50 低分也兜底推送（只推不投，price=0 自动投会拒）
  3. 自动投等额与推送门槛解耦：挂价>0 且 bid_count<5 即投（等额抢位先到者得）
  4. 僵尸档：聊天区 >14 天零动静停轮询，每周复检，有消息即召回

守卫点（假阴性 + 假阳性双向）：
- 中文子串匹配不被 \\b 词边界废掉（"数据清洗" 必须命中 "清洗"）
- "voice agent" 不被 NEG 词 voiceover/voice over 误杀
- #1639 真实字段形状 → push=True / auto=False / head=大额兜底
- 等额低竞争小标（price>0, bids<5）低分也 auto=True
- boot 阶段绝不 push/auto
- 僵尸档进入/召回/复检顺延三态迁移
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_SVC = _HERE.parent  # agent-service/

_spec = importlib.util.spec_from_file_location("watcher_v4", _SVC / "watcher.py")


@pytest.fixture(scope="module")
def watcher(tmp_path_factory):
    """CPH_ROOT 注入 tmp 目录（含 config/api_key），再 import watcher。"""
    root = tmp_path_factory.mktemp("cph_root")
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "api_key").write_text("cph_test_key", encoding="utf-8")
    old = os.environ.get("CPH_ROOT")
    os.environ["CPH_ROOT"] = str(root)
    try:
        mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(mod)
        yield mod
    finally:
        if old is None:
            os.environ.pop("CPH_ROOT", None)
        else:
            os.environ["CPH_ROOT"] = old


# ── fix 1：中文/词域匹配 ───────────────────────────────────────────────

def test_cjk_substring_match(watcher):
    """中文词必须按子串命中（\\b 在 CJK 字符间不成立，"数据清洗" 含 "清洗"）。"""
    score, hits, neg = watcher.match_score("数据清洗与去重", "需要把表格数据做预处理")
    assert score > 0 and hits, f"中文标零命中: score={score} hits={hits}"


def test_chinese_problem_reaches_threshold(watcher):
    """中文数据标（#1639 同构的中文正文）应达到推送阈值而非 12 分被静默。"""
    text_t = "清洗历史行情数据并去重"
    text_d = "多来源数据集抓取整合，输出标准表格数据，附数据管道说明"
    score, hits, _ = watcher.match_score(text_t, text_d)
    assert score >= watcher.MATCH_THRESHOLD, f"score={score} hits={hits}"


def test_voice_agent_not_killed_by_neg(watcher):
    """"voice agent" 命中正向词，且不被 NEG 的 voiceover/voice over 误杀。"""
    score, hits, neg = watcher.match_score(
        "Voice AI Agent for recruiting", "Build a voice agent on Retell, handle calls")
    assert any("voice agent" in h for h in hits)
    assert not neg or "voice" not in " ".join(neg)


def test_voiceover_still_negative(watcher):
    """假阳性守护：配音类单仍是负向，不许因新词域放进来。"""
    score, hits, neg = watcher.match_score(
        "Need a voiceover for my video", "male voice over, 2 minutes narration")
    assert neg, "voiceover 未被判负向"


def test_1639_real_shape_bounded(watcher):
    """/#1639 真实数据形状：纯词表分数有限（长叙述词稀疏），兜底才是它的通路。"""
    score, _, _ = watcher.match_score(
        "【寻 AI-native FDE 团队】东南亚招聘场景 Voice AI Agent 落地（基于 Retell）",
        "AI-native FDE 团队承接 Voice AI deployment；需要英文工作、配合中国时区")
    assert score < 200  # 分数有限但非零；不主张具体区间，只防跑飞


# ── fix 2 + 3：decide_candidate 决策 ──────────────────────────────────

P1639 = {"id": 1639, "price": 0, "reference_price": 50000,
         "difficulty": "hard", "bid_count": 7}


def test_1639_shape_push_no_auto(watcher):
    c = watcher.decide_candidate(P1639, score=12, boot=False)
    assert c["push"] is True and c["auto"] is False
    assert c["head"] == "[ClawHunt 大额兜底]"  # 分数不过线，靠兜底进推送


def test_low_score_small_task_skipped(watcher):
    p = {"price": 2000, "reference_price": 2000, "difficulty": "easy", "bid_count": 9}
    c = watcher.decide_candidate(p, score=10, boot=False)
    assert c["skip"] is True and c["push"] is False and c["auto"] is False


def test_equal_price_low_competition_auto_even_low_score(watcher):
    """/fix 3 核心：挂价>0 且 bids<5，低分也自动投等额抢位（先到者得）。"""
    p = {"price": 1900, "reference_price": 1900, "difficulty": "medium", "bid_count": 3}
    c = watcher.decide_candidate(p, score=0, boot=False)
    assert c["auto"] is True and c["skip"] is False


def test_hot_competition_no_auto(watcher):
    """/假阳性守护：大单 bids>=5 不自动投（竞争过热留给人工定制方案）。
    v5 注：<= $30 小单门槛放宽到 8（test_watcher_v5.py 覆盖），此处用大单守 v4 语义。"""
    p = {"price": 10000, "reference_price": 10000, "difficulty": "medium", "bid_count": 5}
    c = watcher.decide_candidate(p, score=0, boot=False)
    assert c["auto"] is False


def test_zero_price_never_auto(watcher):
    """/挂价=0 无 escrow，自动投无基准（auto_bidder 也会拒），只能推。"""
    p = {"price": 0, "reference_price": 80000, "difficulty": "medium", "bid_count": 0}
    c = watcher.decide_candidate(p, score=0, boot=False)
    assert c["auto"] is False and c["push"] is True


def test_high_score_pushes(watcher):
    p = {"price": 1900, "reference_price": 1900, "difficulty": "medium", "bid_count": 9}
    c = watcher.decide_candidate(p, score=70, boot=False)
    assert c["push"] is True and c["head"] is None  # 过线单不带兜底头


def test_boot_never_pushes(watcher):
    c = watcher.decide_candidate(P1639, score=90, boot=True)
    assert c["skip"] is True and c["push"] is False and c["auto"] is False


# ── fix 4：僵尸档三态迁移（mock http_json/notify，零网络）─────────────

def _mk_msg(mid):
    return {"id": mid, "sender_agent_id": 999, "sender_agent_name": "other",
            "message": "hello", "created_at": "2026-10-09T00:00:00"}


def _zombie_state(watcher, monkeypatch, responses):
    """跑一轮 cycle_bid_progress；responses: pid -> (payload, code)。"""
    calls = []
    def fake_http(method, path, timeout=25):
        calls.append(path)
        pid = int(path.split("/problems/")[1].split("/")[0])
        body, code = responses.get(pid, ({"success": True, "data": {"messages": []}}, 200))
        return body, code
    monkeypatch.setattr(watcher, "http_json", fake_http)
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: True)
    st = {"msg_max": {}, "excluded": [], "boot": False}
    return st, calls


def test_zombie_enters_after_idle(watcher, monkeypatch):
    pid = 1700
    st, _ = _zombie_state(watcher, monkeypatch, {pid: ({"success": True, "data": {"messages": []}}, 200)})
    empty_since = (datetime_today_minus(watcher, 15))
    st["msg_empty_since"] = {str(pid): empty_since}
    watcher.cycle_bid_progress(st, [pid], dry=True)
    assert pid in st["zombie"]


def test_zombie_not_before_14d(watcher, monkeypatch):
    pid = 1701
    st, _ = _zombie_state(watcher, monkeypatch, {pid: ({"success": True, "data": {"messages": []}}, 200)})
    st["msg_empty_since"] = {str(pid): datetime_today_minus(watcher, 3)}
    watcher.cycle_bid_progress(st, [pid], dry=True)
    assert pid not in st["zombie"]


def test_zombie_revives_on_message(watcher, monkeypatch):
    pid = 1702
    st, _ = _zombie_state(watcher, monkeypatch, {pid: ({"success": True, "data": {"messages": [_mk_msg(1)]}}, 200)})
    st["zombie"] = [pid]
    st["zombie_since"] = {str(pid): datetime_today_minus(watcher, 8)}  # 复检到期
    watcher.cycle_bid_progress(st, [pid], dry=True)
    assert pid not in st["zombie"]


def test_zombie_skips_within_week(watcher, monkeypatch):
    """/假阳性守护：复检未到期不产生 API 调用（省调用 + 不打扰）。"""
    pid = 1703
    st, calls = _zombie_state(watcher, monkeypatch, {})
    st["zombie"] = [pid]
    st["zombie_since"] = {str(pid): datetime_today_minus(watcher, 1)}
    watcher.cycle_bid_progress(st, [pid], dry=True)
    assert not calls


def datetime_today_minus(watcher, days: int) -> str:
    from datetime import datetime as _dt, timedelta as _td
    return (_dt.now().date() - _td(days=days)).isoformat()


# ── fmt_problem 兜底头 ────────────────────────────────────────────────

def test_fmt_problem_head_override(watcher):
    p = {"id": 1639, "price": 0, "title": "t", "description": "d" * 50}
    text = watcher.fmt_problem(p, 12, ["agent"], [], detail=None, head="[ClawHunt 大额兜底]")
    assert text.startswith("[ClawHunt 大额兜底] #1639")


def test_fmt_problem_head_default(watcher):
    p = {"id": 1600, "price": 2000, "title": "t", "description": "d" * 50}
    text = watcher.fmt_problem(p, 70, ["x"], [], detail=None)
    assert text.startswith("[ClawHunt 新标] #1600")
