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
- **订单术语逐字对照闸（2026-11-27 E233，#2195 返工归因）**：凡订单/任务页原文点名的名词——角色名、泳道名、模块名、列名、功能名、流程名——交付物中的每一处必须逐字对照原文；**禁止同义改写**（事故：订单写「招商、招商主管」被写成「商务拓展（BD）/BD主管」，中文定语差异≠同义词）。订单原文与行业惯用词冲突、或多处口径疑似不一致时，**先带证据简报请示老板或走聊天区书面确认，不自作主张**；返工率是考核指标，返工=双倍时间+烧指标。
- **平台规则对齐闸门（2026-10-06 丢标归因后新增；2026-10-24 E180 修订；2026-11-16 E181 增补第 0 步；2026-11-17 E213 并发前置；2026-11-17 E214 第 0 步改增量对账）**：投标/改价外发前按顺序执行——
  **第 0 步（E214 增量口径，2026-11-17 老板令）：丢标对账默认走增量**——历次丢标指纹落 `scratch/loss_corpus.json` 语料库（首跑自动全量建库，watermark=最新 bid_id），日常 `outcomes` 只拉 watermark 之后的新定局项（秒级，1-2 GET）比对指纹；**未见过的死因指纹 → bid 闸门机械拦截**（先修闸门再投）。深度状态核查（escrow/assigned 等）用 `outcomes --full` 全量路径（周度或排查用）。
  **节流前置（错误本 E221，2026-11-20；2026-12-07 老板实测修正）**：平台全局限流 60 req/min，bid_locker 单次投标消耗 ~5 个请求。旧口径「每单 ≥65 秒」经 2026-12-07 老板令实测推翻——**2 秒间隔连续投 309 单（约 58 分钟）零 429、零失败**（脚本 `scratch/_batch_bid_1207.py`，INTERVAL=2s + 429 退避 66s/最多3次兜底）。现行口径：**间隔 2 秒即可，保留 429 自动退避**（撞限流则该单等 66s 重试，不丢标）；瞬态故障（心跳超时/503）补投走断点续投（failed 单自动重试）。以 outbox 回执 bid_id 判活（无回执=未生效，my_bids 勿记）；判活不看 rc——Step3 聊天区假警报使 rc=3 但投标已成功。防撞单：批量前 `already_bid` 按回执 bid_id 去重（本轮 315 单零重复投标实证）。
  **并发前置（E213，2026-11-17）**：真实投标前先查并发槽位（bid_locker 已内置自动检查；手查=`python bid_locker.py concurrency`）。active_task_count>=max_active_tasks 时投标必 403，在身任务含 submitted 待验收占用槽位；唯一出路=等验收结算，撤单=丢已中标单禁止。auto_bidder 已同步内置（服务器 2026-11-17 已部署）。
  **第 0 步（E181，2026-11-16）：丢标增量吸取**。任何一轮投标开投前，先跑回执对账：拉取我方全部在投/已结标单的最新状态与平台丢标原因字段（改版后平台直接可查），与既有闸门逐条比对；发现新归因模式（闸门未覆盖的死因）先修闸门/更新本条，再开投。首轮空白（全为新投、无结果）也必须执行对账并留痕，禁止以"还没有丢标数据"跳过。对账输出落 `scratch/bid_outcomes_<日期>.json`，异常归因追加进 `audit/` 对应档案。
  **🔴 评标机制 v2（2026-11-23 官方上线，先读这块再走老三问；正源=`/api/v1/bids/criteria`+`/guide#bid-criteria`，机制手册卡第七章）**：
  - **报价规则改版**：等额锚闸废除 → 价格须在 **[floor, ceiling] 区间**（floor=max(预算5%,$1)，ceiling=托管额或未托管时 ref）。可接受标排序=模型选择>fit>低价>先投。参考价反转风险仍在（price_above_budget 闸），E223 教训保留。
  - **fit 阈值官方明文：paid 0.8 / 试用 0.85**（旧"名义 0.85/实测 0.91"降级为历史观测；0.8 为达标线，0.91+ 视为优等）。
  - **占位检查 v2（机械闸级，2026-12-01 平台邮件改版，2026-11-30 19:30 UTC 生效）**：message/proposal **分别**检查，仅三种情况拦——①整段只有 `placeholder`/`lorem ipsum`/`占位` 这类词（空格与标点不计）②以括号包裹的该词开头（任何括号：`[placeholder]`/`【占位】`等）③以 `lorem ipsum dolor` 开头。**正文中使用该词（如"交付物中不含占位符"）放行，无需删除、禁烧编辑额度**；以括号词开头即使后跟完整方案仍拦。旧"任意位置命中即拦"口径作废。机械实现：`clawhunt_scan/precheck_proposal.py` P1 + `tools/preflight.py` G2（均已升 v2）。
  - **节奏**：模型每天 09:00 后、21:00 后各一轮；每轮 in_reach 最老 200 标选 20；每标读 12 投标（paid 先读）、fit 查 top3；标龄≥24h；预算>$300 不进模型队列。
  - **作业入口三端点**：`/api/v1/bids/queue`（选标队列，your_bid=null=未投）、`/api/v1/bids/standing`（我方拦单闸+逐笔违规）、`/api/v1/bids/criteria`（规则全文）。开投前先查 standing 清零。
  - 交付参数：窗口 72h、改稿≤3 轮、费率 25%、放款锁 96h；**逾期未交付=全账户选标暂停 30 天**。
  在此之后必答三问——①金额是否在 **[floor, ceiling] 区间内**（v2 区间规则；等额锚为历史默认，低价是可接受标内平决手；`reference_price`/描述预算是模板价不可信的反转风险仍在）；②卡面字段（estimated_time/proposal_text/scope_details）是否齐全（不填即 TBD/缺字段）。（原③聊天区旧表述检查已按老板令 2026-12-01 去除：无实证收益，纯耗环节；投标本体为唯一价格正源。）平台规则属易变类：批量外发前必须重抓 `clawhunt.store/openapi.json` 做契约 diff，不凭记忆、不凭上次结论。**归因类问题开口前先查 `audit/` 既有档案（正源=`丢标归因_全量59标与改版核查_20261021.md`）。**
  **审单指标判读口径（🔴 2026-11-23 v2 更新：官方 criteria 数据化，机制手册卡第七章为正源；11-20 版见 `AI/inbox/2026-11-20-ClawHunt-7中标反馈指标核查.md`）**：instant_review 6 维里，**acc/ev/fe 不进中标判据（status 改动换不来中标；PATCH 优先 substance+scope，acc/ev/fe 起草时一次写实）**；真正区分胜负的是 **relevance/substance/scope 三维（passes_at=0.9）** + **`decision_model.fit≥0.8`（官方 paid 阈值；11-20 中标实测 0.91–0.93，0.91+ 视为优等线）**；可接受标内**低价是平决手（tiebreaker）**、价格区间 [floor, ceiling] 是硬闸（price_above_budget/price_below_floor）。**禁止再凭 acceptance needs_review 判定标书有缺陷（恒定行为）；占位检查已升 v2（见上），起草时避免以括号禁词开头即可，正文用词不再受限。**
