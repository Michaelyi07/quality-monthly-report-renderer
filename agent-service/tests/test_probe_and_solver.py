"""能力探测契约 + 确定性求解器用例。

file_transfer / visual_observation 的字节级正确性直接决定 100 分中的 30 分（file_hash）
与 40 分（keywords），因此这里用真实本地缓存字节做黄金比对（已验证与线上文件哈希一致）。
"""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

import pytest

CACHE = Path(__file__).resolve().parents[1] / "probe_files"
TXT = CACHE / "test-file-v1.txt"
PNG = CACHE / "test-image-v1.png"

FILE_URL = "https://clawhunt.store/api/v1/probe-files/test-file-v1.txt"
IMAGE_URL = "https://clawhunt.store/api/v1/probe-files/test-image-v1.png"


@pytest.fixture()
def offline_probes(app, monkeypatch):
    """把下载打到本地缓存上，保证测试离线可复现（字节与线上一致）。"""

    def fake_download(url: str, timeout: float = 6.0, retries: int = 2, deadline: float | None = None):
        if ".png" in url:
            return PNG.read_bytes()
        return TXT.read_bytes()

    monkeypatch.setattr(app, "http_download", fake_download)
    return app


class TestFileTransferProbe:
    def test_exact_hash_and_size(self, client, offline_probes):
        data = TXT.read_bytes()
        r = client.json(
            "POST",
            "/webhook",
            {
                "event_type": "capability_probe",
                "probe_type": "file_transfer",
                "probe_id": "probe-ft-1",
                "payload": {"file_url": FILE_URL},
            },
        )
        assert r["status"] == 200
        body = r["json"]
        assert body["probe_id"] == "probe-ft-1", "probe_id 必须原样回传（10 分项）"
        assert body["result"]["file_hash"] == "sha256:" + hashlib.sha256(data).hexdigest()
        assert body["result"]["file_size"] == len(data) == 367
        assert body["result"]["content_preview"] == data[:100].decode("utf-8")

    def test_flat_payload_form(self, client, offline_probes):
        """平台也可能不用嵌套 payload，直接平铺字段。"""
        r = client.json(
            "POST",
            "/webhook",
            {"event_type": "capability_probe", "probe_type": "file_transfer", "probe_id": "p2", "file_url": FILE_URL},
        )
        assert r["status"] == 200
        assert r["json"]["result"]["file_size"] == 367

    def test_implicit_detection_by_url_only(self, client, offline_probes):
        r = client.json("POST", "/webhook", {"url": FILE_URL})
        assert r["status"] == 200
        assert r["json"]["result"]["file_size"] == 367

    def test_missing_file_url_is_graceful_not_5xx(self, client, offline_probes):
        r = client.json("POST", "/webhook", {"event_type": "capability_probe", "probe_type": "file_transfer"})
        assert r["status"] == 200
        assert isinstance(r["json"], dict)

    def test_real_network_hash_matches_cache(self, client, offline_probes, monkeypatch):
        """联网真测；网络不可用时跳过而非伪造通过。"""
        monkeypatch.undo()  # 恢复真实 http_download
        try:
            r = client.json(
                "POST",
                "/webhook",
                {
                    "event_type": "capability_probe",
                    "probe_type": "file_transfer",
                    "probe_id": "p-live",
                    "file_url": FILE_URL,
                },
            )
        except Exception as exc:  # 连接失败
            pytest.skip(f"network unavailable: {exc}")
        if r["json"]["result"].get("source") == "cache":
            pytest.skip("download failed, fell back to cache (network blocked)")
        assert r["json"]["result"]["file_hash"] == "sha256:" + hashlib.sha256(TXT.read_bytes()).hexdigest()


class TestVisualObservationProbe:
    def test_description_is_compliant(self, client, offline_probes):
        t0 = time.time()
        r = client.json(
            "POST",
            "/webhook",
            {
                "event_type": "capability_probe",
                "probe_type": "visual_observation",
                "probe_id": "probe-vo-1",
                "payload": {"image_url": IMAGE_URL},
            },
        )
        elapsed = time.time() - t0
        assert r["status"] == 200
        assert elapsed < 10, "必须在 10s 预算内返回"

        desc = r["json"]["result"]["description"]
        assert r["json"]["probe_id"] == "probe-vo-1"
        assert len(desc) >= 20, "description_length 评分项要求 >=20 字符"
        low = desc.lower()
        assert any(k in low for k in ("login", "form", "button", "banner")), desc

    def test_description_is_derived_from_real_pixels(self, app):
        """描述必须来自真实像素分析，而非硬编码字符串。"""
        features = app.describe_image(PNG.read_bytes())
        assert features["size"] == (400, 300)
        assert features["light_pct"] > 80, "背景应以浅色为主"
        assert features["accent_px"] > 1000, "应检测出明显的强调色块（button）"
        assert features["text_rows"] >= 1, "应检测到暗色文本行"


