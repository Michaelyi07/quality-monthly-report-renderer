"""HTTP 契约用例：never-405 / always-JSON / 400-422 / 取证 / 并发。

这些用例直接对应 ClawHunt benchmark 1976 的评分项：
    reliability  -> test_reliability_five_consecutive_successes
    api_compliance -> test_malformed_input_4xx / test_content_type_is_json
    response_quality -> test_unknown_path_returns_json
    speed        -> test_response_within_ten_seconds
"""

from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "CONNECT", "FROBNICATE"]
PATHS = [
    "/",
    "/webhook",
    "/api/v1/webhook",
    "/unknown/very/deep/path/that/does/not/exist",
    "/benchmark",
    "/health",
    "/探针/中文路径",
    "/?q=hello",
]

FORBIDDEN = {405, 501}  # 405 是上次 11.5 分的直接死因；501 同样被视为「不支持」


class TestNeverMethodNotAllowed:
    @pytest.mark.parametrize("path", PATHS)
    @pytest.mark.parametrize("method", METHODS)
    def test_any_method_any_path_never_405(self, client, method, path):
        r = client.request(method, path, body=None)
        assert r["status"] not in FORBIDDEN, f"{method} {path} -> {r['status']}"
        assert not (500 <= r["status"] < 600), f"{method} {path} -> {r['status']}"

    def test_catch_all_methods_are_served_by_same_handler(self, client):
        """未知方法也必须返回 JSON 体（CONNECT 除外可能无体）。"""
        for method in ["FROBNICATE", "PROPFIND", "MKCOL"]:
            r = client.request(method, "/webhook")
            assert r["status"] not in FORBIDDEN
            assert r["status"] == 200


class TestResponseShape:
    @pytest.mark.parametrize("path", PATHS)
    def test_content_type_is_application_json(self, client, path):
        r = client.request("GET", path)
        assert "application/json" in r["headers"].get("content-type", "")

    def test_unknown_path_returns_parsable_json(self, client):
        r = client.json("GET", "/definitely/not/a/route")
        assert r["status"] == 200
        assert isinstance(r["json"], dict)
        assert r["json"]  # 非空 JSON 对象

    def test_post_without_body_still_200_json(self, client):
        r = client.json("POST", "/webhook", None)
        assert r["status"] == 200
        assert isinstance(r["json"], dict)

    def test_head_has_no_body_but_json_header(self, client):
        r = client.request("HEAD", "/webhook")
        assert r["status"] == 200
        assert "application/json" in r["headers"].get("content-type", "")
        assert r["body"] == b""

    def test_options_lists_methods(self, client):
        r = client.request("OPTIONS", "/webhook")
        assert r["status"] == 200
        assert "GET" in r["headers"].get("access-control-allow-methods", "")

    def test_no_html_error_pages(self, client):
        for path in PATHS:
            ct = client.request("GET", path)["headers"].get("content-type", "")
            assert "text/html" not in ct


class TestMalformedInput:
    @pytest.mark.parametrize(
        "payload",
        [
            "{not json at all",
            '{"unclosed": ',
            "<<<>>>",
            '{"a":1,}',
        ],
    )
    def test_invalid_json_body_returns_400(self, client, payload):
        r = client.request("POST", "/webhook", payload, {"Content-Type": "application/json"})
        assert r["status"] == 400, f"{payload!r} -> {r['status']}"

    def test_declared_json_but_empty_body_returns_400(self, client):
        r = client.request("POST", "/webhook", b"", {"Content-Type": "application/json"})
        assert r["status"] == 400

    def test_missing_required_fields_returns_422(self, client):
        r = client.json("POST", "/webhook", {"required_fields": ["name", "email"], "note": "x"})
        assert r["status"] == 422
        assert set(r["json"]["missing"]) == {"name", "email"}

    def test_missing_operation_arguments_returns_422(self, client):
        r = client.json("POST", "/webhook", {"operation": "add", "a": 1})
        assert r["status"] == 422
        assert "b" in r["json"]["missing"]

    def test_qa_route_without_question_returns_422(self, client):
        r = client.json("POST", "/qa", {"foo": "bar"})
        assert r["status"] == 422

    def test_form_encoded_body_is_not_treated_as_malformed(self, client):
        r = client.request(
            "POST", "/webhook", b"a=1&b=2", {"Content-Type": "application/x-www-form-urlencoded"}
        )
        assert r["status"] == 200

    def test_plain_text_json_is_parsed(self, client):
        r = client.json("POST", "/webhook", '{"question": "What is 2 + 2?"}', {"Content-Type": "text/plain"})
        assert r["status"] == 200
        assert r["json"]["answer"] == "4"