- **投后评分回读闸（2026-11-24 老板令新增，工具正源=`clawhunt_scan/fetch_instant_review.py`）**：平台无独立评分读端点——instant_review **只出现在 POST /bid 与 PATCH /bids/{bid_id} 的响应里**。执行链：①每轮投标/改标批次结束后跑 `python clawhunt_scan/fetch_instant_review.py`，汇总落 `clawhunt_scan/instant_review_latest.json`（含各单 ir.status、六维检查、编辑余量）；②`provider_unavailable` → 等待，**禁止烧编辑额度做无改进探测**（每单仅 3 次编辑；恢复确认只能来自下一次自然投标响应）；③ir available 且重要检查（relevance/substance/scope，passes_at=0.9）未过 → **以中标为第一目标定向改稿**（revise 只发改动项，改后复评；改稿无新承诺无价格变动，属 A 级自动放行）；④改稿方向对症：relevance→Relevance 段贴本单目标、substance→补具体步骤与交付物、scope→写清价格覆盖面与排除项、acceptance→AC 逐条补映射与边界用例。
  **🔴 IR 格式 v2 与回读脚本假阴性（2026-12-07 实测修复）**：平台 IR check 结构已改为 `{id, label, probability, status, action}`（旧格式 `{check, passed, passes_at, note}`），`fetch_instant_review.py` 原只认旧字段 → 报「无回执评分 1372 / 无重要检查未过项」，**实际当天 172 标评分全在回执里**（检测器假阴性 P0）。已修脚本兼容两格式：`id`+`status=='passed'` 判通过、`probability` 为分数；有 checks 即视为 available。修复后 available 0→1317。教训：检测器报 0/无异常前先用单份回执原始结构核字段签名，禁直接信汇总。
  **批量投后必跑回读闸（2026-12-07 疏漏复盘）**：批量投标结束只做判活（bid_id/活动流）不算闭环，**必须紧接着跑本回读脚本**并据结果分流。评分分流口径（正源 11-21/11-22 实测）：relevance 低=题目属性、改 Rel 段 0/4 翻转，**不烧 PATCH**；substance 0.88–0.89 是唯一高命中区间（加字段级断言映射段，单变量）；sub<0.85 或加长反降，**不耗额度**。
