# 处理说明（Processing Note）

- 生成时间：2026-09-19 09:50:37
- 输入文件：`examples\dirty_orders.xlsx`
- 文件编码/格式：xlsx/binary
- 生效工作表：订单导出（可选工作表：订单导出、Sheet2）
- 扫描数据行 125 行，剔除全空行 5 行，实际摄入 120 行
- 合并单元格区域 3 处，已用左上角锚点值填充：B12:B13、A1:K1、B60:B61
- 处理结果：主表 98 行、隔离 22 行、字段级未决 37 条、变更单元格 432 个

## 一、字段映射（目标字段 <- 来源列）

| 目标字段 | 来源列 | 类型 | 必填 | 缺失策略 | 非法值策略 | 异常值策略 |
|---|---|---|---|---|---|---|
| order_id | `订单号` | text | 必填 | drop | flag | - |
| customer_name | `客户姓名` | text | 选填 | fill | flag | - |
| phone | `手机号` | phone | 选填 | flag | flag | - |
| email | `Email` | email | 选填 | flag | flag | - |
| order_date | `下单日期` | date | 选填 | flag | quarantine | - |
| amount | `金额`、`金额__2` | number | 选填 | flag | quarantine | IQR 法，[Q1-3.0×IQR, Q3+3.0×IQR] 之外视为异常，处置=quarantine |
| status | `订单状态` | enum | 选填 | fill | flag | - |
| receiver | `收货人` | text | 选填 | flag | flag | - |
| note | `备注` | text | 选填 | fill | flag | - |

> 未映射到目标字段的来源列（不进入主表，仅保留在原始留档）：`内部标签`

## 二、执行的处理规则

1. **表头规范化**：全角转半角、去除不可见字符、折叠空白、补空列名、重复列名加序号后缀。
2. **空行剔除**：整行全空的行不计入加工，但单独计数并在校验报告中核对。
3. **合并单元格填充**：合并区域以左上角锚点值填充被覆盖单元格，区域清单见上文。
4. **字段映射与重名列合并**：同一目标字段命中多个来源列时，取首个非空值并记录来源。
5. `order_id` 按 `text` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `drop`；非法值策略 `flag`。
6. `customer_name` 按 `text` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `fill`；非法值策略 `flag`。
7. `phone` 按 `phone` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `flag`；非法值策略 `flag`。
8. `email` 按 `email` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `flag`；非法值策略 `flag`。
9. `order_date` 按 `date` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；日期格式 `%Y-%m-%d`、`%Y/%m/%d`、`%Y年%m月%d日`、`%d/%m/%Y`；缺失值策略 `flag`；非法值策略 `quarantine`。
10. `amount` 按 `number` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `flag`；非法值策略 `quarantine`；数值精度 2 位小数；异常值：IQR 法，[Q1-3.0×IQR, Q3+3.0×IQR] 之外视为异常，处置=quarantine。
11. `status` 按 `enum` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；枚举映射 `paid`->`已支付`、`PAID`->`已支付`、`已支付`->`已支付`、`shipped`->`已发货`、`待发货`->`待发货`、`refunded`->`已退款`、`REFUNDED`->`已退款`、`已取消`->`已取消`；缺失值策略 `fill`；非法值策略 `flag`。
12. `receiver` 按 `text` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `flag`；非法值策略 `flag`。
13. `note` 按 `text` 解析；规范化链 `halfwidth` -> `collapse_space` -> `trim`；缺失值策略 `fill`；非法值策略 `flag`。

## 三、去重

- 去重键：`order_id`；保留策略：`last`；重复组 10 组，剔除 10 行，去重键为空的行 0 行（标记后保留在主表）。
- 被剔除的重复行处置方式：`quarantine`，可在异常分表中按 `DUPLICATE_DROPPED` 检索。

## 四、异常值检测

| 字段 | 方法 | 状态 | 判定区间 | 命中数 | 处置 |
|---|---|---|---|---|---|
| amount | iqr | applied | [-7152.42, 12442.26] | 3 | quarantine |

## 五、未决事项与异常处置

| 异常代码 | 条数 | 含义与处置 |
|---|---|---|
| DUPLICATE_DROPPED | 10 | 与保留行重复，整行移入异常表 |
| INVALID_VALUE | 17 | 取值无法按目标类型解析，按配置隔离或标记 |
| MISSING_VALUE | 26 | 字段为空且未允许填充，保留主表并标记 |
| OUTLIER | 3 | 数值超出统计区间，按配置隔离或标记 |
| REQUIRED_MISSING | 3 | 必填字段为空，整行移入异常表待补 |

- `QUARANTINED`：整行移出主表，完整原始快照保留在异常分表的 `snapshot` 列。
- `FLAGGED`：行保留在主表，问题字段写入主表标记列，同时在异常分表登记。

## 六、交付物

| 文件 | 说明 |
|---|---|
| `cleaned_orders.xlsx` / `cleaned_orders.csv` | 清洗后主表 |
| `exceptions.xlsx` / `exceptions.csv` | 异常与未决事项分表 |
| `raw_archive.xlsx` / `raw_archive.csv` | 原始数据只读留档 |
| `change_log.csv` | 逐格变更审计流水 |
| `PROCESSING_NOTE.md` | 本文件：处理说明 |
| `VERIFICATION_REPORT.md` | 校验报告 |

## 七、复现命令

```bash
python -m cleankit --input examples/dirty_orders.xlsx --config examples/rules.orders.yaml --outdir examples/delivery --seed 20260301 --sample-size 30
```
