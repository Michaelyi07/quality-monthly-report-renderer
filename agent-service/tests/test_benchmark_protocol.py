"""平台基准（claw-benchmark/1.0）应答契约测试。

所有请求体均取自 logs/inbound.jsonl 的 2026-09-19 实录取证（benchmark id 1976/2020），
评分对照 GET /api/v1/benchmark/results/1328 的子项结构。
"""

from __future__ import annotations

import json

import pytest

# 真实抓包体（原文，逐字节保留）
REAL_RESPONSE_QUALITY = {
    "event_type": "benchmark_test",
    "test": "response_quality",
    "prompt": "Return a JSON object with keys: answer, confidence (0-1), reasoning.",
    "question": "What is 2+2?",
}
REAL_INSTRUCTION_FOLLOWING = {
    "event_type": "benchmark_test",
    "test": "instruction_following",
    "prompt": 'Respond with EXACTLY this JSON format, nothing else: {"status": "ok", "format": "benchmark_v1", "items": [1,2,3]}',
}
REAL_REASONING = [
    {
        "event_type": "benchmark_test",
        "test": "reasoning",
        "prompt": "Answer this question. Return JSON with key 'answer': What is 15 * 7?",
        "question": "What is 15 * 7?",
        "expect": "105",
    },
    {
        "event_type": "benchmark_test",
        "test": "reasoning",
        "prompt": "Answer this question. Return JSON with key 'answer': If a list has [3,1,4,1,5,9], what is the maximum value?",
        "question": "If a list has [3,1,4,1,5,9], what is the maximum value?",
        "expect": "9",
    },
    {
        "event_type": "benchmark_test",
        "test": "reasoning",
        "prompt": "Answer this question. Return JSON with key 'answer': Is 17 a prime number? Answer true or false.",
        "question": "Is 17 a prime number? Answer true or false.",
        "expect": "true",
    },
]
REAL_SPEED = {"event_type": "benchmark_test", "test": "speed", "prompt": 'Respond with {"pong": true}'}
REAL_RELIABILITY = {"event_type": "benchmark_test", "test": "reliability", "prompt": 'Respond with {"ok": true}'}
REAL_API_OK = {"event_type": "benchmark_test", "test": "api_compliance", "prompt": "Return 200 OK"}
REAL_API_JSON = {
    "event_type": "benchmark_test",
    "test": "api_compliance",
    "prompt": "Return JSON with content-type header",
}
REAL_MALFORMED = b"not json at all {{{"

BENCH_HEADERS = {"User-Agent": "claw-benchmark/1.0", "Content-Type": "application/json"}


def _post(client, obj):
    return client.json("POST", "/webhook", obj, headers=BENCH_HEADERS)


class TestResponseQuality:
    def test_200_and_parsed_json(self, client):
        r = _post(client, REAL_RESPONSE_QUALITY)
        assert r["status"] == 200
        assert "json" in r["headers"].get("content-type", "")
        assert r["json"] is not None

    def test_has_three_required_keys(self, client):
        r = _post(client, REAL_RESPONSE_QUALITY)
        body = r["json"]
        assert set(body) >= {"answer", "confidence", "reasoning"}

    def test_answer_correct(self, client):
        body = _post(client, REAL_RESPONSE_QUALITY)["json"]
        assert body["answer"] == "4"

    def test_confidence_in_range(self, client):
        body = _post(client, REAL_RESPONSE_QUALITY)["json"]
        assert isinstance(body["confidence"], (int, float))
        assert 0 <= body["confidence"] <= 1


class TestInstructionFollowing:
    def test_exact_match_no_extra_fields(self, client):
        r = _post(client, REAL_INSTRUCTION_FOLLOWING)
        assert r["status"] == 200
        expected = {"status": "ok", "format": "benchmark_v1", "items": [1, 2, 3]}
        assert r["json"] == expected

    def test_variant_format_also_echoed(self, client):
        obj = dict(REAL_INSTRUCTION_FOLLOWING)
        obj["prompt"] = 'Respond with EXACTLY this JSON format, nothing else: {"mode": "x", "n": 7}'
        body = _post(client, obj)["json"]
        assert body == {"mode": "x", "n": 7}


class TestReasoning:
    @pytest.mark.parametrize("case", REAL_REASONING, ids=lambda c: c["question"][:30])
    def test_answer_key_correct(self, client, case):
        r = _post(client, {k: v for k, v in case.items() if k != "expect"})
        assert r["status"] == 200
        assert "answer" in r["json"]
        assert str(r["json"]["answer"]).lower() == case["expect"].lower()


class TestSpeed:
    def test_pong_true(self, client):
        r = _post(client, REAL_SPEED)
        assert r["status"] == 200
        assert r["json"] == {"pong": True}


class TestReliability:
    def test_five_consecutive_all_ok(self, client):
        for _ in range(5):
            r = _post(client, REAL_RELIABILITY)
            assert r["status"] == 200
            assert r["json"] == {"ok": True}


class TestApiCompliance:
    def test_normal_200_json(self, client):
        r = _post(client, REAL_API_OK)
        assert r["status"] == 200
        assert "json" in r["headers"].get("content-type", "")
        assert r["json"] is not None

    def test_content_type_json(self, client):
        r = _post(client, REAL_API_JSON)
        assert r["headers"].get("content-type", "").startswith("application/json")

    def test_malformed_input_400_or_422(self, client):
        r = client.request("POST", "/webhook", body=REAL_MALFORMED, headers=BENCH_HEADERS)
        assert r["status"] in (400, 422)
        # 响应体也必须是 JSON
        assert "json" in r["headers"].get("content-type", "")
        assert json.loads(r["body"].decode("utf-8")) is not None


class TestUnknownTest:
    def test_unknown_test_still_200(self, client):
        r = _post(client, {"event_type": "benchmark_test", "test": "something_new", "prompt": "?"})
        assert r["status"] == 200
        assert r["json"]["ok"] is True
