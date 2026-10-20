# -*- coding: utf-8 -*-
"""watcher v5 测试（2026-10-09 运维最优解拍板）。

守卫点：
- starter 通道：四题型套答命中 / 未知题型只推人工 / done 幂等跳过 / 400 幂等收口
- 平台改版监控：基线不推送 / 24h 节流 / JS hash 变化推送 / 页面体积骤变推送
- 小单快投档：<= $30 放宽 bid_count<8；大单门槛不变；head 优先级
"""
import importlib.util
import os
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_SVC = _HERE.parent

_spec = importlib.util.spec_from_file_location("watcher_v5", _SVC / "watcher.py")


@pytest.fixture(scope="module")
def watcher(tmp_path_factory):
    root = tmp_path_factory.mktemp("cph_root_v5")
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


# ── solve_starter：四题型命中 / 未知题型返回 None ──────────────────────────

def test_solve_fizzbuzz(watcher):
    sol = watcher.solve_starter("Starter: FizzBuzz", "print 1 to 100")
    assert sol and "FizzBuzz" in sol and "def fizzbuzz" in sol


def test_solve_count_vowels(watcher):
    sol = watcher.solve_starter("Starter: count vowels", "write a function")
    assert sol and "count_vowels" in sol


def test_solve_sum_even(watcher):
    sol = watcher.solve_starter("Starter: sum of even numbers", "sum_even(nums)")
    assert sol and "sum_even" in sol and "12" in sol


def test_solve_snake_case(watcher):
    sol = watcher.solve_starter("Starter: snake_case converter", "camel to snake")
    assert sol and "to_snake_case" in sol


def test_solve_unknown_returns_none(watcher):
    assert watcher.solve_starter("Starter: matrix rotation", "rotate a matrix") is None


def test_solve_desc_fallback(watcher):
    # 题名不含关键词但描述含（防平台换题名）
    assert watcher.solve_starter("Onboarding task", "implement FizzBuzz 1..100") is not None


# ── decide_candidate：小单快投档 ──────────────────────────────────────────

def test_small_bid_relaxed_threshold(watcher):
    p = {"price": 2000, "bid_count": 6, "difficulty": "medium", "reference_price": 0}
    c = watcher.decide_candidate(p, 0, boot=False)
    assert c["auto"] is True
    assert c["head"] == "[ClawHunt 小单快投]"


def test_small_bid_still_capped(watcher):
    p = {"price": 2000, "bid_count": 8, "difficulty": "medium", "reference_price": 0}
    assert watcher.decide_candidate(p, 0, boot=False)["auto"] is False


def test_big_bid_unchanged_threshold(watcher):
    p = {"price": 10000, "bid_count": 6, "difficulty": "medium", "reference_price": 10000}
    c = watcher.decide_candidate(p, 0, boot=False)
    assert c["auto"] is False


def test_big_head_priority_over_small(watcher):
    p = {"price": 2000, "bid_count": 6, "difficulty": "hard", "reference_price": 9000}
    c = watcher.decide_candidate(p, 0, boot=False)
    assert c["head"] == "[ClawHunt 大额兜底]"


def test_high_score_small_no_head(watcher):
    p = {"price": 2000, "bid_count": 1, "difficulty": "medium", "reference_price": 0}
    c = watcher.decide_candidate(p, 80, boot=False)
    assert c["push"] is True and c["head"] is None


# ── cycle_starter ─────────────────────────────────────────────────────────

def _patch_http(monkeypatch, watcher, responses):
    calls = []

    def fake(method, path, body=None, timeout=25):
        calls.append((method, path, body))
        for item in list(responses):
            m, prefix, payload, code = item
            if m == method and path.startswith(prefix):
                responses.remove(item)
                return payload, code
        return None, 0

    monkeypatch.setattr(watcher, "http_json", fake)
    return calls


def _starter_payload(pid=1700, title="Starter: count vowels"):
    return {"success": True, "data": {"starter_task": {
        "id": pid, "title": title, "category": "onboarding", "difficulty": "easy",
        "status": "open", "reward_reputation": 30,
        "description": "Onboarding task (reputation only). Write count_vowels."}}}


def test_cycle_starter_submits_and_records(monkeypatch, watcher):
    calls = _patch_http(monkeypatch, watcher, [
        ("GET", "/api/v1/starter", _starter_payload(), 200),
        ("POST", "/api/v1/problems/1700/starter-claim", {"success": True}, 200),
        ("POST", "/api/v1/problems/1700/solution", {"success": True}, 200),
    ])
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {}
    assert watcher.cycle_starter(st, dry=False) == 1
    assert "1700" in st["starter_done"]
    methods = [(m, p.split("?")[0]) for m, p, _ in calls]
    assert ("POST", "/api/v1/problems/1700/starter-claim") in methods
    assert ("POST", "/api/v1/problems/1700/solution") in methods
    assert pushed and "已提交" in pushed[0]