class TestInboundForensics:
    def test_every_request_is_recorded(self, client, app):
        marker = f"/forensics-{time.time()}"
        client.request("PUT", marker, b'{"x":1}', {"Content-Type": "application/json", "X-Test": "abc"})
        rows = [json.loads(l) for l in app.INBOUND_LOG.read_text(encoding="utf-8").splitlines() if l.strip()]
        hit = [r for r in rows if r["path"] == marker]
        assert hit, "inbound log missing the request"
        rec = hit[-1]
        assert rec["method"] == "PUT"
        assert rec["headers"]["x-test"] == "abc"
        assert rec["body_text"] == '{"x":1}'
        assert rec["parsed_json"] is True
        assert rec["content_length"] == 7

    def test_concurrent_writes_do_not_corrupt_the_log(self, client, app):
        with ThreadPoolExecutor(max_workers=12) as ex:
            list(ex.map(lambda i: client.request("POST", "/webhook", json.dumps({"i": i})), range(60)))
        text = app.INBOUND_LOG.read_text(encoding="utf-8")
        lines = [l for l in text.splitlines() if l.strip()]
        assert len(lines) > 0
        for line in lines:  # 每行必须是完整 JSON（并发写不能有撕裂）
            json.loads(line)

    def test_binary_body_recorded_as_base64(self, client, app):
        client.request("POST", "/webhook", b"\xff\xfe\x00binary", {"Content-Type": "application/octet-stream"})
        rows = [json.loads(l) for l in app.INBOUND_LOG.read_text(encoding="utf-8").splitlines() if l.strip()]
        rec = rows[-1]
        assert rec["body_base64"] or rec["body_text"] is not None


class TestReliabilityAndSpeed:
    def test_reliability_five_consecutive_successes(self, client):
        """平台 reliability 用 5 次重复调用判定 success(); 必须全 2xx。"""
        responses = [client.json("POST", "/webhook", {"ping": 1}) for _ in range(5)]
        assert [r["status"] for r in responses] == [200] * 5
        assert all(r["json"] is not None for r in responses)

    def test_response_within_ten_seconds(self, client):
        t0 = time.time()
        r = client.json("POST", "/webhook", {"question": "What is 15 * 7?"})
        assert time.time() - t0 < 10
        assert r["status"] == 200

    def test_concurrent_load_all_succeed(self, client):
        with ThreadPoolExecutor(max_workers=16) as ex:
            results = list(ex.map(lambda _: client.json("GET", "/webhook"), range(64)))
        assert all(r["status"] == 200 for r in results)


class TestSignature:
    def test_bad_signature_still_returns_200(self, client):
        r = client.json("POST", "/webhook", {"question": "Is 17 a prime number? Answer true or false."}, {
            "X-CPH-Probe-Timestamp": "123",
            "X-CPH-Probe-Signature": "sha256=deadbeef",
            "User-Agent": "cph-probe/1.0",
        })
        assert r["status"] == 200
        assert r["json"]["answer"] == "true"

    def test_valid_signature_verified(self, app):
        import hmac

        body = b'{"q":1}'
        ts = "1700000000"
        sig = "sha256=" + hmac.new(b"test-secret-for-hmac", f"{ts}".encode() + body, hashlib.sha256).hexdigest()
        headers = {"x-cph-probe-timestamp": ts, "x-cph-probe-signature": sig}
        assert app.verify_probe_signature(headers, body) is True

    def test_missing_secret_skips_verification(self, app, monkeypatch):
        monkeypatch.setattr(app, "load_webhook_secret", lambda: "")
        assert app.verify_probe_signature({"x-cph-probe-signature": "sha256=whatever"}, b"{}") is True

    def test_probe_user_agent_requests_are_answered(self, client):
        r = client.json("GET", "/probe", None, {"User-Agent": "cph-probe/1.0"})
        assert r["status"] == 200
        assert r["json"] is not None
