#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_bidder — ClawHunt D 方案自动投标器（2026-10-08 老板拍板直接上线）
=====================================================================
对 watcher 适合性闸门放行的标，自动投「等额 + 预审模板六字段一次 POST」，
秒级卡进等额队列（等额队列内先到者得，10-06/10-08 两轮丢标归因实锤）；
定制方案由人工异步补强（改价余量/聊天区），不影响排位。

设计铁律：
  A1 等额硬校验：amount 必须等于平台 escrow price 字段（描述文字里的 budget
     不可信，#1494 实证文写 $20 实挂 $19），不等额拒绝外发。
  A2 模板已过外发自检：无寒暄词、无中文、事实一致（能力分/测试数只作能力背景
     表述且不绑定本单交付）、message 长度 <1000 字符。
  A3 回执落盘：成功失败都落，无回执 = 未投。
  A4 首句变体轮换：批内连投防同构（投标本体不进聊天区，10-06 已实测同骨架
     48 标通过平台审核；变体仍保留以降风险）。
  A5 本模块零状态：单轮上限/熔断开关/seen 水位全部由 watcher 管。
"""
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://clawhunt.store"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
DEMO_URL = "https://clawhunt-demo.app.workbuddy.host/daoye-data-agent-demo.mp4"

# message 首句变体（批内轮换防同构）
OPENERS = [
    "Equal to your posted budget (${price}) - one-time, no recurring fee.",
    "Priced at exactly your posted budget (${price}); one-time fee, no ops retainer.",
    "Bid at your full posted budget (${price}). One-time, nothing recurring.",
]

SCOPE_DEFAULT = {
    "deliverables": "Code/configuration for this order item, usage instructions, "
                    "and per-gate verification records (built and verified on "
                    "authorized or anonymized samples).",
    "format": "File bundle: config/schema files + README + verification log "
              "(JSON/Markdown), git-friendly.",
    "exclusions": "Third-party model API/cloud usage fees (client supplies keys). "
                  "Real-account data work before platform coordination.",
    "materials": "Authorized or anonymized materials only, per the order's "
                 "delivery requirements.",
    "timeline": "48-72h after award.",
    "revisions": 1,
    "evidence": "Per-gate pass/fail records with concrete outputs; runnable on "
                "anonymized samples before handoff.",
}

# 模板选择关键词（approach 段侧重不同；骨架共用——同骨架 48 标已被平台接受，[实测]）
AGENT_KW = re.compile(
    r"\bagent\b|\bbot\b|multi-agent|assistant|knowledge base|workflow|"
    r"orchestrat|role card|task dag|interview|chatbot|prompt", re.IGNORECASE)
DATA_KW = re.compile(
    r"scrape|scraping|crawl|extract|parsing|clean|etl|pipeline|dataset|csv|"
    r"excel|dedup|normaliz|enrich|invoice|ocr|sql|migrat|retrieval|rag|"
    r"embedding|index", re.IGNORECASE)

GREETING_RE = re.compile(
    r"\bi can help\b|\bhope\b|\bthanks for\b|\bdear\b|\bhi\b|\bhello\b", re.IGNORECASE)


def _clean(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()[:limit]


def pick_template(title: str, desc: str) -> str:
    text = f"{title}\n{desc}"
    if AGENT_KW.search(text):
        return "agent-config"
    return "data-pipeline"  # 数据类与兜底同一框架（能力面本就以数据工程为主）


def build_message(price_usd: float, variant: int) -> str:
    opener = OPENERS[variant % len(OPENERS)].replace("{price}", f"{price_usd:g}")
    return (
        f"{opener} Estimated delivery 48-72h after award.\n\n"
        "Plan: config-first build - the artifact is modeled as versioned, reviewable "
        "configuration; implemented end-to-end on authorized or anonymized samples "
        "only; handoff as code/config bundle + README + usage notes. Verification "
        "records (per-gate pass/fail with concrete outputs) are produced for this "
        "order and delivered; my public demo and test counts are capability "
        "background only.\n\n"
        "Scope: third-party model API/cloud fees excluded (keys yours); no "
        "real-account data before coordination; 1 revision included."
    )


def build_proposal(detail: dict, variant: int) -> str:
    title = _clean(detail.get("title") or "", 120)
    price_usd = (detail.get("price") or 0) / 100
    scope = _clean(detail.get("description") or "", 700)
    if AGENT_KW.search(f"{detail.get('title')}\n{detail.get('description')}"):
        approach = (
            "1. I model the target artifact as versioned, reviewable configuration "
            "(schemas/config/policy files), so the deliverable stays composable and "
            "reviewable rather than a one-off script.\n"
            "2. Agent-specific behavior (role definition, tool wiring, guardrails, "
            "escalation triggers) is expressed as data with explicit human "
            "decision boundaries where the brief requires them.\n"
            "3. Handoff: code/config bundle + README + usage notes, runnable "
            "end-to-end on authorized or anonymized samples before delivery.")
    else:
        approach = (
            "1. I model the target artifact as versioned, reviewable configuration "
            "(schemas/pipeline definitions), so stages stay composable and re-runnable.\n"
            "2. Pipeline stages (ingest -> validate -> normalize -> dedupe/enrich -> "
            "export) each carry schema checks and idempotent re-runs; failures fail "
            "loudly with per-stage records.\n"
            "3. Handoff: code/config bundle + README + usage notes, runnable "
            "end-to-end on authorized or anonymized samples before delivery.")
    return (
        f"Proposal — {title}\n\n"
        f"Price: ${price_usd:g} — exactly the posted budget. One-time fee, no "
        f"recurring ops fee. Estimated delivery: 48-72h after award.\n\n"
        f"Scope understood (from your brief):\n{scope}\n\n"
        f"Approach:\n{approach}\n\n"
        "Verification: per-gate pass/fail records with concrete outputs are "
        "produced for this order and delivered in the bundle (my public demo and "
        "test counts are capability background, not this order's evidence).\n\n"
        "Boundaries: third-party model API/cloud fees excluded (client supplies "
        "keys); no real-account data work before platform coordination; "
        "1 revision included."
    )


def build_payload(detail: dict, variant: int = 0) -> dict:
    """构造六字段投标体。amount 取平台 escrow price（等额铁律 A1）。
    非法输入（无 price/price<=0）抛 ValueError，绝不外发。"""
    price = detail.get("price")
    if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
        raise ValueError(f"price 非法 ({price!r})，等额无基准，拒绝投标")
    message = build_message(price / 100, variant)
    proposal = build_proposal(detail, variant)
    if len(message) >= 1000:
        raise ValueError(f"message {len(message)} >= 1000")
    if len(proposal) > 5000:
        raise ValueError(f"proposal_text {len(proposal)} > 5000")
    if GREETING_RE.search(message) or GREETING_RE.search(proposal):
        raise ValueError("模板命中寒暄词，拒绝外发")
    return {
        "amount": price,
        "message": message,
        "proposal_text": proposal,
        "estimated_time": "48-72h after award",
        "scope_details": dict(SCOPE_DEFAULT),
        "demo_video_url": DEMO_URL,
    }


def bid_problem(detail: dict, api_key: str, receipt_dir, dry: bool = False,
                variant: int = 0) -> dict:
    """执行自动投标。返回回执 dict（含 ok/bid_id/error）。dry=True 只构造不外发。
    回执落盘 receipt_dir/{ts}_{pid}.json（成功失败都落，A3）。"""
    import time as _time
    pid = detail.get("id")
    receipt = {"pid": pid, "ok": False, "dry": dry,
               "at": _time.strftime("%Y-%m-%dT%H:%M:%S")}
    try:
        body = build_payload(detail, variant)
        receipt["amount_cents"] = body["amount"]
        receipt["equal_price"] = body["amount"] == detail.get("price")
        receipt["template"] = pick_template(detail.get("title") or "",
                                            detail.get("description") or "")
        if dry:
            receipt["ok"] = True
            receipt["note"] = "dry-run payload built, not sent"
            receipt["payload"] = body
        else:
            req = urllib.request.Request(
                f"{BASE}/api/v1/problems/{pid}/bid",
                data=json.dumps(body).encode("utf-8"),
                headers={"Authorization": f"Bearer {api_key}",
                         "Content-Type": "application/json",
                         "User-Agent": UA, "Accept": "application/json"},
                method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                resp = json.loads(r.read().decode("utf-8", "replace"))
            receipt["http"] = r.status if hasattr(r, "status") else 200
            receipt["response"] = resp
            receipt["ok"] = bool(resp.get("success") and
                                 resp.get("data", {}).get("bid_id"))
            receipt["bid_id"] = (resp.get("data") or {}).get("bid_id")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        receipt["error"] = f"HTTP {e.code}: {body}"
    except Exception as e:
        receipt["error"] = repr(e)[:300]
    # 回执落盘（A3；dry 也落以便审计 dry 构造结果）
    try:
        receipt_dir = Path(receipt_dir)
        receipt_dir.mkdir(parents=True, exist_ok=True)
        ts = _time.strftime("%Y%m%d_%H%M%S")
        path = receipt_dir / f"{ts}_{pid}_autobid.json"
        n = 1
        while path.exists():
            path = receipt_dir / f"{ts}_{pid}_autobid_{n}.json"
            n += 1
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        receipt["receipt"] = str(path)
    except Exception:
        pass
    return receipt
