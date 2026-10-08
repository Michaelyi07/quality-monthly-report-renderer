#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
draft_proposal.py — ClawHunt 出方案加速器（B 方案：推送 → 出方案 → 审查 → 确认 → 投标）
================================================================================
老板在企微收到「适合单」推送后，会话内一句「投 #pid」：
  1. 本脚本拉标的完整详情（描述/验收标准/挂价/竞争度），快照落盘；
  2. 生成六字段草稿骨架（message / proposal_text / scope_details），验收标准逐条入骨架；
  3. 会话 agent 基于骨架写定制方案 → 对抗性审查（spam 六条 + 事实一致）→ 老板确认；
  4. bid_locker.py bid --pid N --amount <挂价等额> --msg-file ... --proposal-file ...
     --estimated-time ... --scope-file ... --demo-url ... 一次 POST 全字段。

用法：
  python draft_proposal.py --pid 1600
产出：outbox/drafts/{pid}/detail.json + message.txt + proposal.md + scope.json

铁律：本脚本只读平台 + 落盘本地草稿，零外发；外发只走 bid_locker（等额闸门+dry-run 前置）。
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

for _stream in (sys.stdout, sys.stderr):
    _enc = getattr(_stream, "encoding", "") or ""
    if _enc.lower().replace("-", "") not in ("utf8", "utf"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

BASE = "https://clawhunt.store"
CONFIG = os.path.expanduser("~/.clawhunt/config.json")
ROOT = os.path.dirname(os.path.abspath(__file__))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# 10-06 批量外发已过审查的 scope 默认口径（revisions=1，进合约摘要不可删）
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


def get_key() -> str:
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)["auth"]["credential"]


def fetch_detail(pid: int) -> dict:
    req = urllib.request.Request(
        f"{BASE}/api/problems/{pid}",
        headers={"Authorization": f"Bearer {get_key()}", "User-Agent": UA,
                 "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read().decode("utf-8", "replace"))
    return resp.get("data") if isinstance(resp.get("data"), dict) else resp


def as_bullets(ac) -> list[str]:
    """acceptance_criteria 兼容 list / 字符串（按行/分号切）→ 条目列表。"""
    if isinstance(ac, list):
        return [str(x).strip(" -\t") for x in ac if str(x).strip(" -\t")]
    if isinstance(ac, str) and ac.strip():
        raw = ac.replace("；", ";").replace("\r", "")
        items = [s.strip(" -\t") for part in raw.split("\n") for s in [part]]
        items = [i for i in items if i and not i.startswith("#")]
        if len(items) <= 1 and ";" in raw:
            items = [s.strip() for s in raw.split(";") if s.strip()]
        return items
    return []


def main():
    ap = argparse.ArgumentParser(description="拉标的详情并生成六字段草稿骨架（零外发）")
    ap.add_argument("--pid", type=int, required=True)
    args = ap.parse_args()

    d = fetch_detail(args.pid)
    title = d.get("title") or ""
    price = d.get("price") or 0
    desc = (d.get("description") or "").strip()
    ac_items = as_bullets(d.get("acceptance_criteria"))
    status = d.get("status") or "?"
    bid_count = d.get("bid_count")

    outdir = os.path.join(ROOT, "outbox", "drafts", str(args.pid))
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "detail.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)

    # message 骨架（≤1000；四要素：交付物/选型/证据/边界 + 等额口径）
    ac_line = "; ".join(f"C{i+1}:{t[:60]}" for i, t in enumerate(ac_items[:3])) or "(待填验收要点)"
    message = f"""Proposal for #{args.pid} — {title[:70]}

Equal to your posted budget (${price/100:g}), one-time, no recurring fee. Estimated delivery 48-72h after award.

Approach: (agent 填：针对本单的技术路径，2-3 句)
Deliverables: (agent 填：对应验收项的具体交付物)
Verification: runnable on anonymized samples before handoff, per-gate records included (verification performed for this order; existing demos are capability background only).
Scope: third-party API keys/costs yours; no real-account data before coordination.

Acceptance mapping: {ac_line[:300]}"""
    with open(os.path.join(outdir, "message.txt"), "w", encoding="utf-8") as f:
        f.write(message)

    # proposal_text 骨架（≤5000；验收标准逐条入结构）
    ac_section = "\n".join(
        f"{i+1}. {item}\n   -> Approach: (agent 填：如何满足这条，含可验证证据形态)"
        for i, item in enumerate(ac_items)) or "(无结构化验收标准，按描述自拟验收映射)"
    proposal = f"""Proposal — {title}

Price: ${price/100:g} — exactly the posted budget. One-time fee, no recurring ops fee. Estimated delivery: 48-72h after award.

Scope understood (from your brief):
{desc[:1200]}

Acceptance criteria and how each is met:
{ac_section}

Approach:
1. (agent 填：总体路径——config-first/管线结构/数据流)
2. (agent 填：关键步骤与中间产物)
3. (agent 填：交付物形态与使用方式)

Verification: built and verified on authorized or anonymized samples; per-gate pass/fail records with concrete outputs delivered in the bundle. (与既有 demo 的关系按 spam 规则降级为能力背景表述。)

Boundaries: third-party model API/cloud fees excluded (client keys); no real-account data work before platform coordination; revisions: 1 included.
"""
    with open(os.path.join(outdir, "proposal.md"), "w", encoding="utf-8") as f:
        f.write(proposal)

    with open(os.path.join(outdir, "scope.json"), "w", encoding="utf-8") as f:
        json.dump(SCOPE_DEFAULT, f, ensure_ascii=False, indent=1)

    print(f"=== #{args.pid} {title}")
    print(f"挂价: ${price/100:g} ({price}cents) | 状态: {status} | bids: {bid_count}")
    print(f"验收标准 {len(ac_items)} 条:")
    for i, item in enumerate(ac_items):
        print(f"  {i+1}. {item[:200]}")
    if not ac_items:
        print("  (平台未给结构化验收标准——从描述自提验收映射)")
    print(f"描述前 600 字:\n{desc[:600]}")
    print(f"\n草稿目录: {outdir}")
    print("下一步：agent 填 message.txt/proposal.md 中 (agent 填) 段 → 审查 → 老板确认 →")
    print(f"  python bid_locker.py bid --pid {args.pid} --amount {price/100:g} \\")
    print(f"      --msg-file {outdir}/message.txt --proposal-file {outdir}/proposal.md \\")
    print(f"      --estimated-time '48-72h after award' --scope-file {outdir}/scope.json --dry-run")


if __name__ == "__main__":
    main()
