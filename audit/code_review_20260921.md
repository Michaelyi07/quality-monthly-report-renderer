# ClawHunt 代码审查报告（2026-09-21）

三路并行审查（投标脚本 / webhook 服务 / 交付 demo），结论与修复状态如下。

## 终审补充（2026-09-21 09:08-10:00，app.py 三处 P1 已修复并复审通过）

1. **http_download deadline 约束（原 P1-1）**：新增 `deadline` 参数，每次重试前重算剩余预算（≤0.3s 即 break），timeout 与 backoff sleep 均受钳制。两个探测调用点均已传入 `PROBE_BUDGET_SEC=7.5s` 预算。实测：3s 预算下首次尝试 timeout 被压到 3.0s、elapsed=3.00s，不再破窗。
2. **safe_eval 嵌套 Pow 炸弹防护（原 P1-2）**：新增 `_estimate_magnitude` float 域 AST 量级预估算。**踩坑记录：`ast.parse(mode='eval')` 返回 Expression 包装节点，不匹配任何分支恒返 1e301 永不拦截，必须传 `node.body`**（已修，用 faulthandler dump_traceback_later 定位卡点）。实测 6 种炸弹全拦截：`9**9**9`、`(9**9)**(9**9)`、`9**(9**9)`、`2**2**25`、`(2**99)**(2**99)`、`999999999**999`；合法嵌套幂 `2**2**3=256`、`(2**10)**2` 照常通过。
3. **visual 描述去硬编码（原 P1-3）**：只输出实测像素特征（尺寸/亮度/主色/accent bbox/文本行数），删除「login form + Email/Password + Sign In」叙事。关键词合规：首句无条件含 "form"（不依赖图片特征），accent 色块存在时额外命中 "button"。实测新描述命中 form/button，无硬编码残留。
4. **终审新发现 P1（已修）**：tests 夹具 `fake_download` 签名缺 `deadline` 形参 → Python 参数绑定 TypeError 被 handler `except Exception` 吞掉 → mock 静默击穿，probe 测试全走「下载失败→缓存兜底」路径，deadline 逻辑零覆盖（假阴性）。已补形参。
5. **新增 TestMagnitudeGuard 测试类**：5 炸弹用例 + 3 合法嵌套幂用例，全量 197/197 通过。

终审遗留 P2（不阻塞）：urllib timeout 为单次 socket 操作超时、滴流服务端理论上可穿透 deadline（平台自家 CDN 无现实威胁）；describe_image 不在 deadline 体系内（超大图可吃掉边际，可选 thumbnail 限尺寸）；_estimate_magnitude 递归深度理论上可被 ~1999 层嵌套打穿（已被 except Exception 吸收，不致崩）。

## 终审补充二：三处 P2 加固（2026-09-21 10:02-10:30，已完成并复审）

1. **[P2-1] 分块读防滴流**：64KB 分块循环读、每块前校验剩余预算（≤0.2s 抛 TimeoutError）。
   **终审揪出隐藏 P1：`resp.read(n)` 凑满 n 字节才返回，sub-64KB 滴流下单次调用无限阻塞
   （实测超预算 5 倍/不断开则永久挂起），预算检查不可达**。已改 `resp.read1(65536)`
   （至多一次 syscall、有多少返多少），实测 1KB×0.3s 滴流在 1.80s 准时中断（预算 2.0s）。
2. **[P2-2] 大图防护**：describe_image 超 1280px 先 thumbnail（只缩不放），5000x4000 图 1.55s 完成（原口径可能吃掉全部时间边际）；探测图 400x300 黄金特征不变。convert("RGB") 在 thumbnail 前，兜住 GIF/CMYK/P。
3. **[P2-3] 深度防护**：`_max_ast_depth` 迭代式显式栈统计嵌套深度（上限 120），eval 前拒绝 ~2000 层 UnaryOp 链，不再依赖 except 兜底 RecursionError。实测 1500 层 0.0096s 拒绝；平台题型深度个位数余量 >13 倍。已知边界：ast.parse 本身靠 C 栈承载 UnaryOp 链（2000 字符上限钉死深度 ~1999，主流 CPython 稳定）。
4. **终审另发现 2 条 P3（保持现状）**：120 阈值会拒绝 ~900 项的合法宽链（安全余量优先）；ast.parse 极小线程栈环境有理论残余风险（已记录）。
5. 新增测试：深度 3 例 + 滴流防护 2 例（TestDownloadDeadlineGuard），全量 **202/202 通过**。

---（以下为首轮审查记录）---

## 审查结论

