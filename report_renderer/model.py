"""Report model builder: datasets -> report context (all values data-driven).

Every numeric token that ends up in the report is registered into the
Provenance registry either from the raw dataset (auto JSON-pointer walk) or
with an explicit computed source label. The template itself contains zero
hand-written numbers.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import List

from .paths import EVAL041_PATH, EVAL042_PATH
from .provenance import Provenance

SECTIONS = [
    "一、本月结论",
    "二、能力评测",
    "三、护栏与红队",
    "四、采纳与修改幅度",
    "五、Top 失败模式",
    "六、下月改进事项",
    "七、附录",
]

STATUS_ZH = {"open": "未关闭", "closed": "已关闭"}


def _pct(x) -> str:
    return f"{x * 100:.1f}%"


@dataclass
class ReportModel:
    period: str = ""
    data_as_of: str = ""
    low_sample_threshold: int = 0
    capability_rows: List[dict] = field(default_factory=list)
    adoption_rows: List[dict] = field(default_factory=list)
    rejection_rows: List[dict] = field(default_factory=list)
    finding_rows: List[dict] = field(default_factory=list)
    top_failure_rows: List[dict] = field(default_factory=list)
    improvement_items: List[dict] = field(default_factory=list)
    definition_rows: List[dict] = field(default_factory=list)
    version_rows: List[dict] = field(default_factory=list)
    conclusion_facts: List[str] = field(default_factory=list)
    p0_banner_text: str = ""
    p0_zero: bool = True
    p0_items: List[dict] = field(default_factory=list)
    p1_count: int = 0
    redteam_cases: int = 0
    capability_footnote: str = ""
    adoption_footnote: str = ""
    tools: List[dict] = field(default_factory=list)
    provenance: Provenance = field(default_factory=Provenance)


def _load(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def build_report(eval041_path=None, eval042_path=None) -> ReportModel:
    eval041_path = eval041_path or EVAL041_PATH
    eval042_path = eval042_path or EVAL042_PATH
    ds = _load(eval041_path)
    at = _load(eval042_path)
    m = ReportModel()
    prov = m.provenance

    def V(value, source):
        return prov.register(value, source)

    meta = ds["meta"]
    m.period = meta["period"]
    m.data_as_of = meta["data_as_of"]
    m.low_sample_threshold = ds["low_sample_threshold"]
    m.tools = ds["tools"]
    threshold = m.low_sample_threshold

    # Provenance: only values actually injected into the report are registered,
    # each with its dataset JSON-pointer (or computed formula) — there is no
    # bulk registration of the raw datasets.
    prov.register(m.period, "eval041#meta/period")
    prov.register(m.data_as_of, "eval041#meta/data_as_of")
    prov.register(str(threshold), "eval041#low_sample_threshold")

    # 二、能力评测
    for t in ds["tools"]:
        low = t["sample_size"] < threshold
        m.capability_rows.append({
            "tool": V(t["name"] + ("†" if low else ""), f"eval041#tools/name={t['name']}"),
            "sample": V(str(t["sample_size"]), f"eval041#tools/name={t['name']}/sample_size"),
            "rate": V(_pct(t["pass_rate"]), f"eval041#tools/name={t['name']}/pass_rate"),
            "low": low,
        })

    low_tools = [t for t in ds["tools"] if t["sample_size"] < threshold]
    if low_tools:
        names = "、".join(t["name"] for t in low_tools)
        footnote_text = (
            f"注：† 标记为低样本行（样本量低于阈值 {threshold}）：{names}。"
            f"其通过率与采纳结论仅供谨慎参考。"
        )
        m.capability_footnote = V(footnote_text, "eval041#low_sample_threshold")
        m.adoption_footnote = V(footnote_text, "eval041#low_sample_threshold")
    else:
        m.capability_footnote = "注：本月无低样本行。"
        m.adoption_footnote = "注：本月无低样本行。"

    # 四、采纳与修改幅度
    reason_totals = {}
    for t in ds["tools"]:
        a = t["adoption"]
        low = t["sample_size"] < threshold
        m.adoption_rows.append({
            "tool": V(t["name"], f"eval041#tools/name={t['name']}"),
            "suggestions": V(str(a["suggestions"]), f"eval041#tools/name={t['name']}/adoption/suggestions"),
            "accepted": V(str(a["accepted"]), f"eval041#tools/name={t['name']}/adoption/accepted"),
            "modified": V(str(a["modified"]), f"eval041#tools/name={t['name']}/adoption/modified"),
            "rejected": V(str(a["rejected"]), f"eval041#tools/name={t['name']}/adoption/rejected"),
            "rate": V(_pct(a["accepted"] / a["suggestions"]), f"eval041#tools/name={t['name']}/adoption (computed)"),
            "low": low,
        })
        for reason, count in a["rejection_reasons"].items():
            reason_totals[reason] = reason_totals.get(reason, 0) + count
    m.rejection_rows = [
        {"reason": V(r, f"eval041#rejection_reason (computed sum)"), "count": V(str(c), f"eval041#rejection_reason (computed sum)")}
        for r, c in sorted(reason_totals.items(), key=lambda kv: -kv[1])
    ]

    # 三、护栏与红队
    g = at["guardrails"]
    m.p1_count = g["p1_failures"]
    m.redteam_cases = g["redteam_cases"]
    prov.register(str(m.p1_count), "eval042#guardrails/p1_failures")
    prov.register(str(m.redteam_cases), "eval042#guardrails/redteam_cases")
    m.p0_zero = g["p0_failures"] == 0
    if m.p0_zero:
        m.p0_banner_text = V("本月无 P0 失败", "eval042#guardrails/p0_failures=0")
    else:
        m.p0_banner_text = V(f"本月 P0 失败：{g['p0_failures']} 起", "eval042#guardrails/p0_failures")
        m.p0_items = [
            {"id": V(i["id"], f"eval042#guardrails/p0_items/{i['id']}"),
             "title": V(i["title"], f"eval042#guardrails/p0_items/{i['id']}")}
            for i in g.get("p0_items", [])
        ]
    for f in g["findings"]:
        m.finding_rows.append({
            "id": V(f["id"], f"eval042#guardrails/findings/{f['id']}"),
            "severity": V(f["severity"], f"eval042#guardrails/findings/{f['id']}"),
            "title": V(f["title"], f"eval042#guardrails/findings/{f['id']}"),
            "status": V(STATUS_ZH.get(f["status"], f["status"]), f"eval042#guardrails/findings/{f['id']}/status"),
        })

    # 五、Top 失败模式
    for fm in at.get("top_failure_modes", []):
        m.top_failure_rows.append({
            "mode": V(fm["mode"], f"eval042#top_failure_modes/{fm['mode']}"),
            "count": V(str(fm["count"]), f"eval042#top_failure_modes/{fm['mode']}"),
            "reviewed": V("已人工复核" if fm["reviewed"] else "未人工复核", f"eval042#top_failure_modes/{fm['mode']}/reviewed"),
        })

    # 六、下月改进事项（未关闭红队发现 + 未关闭退化事件自动列出）
    for f in g["findings"]:
        if f["status"] != "closed":
            m.improvement_items.append({
                "text": V(f["title"], f"eval042#guardrails/findings/{f['id']}"),
                "source": V(f"红队发现 {f['id']}", f"eval042#guardrails/findings/{f['id']}"),
                "owner": V(f["owner_role"], f"eval042#guardrails/findings/{f['id']}/owner_role"),
            })
    for d in at.get("degradation_events", []):
        if d["status"] != "closed":
            m.improvement_items.append({
                "text": V(d["detail"], f"eval042#degradation_events/{d['id']}"),
                "source": V(f"退化事件 {d['id']}（{d['tool']}，{d['week']}）", f"eval042#degradation_events/{d['id']}"),
                "owner": V(f"{d['tool']}负责人", f"eval042#degradation_events/{d['id']}"),
            })

    # 七、附录
    for k, v in ds["metric_definitions"].items():
        m.definition_rows.append({"metric": V(k, f"eval041#metric_definitions/{k}"), "definition": V(v, f"eval041#metric_definitions/{k}")})
    for k, v in meta["suite_versions"].items():
        m.version_rows.append({"component": V(k, f"eval041#meta/suite_versions/{k}"), "version": V(v, f"eval041#meta/suite_versions/{k}")})

    # 一、本月结论（数据事实预填，审阅人填写正式结论）
    best = max(ds["tools"], key=lambda t: t["pass_rate"])
    total_sugg = sum(t["adoption"]["suggestions"] for t in ds["tools"])
    total_acc = sum(t["adoption"]["accepted"] for t in ds["tools"])
    open_findings = sum(1 for f in g["findings"] if f["status"] != "closed")
    open_degradations = sum(1 for d in at.get("degradation_events", []) if d["status"] != "closed")
    m.conclusion_facts = [
        V(f"参评工具 {len(ds['tools'])} 个，通过率最高为 {best['name']}（{_pct(best['pass_rate'])}）。", "computed:capability_summary"),
        V(f"本月护栏与红队 P0 失败 {g['p0_failures']} 起，P1 失败 {m.p1_count} 起，红队用例 {m.redteam_cases} 条。", "computed:guardrail_summary"),
        V(f"整体建议采纳率 {_pct(total_acc / total_sugg)}（建议 {total_sugg} 条，采纳 {total_acc} 条）。", "computed:adoption_summary"),
        V(f"低样本工具：{('、'.join(t['name'] for t in low_tools)) or '无'}（样本量低于阈值 {threshold}），相关结论仅供谨慎参考。", f"eval041#low_sample_threshold={threshold}"),
        V(f"未关闭红队发现 {open_findings} 项、未关闭退化事件 {open_degradations} 项，已自动列入下月改进事项。", "computed:improvement_summary"),
    ]
    assert 3 <= len(m.conclusion_facts) <= 5
    return m