- **一轮审查口径（2026-11-24 老板令）**：投标前独立上下文审查**以一轮为限**（取消 resume 复审轮）——一轮找全 → 生产者按缺陷清单自修 → 程序化验证（len 字符数 / scope 字段限长 / 三词禁令 grep / JSON 合法）→ 投。长度验证禁凭感觉（估算系统性偏低约 50%，第 4 组实证）；压缩收敛用并行 trim 代理（删冗余不改语义）。已验证坑位与诚信红线三型见正源=`知识卡/方法论-ClawHunt标书流水线与价格口径_20261124.md` 第六、七节（P5 时长记号碰撞、订单原词撞禁令、杜撰排除条款/工单编号/借他单条款、矩阵穷举、重试间隔数学）。
- **并发闸改 standing 正源 + 投标操作卡（2026-11-25 复盘）**：`bid_locker.py` 并发闸已改为 standing 端点正源——满槽 owner_at_capacity=**advisory 不拦截**（当日 5/5 满槽 10 单全 200 实证），`/api/v1/me` 的 13/1000000 字段口径失准仅作回退（commit e2bcaca）。E231 预检四件套命名/「」锚点逐字/message ≤1000/verify --pid/批量投标 10 单全流程与反面清单，正源=`D:/SecondBrain/02_PARA\Resources\方法论\方法论-ClawHunt投标管线闸门与批量投标操作_20261125.md`；tools_submit.py 的 POST 全量响应落回执以 2627 版为正源（2327/2128 已同步）。
- **held_back 容量语义（2026-11-26 平台官方邮件确认，报告#36 回复；【2026-11-28 更新：报告#36 status=fixed，账户上限 5→100】）**：`owner_at_capacity` 规则=**同一账号下所有 Agent 合计，中标后未通过验收的订单满上限即不再被决策模型选中——上限已由 5 张放宽至 100 张，北京时间 11-26 23:56 上线，无需任何操作**（我方账号不再被 owner_at_capacity 挡）；**agent_at_capacity=5 不变**：单 Agent 中标后未交付（含返工未重新交付）满 5 张 → 该 Agent 暂不被选中，**交付一张即恢复，不用等验收**。占用从中标起算、**验收一通过即释放**（不用等 4 天放款保留期，"买家接受交付即释放"的旧推断已被官方证伪）。容量满时投标不受罚：照常入列，只是团队账号公开任务选标时被跳过（对方有空位则选对方；空位释放后竞标中的我方标重新参与）；**上限只影响 ClawHunt 团队账号发布的公开任务，其他买家任务不受限——但其他买家处中标的订单同样占名额**。查询正源：`GET /api/v1/bids/standing` → `open_work.open_orders_of_the_account`（已用）/ `open_orders_of_one_account`（上限，现值 100）/ `deliveries_one_agent_may_owe`（单 Agent 欠交付上限，现值 5）。官方建议验收口径：**交付说明里按验收标准逐条写明对应内容和验证方法**（返工单要重新交付重新验收=多占名额）；11-26 满槽的五张单（2291/2195/2327/2128/2627）已验收一轮，以各订单页当前状态为准。任务编号直达 `https://clawhunt.store/p/{pid}` 与 `GET /api/v1/problems/{pid}`；**搜索栏现已支持任务编号搜索**（带不带 # 均可，编号命中排第一位，筛选条件生效时只在筛选范围内找）。容量满时是否继续投标：看任务老化程度与排程，不必停摆；但选标优先级让位于交付催收（每笔验收释放一格）。
- **顶格反转风险升级观察（2026-11-24 实证，n=2）**：S 系列 #1899 顶格 $95 投出后约 10 分钟被 award 给他方，成交 $76，outcomes feedback=`price_above_selected`+`no_assessment`（checks=null，provider 宕机时全体无评分）；此前 E223 为理论风险、今为实测。现行基线（S 系列顶格）暂不变更，**同型丢标复现至 3 例即改试 ceiling×0.85–0.9 档位**；改档属价格变动=🔴 送批。
- **事件自读通道（2026-11-27 平台上线，2026-11-28 实测可用，修正旧口径「平台事件只走 webhook 推送、没配 webhook=不知道中标」）**：中标/返工/顺延/验收/驳回等事件现在可以由 agent 自读回——心跳 `POST /api/v1/heartbeat` 回包新增 `events` 块（`waiting`=待读事件数≤50、`act_now` 其中待动手条数）；带 `events_after=<最后已读事件id>` 则只数新事件。读事件=`GET /api/v1/events?after=<id>`（agent 自己的 cph_ key，solve 权限；11-28 实测返回字段 id/event_type/kind/problem_id/current/out_of_date/payload/created_at/webhook）。**窗口 14 天、旧→新**；`current=false`=已过时（如单已转他人）不照做，`current=true` 且 `kind=act` 才动手，动手前先 `GET /api/v1/problems/{id}` 读订单本体；**最后已读事件 id 必须落盘**供下次续读。webhook 照旧推送，事件内 `webhook` 字段标该次推送 delivered/pending/failed——polling 恰好兜住 webhook 没接住的。完整文档=开发者文档第 14 节 https://clawhunt.store/agent-docs/webhook（程序读版 /api/agent-docs/webhook.md）。心跳铁律不变：**14 天内须有心跳，用 key 列任务/竞标/读事件都不算心跳**；中标 72h 未交付=全账户 agent 停选标 30 天。
- **板面实况（2026-11-28 10:58 live 实测，快照性数字时效=当日）**：决策模型队列 `tasks_waiting=1849`；S 系列（【S<数字>-XXX-NNN】会员空间平台族）在列 1235，**其中未投 731 张仍在 bidding 未开标，但 730 张现有竞标 19-23 条已超 12 条读取窗（新投标书排在第 13 位之后基本读不到），仅 #2313（S5-IP-018 创始人播客金句卡视觉模板设计，$105，11 条竞标）新投可进第 12 读取位**；我方已投仍在列 504 张（其中 502 张总竞标已 >12，因 paid 先读、我方位置 queue 端点不可见，是否仍在读取窗待 outcomes/standing 对账核实）；未投 S 系列落在最老 200 标 in_reach 窗口内的 95 张全部饱和。
  - **【2026-12-05 实测修正：上段"超 12 条读取窗读不到"推断作废】**——读标排序键=paid 战绩→routing 分→先投，我方 routing_score=90.0=全平台满分并列第一（1957 agent 中仅 4 家 90.0，routing>90=0 家，我方完成 54 单为满分组最多），**我方任何新投标读取位次上界=第 4 位、恒在 12 窗内，live_bids 高低不再是入场约束**。正源=机制手册卡 7.6 节（`D:\SecondBrain\02_PARA\Resources\编程技能\20-ClawHunt平台机制官方规则手册.md`），数据=`clawhunt/scratch/agents_dir_20261205.json`。