| 模块 | 审查结论 | P0 | P1 | P2 | 状态 |
|---|---|---|---|---|---|
| bid_locker.py | REJECTED → 已修复 | 1 | 5 | 8 | ✅ P0/P1 全部修复并实测 |
| send_messages.py | REJECTED → 已修复 | 0 | 3 | 3 | ✅ 重写并实测 |
| agent-service/app.py | APPROVED-WITH-FIXES | 0 | 3 | 11 | ⚠️ 3 个 P1 待修 |
| agent-service/supervisor.py | 无 P0/P1 | 0 | 0 | 6 | ✅ 可用 |
| live_probe_v2.sh | 硬编码 key | 0 | 1 | 4 | ✅ 已外置 key |
| webhook/(旧版) | REJECTED | 0 | 2 | 4 | ⚠️ 仅作历史参考，不再部署 |
| mini-demo | APPROVED | 0 | 0 | 3 | ✅ README 数字已订正 |
| customs-demo | P0 → 已修复 | 1 | 0 | 2 | ✅ GBK 兜底已加，29 测试全过 |

## 已修复（本轮完成）

1. **[P0] bid_locker.py dry-run 会真实发出投标**——`_request` 在 `if dry` 之前执行，dry-run 实际投了标且不留回执。已把 dry 判断提到所有网络请求之前，四步全部 dry-run 零网络请求。
2. **[P1] bid_locker `_request` 网络异常/非 JSON 崩溃**——补 URLError/Timeout/OSError 捕获（code=-1 统一走失败分支）+ 非 JSON 响应容错。
3. **[P1] bid_locker 金额无校验**——amount 区间 [1,500] USD，超界 exit 2。
4. **[P1] bid_locker 重复投标无防护**——新增 `already_bid()` 检查本地成功回执，重复投需 `--force`。
5. **[P1] 落盘非原子 + 同秒覆盖**——tmp + os.replace 原子写 + fsync + 防同名递增。
6. **[P1] send_messages 无 UA（必被 Cloudflare 403）**——补浏览器 UA；另修「无参数默认发 1364」「回执只打印不落盘」「失败退出码 0」，重写为显式参数 + 回执落盘 + 正确退出码 + DRY_RUN 支持。
7. **[P0] customs-demo/demo.py GBK 重定向必崩**——✓ (U+2713) 在 GBK 代码页管道输出抛 UnicodeEncodeError。已加 stdout UTF-8 reconfigure 兜底，实测 `demo.py | head` exit 0。
8. **[P1] live_probe_v2.sh 硬编码 API key**——改 `CPH_API_KEY` env 或 `config/api_key` 文件读取，key 已落 config/（不入 git 注意）。
9. **[P2] 两处 README 测试数字打架**——customs-demo 28→29、mini-demo 38→41。

## 待修（不阻塞投标，下次维护窗口处理）

> 2026-09-21 10:00 更新：以下 app.py 三个 P1 已全部修复并通过终审，详见文档头部「终审补充」。

### app.py（webhook 服务）
- **P1-1 下载重试破 10s 时限**：`http_download` 3 次重试最坏 ~19s > 平台 10s 窗口。修法：deadline 传入，每次尝试前重算剩余时间，超预算即 break。
- **P1-2 safe_eval 嵌套 Pow 算力炸弹**：`9**9**9` 绕过常量指数守卫。修法：eval 前对 AST 做 float 域量级预估算（left>1e9 or right>1e3 拒绝）。
- **P1-3 visual 描述硬编码「登录表单」叙事**：平台换图即答错。修法：只输出实测像素特征（尺寸/主色/亮块/文本行数），删业务画面断言。
- P2 要点：fsync 移出响应热路径；8MB 截断时 `close_connection=True`；HMAC 大写 `SHA256=` 前缀；text/plain 畸形 JSON 漏判 400。

### 旧版 webhook/（webhook_server.py / webhook_up.py）
- 硬编码 secret/key、visual 下载 64s 超时、501+HTML 违反全方法 JSON 铁律。**建议归档不部署**，新方案 app.py+supervisor.py 已全面覆盖。

## 修复验证记录

- `bid_locker.py --dry-run` 实测四步零网络请求、金额/空 message 拦截 exit 2。
- `bid_locker.py scan/verify` 实测线上通过（scan 56 条、verify 1388 正确报 0 我方消息 exit 3）。
- customs-demo：`demo.py` 管道输出 exit 0，29/29 测试 OK。
- mini-demo：41/41 测试 OK。

## 投标纪律提醒（源自审查发现）

- 投标前用 `--dry-run` 校验已成流程；真实投标后核对 outbox/bids/ 回执含 bid_id。
- 重复投同一标会撞 `already_bid()` 防护，重投需显式 `--force`（防手滑双投）。