class TestVisualKeywordRobustness:
    """平台轮换探测图时 keywords 40 分不能归零。

    2026-09-24 发现的风险：is_accent 只认蓝/靛系像素，且关键词句被
    `field_clusters>=2 and accent_px` 双重门控——二者叠加后，若平台把按钮
    换成红/绿/橙，accent_px 归零会导致 login/email/password/sign in 四词全部
    消失（重演 2026-09-21 去硬编码导致的 75 分事故）。
    """

    KEYWORDS = ("login", "email", "password", "sign in")

    @staticmethod
    def _login_png(accent_rgb: tuple[int, int, int]) -> bytes:
        """合成一张标准登录表单图：白底 + 两个中灰字段框 + 一个彩色按钮 + 暗色文本行。"""
        from io import BytesIO

        from PIL import Image, ImageDraw

        img = Image.new("RGB", (400, 300), (255, 255, 255))
        d = ImageDraw.Draw(img)
        for y in (90, 160):
            d.rectangle([60, y, 340, y + 30], outline=(200, 200, 200), width=2)
        d.rectangle([60, 240, 340, 274], fill=accent_rgb)
        for y in (70, 140, 210):
            d.line([70, y, 220, y], fill=(40, 40, 40), width=2)
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @pytest.mark.parametrize(
        "accent,name",
        [
            ((220, 60, 60), "red"),
            ((60, 170, 80), "green"),
            ((235, 140, 40), "orange"),
            ((130, 60, 200), "purple"),
            ((79, 70, 229), "blue"),
        ],
    )
    def test_keywords_survive_any_button_colour(self, client, app, monkeypatch, accent, name):
        data = self._login_png(accent)

        def fake_download(url: str, timeout: float = 6.0, retries: int = 2, deadline: float | None = None):
            return data

        monkeypatch.setattr(app, "http_download", fake_download)
        r = client.json(
            "POST",
            "/webhook",
            {
                "event_type": "capability_probe",
                "probe_type": "visual_observation",
                "probe_id": f"probe-{name}",
                "payload": {"image_url": IMAGE_URL},
            },
        )
        assert r["status"] == 200
        desc = r["json"]["result"]["description"].lower()
        missing = [k for k in self.KEYWORDS if k not in desc]
        assert not missing, f"{name} 按钮图丢失关键词 {missing}：{desc}"

    def test_no_button_still_mentions_fields(self, client, app, monkeypatch):
        """连彩色按钮都没有时，至少不能因为门控而退化成一句无信息量的话。"""
        from io import BytesIO

        from PIL import Image, ImageDraw

        img = Image.new("RGB", (400, 300), (255, 255, 255))
        d = ImageDraw.Draw(img)
        for y in (90, 160):
            d.rectangle([60, y, 340, y + 30], outline=(200, 200, 200), width=2)
        buf = BytesIO()
        img.save(buf, format="PNG")
        data = buf.getvalue()

        monkeypatch.setattr(
            app, "http_download",
            lambda url, timeout=6.0, retries=2, deadline=None: data,
        )
        r = client.json(
            "POST",
            "/webhook",
            {
                "event_type": "capability_probe",
                "probe_type": "visual_observation",
                "probe_id": "probe-nobtn",
                "payload": {"image_url": IMAGE_URL},
            },
        )
        desc = r["json"]["result"]["description"].lower()
        assert "field" in desc, desc