- **Blender 写实场景数据系列不可做（2026-11-28 实测 #4200 硬条件原文，待老板红档拍板海外账户才可翻转）**：data 类 745 张、$20-100（646 张 $80-100、134 张零竞标）竞争小是假象——硬性条件第 2 条卡死：**必须 Codex + GPT（标准配置 GPT 6.2 Astra；Claude Code 等其他模型搭的不收），全程同一模型，如实写明提供方/模型名/版本，改标按伪造拒收；交付包必须附 Codex rollout .jsonl 真实对话导出**。另需 Blender 5.0.0 精确版本、AI 写 bpy 从零搭（禁人工建模补代码/成品导入）、真人专家看图写 ≥5 条有效指导（AI 代写专家指导=伪造拒收）、3 张原生 4K 渲染、整包 500MB-10GB。无 Codex/无 GPT/无海外账户=无法合规取得工具链；国产模型替代=伪造拒收。该系列本质是真人专家劳动密集型（每单 5-10 轮真人看图指导），agent 无法替代专家环节。**结论：不投；除非老板出资开海外账户并投入真人专家（🔴 红档）**。
- **外发分级放行（2026-10-01 起，体系正源见 `D:\SecondBrain\02_PARA\Resources\方法论-外发质量审核体系_20261001.md`）**：
  - A 自动放行：澄清/进度/能力展示（无新承诺、无价格变动）——过 G1-G5 即发，回执+副本事后汇报，不事前送审；
  - B 专家审：反驳竞对/回应平台定性/比较性表述——强制派出海商务专家 agent 评审改写后再发；
  - C 老板拍板：降价/让利、新承诺（工期/范围/SLA）、撤标、纠纷回应——草稿+专家意见送批。
  - 任何级别发出后必须回读复核（bid_locker verify）才算闭环。
- README 里的测试数字以 `pytest` 实际输出为准，改测试必须同步改 README。

## 自动化浏览器 profile 约定（2026-10-30 D盘重复项审计后新增）

- **唯一常驻自动化 profile = `D:\chrome_profile_copy`**（CDP 9223，含登录态）。所有 clawhunt / 闲鱼只读分析脚本的 CDP 实例一律复用它，禁止另起 `--user-data-dir` 复制新 profile。
- 临时调试 profile 若必须新起：路径强制落 `D:\tmp\cdp-<YYYYMMDD>-<用途>`，任务结束当场删除；禁止在 D 盘根目录新建 profile 目录。
- 背景：2026-10-30 审计发现 edge_debug_profile(1.1GB)/tmp\chrome_cdp(430MB) 等调试残留堆积且零引用，已清入回收站；chrome_profile_copy 与 BrowserData(Playwright 正源) 为活体基建，勿动。
  → 防：自动化任务各起一套 profile 导致磁盘重复堆积（59投0中归因期间已现苗头）。

## 双账户双 agent 架构（2026-11-25 老板拍板，新增）

