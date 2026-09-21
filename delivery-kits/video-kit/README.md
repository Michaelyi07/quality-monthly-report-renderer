# 短视频交付流水线

一条命令把素材装成成片，再一条命令把成片逐项自检。
自检结果由 ffmpeg 实测得出，不是人工目检，报告随片交付。

---

## 目录

```
video-kit/
  pipeline/
    ffmpeg_adapter.py   ffmpeg 可注入适配层（有 ffmpeg 就真跑，没有就降级记录）
    probe.py            媒体信息读取（有 ffprobe 用 ffprobe，没有就解析 ffmpeg -i）
    materials.py        素材登记与授权范围核对
    subtitles.py        时间线 -> 双语 ASS + 中英 SRT
    render.py           分镜驱动装配 + 多比例导出 + EDL
    run_pipeline.py     CLI：装配 + 自检一条龙
  qc/
    qc.py               交付前自检，输出 QC_REPORT.md
    lexicon.txt         英文台词词表（可增补）
  templates/
    BRIEF.md            给甲方填的需求对齐表（把空模板四个问题变成勾选项）
    STORYBOARD.yaml     分镜与素材登记表模板
  examples/
    make_assets.py      用 ffmpeg lavfi 从零合成示例素材
    storyboard.demo.json
    materials.demo.json
    output/             示例成片与对应的 QC 报告
```

---

## 快速开始

第一步，生成示例素材（全部由 ffmpeg 测试源合成，无第三方版权）。

```bash
python examples/make_assets.py
```

第二步，装配并自检。

```bash
python pipeline/run_pipeline.py \
  --storyboard examples/storyboard.demo.json \
  --materials  examples/materials.demo.json \
  --out        examples/output
```

跑完之后 `examples/output/` 里有三个比例的成片、`QC_REPORT.md`，
以及随片交付的可编辑文件（双语 ASS、中英 SRT、EDL、分镜 JSON、命令清单）。

换成你自己的项目时，只需要换掉 `--storyboard` 和 `--materials` 两个文件，
代码一行不用改。

---

## 环境依赖

| 依赖 | 是否必需 | 缺失时的行为 |
| --- | --- | --- |
| Python 3.10+ | 必需 | 无法运行 |
| ffmpeg（含 libass / libfreetype / libx264 / aac） | 出片必需 | 见下 |
| ffprobe | 可选 | 自动改用解析 `ffmpeg -i` 输出的方式读取媒体信息 |

ffmpeg 的查找顺序：命令行 `--ffmpeg` → 环境变量 `FFMPEG_BIN` →
`imageio-ffmpeg` 自带二进制 → PATH。四个都没有时，`ffmpeg_adapter.py` 会返回
`NullFFmpegAdapter`：命令只记录到 `build_commands.txt` 不执行，
素材授权核对、时间线校验、字幕生成、报告生成这些纯 Python 环节照常跑通；
到需要出片的那一步就地停下，QC 对缺失的成片如实判 FAIL，
画面与声音类检查判 SKIP，不会伪造通过。

已实测这条降级路径：没有 ffmpeg 时，时间线 / 素材 / 字幕三步 PASS 并产出中英 SRT，
装配在第一步 ffmpeg 调用处停止，QC 结论 FAIL（成片缺失），不假装成功。

需要真正出片时调用 `require_ffmpeg()`，缺 ffmpeg 会直接抛错，不静默降级。

---

## 流水线的七个阶段

| 阶段 | 做什么 | 依赖 ffmpeg |
| --- | --- | --- |
| 1 时间线校验 | 分镜总时长与目标时长比对，偏差超容差就停 | 否 |
| 2 素材登记 | 定位素材、算 sha256、核对授权范围 | 否 |
| 3 字幕生成 | 由分镜时间轴推导中英 SRT 与各比例的 ASS | 否 |
| 4 逐镜归一化 | 统一分辨率、帧率、SAR，按 in/duration 切片 | 是 |
| 5 拼接 | concat demuxer 按分镜顺序接成一条 | 是 |
| 6 调色 | eq 基础调色，此时不烧字幕 | 是 |
| 7 按比例出片 | 每个比例独立走"取景 -> 烧字幕 -> 配乐与响度归一" | 是 |

字幕必须在画面裁到目标比例之后再烧。先烧后裁会把横屏字号的两边切掉，
这是竖屏交付最常见的翻车点，流水线里把顺序锁死了。

---

## 自检项目与判定口径