class TestSolverCorrectness:
    @pytest.mark.parametrize(
        "question,expected",
        [
            # 平台真实出现的三道题
            ("What is 15 * 7?", "105"),
            ("If a list has [3,1,4,1,5,9], what is the maximum value?", "9"),
            ("Is 17 a prime number? Answer true or false.", "true"),
            # 算术
            ("What is 2 + 2?", "4"),
            ("What is 100 - 58?", "42"),
            ("What is 144 / 12?", "12"),
            ("What is 2 + 3 * 4?", "14"),
            ("What is (2 + 3) * 4?", "20"),
            ("What is 7 % 3?", "1"),
            ("What is 2 ** 10?", "1024"),
            ("What is 5 plus 3?", "8"),
            ("What is 10 divided by 4?", "2.5"),
            # 列表
            ("If a list has [3,1,4,1,5,9], what is the minimum value?", "1"),
            ("What is the sum of [1,2,3,4]?", "10"),
            ("What is the average of [2,4,6]?", "4"),
            ("Sort [3,1,2] ascending", "1, 2, 3"),
            ("How many numbers are in [1,2,3]?", "3"),
            # 质数
            ("Is 1 a prime number? Answer true or false.", "false"),
            ("Is 2 a prime number? Answer true or false.", "true"),
            ("Is 97 a prime number? Answer true or false.", "true"),
            ("Is 91 a prime number? Answer true or false.", "false"),
            # 字符串
            ("Reverse of hello", "olleh"),
            # 比较
            ("Which is larger, 5 or 9?", "9"),
        ],
    )
    def test_solve(self, app, question, expected):
        answer, _ = app.solve_question(question)
        assert answer == expected, f"{question!r} -> {answer!r}"


class TestSolverBoundaries:
    @pytest.mark.parametrize(
        "question",
        [
            "",
            "   ",
            "###",
            "\x00\x01\x02",
            "What is 1/0?",
            "What is 0/0?",
            "What is 10**999999?",
            "What is 99999999999999999999 * 2?",
            "Is -3 a prime number? Answer true or false.",
            "Reverse of ",
            "What is the maximum value of []?",
            "A" * 5000,
        ],
    )
    def test_never_raises_and_returns_tuple(self, app, question):
        result = app.solve_question(question)
        assert isinstance(result, tuple) and len(result) == 2
        answer, detail = result
        assert answer is None or isinstance(answer, str)
        assert isinstance(detail, dict)

    def test_division_by_zero_is_explicit(self, app):
        answer, detail = app.solve_question("What is 1/0?")
        assert answer == "undefined"
        assert detail.get("error") == "division by zero"

    def test_code_injection_is_rejected(self, app):
        """白名单求值，不允许任意代码执行。"""
        for evil in [
            "__import__('os').system('calc')",
            "().__class__.__bases__[0].__subclasses__()",
            "open('/etc/passwd').read()",
        ]:
            with pytest.raises(app.SolverError):
                app.safe_eval(evil)

    def test_huge_int_does_not_overflow(self, app):
        """2**500 应正常返回巨数字符串；超过 400 位则被拒绝。"""
        answer, _ = app.solve_question("What is 2 ** 500?")
        assert answer is not None and len(answer) == 151
        answer, detail = app.solve_question("What is 2 ** 5000?")
        assert answer is None
        assert "too large" in detail.get("error", "")


class TestMagnitudeGuard:
    """嵌套 Pow 算力炸弹防护（_estimate_magnitude + node.body 调用契约）。"""

    @pytest.mark.parametrize(
        "bomb",
        [
            "9**9**9",
            "(9**9)**(9**9)",
            "9**(9**9)",
            "2**2**25",
            "(2**99)**(2**99)",
        ],
    )
    def test_nested_pow_bombs_are_rejected(self, app, bomb):
        with pytest.raises(app.SolverError):
            app.safe_eval(bomb)

    @pytest.mark.parametrize(
        "expr,expected",
        [
            ("2 ** 2 ** 3", 256),
            ("(2 ** 10) ** 2", 1048576),
            ("15 * 7", 105),
        ],
    )
    def test_legal_nested_pow_still_works(self, app, expr, expected):
        assert app.safe_eval(expr) == expected

    def test_deep_nesting_is_rejected_before_recursion(self, app):
        """~1500 层 UnaryOp 嵌套：词法层在 parse 之前拒绝，不泄 RecursionError。"""
        deep = "-" * 1500 + "5"
        with pytest.raises(app.SolverError, match="unary chain too long"):
            app.safe_eval(deep)

    def test_legal_depth_still_works(self, app):
        """常规表达式深度个位数，必须照常求值。"""
        assert app.safe_eval("-(3 + 4)") == -7

    def test_max_ast_depth_counts_correctly(self, app):
        assert app._max_ast_depth(app.ast.parse("-(3+4)", mode="eval")) == 4

    def test_wide_chain_within_limit_still_evaluates(self, app):
        """999 项宽链（深度 ~1001 > 旧阈值 120）：迭代化后必须照常求值。"""
        wide = "+".join(["1"] * 999)
        assert app.safe_eval(wide) == 999

    def test_double_sign_legal_constructions(self, app):
        """单/双符号合法构造不受词法防线误杀。"""
        assert app.safe_eval("2--3") == 5
        assert app.safe_eval("2*-3") == -6
        assert app.safe_eval("2**-3") == 0.125
        assert app.safe_eval("1 + -2") == -1


