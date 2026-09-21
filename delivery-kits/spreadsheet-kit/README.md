# 表格整理交付套件（cleankit）

把一份「脏表格」加工成一套**可直接交付、可逐格核验**的文件包。
规则全部写在配置文件里，代码不内置任何业务约定；跑完自带校验报告，过不了会直接以非零退出码报错。

- 纯标准库 + `openpyxl`，无重型依赖
- 支持 xlsx（多工作表 / 合并单元格 / 脏表头）与 csv（UTF-8 BOM / UTF-8 / GB18030 / UTF-16 / Big5，自动嗅探分隔符）
- 每条改动都能回溯到「原始文件的哪个单元格、被哪条规则改成什么」

---

## 一、验收标准逐条落地位置

| 验收标准（原文） | 落地文件 / 模块 | 甲方怎么验 |
|---|---|---|
| Deliver a table conforming to the agreed-upon fields and format | `cleaned_orders.xlsx` / `cleaned_orders.csv`（`deliver.py`）；字段与格式由 `rules.orders.yaml` 约定 | 打开主表，字段名、类型、日期与金额格式与配置一一对应 |
| Process data according to the confirmed rules, listing unresolved exceptions separately | `exceptions.xlsx` / `exceptions.csv`（`rules.py` + `deliver.py`）；`QUARANTINED` 为整行隔离并附原始快照，`FLAGGED` 为字段级未决并在主表 `data_flags` 列标注 | 按 `code` 列筛选：`REQUIRED_MISSING` / `INVALID_VALUE` / `OUTLIER` / `DUPLICATE_DROPPED` / `MISSING_VALUE` |
| Retain the original data for cross-checking purposes | `raw_archive.xlsx` / `raw_archive.csv`（原始值不改写、工作表已保护）+ `change_log.csv`（逐格变更流水） | 用主表 `row_id` / `source_row` 回到留档同名单元格比对；`VERIFICATION_REPORT.md` 的抽样比对已自动做过一遍 |
| Include a brief processing note and verification results | `PROCESSING_NOTE.md`（处理说明）+ `VERIFICATION_REPORT.md`（校验报告） | 报告给出 8 项检查的结论与指标，以及行数守恒等式 |

---

## 二、5 分钟上手

```bash
# 0) 准备环境（Python 3.9+）
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 1) 直接跑自带示例（合成脏数据已放在 examples/）
python -m cleankit --input examples/dirty_orders.xlsx --config examples/rules.orders.yaml --outdir my_output

# 2) 换成您自己的表：只需要改一份配置
python -m cleankit --input 您的文件.xlsx --config 您的规则.yaml --outdir 输出目录
```

### 真实运行输出（示例数据）

```text
====================================================================
cleankit 1.0.0 | 输入 examples\dirty_orders.xlsx
====================================================================
工作表 订单导出 | 扫描 125 行 | 剔除空行 5 行 | 摄入 120 行
主表 98 行 | 隔离 22 行 | 字段级未决 37 条 | 变更单元格 432 个
--------------------------------------------------------------------
校验项：
  [PASS] 行数守恒       摄入 120 行 = 主表 98 行 + 隔离 22 行（另剔除全空行 5 行，单独计数）
  [PASS] 字段完整性      目标字段 9 个；缺失 无；多余 无
  [PASS] 规则覆盖率      9 个目标字段均在 120 行上完成评估；未覆盖：无
  [PASS] 类型符合性      复核 838 个有效取值，不符合目标类型的：无
  [PASS] 异常清单完整性    隔离条目 22 条 = 隔离行 22 行；字段级未决 37 条；孤儿条目 无
  [PASS] 去重有效性      主表在去重键 order_id 上的重复：无
  [PASS] 抽样比对       随机抽样 30 行（seed=20260301），比对 270 个单元格原始值，差异 0 处
  [PASS] 溯源完整性      发生变更的单元格 421 个（对应 432 条审计记录），全部具备规则名与来源引用；异常：无
  [WARN] 来源列覆盖      以下来源列未映射到任何目标字段，未进入主表：['内部标签']
--------------------------------------------------------------------
交付目录：examples\delivery
  - cleaned_orders.xlsx         13984 bytes  清洗后主表（Excel）
  - cleaned_orders.csv          13291 bytes  清洗后主表（CSV）
  - exceptions.xlsx             10664 bytes  异常/未决事项分表（Excel）
  - exceptions.csv              14440 bytes  异常/未决事项分表（CSV）
  - raw_archive.xlsx            15292 bytes  原始数据只读留档（Excel，工作表已保护）
  - raw_archive.csv             15773 bytes  原始数据只读留档（CSV）
  - change_log.csv              42675 bytes  逐格变更审计流水（CSV）
  - PROCESSING_NOTE.md           5440 bytes  处理说明（Markdown）
  - VERIFICATION_REPORT.md       3038 bytes  校验报告（Markdown）
--------------------------------------------------------------------
结论：PASS
```