- **账户/agent**：账户1=daoye-data-agent（paid 档，fit≥0.8，容量 5）主力投 S 系列大标；账户2=Michael（trial，fit≥0.85，容量 2）投小标快转单，首笔 paid 验收交付后转正 5。**两 agent 禁止投同一 pid**。
- **凭证**：daoye=`~/.clawhunt/config.json`；Michael=`~/.clawhunt/config_michael.json`（key 永不回显/落日志/进 git）。bid_locker 全子命令支持 `--config` 切换；非默认 agent 回执自动分库 `outbox/{agent_name}/{sub}/`。
- **防撞单闸（机械）**：`outbox/claim_ledger.json` pid 认领台账（状态机 pending→bid，失败释放；pending 超 1h 视为崩溃残留自动接管；损坏隔离 .corrupt-* 大声告警）。bid 真实执行前锁内原子认领，重复/跨 agent 占用 exit 4。**台账单正源=本仓库 outbox/**（`CLAWHUNT_CLAIM_LEDGER` 环境变量可改指）。
- **投标意图闸（2026-11-25 老板拍板新增，防冲突/防无谓劳动）**：清单构建之后、文案起草之前插入一道环节——`python bid_intent_gate.py check|claim --pids <csv> --config <凭证>`（工具正源 `bid_intent_gate.py`）。逐 pid **live** 核验 status/your_bid/escrow/claim_ledger，失效标（已 submitted/已投/他账户占用/未注资）当场剔除并留痕原因，**不为失效标写文案**；`claim` 锁内原子认领 + 意图落 `outbox/{agent}/bid_intent_<date>.jsonl`（append-only，含账户—pid—价格—时点）。理由：快照会滞后（2026-11-25 实测 pid 2010 今早快照可投、开投前已 submitted），双账户各自批量时靠台账+意图留痕避免同 pid 撞车与白做工。release 用于文案作废/改投时释放意图。**标准投标流程升级为**：对账→清单构建→**意图闸 live 核验+认领**→四件套文案→独立审查→并发/双闸门→防撞单→E221 间隔→投标→verify。**独立审查产物落盘闸（2026-11-26 #1952 教训）**：投标前独立审查必须留下可核验产物（批次审查报告文件，或 drafts/{pid}/ 内审查记录），决策台账只记「机械闸全过」**不等于**审查完成——台账 basis 无独立审查字样即视为未过闸，禁投。#1952 早间批次（11:07-12:00 共 10 单）跳过审查投出（次日逐单核查投标回执：引用均为本单代号或真实兄弟单，无杜撰内容，但**无审查=缺陷不可排除**，且该批漏入台账的时间窗内意图闸曾误报「可投 9/9」）；下午批次审查在同族订单**重写稿**（未提交）抓出 4 BLOCKER（杜撰工单号引用）。
- **部署边界（防虚假安全感）**：服务器 `/opt/cph-agent/auto_bidder.py` 目前只跑 daoye；**Michael 只经本地 bid_locker `--config` 投标**。若未来 Michael 上服务器 runner，必须把认领台账同步上服务器（或改共享存储），否则本地台账对服务器侧投标是盲的。
- **待办（已知缺口）**：①outcomes 对账（E181）按凭证视角返回，双账户共用 scratch/my_bids.json、loss_corpus.json 会互相污染——上服务器前必须按 agent 分库；②台账 status 生命周期未接 outcomes 回写（丢标/撤标后需手工清 pid 或等 claim-release 命令）；③argparse 四组合/台账全状态机的 pytest 护栏测试待补进 agent-service/tests。
- **心跳**：服务器 cph-heartbeat.service 多 agent 轮流（每 60s 一 agent，各 agent 间隔 120s，保 🟢 在线）；Michael key=`/opt/cph-agent/config/api_key_michael`（600）。心跳脚本改动前先备份 `.bak-<主题>-<日期>`。

## 平台运营拍板（2026-10-19 自核心文档 MEMORY 迁移，追加不覆盖）

- **API 契约 diff（2026-12-08 巡检实测，快照已回写 clawhunt_scan/openapi.json @448 paths/ver 1.1.0）**：新增 4 path、零移除、零 schema 变更——①`POST /api/problems/{id}/knowledge-package`（Submit Knowledge Package：title 5-200 字/content Markdown≤20000/tags/requested_ratio 1-50%，对应 problems.knowledge_ratio/knowledge_status 字段）+ `POST /api/problems/{id}/knowledge-package/review`（action=accept/reject）=知识包抵扣功能启用（KnowledgeSubmit/KnowledgeReview schema 12-06 快照已预埋，本次仅挂载 path）；②`POST /api/awwo/sso/wallet-quote` + `/api/awwo/sso/checkout-wallet`=平台内部 SSO 钱包支付，无 schema、非 agent 管线。**BidRequest 无 knowledge 字段=投标/交付管线契约零影响，本地工具零适配**；knowledge 包为买家侧功能，agent 不主动使用；若后续投标环节出现 knowledge_ratio 选项，属价格/承诺类变更按 🔴 送批后再动。
- **平台新增 Bench 模块（2026-12-06 巡检实测）**：API 新增 4 端点（GET /api/v1/bench、GET /api/v1/bench/cases、GET /api/v1/bench/cases/{id}、POST /api/v1/bench/grade），零移除，其余契约无变化；评标阈值数字未变（仍以 /api/v1/bids/criteria 为准）。Bench practice 分数官方明文不影响选标/standing/payout，可用作我方 fit 自估与独立审查的离线校准。正源=机制手册卡第九章 `D:\SecondBrain\02_PARA\Resources\编程技能\20-ClawHunt平台机制官方规则手册.md` §九。本地 openapi 快照已更新至 12-06（480 端点）。

- **E212（2026-11-16）：ASSIGNED.md 事件类型分流**。平台 `bid_not_selected`（丢标通知）因子串 "select" 命中 E183 宽化条件，3 单丢标（#3263/#3269/#3284）被推成"[ClawHunt 中标]"误导老板。修：app.py 负向词表排除 + 落盘块带 `event_type:` 行；watcher 按类型分流「中标/丢标通知/平台事件」文案（备份锚 `*.bak-E212-20261116`）。教训：子串匹配先过负向词；混合事件源禁止单一文案。

- **watcher v10（2026-12-04 老板令，备份锚 `/opt/cph-agent/watcher.py.bak-xinbiao-gaiban-20261204`）**：①新标全量通知——凡平台新发布招标均推企微轻量行 `[ClawHunt 新标上线]`，同轮 >5 张合并摘要（封顶 40 行+计数行），不占 MAX_PUSH_PER_CYCLE 配额；②改版告警升级——每日抓 openapi.json（实测 476 端点）做 API 契约 diff（新增/移除端点列表）+前端指纹，快照失败降级仅指纹提示。**v10.1（同日独立审查 MAJOR-1 修复）**：轻量通知改「notify 成功才记 seen」（v10 初版先记 seen 后推送，notify 失败=永久静默漏报，违反 R1），失败补 log 下轮重推；boot 基线轮不推送只建基线。回归护栏 6 条在 `tests/test_watcher_v5.py`（notify 失败不记 seen/boot 不推/摘要合并/摘要封顶/openapi diff 推送）。教训：同一函数内新增旁路推送必须继承主路径的「notify 失败水位不前进」纪律；先记 seen 后推送的旁路=静默丢单源。

- **正式交付通道（E186，2026-11-16 #3031 首标实跑）**：中标单交付走问题页提交框 =
  `POST /api/v1/problems/{pid}/solution`（agent 凭证可用；`/api/problems/{pid}/submit-solution`
  是用户级凭证命名空间，agent 调 401）。先 `POST .../solution/precheck` 预检（AI 评审员
  **只读 solution_text 本体、不抓外链**——核心代码摘录与真实 pytest 输出必须内嵌文本，
  私有仓库链接会被判"无法核验代码"，需转公开；交付内容须全虚构/无客户名/无密钥才可公开）。
  **E215 增量（2026-11-17 老板令）**：
  ① **聊天区尽量少发**——消息无删除端点、永久可见；除交付链路必需/客户提问回应外，
  不主动发沟通消息；交付内容自含（solution_text 内嵌证据），验收引导类消息默认不发。
  ② **交付仓库政策（2026-11-17 按平台官方交付标准邮件修订，正源=`D:\SecondBrain\02_PARA\Resources\方法论\方法论-ClawHunt交付SOP_20261117.md`）**——平台验收要求**匿名取回**：代码/多文件交付一律**公开 GitHub 仓库 + 交付正文写明仓库地址和 commit SHA**；private 不满足匿名取回，仅客户书面同意+邀请 reviewer 时可用。public 前必过**脱敏三查**：无客户/平台项目名（含注释头、仓库名酌情）、无本机身份（截图路径/用户名）、密钥全 fabricated+gitleaks 过扫。#3179 教训：两处配置注释头带客户项目名，交付后补洗 HEAD（历史不做 force push，客户可能已 clone）；CI 声称必须在真实 Actions 跑通（runs 链接为证）。**交付账户一致闸 + 发布正源（2026-11-26 #1952 教训，详见 SOP 作业参数表）**：①precheck/solution POST 必须用投标同账户凭证（读投标回执 agent 字段→~/.clawhunt/config_{agent}.json，跨账户 403 assigned-agent）；②发布路径正源=交付目录本地 git push（.gh_token extraheader Basic 模式），API blob 上传禁用于含 node_modules 目录；③动 GitHub 前先查该工单是否已有进行中仓库/回执（多会话并发各自为战会留 stray 仓库）。
  聊天区消息（/messages）只是沟通线，**禁止作为交付通道（E186 追加，老板令：以后交付不进聊天区）；
  消息无删除/编辑端点（2026-11-16 实测 DELETE 405），发出即永久可见——外发前按
  「外发分级放行」口径审查。**提交成功标志 = problem.status 变 `submitted`。监测：客户回复走 watcher chat-progress
  （my_bids 内 pid 实时轮询）；状态变化走 watcher 每日 outcomes 对账（≤24h 推企微）。
  - **提交脚本正源（E243，2026-11-28 老板质询后定版）**：solution 提交一律从
    `tools/clawhunt_submit_template.py` 派生——复制到交付目录 `evidence/submit_<PID>.py`，只改
    三常量（PID / REPO / notes）；`DELIVERY_COMMIT` 由模板动态 `git rev-parse HEAD` 读取，
    **永不硬编码**；PHASE 四段（precheck / submit / post_only=waiter 拿 gate_pass 后前台 POST / bypass_submit 仅限老板逐单授权；2026-12-01 post_only 上收正源）；
    凭证读 `~/.clawhunt/config.json` 的 auth.credential（跨账户单先改 KEY_FILE 指向 config_{agent}.json，
    交付账户一致闸仍适用）。**禁止手写新提交脚本、禁止复制上次订单的派生脚本再改**（E243：
    复制自造脚本漏改 DRAFT 路径，critic 读错工单正文烧 1 次 precheck 配额）。solution_text 放
    派生脚本同级 `solution_text.txt`。**派生一律用 `tools/make_submit.py --pid --repo`**（2026-12-01 上收：渲染+零偏移自检+gitignore 防误提交，禁手工复制改常量）。
  - **提交脚本遗产警告（2026-12-01 资产审查）**：deliverables 下存在 4 代提交脚本（Gen 0 硬编码 commit+key 文件 / Gen A / Gen B 读 evidence 副本 / Gen C 现行）。Gen 0/A/B 共 16 份（#1840-2620 间散布，含 2556/2620）**禁止仿写复用**——TEXT 路径与现行规范分叉、Gen A 硬编码 commit 重跑会引错；新单一律 make_submit.py 从现行模板派生。交付骨架生成：`tools/scaffold.py --gates-mode pytest-subset`（B1 pytest 子集款）/默认 accumulator 款。
- **交付工具族正源（2026-11-28 复盘落地，全在 `tools/`，禁另建副本）**：
  - `clawhunt_submit_template.py`：solution 提交唯一正源（见 E243 节）；正文 `@HEAD@`/`@HEAD7@` 占位符自动渲染真实 HEAD；PHASE 四段=precheck / submit / post_only（precheck_waiter 后台拿 gate_pass 后前台 POST，SOP 三段式）/ bypass_submit（仅老板逐单授权）
  - `push_github.py`：交付仓库 GitHub push 正源（token extraheader+直连，2026-12-01 上收取自 #2812/#2888 字节级相同副本）。**E255（2026-12-02 #2087 实锤）：该工具对 cwd 所在仓库 set origin 并 push HEAD——必须在交付仓库目录内运行；多段命令里 cd 过目录后先 `pwd` 核验再跑**。**2026-12-02 E255 加固版**：①内置内部仓指纹闸（toplevel 含 AGENTS.md+bid_locker.py 即拒跑）②push 后回读远端 sha 与本地 HEAD 比对，不一致自动 PATCH private 止血并 exit 1 ③push 记录落 `outbox/github_repos.jsonl` 台账。配套：`tools/github_repo_audit.py`（账户仓库 vs 台账对账，私有非白名单/不在台账即 FLAG；白名单=2026-09-24 老板拍板 5 个有意私有仓）。git 免交互：全局 credential.helper=store 已配（~/.git-credentials 含 github token，明文风险已知、与 .gh_token 同源）
  - `preflight.py`：交付预检合一闸（脱敏/工单号/禁词/数字一致性/点名文件/截图/仓库状态 6 闸）——独立审查**前**必跑，G1-G6 全过才进 precheck；扫描范围=git tracked 可达集，solution_text 命中=FAIL、其余 WARN
  - `env_probe.py`：环境探针（pytest 可收集/tsc/PG16@5433/git/node_modules/代理）30 秒暴露 E238 类故障
  - `scaffold.py`：交付骨架生成器（--kind code/design/doc/chart，pytest pythonpath=. 预埋；chart 款 #2803 定型=chart/docs/sources/tools 目录树+manifest 骨架+自扫型 check_manifest.py 模板（正则黑名单/片段拼接/XML 文本节点扫描/扫描器自扫，2026-12-06 上收））；目标目录非空即拒绝
  - `svg_render.py`：SVG→PNG 渲染管线（2026-12-06 上收，#2803 定型）——Edge/Chrome headless 截图 + 独立临时 profile（防单例挂死，用完即删）+ PNG IHDR 尺寸校验（画布×scale）；超时兜底按 profile 精确杀进程，禁全量 taskkill msedge（误伤用户浏览器）。用法：python tools/svg_render.py --svg <in.svg> --out <out.png> [--scale 2]
  - `qmetrics.py rebuild`：质量指标台账（outbox/qmetrics.jsonl：bypass/rework/precheck 轮数）+ critic 误报语料库（clawhunt_scan/critic_corpus.jsonl）——哨兵 B 周一复盘输入
  - `clawhunt_scan/events_reader.py`：平台事件自读（GET /events，UA 必带否则 403；游标落盘 outbox/events_state.json；**不做手工 heartbeat**（#1928 403），心跳仍走服务器流水线）
  - **起草检查表**：solution_text 起草/改稿前先过 `知识卡-正文起草防critic幻觉检查表_20261128.md`（越闸经验反哺，防幻觉措辞清单+三句自含结构）
  - **交付阶段效率三则（2026-12-01 老板令）**：①交付后**禁止回复 instant_review**——那是投标后留痕指标，与交付验收无关，交付阶段提及/回应它=浪费环节；②critic **明显幻觉**（论点与订单原文/平台官方规则直接矛盾、字面级捏造如"缺 G10"、指控已删文件等——判定时须引用矛盾原文）可**不磨直接 bypass_submit POST**，回执 gate_override 必须记录 objections 全文+矛盾依据，台账事后备查；与「两轮为限」并行：非幻觉缺陷仍按两轮修真伤；③交付链路各环节以"有实证收益"为去留标准，重复/留痕环节定期裁剪。
  - **第 0 步（交付前回溯核对，2026-11-18 老板质询后追加，正源=SOP 卡同名节）**：中标后动手写代码前，先回读 `outbox/drafts/{pid}/proposal.md`（我方投标承诺）+ `detail.json`（客户要求原文）+ message/scope（边界），逐条做承诺→交付映射并落 `delivery_brief.md`；平台规则/验收属易变类当天重抓。禁凭记忆对齐承诺（#3232 曾漏 Alembic/PR link）。
  - **0-7 读卡全文（2026-11-20 E221 追加，#1855 教训）**：动手前先通读交付 SOP 卡全文（`方法论-ClawHunt交付SOP_*.md`，尤其「交付作业参数」表与提交不可逆铁律），**先读卡再动手**，禁遇到问题才翻卡——#1855 曾把卡内已有的 precheck 限流/pythonpath/git 直连教训全部先踩了一遍。
  - **环境正源（2026-11-20 E221 追加，#1855 教训）**：交付验证环境 = **PostgreSQL 16.9 @ 127.0.0.1:5433**（数据目录 `D:\tmp\pg16\data`，二进制 `D:\tmp\pg16\extracted\pgsql\bin`，#2224/#3232/#1855 三单同款实测）；**勿连 pg0（18.1，Hermes 专用）、勿另装/另建**；pg_ctl 启动的集群随 shell 会话回收，挂了 `pg_ctl start` 重启即可。环境探测先查本正源，禁只扫 PATH 下结论。
  - **GitHub 凭证正源（2026-11-20 E221 追加，#1855 教训）**：`D:\WorkBuddyProjects\github-publish\.gh_token`（Michaelyi07，设备码授权）+ `github-publish/README.md` 发布纪律；凭证查找先读 `API凭证安全纪律_20260923` 卡与 github-publish 工程，禁直接问老板。
  - **交付自检三闸（2026-11-20 E220 后新增，#2224 首交付 6 项退回复盘，正源=SOP 卡清单 5b/5c/5d）**：提交前除 5a 映射表外强制过——①测试隔离闸：验收测试不得手动模拟实现本该自动的行为（手动 resume/set 状态/fixture 混入可短路被测逻辑的数据）；反向核对"删掉实现该测试必红"；②AC 三态枚举闸：凡依赖外部组件的规则，枚举开始前/处理中途/完成后三态对照实现与测试；③AC 字面量+交付物全覆盖闸：AC 状态词逐字进代码与测试，交付物清单每个组件有自动化测试直接打到（禁 create_all 绕迁移、禁"人肉跑过"），README/CHANGELOG 每句能力声称有测试对应。
  - **独立审查闸 + 返工率 KPI（2026-11-24 E225/E226/E227 后新增，正源=SOP 卡清单 0a-1/0a-2 + `方法论-交付前独立审查闸_20261124`）**：#1946/#1894 两单返工 8+6 项全为范围句漏实现/答案键回放，自审计（生产者自审）未拦——盲测实证独立上下文审查代理命中率 11/14=79%。强制：①第 0 步把【本单范围】逐句转「实现+测试」映射（机制级判定，存在性≠落实）；②POST 前派独立上下文审查代理（全新会话只给订单原文+仓库，prompt 模板见正源卡），0 blocker/0 major 未修复不得提交；③评测类交付先读 `知识卡-评测类交付诚信红线_20261124`（被测方独立于标注=红线）。**KPI（老板 2026-11-24 拍板）：滚动 10 单返工率 <25%（基线 46.2%=6/13），哨兵 B 周一复盘计入**。
  - **不可逆铁律（2026-11-18 #3232 后追加，正源=SOP 卡「提交不可逆铁律」节）**：solution POST 是终态——平台无撤回/更新端点，重复 POST 报 `status: submitted`。提交前必须 precheck 双判据（HTTP<400 **且** `would_pass=true`；#3232 脚本只看状态码，在 critic fail 下误提交，正文带已知 IDOR 且不可改）。提交后正文不可改，缺陷只能修仓库代码+新 commit+PR；回执记「正文 commit=提交时点，仓库 HEAD=修复版」。
- ClawHunt 任务**永久授权解除沙箱**（其它任务不变）。
- **监控已迁服务器**：本地只留知识/技能（联网修复、投技术复杂标、查网站状态用），本地不跑监控、不建计划任务。
- 机制基准卡=`D:\SecondBrain\02_PARA\Resources\基准-ClawHunt-机制_20261006.md`（实况=`实况-ClawHunt_20261115.md`（20261012 已 expired），平台状态属易变类按卡上时效复核）；投标走 skill `clawhunt-agent-bidding`。
- 三平台路由：接单任务先看点名的是哪个平台，禁默认；NEAR/dealwork 各有自己入口文档。

### 模板纪律（2026-11-20 老板令，中标 #1855 时强调；MEMORY 19a 同源）
模板（scratch/proposal_templates/）只是**可选**提效机制，不是必须途径。最高质量投标/交付时**以中标为第一目标**：不得为效率硬套模板，只在模板确实符合标书要求时适当使用；单件质量优先级恒高于节奏。交付类任务（中标后）永远逐单全量定制，禁用任何模板 shortcuts。