| 分组 | 检查项 | 判定 |
| --- | --- | --- |
| 时长 | 每个比例的实测时长 vs 约定时长 | 超出容差（默认 ±0.5s）判 FAIL |
| 交付格式 | 分辨率、SAR、编码、帧率 | 分辨率不符或音轨缺失判 FAIL，SAR 非 1:1 判 WARN |
| 字幕 | 乱码字符、英文重复词、标点空格、词表匹配、单行长度、中英配对 | 前三项命中判 FAIL；生词与超长判 WARN 交人工确认 |
| 画面 | 黑帧（blackdetect）、花屏与卡帧（亮度采样） | 检出黑帧判 FAIL；花屏卡帧判 WARN 交人工复核 |
| 声音 | 响度（ebur128）、音画同步（showinfo / ashowinfo） | 响度偏离目标 1 LUFS 以上或真峰值超标判 FAIL；同步偏差超 60ms 判 FAIL |
| 授权范围 | 用途、平台、地域、比例、有效期、二次加工、署名、文件存在性 | 超范围、过期、禁止二次加工判 FAIL；未声明判 WARN |
| 完整性 | 每个成片与工程文件的 MD5 | 文件缺失判 FAIL |

报告最后有一张表，把这七组检查映射回甲方的四条验收标准，
每条验收标准给出 PASS / PASS_WITH_WARNINGS / FAIL。

---

## 需求对齐表

甲方原始需求里"目标受众 / 时长与宽高比 / 可授权素材 / 风格参考与输出格式"
四个字段常常是空的。空着开工等于赌，所以 `templates/BRIEF.md` 把这四个问题
拆成了可勾选的表，开工前请甲方勾完回传。

勾完的结果直接翻译成两份机器可读的文件：`storyboard.json`（时长、比例、
帧率、调色、响度目标、分镜与台词）和 `materials.json`（每个素材的授权范围）。
这两份文件既是生产输入，也是自检依据。

---

## 示例产物的真实执行结果

在 Windows + ffmpeg 7.1 环境实测（本机 PATH 里没有 ffmpeg，用的是
`imageio-ffmpeg` 自带的 7.1 静态构建；没有 ffprobe，走的是解析 `ffmpeg -i` 的分支）：

- 装配 16 个步骤全部 PASS，产出 24.000s / 1920x1080 / 1080x1920 / 1080x1080 三版成片。
- 自检 88 项，结论 PASS（0 警告 0 失败），详见 `examples/output/QC_REPORT.md`。
- 音画同步实测起始 +0.0ms、结尾 -12.0ms；响度实测 I=-15.9 LUFS、TP=-4.1 dBFS。
- 双语字幕在三个比例下分别烧录，竖屏与方版里中文台词完整可见，
  抽帧样张见 `examples/output/preview_*.png`。

---

## 已知限制

这几条不是免责声明，是真的做不到或者没做到，交付前请一起看：

- 9:16 与 1:1 由 1920x1080 画面中心裁切取得：竖屏是把 607x1080 放大到 1080x1920，
  有画质损失；素材本身是横构图时，竖屏取景本身就不成立。要原生竖屏请提供竖版素材，
  并在分镜里单独标注安全区。
- 字幕字号按画面短边取比例，长句靠 libass 自动折行。竖屏里一行放不下时
  会折成两行，占用的画面高度比横屏大，排台词时请按竖屏的最坏情况估长度。
- 花屏检测是启发式的：只在"单帧亮度异常、且前后采样帧都正常"时报警，
  持续的高对比画面（色条图、强纹理）不会误报。它拦得住孤立的花屏帧和闪帧，
  对连续多帧的细碎噪块不敏感，命中只报 WARN 交人工复核，不自动判死。
- 卡帧检测用 ffmpeg 的 freezedetect 做帧级比对（n=0，持续 2 秒以上判冻结）。
  缓慢移动的空镜如果单帧位移小于一个码表单位，会被当成运动而不是卡帧，
  这类素材建议同时提供原始工程核对。
- 字幕拼写检查靠词表匹配，未命中的词只报 WARN。专有名词、品牌名需要手工加进
  `qc/lexicon.txt`，否则每次都会报。
- 响度用的是单遍 `loudnorm`。对动态范围极大的素材，两遍测量的精度更高，
  需要时可以改成两遍。
- 没有 ffprobe 时，时长与帧率从 `ffmpeg -i` 的输出文本里解析，
  精度到毫秒；对可变帧率素材会读到平均帧率。
- 示例素材全部是 ffmpeg 测试源合成的纯色渐变与测试图，用来验证流水线跑得通，
  不代表最终成片的观感。真实项目的观感取决于甲方提供的素材与分镜。