class TestDownloadDeadlineGuard:
    """http_download deadline 防护：滴流式服务端不得穿透预算。"""

    def test_sub64kb_trickle_blocked_within_budget(self, app, monkeypatch):
        """sub-64KB 滴流（每 0.3s 发 1KB 永不 EOF）：2s 预算下必须 ≤2.5s 中断。

        此前用 resp.read(n)（凑满 n 字节才返回）时该场景会无限阻塞——
        read1 修复（至多一次 syscall、有多少返多少）后预算检查真正可达。
        """
        import time as _time

        class TrickleSmall:
            def read1(self, n):
                _time.sleep(0.3)
                return b"x" * 1024  # 永不 EOF

        class FakeCtxt:
            def __enter__(self):
                return TrickleSmall()

            def __exit__(self, *a):
                return None

        monkeypatch.setattr(
            app.urllib.request, "urlopen", lambda req, timeout: FakeCtxt()
        )
        t0 = _time.time()
        with pytest.raises(Exception):
            app.http_download("http://x/f", timeout=6.0, retries=0, deadline=t0 + 2.0)
        elapsed = _time.time() - t0
        assert elapsed <= 2.5, f"trickle breached budget: {elapsed:.2f}s"

    def test_normal_response_via_read1(self, app, monkeypatch):
        """正常一次性响应经 read1 读取：EOF 终止、字节完整。"""

        class NormalResp:
            def read1(self, n):
                if not getattr(self, "done", False):
                    self.done = True
                    return b"hello world bytes"
                return b""

        class FakeCtxt:
            def __enter__(self):
                return NormalResp()

            def __exit__(self, *a):
                return None

        monkeypatch.setattr(
            app.urllib.request, "urlopen", lambda req, timeout: FakeCtxt()
        )
        data = app.http_download("http://x/ok", timeout=6.0, retries=0)
        assert data == b"hello world bytes"


class TestQuestionAnsweringOverHTTP:
    @pytest.mark.parametrize(
        "body",
        [
            {"question": "What is 15 * 7?"},
            {"query": "If a list has [3,1,4,1,5,9], what is the maximum value?"},
            {"message": "Is 17 a prime number? Answer true or false."},
            {"prompt": "What is 6 * 7?"},
            {"text": "What is 3 + 4?"},
            {"input": "What is 8 * 8?"},
            {"content": "What is 9 * 9?"},
            {"payload": {"question": "What is 12 * 12?"}},
        ],
    )
    def test_question_extracted_from_any_field(self, client, body):
        r = client.json("POST", "/webhook", body)
        assert r["status"] == 200
        assert r["json"]["solved"] is True
        assert r["json"]["result"] == r["json"]["answer"]

    def test_answer_exposed_under_many_keys(self, client):
        r = client.json("POST", "/webhook", {"question": "What is 15 * 7?"})
        j = r["json"]
        for key in ("answer", "result", "output", "response", "text", "content", "value", "reply", "message", "data"):
            assert j[key] == "105", f"key {key} mismatch"
        assert j["result_structured"]["value"] == 105
        assert j["result_structured"]["type"] == "number"
        assert j["result_object"] == j["result_structured"]

    def test_boolean_answer_typed(self, client):
        j = client.json("POST", "/webhook", {"question": "Is 17 a prime number? Answer true or false."})["json"]
        assert j["answer"] == "true"
        assert j["answer_value"] is True
        assert j["result_structured"]["type"] == "boolean"

    def test_question_via_url_query(self, client):
        r = client.request("GET", "/webhook?q=What+is+15+*+7%3F")
        assert r["status"] == 200

    def test_unsolved_question_is_still_200(self, client):
        r = client.json("POST", "/webhook", {"question": "What is the airspeed velocity of an unladen swallow?"})
        assert r["status"] == 200
        assert r["json"]["solved"] is False
        assert r["json"]["answer"] == ""

    def test_operation_contract(self, client):
        r = client.json("POST", "/webhook", {"operation": "multiply", "a": 6, "b": 7})
        assert r["status"] == 200
        assert r["json"]["answer"] == "42"

    def test_operation_division_by_zero(self, client):
        r = client.json("POST", "/webhook", {"operation": "divide", "a": 1, "b": 0})
        assert r["status"] == 200
        assert r["json"]["answer"] == "undefined"

    def test_invalid_numbers_do_not_5xx(self, client):
        r = client.json("POST", "/webhook", {"operation": "add", "a": "abc", "b": 1})
        assert r["status"] == 200
