"""生成合成消费知识样例数据（60 条）用于 mini-demo 演示。

说明：全部为**合成示例数据**，品牌、链接、结论均为虚构，仅用于演示
schema、治理流程、检索与合规引擎，不含任何客户私有数据。
运行：python generate_sample_data.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path

OUT = Path(__file__).parent / "data" / "kb_sample.jsonl"

BRANDS = ["悦活", "清源", "麦禾", "沁凉", "安贝", "优仕", "禾木", "蓝汐", "朴物", "嘉选"]

# 品类 → (适用人群/场景, 该品类合理的产品特性)。做绑定是为了让合成数据读起来
# 符合常识（不会出现"小家电主打冷萃工艺、适合控糖人群"这种荒谬组合）。
TAXONOMY = {
    "包装饮用水": (["日常饮用", "户外运动", "办公室", "控糖人群"],
                ["低钠配方", "无添加蔗糖", "小包装便携", "冷链保鲜"]),
    "坚果炒货": (["办公室", "节日送礼", "户外运动"],
               ["小包装便携", "无添加蔗糖", "双滚珠设计"]),
    "婴幼儿配方奶粉": (["母婴喂养", "节日送礼"],
                 ["低敏配方", "高蛋白配比", "冷链保鲜"]),
    "护肤精华": (["日常护理", "节日送礼"],
              ["低敏配方", "冷萃工艺"]),
    "小家电": (["厨房烹饪", "办公室"],
             ["可替换滤芯", "双滚珠设计"]),
    "宠物食品": (["养宠家庭"],
              ["高蛋白配比", "无添加蔗糖", "小包装便携"]),
    "咖啡": (["办公室", "户外运动", "控糖人群"],
           ["冷萃工艺", "无添加蔗糖", "小包装便携"]),
    "食用油": (["厨房烹饪", "节日送礼"],
            ["一级压榨", "低钠配方"]),
}
CATEGORIES = list(TAXONOMY)

SOURCES = [
    ("国家市场监督管理总局抽检公告", "https://example.gov/inspection", "A"),
    ("方圆第三方检测报告", "https://example-lab.org/report", "B"),
    ("中国消费者协会比较试验", "https://example-cca.org/compare", "B"),
    ("品牌官方产品页", "https://example-brand.com/product", "C"),
    ("电商平台公开评价聚合", "https://example-mall.com/reviews", "D"),
]

TEMPLATES = [
    "{brand}{cat}在{scene}场景下主打{feature}，{metric}。",
    "{brand}{cat}的{feature}表现稳定，适合{scene}，{metric}。",
    "{scene}选择{brand}{cat}时，需关注{feature}，{metric}。",
]

FEATURES = [
    "低钠配方", "无添加蔗糖", "冷链保鲜", "小包装便携", "高蛋白配比",
    "低敏配方", "冷萃工艺", "一级压榨", "可替换滤芯", "双滚珠设计",
]

METRICS = [
    "第三方实测钠含量为标示值的 92%",
    "近一年抽检结果均为合格",
    "用户复购率处于同品类中等水平",
    "单位价格高于同规格均值约 15%",
    "开封后建议 7 日内用完",
    "曾因标签标识不规范被要求整改",
]

RISK_TAGS = [
    [], [], [],
    ["抽检不合格"], ["投诉集中"], ["标签标识整改"], ["添加剂争议"],
]

# 故意混入的违规表述，用于演示合规引擎检出（非真实宣传语）
DIRTY_SNIPPETS = [
    "该产品是最好的选择",
    "国家权威认证，销量遥遥领先",
    "可彻底根治相关问题",
    "100%安全无副作用",
]


def main(seed: int = 20260910, total: int = 60) -> None:
    rnd = random.Random(seed)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(1, total + 1):
        brand = rnd.choice(BRANDS)
        cat = rnd.choice(CATEGORIES)
        scene = rnd.choice(TAXONOMY[cat][0])
        feature = rnd.choice(TAXONOMY[cat][1])
        src_name, src_url, cred = rnd.choice(SOURCES)
        claim = rnd.choice(TEMPLATES).format(
            brand=brand, cat=cat, scene=scene,
            feature=feature, metric=rnd.choice(METRICS),
        )
        if rnd.random() < 0.15:  # 约 15% 混入待检出的违规表述
            claim += "，" + rnd.choice(DIRTY_SNIPPETS)
        row = {
            "id": f"kb-{i:04d}",
            "brand": brand,
            "category": cat,
            "scene": scene,
            "claim": claim,
            "source": {
                "name": src_name,
                "url": f"{src_url}/{i}",
                "published_at": f"2026-{rnd.randint(1, 9):02d}-{rnd.randint(1, 28):02d}",
                "credibility": cred,
            },
            "risk_tags": rnd.choice(RISK_TAGS),
            "compliance_flags": [],
            "updated_at": f"2026-{rnd.randint(6, 9):02d}-{rnd.randint(1, 28):02d}",
            "version": 1,
        }
        rows.append(row)

    with OUT.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"generated {len(rows)} synthetic entries -> {OUT}")


if __name__ == "__main__":
    main()