> `[WARN] 来源列覆盖` 是刻意保留的提示：没有被规则映射的来源列（示例中的 `内部标签`）不会被静默丢弃，而是明确列出并留在原始留档里。`WARNING` 不影响 PASS 判定。

### 不看代码也能验收

`examples/delivery/` 里放的是**真实跑出来的完整产物**，直接打开即可：

| 打开这个文件 | 能看到什么 |
|---|---|
| `cleaned_orders.xlsx` | 98 行干净主表：金额统一 2 位小数、日期统一 `yyyy-mm-dd`、手机号为 11 位、状态归一为中文枚举；首列 `row_id` 与 `source_row` 可回查原始行 |
| `exceptions.xlsx` | 22 条整行隔离（含原始快照）+ 37 条字段级未决，每项都写明原因与来源行号 |
| `raw_archive.xlsx` | 120 行原始留档，值一字未改，工作表已设为保护 |
| `PROCESSING_NOTE.md` | 字段映射表、逐条处理规则、去重与异常值判定区间、未决事项统计 |
| `VERIFICATION_REPORT.md` | 8 项检查结论、行数守恒等式、字段填充率、抽样比对结果 |

---

## 三、规则配置怎么改

规则是一份 YAML（也支持 JSON），示例见 `examples/rules.orders.yaml`。核心字段：

| 配置项 | 取值 | 说明 |
|---|---|---|
| `sheet` / `header_row` | 工作表名 / 行号 | 指定生效工作表与表头所在行；不指定则自动选数据量最大的表 |
| `columns[].name` | 字符串 | 交付主表的字段名 |
| `columns[].source` | 列名数组 | 来源列别名，按规范化键比对（忽略大小写、全角半角、空格与分隔符） |
| `columns[].type` | `text` `int` `number` `date` `datetime` `phone` `email` `enum` `bool` | 目标类型，解析失败即按 `on_invalid` 处置 |
| `columns[].missing` | `fill` `drop` `flag` | 缺失值：填充 / 整行隔离 / 保留并标记 |
| `columns[].fill_value` | 任意 | `missing: fill` 时的填充值 |
| `columns[].on_invalid` | `flag` `quarantine` `keep` | 非法值：标记 / 整行隔离 / 原样保留 |
| `columns[].formats` | 日期格式数组 | 仅 `date` / `datetime` 生效，按顺序匹配 |
| `columns[].enum` | 映射表 | 仅 `enum` 生效，键大小写不敏感 |
| `columns[].scale` | 整数 | `number` 保留的小数位 |
| `columns[].outlier` | `method: iqr\|zscore\|range`、`factor`、`min`/`max`、`action` | 异常值检测与处置 |
| `dedupe` | `keys`、`keep: first\|last\|max:<字段>\|min:<字段>`、`drop_disposition` | 去重键与保留策略 |
| `output` | 文件名前缀、是否附带溯源列、CSV 编码、日期显示格式 | 交付物命名与格式 |

最小可用示例：

