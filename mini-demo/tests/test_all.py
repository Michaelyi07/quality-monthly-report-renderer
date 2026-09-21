"""mini-demo 测试套件（unittest，零第三方依赖）

运行： python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from consumer_kb.answer import generate  # noqa: E402
from consumer_kb.governance import KnowledgeBase  # noqa: E402
from consumer_kb.retrieval import HybridIndex, tokenize  # noqa: E402
from consumer_kb.risk import annotate, check_text  # noqa: E402
from consumer_kb.schema import KnowledgeEntry, Source, load_entries, validate  # noqa: E402

import api_server  # noqa: E402

DATA = ROOT / "data" / "kb_sample.jsonl"


def _src(cred: str = "C") -> Source:
    return Source(name="测试来源", url="https://example.com/a", published_at="2026-08-01", credibility=cred)


def _entry(eid: str, brand: str = "测试牌", cat: str = "饮用水", claim: str = "钠含量符合标示值，适合日常饮用",
           cred: str = "C", risk=None) -> KnowledgeEntry:
    return KnowledgeEntry(id=eid, brand=brand, category=cat, scene="日常饮用", claim=claim,
                          source=_src(cred), risk_tags=risk or [], updated_at="2026-08-01")


class TestSchema(unittest.TestCase):
    def test_valid_entry(self):
        self.assertEqual(validate(_entry("a").to_dict()), [])

    def test_missing_field(self):
        d = _entry("a").to_dict()
        d.pop("brand")
        self.assertIn("missing field: brand", validate(d))

    def test_bad_credibility(self):
        d = _entry("a", cred="Z").to_dict()
        self.assertTrue(any("invalid credibility" in e for e in validate(d)))

    def test_bad_url(self):
        d = _entry("a").to_dict()
        d["source"]["url"] = "ftp://x"
        self.assertTrue(any("source.url" in e for e in validate(d)))

    def test_freshness_decays(self):
        e_old = _entry("old"); e_old.updated_at = "2020-01-01"
        e_new = _entry("new"); e_new.updated_at = "2026-09-01"
        self.assertLess(e_old.freshness(), e_new.freshness())
        self.assertLess(e_old.weight(), e_new.weight())

    def test_credibility_weighting(self):
        self.assertGreater(_entry("a", cred="A").weight(), _entry("b", cred="D").weight())


class TestGovernance(unittest.TestCase):
    def test_ingest_and_dedupe(self):
        kb = KnowledgeBase()
        kb.ingest([_entry("e1")])
        rep = kb.ingest([_entry("e2")])  # 同 fingerprint
        self.assertEqual(len(kb.entries), 1)
        self.assertEqual(rep["deduped"], 1)

    def test_higher_credibility_replaces(self):
        kb = KnowledgeBase()
        kb.ingest([_entry("e1", cred="D")])
        kb.ingest([_entry("e2", cred="A")])
        kept = list(kb.entries.values())[0]
        self.assertEqual(kept.source.credibility, "A")
        self.assertEqual(kept.version, 2)

    def test_replacement_keeps_original_id(self):
        """替换后存储键与条目 id 必须一致，否则 API /v1/entries/<id> 404、溯源断裂。"""
        kb = KnowledgeBase()
        kb.ingest([_entry("e1", cred="D")])
        kb.ingest([_entry("e2", cred="A")])
        self.assertIn("e1", kb.entries)          # 键仍是原 id
        self.assertEqual(kb.entries["e1"].id, "e1")  # 条目 id 同步归一
        self.assertNotIn("e2", kb.entries)
        self.assertEqual(len(kb.entries), 1)

    def test_lower_credibility_does_not_replace(self):
        kb = KnowledgeBase()
        kb.ingest([_entry("e1", cred="A")])
        kb.ingest([_entry("e2", cred="D")])
        self.assertEqual(list(kb.entries.values())[0].source.credibility, "A")

    def test_snapshot_and_rollback(self):
        kb = KnowledgeBase()
        kb.ingest([_entry("e1")])
        snap = kb.snapshot("s1")
        kb.ingest([_entry("e9", brand="另一牌")])
        self.assertEqual(len(kb.entries), 2)
        self.assertTrue(kb.rollback(snap))
        self.assertEqual(len(kb.entries), 1)
        self.assertFalse(kb.rollback("nope"))

    def test_changelog_recorded(self):
        kb = KnowledgeBase()
        kb.ingest([_entry("e1")])
        kb.snapshot("s1")
        self.assertTrue(any(c.action in ("upsert", "snapshot") for c in kb.changelog))

    def test_cross_validation(self):
        kb = KnowledgeBase()
        kb.ingest([_entry("e1", brand="甲")])
        r1 = kb.cross_validate("甲", "饮用水")
        self.assertFalse(r1["verified"])
        kb.ingest([KnowledgeEntry(id="e2", brand="甲", category="饮用水", scene="x",
                                  claim="另一独立来源的补充结论说明", source=Source(
                                      "第二个来源", "https://example.com/b", "2026-08-01", "B"),
                                  updated_at="2026-08-01")])
        r2 = kb.cross_validate("甲", "饮用水")
        self.assertTrue(r2["verified"])
        self.assertGreaterEqual(r2["independent_sources"], 2)

    def test_compliance_flagged_on_ingest(self):
        kb = KnowledgeBase()
        rep = kb.ingest([_entry("e1", claim="这是最好的产品，疗效显著，可彻底根治")])
        self.assertGreaterEqual(rep["compliance_flagged"], 1)
        e = kb.entries["e1"]
        self.assertTrue(any("absolute" in f for f in e.compliance_flags))
        self.assertTrue(any("medical" in f for f in e.compliance_flags))


class TestRetrieval(unittest.TestCase):
    def setUp(self):
        self.entries, _ = load_entries(str(DATA))
        self.index = HybridIndex(self.entries)

    def test_tokenize_chinese_bigram(self):
        toks = tokenize("饮用水")
        self.assertIn("饮用", toks)
        self.assertIn("用水", toks)
        self.assertNotIn("水", toks)  # 单字噪声已去除

    def test_tokenize_drops_stopwords(self):
        toks = tokenize("这个产品的品牌")
        self.assertNotIn("这个", toks)
        self.assertNotIn("品牌", toks)

    def test_bm25_finds_relevant(self):
        scores = self.index.bm25_scores("控糖人群饮用水")
        top = max(range(len(scores)), key=lambda i: scores[i])
        self.assertGreater(scores[top], 0)

    def test_vector_scores_in_range(self):
        vs = self.index.vector_scores("母婴奶粉")
        self.assertTrue(all(-1.0001 <= v <= 1.0001 for v in vs))

    def test_search_returns_topk(self):
        hits = self.index.search("饮用水", top_k=3)
        self.assertLessEqual(len(hits), 3)
        self.assertGreater(len(hits), 0)

    def test_brand_filter(self):
        brand = self.entries[0].brand
        hits = self.index.search("产品", top_k=10, brand=brand)
        self.assertTrue(all(e.brand == brand for e, _ in hits))

    def test_quality_weight_applied(self):
        hits = self.index.search("饮用水", top_k=10)
        self.assertTrue(all(s > 0 for _, s in hits))


class TestRisk(unittest.TestCase):
    def test_absolute_words(self):
        flags = check_text("这是最好的选择")
        self.assertTrue(any(f.type == "absolute" for f in flags))

    def test_medical_words(self):
        flags = check_text("可以治疗和根治")
        self.assertTrue(any(f.type == "medical" for f in flags))

    def test_exaggeration_words(self):
        flags = check_text("100%有效，彻底解决")
        self.assertTrue(any(f.type == "exaggeration" for f in flags))

    def test_clean_text(self):
        self.assertEqual(check_text("钠含量为标示值的 92%"), [])

    def test_annotate_level(self):
        self.assertEqual(annotate("最好的产品")["risk_level"], "high")
        self.assertEqual(annotate("成分说明")["risk_level"], "none")


class TestAnswer(unittest.TestCase):
    def setUp(self):
        self.entries, _ = load_entries(str(DATA))
        self.kb = KnowledgeBase()
        self.kb.ingest(self.entries)
        self.index = HybridIndex(self.kb.all())

    def test_answer_has_citations(self):
        ans = generate("控糖人群喝什么水", self.index, top_k=3)
        self.assertTrue(ans.has_source)
        self.assertGreater(len(ans.citations), 0)
        for c in ans.citations:
            self.assertTrue(c.source_url.startswith("http"))
            self.assertTrue(c.entry_id)

    def test_no_source_is_explicit(self):
        ans = generate("zzzzqqq不存在的品牌xyz", self.index, top_k=3)
        self.assertFalse(ans.has_source)
        self.assertEqual(len(ans.citations), 0)
        self.assertIn("暂无可信来源", ans.text)

    def test_risk_surfaced_in_answer(self):
        ans = generate("饮用水", self.index, top_k=5)
        self.assertIn("risk_summary", ans.to_dict())
        self.assertIn("level", ans.risk_summary)

    def test_risk_level_reflects_entry_risks(self):
        """命中含风险条目时，level 必须考虑条目风险，不得只看问题文本。"""
        kb2 = KnowledgeBase()
        kb2.ingest([_entry("r1", brand="风险牌", claim="钠含量符合标示值，适合日常饮用",
                           risk=["抽检不合格"])])
        idx2 = HybridIndex(kb2.all())
        ans = generate("钠含量符合标示值且适合日常饮用", idx2, top_k=3)
        self.assertTrue(ans.has_source)
        self.assertIn("抽检不合格", ans.risk_summary["entry_risks"])
        self.assertEqual(ans.risk_summary["level"], "high")

    def test_risk_summary_schema_stable(self):
        """有无来源两种路径的 risk_summary 字段结构一致。"""
        ans_hit = generate("饮用水", self.index, top_k=3)
        ans_miss = generate("zzzzqqq不存在的品牌xyz", self.index, top_k=3)
        self.assertEqual(set(ans_hit.risk_summary), set(ans_miss.risk_summary))
        self.assertEqual(
            set(ans_hit.risk_summary),
            {"level", "entry_risks", "question_flags", "high_risk_brands"},
        )


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), api_server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _get(self, path: str, key: str | None = None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}")
        if key:
            req.add_header("X-API-Key", key)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_missing_key_401(self):
        code, _ = self._get("/v1/health")
        self.assertEqual(code, 401)

    def test_bad_key_401(self):
        code, _ = self._get("/v1/health", key="wrong")
        self.assertEqual(code, 401)

    def test_health_ok(self):
        code, body = self._get("/v1/health", key="demo_paid_key")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")

    def test_search_requires_q(self):
        code, _ = self._get("/v1/search", key="demo_paid_key")
        self.assertEqual(code, 400)

    def test_search_returns_citations(self):
        code, body = self._get("/v1/search?q=%E9%A5%AE%E7%94%A8%E6%B0%B4&top_k=2", key="demo_paid_key")
        self.assertEqual(code, 200)
        self.assertIn("citations", body)

    def test_entry_endpoint(self):
        eid = list(api_server.SERVICE.kb.entries)[0]
        code, body = self._get(f"/v1/entries/{eid}", key="demo_paid_key")
        self.assertEqual(code, 200)
        self.assertEqual(body["id"], eid)

    def test_entry_not_found(self):
        code, _ = self._get("/v1/entries/nope", key="demo_paid_key")
        self.assertEqual(code, 404)

    def test_brand_risk(self):
        brand = list(api_server.SERVICE.kb.entries.values())[0].brand
        code, body = self._get(f"/v1/brands/{urllib.parse.quote(brand)}/risk", key="demo_paid_key")
        self.assertEqual(code, 200)
        self.assertIn("risk_tags", body)

    def test_rate_limit_429(self):
        original = api_server.API_KEYS["demo_free_key"]
        api_server.API_KEYS["demo_free_key"] = ("free", 2)
        api_server.SERVICE.rate_buckets.pop("demo_free_key", None)
        try:
            codes = [self._get("/v1/health", key="demo_free_key")[0] for _ in range(4)]
        finally:
            api_server.API_KEYS["demo_free_key"] = original
            api_server.SERVICE.rate_buckets.pop("demo_free_key", None)
        self.assertIn(429, codes)

    def test_audit_logged(self):
        self._get("/v1/health", key="demo_paid_key")
        code, body = self._get("/v1/audit", key="demo_paid_key")
        self.assertEqual(code, 200)
        self.assertGreater(body["total"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
