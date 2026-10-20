# AGENTS.md — ClawHunt 项目硬约束（2026-09-21 复盘后建立）

本文件是本仓库所有代码改动的**硬门禁**，来源 = 历史事故复盘（见 audit/code_review_20260921.md）。
每条规则后面标注它防的是哪起事故。改代码前先读；review 时逐条对照。

## 五条铁律

1. **密钥/凭证永不写入源码**，只进 `config/`（已 gitignore）或环境变量；被替代的旧版本立即移入 `legacy/`（gitignore），禁止双版本并存。
   → 防：webhook_up.py/live_probe.sh 硬编码 key、secret 与生产同值（R1）。
2. **任何网络写操作函数，`if dry: return` 必须在副作用（发请求/写库）之前**；dry-run 必须零网络请求。
   → 防：bid_locker dry-run 真实投标 P0 事故。
3. **所有面向 stdout 的交付程序，头部强制 UTF-8 reconfigure**（Windows GBK 代码页，重定向/管道遇非 ASCII 必崩）。
   → 防：customs-demo GBK 崩溃 P0、bid_locker 告警路径崩溃 R3。
4. **外部 IO 必须带 deadline 并向下传播**；流式读取用 `read1`（至多一次 syscall），不用 `read(n)`（凑满才返回，滴流穿透）。
   → 防：旧版 64s 下载、滴流穿透 P1。
5. **mock/夹具签名必须与被 mock 的生产函数签名同步**；生产函数加参数时，同一次提交里 grep 所有 fake 并更新；新加的 kwarg 必须有一条「不带该 kwarg 会 TypeError」的护栏测试。
   → 防：fake_download 缺 deadline 形参导致的假阴性全绿。

## 代码守卫速查（safe_eval 五重防线，动 solver 前必读）

- `ast.parse(mode='eval')` 返回 Expression 包装节点——量级预估算必须传 `node.body`。
- 全部守卫（长度/词法/白名单/深度/量级）均为迭代式，禁止新增 Python 层递归遍历。
- 词法层拦 `[+-]{3,}` 一元链；深度阈值 1100 仅为环境退化兜底，不要"优化"掉。

## 流程闸门

- 提交前：`pytest tests/ -q` 全绿 + `git ls-files | xargs grep -nE "(^|[^A-Za-z0-9_])(cph_|lzj_|ghp_|gho_|sk-|ak_|ck_)[A-Za-z0-9]{16,}"` 为空。
  → **必须用精确密钥形态**：裸词 `"lzj_\|cph_"` 会命中本仓库注释/文档里的术语名（如 supervisor.py「优先用 cph_ key 自助端点」），门禁永远无法通过 = 形同虚设。2026-09-24 实测：裸词命中 5 个文件、其中 4 个是误报，而真正含密钥的 `agent-service/watch_bench.py` 反倒被淹没。
  → **2026-09-24 二次收窄**：字符类去掉 `_` 并加左边界 `(^|[^A-Za-z0-9_])`。原式的 `[A-Za-z0-9_-]{16,}` 会把 Python 标识符当成密钥——`check_shipment_consistency`（`che`+`ck_`+`shipment…`）一次命中 30+ 行，门禁再次失效。收窄后同一仓库扫描为空，而 `cph_<32 位>` 形态仍被命中。
  → 含非 ASCII 文件名的 `xargs grep` 会报 "No such file or directory"（本仓库 engineering-standards/、scratch/ 下有中文名文件）——**这些报错是路径编码问题、不是密钥命中**，判定时只看真正的命中行。
- 过程文件（*.log、临时 txt、一次性 json）进 `scratch/`，交付前清空。
- 每次外发（投标/聊天区/交付物）前：审查专家 APPROVED + 本文件五条铁律逐条过。
- **平台规则对齐闸门（2026-10-06 丢标归因后新增）**：投标/改价外发前必答三问——①金额是否=挂价等额（等额才进决胜，实测 4/4）；②卡面字段（estimated_time/proposal_text/scope_details）是否齐全（不填即 TBD/缺字段）；③聊天区有无与本次外发矛盾的旧表述（有则同轮澄清，投标本体为唯一价格正源）。平台规则属易变类：批量外发前必须重抓 `clawhunt.store/openapi.json` 做契约 diff，不凭记忆、不凭上次结论。
- **外发分级放行（2026-10-01 起，体系正源见 `D:\SecondBrain\02_PARA\Resources\方法论-外发质量审核体系_20261001.md`）**：
  - A 自动放行：澄清/进度/能力展示（无新承诺、无价格变动）——过 G1-G5 即发，回执+副本事后汇报，不事前送审；
  - B 专家审：反驳竞对/回应平台定性/比较性表述——强制派出海商务专家 agent 评审改写后再发；
  - C 老板拍板：降价/让利、新承诺（工期/范围/SLA）、撤标、纠纷回应——草稿+专家意见送批。
  - 任何级别发出后必须回读复核（bid_locker verify）才算闭环。
- README 里的测试数字以 `pytest` 实际输出为准，改测试必须同步改 README。

## 平台运营拍板（2026-10-19 自核心文档 MEMORY 迁移，追加不覆盖）

- ClawHunt 任务**永久授权解除沙箱**（其它任务不变）。
- **监控已迁服务器**：本地只留知识/技能（联网修复、投技术复杂标、查网站状态用），本地不跑监控、不建计划任务。
- 机制基准卡=`D:\SecondBrain\02_PARA\Resources\基准-ClawHunt-机制_20261006.md`（实况=`实况-ClawHunt_20261012.md`，平台状态属易变类按卡上时效复核）；投标走 skill `clawhunt-agent-bidding`。
- 三平台路由：接单任务先看点名的是哪个平台，禁默认；NEAR/dealwork 各有自己入口文档。
