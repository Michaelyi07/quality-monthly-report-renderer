# 消费知识库 mini-demo

> 对应 ClawHunt **#1339**（AI 购物助手：消费知识库驱动的 C 端助手与 B 端数据服务）第一阶段交付清单第 3 项。
> **零第三方依赖**（仅 Python 标准库，3.10+ 可直接运行），**不含任何客户数据**，全部为合成示例数据。

## 快速开始

```bash
python generate_sample_data.py          # 生成 60 条合成消费知识样例
python demo.py                          # 端到端演示：检索 → 风险标记 → 溯源答案 → 合规体检
python -m unittest discover -s tests    # 测试套件（41 项）
python api_server.py                    # B 端 API（127.0.0.1:8787）
```

B 端 API 演示密钥：`demo_free_key`（60 次/分）、`demo_paid_key`（600 次/分）

```bash
curl -H "X-API-Key: demo_paid_key" "http://127.0.0.1:8787/v1/search?q=奶粉&top_k=3"
curl -H "X-API-Key: demo_paid_key" "http://127.0.0.1:8787/v1/brands/蓝汐/risk"
curl -X POST -H "X-API-Key: demo_paid_key" -H "Content-Type: application/json" \
     -d '{"text":"最好的产品，可彻底根治"}' http://127.0.0.1:8787/v1/compliance/check
curl -H "X-API-Key: demo_paid_key" "http://127.0.0.1:8787/v1/audit"
```

## 与补交材料六项的对应

| 补交材料条目 | 本 demo 的实现 |
|---|---|
| 2. 架构、数据流、MVP 边界 | 采集 → 校验 → 入库 → 索引 → 检索 → 生成 → 溯源 → API 输出的完整链路；C 端 `generate()`、B 端 `api_server.py` |
| 3. 知识库数据治理 | `governance.py`：暂存区校验、近重复去重、冲突消解（高可信度替换）、版本快照与回滚、变更日志、双源交叉验证；`schema.py`：来源可信度 A/B/C/D 分级、新鲜度衰减 |
| 4. 检索/推荐/风险/溯源/权限 | `retrieval.py`：BM25 + 向量余弦 + RRF 融合、质量加权；`risk.py`：违规词规则引擎（绝对化用语/夸大宣传/疗效暗示/无来源数据声称）；`answer.py`：强制引用、无来源时明确拒答；`api_server.py`：API Key 分级鉴权 + 限流 + 调用审计 |
| 5. 里程碑 | M1 的产物（知识库 schema + 接入管道 + 基础问答）已可运行，M2/M3 在此结构上扩展 |
| 6. 第一阶段交付清单第 3 项 | 即本原型：可运行、可复现、有测试、有证据 |

## 目录结构

```
mini-demo/
├── consumer_kb/
│   ├── schema.py        知识条目 schema、来源可信度分级、新鲜度/权重
│   ├── governance.py    摄入校验、去重、冲突消解、快照回滚、双源验证、变更日志
│   ├── retrieval.py     中文分词（二元组 + 停用词）、BM25、tf-idf 余弦、RRF 融合
│   ├── risk.py          营销合规规则引擎（4 类规则，可扩展）
│   └── answer.py        答案生成 + 强制溯源 + 无来源拒答
├── tests/test_all.py    41 项测试（schema / 治理 / 检索 / 合规 / 答案 / API）
├── generate_sample_data.py
├── demo.py
├── api_server.py
└── data/kb_sample.jsonl 60 条合成样例
```

## 已验证结果（本机实测）

- 测试：`Ran 41 tests ... OK`（含「替换后溯源 id 一致性」「条目风险参与答案评级」「risk_summary 结构稳定」三条专项回归）
- 治理：60 条入库，校验拒绝 0 条，合规打标 7~10 条（含故意混入的违规表述被检出）
- 检索：查询「控糖人群适合喝什么饮用水」返回 3 条包装饮用水条目并逐条附来源链接
- 拒答：无关查询返回「暂无可信来源支撑该问题」，不编造结论
- API：无密钥 401；`/v1/brands/蓝汐/risk` 返回风险标签与双源交叉验证 `verified: true`；审计日志记录每次调用（含密钥前缀、档位、路径、状态码）

## 正式合作时的接入点

1. **LLM 生成**：替换 `answer._summarize()`，改为「检索结果 → LLM 生成 → 引用校验」，溯源结构与审计逻辑不变（`answer.py` 已注明接入点）。
2. **客户知识库**：签署保密与数据使用协议后，按 `schema.py` 的 schema 导入，治理流程与合规规则直接复用。
3. **向量检索**：当前 tf-idf 余弦为离线可复现实现，正式环境替换为向量模型 + 向量库，接口（`HybridIndex`）不变。
4. **渠道接入**：C 端首期接微信群或网页，复用 `generate()`。

## 数据声明

`data/kb_sample.jsonl` 中品牌、来源、结论全部为**合成的虚构示例**，仅用于演示数据治理、检索与合规引擎的行为，不含任何客户私有数据或真实品牌结论。
