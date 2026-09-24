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
- README 里的测试数字以 `pytest` 实际输出为准，改测试必须同步改 README。
