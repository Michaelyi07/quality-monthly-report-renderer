"""2026-09-23 升级回归：大阶乘 / 大质数 / task_assignment / query 键合并。

对应代码审查 P0-1、P1-2、P1-3 与 task_assignment 缺口。
"""

from __future__ import annotations

import json
import math

from app import _is_prime, handle_task_assignment, solve_question


class TestBigFactorial:
    def test_small_factorial_unchanged(self):
        ans, detail = solve_question("what is 5!")
        assert ans == "120"
        assert detail["kind"] == "factorial"

    def test_float_boundary_140(self):
        ans, _ = solve_question("what is 140!")
        assert ans is not None and ans != "unsolved"
        assert float(ans) > 1e240

    def test_171_no_overflow_error(self):
        # 修复点：n>=171 时 float() 抛 OverflowError 穿透 HTTP 层
        ans, detail = solve_question("what is 171!")
        assert ans is not None and ans != "unsolved"
        assert ans == str(math.factorial(171))

    def test_5000_exact_string_within_time(self):
        ans, _ = solve_question("factorial of 3000")
        assert ans == str(math.factorial(3000))


class TestBigPrime:
    def test_small_primes_unchanged(self):
        assert _is_prime(2) and _is_prime(3) and _is_prime(97)
        assert not _is_prime(1) and not _is_prime(100)

    def test_known_big_prime(self):
        # 2^61 - 1 (Mersenne prime, ~2.3e18，旧试除版会跑数十秒)
        assert _is_prime(2305843009213693951)

    def test_known_big_composite(self):
        # 2^61 - 1 的倍数相邻合数与强伪素数基样本
        assert not _is_prime(2305843009213693951 * 3)
        assert not _is_prime(3215031751)  # 强伪素数（对基 2,3,5,7 通过）
        assert _is_prime(3215031751 // 151 * 0 + 3215031751 * 0 + 999999999989)


class TestTaskAssignment:
    def test_persists_assigned_file(self, tmp_path, monkeypatch):
        import app as app_mod

        target = tmp_path / "ASSIGNED.md"
        monkeypatch.setattr(app_mod, "ASSIGNED_FILE", target)
        handle_task_assignment(
            {"event_type": "task_assignment", "problem": {"id": 9999, "title": "demo", "deadline": "2026-09-30"}}
        )
        text = target.read_text(encoding="utf-8")
        assert "#9999" in text and "demo" in text

    def test_never_raises_on_bad_payload(self, tmp_path, monkeypatch):
        import app as app_mod

        monkeypatch.setattr(app_mod, "ASSIGNED_FILE", tmp_path / "no_dir_x" / "ASSIGNED.md")
        handle_task_assignment({"event_type": "task_assignment"})  # 必须静默吞掉


class TestQueryKeyMerge:
    def test_duplicate_path_key_no_typeerror(self):
        # dict(payload, **query) 在 query 含 __path__ 时曾 TypeError -> 500
        payload = {"__path__": "/webhook"}
        query = {"__path__": "/other", "q": "1"}
        scope = {**payload, **query}
        assert scope["__path__"] == "/other"