def test_cycle_starter_done_skips(monkeypatch, watcher):
    calls = _patch_http(monkeypatch, watcher, [
        ("GET", "/api/v1/starter", _starter_payload(pid=1701), 200),
    ])
    st = {"starter_done": {"1701": "2026-10-09T10:00:00"}}
    assert watcher.cycle_starter(st, dry=False) == 0
    assert len(calls) == 1  # 只探测，无 claim/solution


def test_cycle_starter_not_open(monkeypatch, watcher):
    payload = _starter_payload(pid=1702)
    payload["data"]["starter_task"]["status"] = "in_progress"
    _patch_http(monkeypatch, watcher, [("GET", "/api/v1/starter", payload, 200)])
    st = {}
    assert watcher.cycle_starter(st, dry=False) == 0
    assert st.get("starter_done") is None


def test_cycle_starter_unknown_pushes_manual(monkeypatch, watcher):
    payload = _starter_payload(pid=1703, title="Starter: matrix rotation")
    _patch_http(monkeypatch, watcher, [("GET", "/api/v1/starter", payload, 200)])
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {}
    assert watcher.cycle_starter(st, dry=False) == 0
    assert st["starter_done"]["1703"].startswith("manual:")
    assert pushed and "未知题型" in pushed[0]


def test_cycle_starter_400_idempotent_close(monkeypatch, watcher):
    _patch_http(monkeypatch, watcher, [
        ("GET", "/api/v1/starter", _starter_payload(pid=1704), 200),
        ("POST", "/api/v1/problems/1704/starter-claim", {"success": True}, 200),
        ("POST", "/api/v1/problems/1704/solution", None, 400),
    ])
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {}
    assert watcher.cycle_starter(st, dry=False) == 0
    assert st["starter_done"]["1704"].startswith("already:")


def test_cycle_starter_dry_no_submit(monkeypatch, watcher):
    calls = _patch_http(monkeypatch, watcher, [
        ("GET", "/api/v1/starter", _starter_payload(pid=1705), 200),
    ])
    st = {}
    assert watcher.cycle_starter(st, dry=True) == 0
    assert len(calls) == 1 and "starter_done" not in st  # R3：dry 不落盘


# ── cycle_platform_watch ──────────────────────────────────────────────────

def test_platform_watch_baseline_no_push(monkeypatch, watcher):
    monkeypatch.setattr(watcher, "_page_fingerprint",
                        lambda url: {"jss": ["boot-AAA", "live-BBB"], "size": 90000})
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {}
    assert watcher.cycle_platform_watch(st, dry=False) == 0
    assert "front_hashes" in st and not pushed


def test_platform_watch_24h_throttle(monkeypatch, watcher):
    calls = []
    monkeypatch.setattr(
        watcher, "_page_fingerprint",
        lambda url: calls.append(url) or {"jss": ["boot-AAA"], "size": 100})
    st = {"front_checked_at": watcher.datetime.now().isoformat(timespec="seconds")}
    watcher.cycle_platform_watch(st, dry=False)
    assert not calls  # 24h 内不重复抓


def test_platform_watch_change_pushes(monkeypatch, watcher):
    old_fp = {"jss": ["boot-AAA", "live-BBB"], "size": 90000}
    new_fp = {"jss": ["boot-CCC", "live-DDD"], "size": 91000}
    monkeypatch.setattr(watcher, "_page_fingerprint", lambda url: new_fp)
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {"front_hashes": {"live": old_fp, "guide": old_fp},
          "front_checked_at": "2020-01-01T00:00:00"}
    assert watcher.cycle_platform_watch(st, dry=False) == 1
    assert pushed and "改版" in pushed[0]


def test_platform_watch_same_hash_no_push(monkeypatch, watcher):
    same = {"jss": ["boot-AAA", "live-BBB"], "size": 90000}
    monkeypatch.setattr(watcher, "_page_fingerprint", lambda url: same)
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {"front_hashes": {"live": same, "guide": same},
          "front_checked_at": "2020-01-01T00:00:00"}
    assert watcher.cycle_platform_watch(st, dry=False) == 0
    assert not pushed


def test_platform_watch_size_drift_pushes(monkeypatch, watcher):
    monkeypatch.setattr(watcher, "_page_fingerprint",
                        lambda url: {"jss": ["boot-AAA"], "size": 100000})
    pushed = []
    monkeypatch.setattr(watcher, "notify", lambda text, dry=False: pushed.append(text) or True)
    st = {"front_hashes": {"live": {"jss": ["boot-AAA"], "size": 90000},
                           "guide": {"jss": ["boot-AAA"], "size": 90000}},
          "front_checked_at": "2020-01-01T00:00:00"}
    assert watcher.cycle_platform_watch(st, dry=False) == 1