```yaml
version: 1
sheet: 订单导出
header_row: 2
columns:
  - name: order_id
    source: [订单号, 订单编号, order_id]
    type: text
    required: true
    missing: drop
  - name: amount
    source: [金额, 订单金额, amount]
    type: number
    scale: 2
    missing: flag
    on_invalid: quarantine
    outlier: {method: iqr, factor: 3.0, action: quarantine}
dedupe:
  enabled: true
  keys: [order_id]
  keep: last
```

配置写错会在运行前以中文报错退出（例如 `columns[2]('phone').type 取值 'bogus' 不受支持...`），不会带着错误配置静默跑完。

---

## 四、自检都查什么

`verify.py` 每次运行都会跑 8 项 BLOCKER 检查，任一不过则整体 FAIL、CLI 退出码 2：

| 检查项 | 判据 |
|---|---|
| 行数守恒 | 摄入行数 = 主表行数 + 隔离行数（全空行单独计数） |
| 字段完整性 | 主表列与目标字段完全一致，无缺列、无多列 |
| 规则覆盖率 | 每个目标字段在每一行都被评估，覆盖率 100% |
| 类型符合性 | 主表非空且未被标记的取值全部符合目标类型 |
| 异常清单完整性 | 隔离条目数 = 隔离行数，且每条异常都能回溯到具体行 |
| 去重有效性 | 主表在去重键上无重复 |
| 抽样比对 | 随机抽样（可指定 seed）逐格比对主表记录的原始值与原始留档 |
| 溯源完整性 | 所有变更单元格都带规则名与来源单元格坐标 |

---

## 五、目录结构

```text
spreadsheet-kit/
├── README.md                      本文件
├── requirements.txt               运行依赖
├── pytest.ini
├── cleankit/                      生产级流水线
│   ├── __init__.py                run_pipeline 高层 API
│   ├── __main__.py / cli.py       python -m cleankit 命令行
│   ├── ingest.py                  读取 xlsx / csv，产出统一中间表示
│   ├── config.py                  YAML / JSON 规则加载与校验
│   ├── normalizers.py             规范化与类型强制转换
│   ├── rules.py                   规则引擎（缺失值/去重/类型/异常值）
│   ├── verify.py                  交付前 8 项自检
│   ├── deliver.py                 四件套输出与两份 md 报告
│   └── model.py                   中间表示与审计记录结构
├── examples/
│   ├── dirty_orders.xlsx          合成脏数据（120 行）
│   ├── dirty_orders_gb18030.csv   同一批数据的 GB18030 编码版本
│   ├── rules.orders.yaml          示例规则
│   └── delivery/                  真实跑出来的完整交付产物
├── scripts/generate_sample_data.py  脏数据生成器（固定随机种子，可复现）
└── tests/                         pytest 用例（124 项）
```

---

## 六、测试与复现

```bash
python -m pytest -q
```

本机实测：`124 passed`（Python 3.13 + openpyxl 3.1.5 + pytest 9.1.1）。
覆盖：摄入层（脏表头 / 空行 / 合并单元格 / 多工作表 / 编码 / 分隔符）、规则引擎（三种缺失值策略、四种去重保留策略、六类类型边界、三种异常值方法、重名列合并、15 组配置错误）、自检（8 项通过路径 + 8 项失败注入）、交付层（10 个产物、留档一致性、报告章节、幂等）、CLI 端到端（含子进程调用与退出码）。

---

## 七、已知边界

- 异常值检测是统计方法（IQR / Z-score / 固定区间），结论供人工复核，不替代业务判断。
- 日期按配置格式顺序匹配，`日/月/年` 与 `月/日/年` 有歧义时以配置顺序为准。
- 原始留档保存的是摄入层快照（已展开合并单元格），不保留单元格样式与公式；公式读取的是计算后的值（`data_only=True`）。
- 主表默认附带 `row_id` / `source_sheet` / `source_row` / `data_flags` 四列便于回查，可用 `output.include_trace_columns: false` 关闭。
