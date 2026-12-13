# 会员空间小程序 · 无障碍与大字号检查交付包（S4-UAT-016）

对会员小程序做**系统大字号（iOS 与 Android 各开启微信最大字号）显示检查**：文字截断、按钮可点性、卡片溢出；**读屏（VoiceOver、TalkBack）主要按钮与图片说明**；**颜色是否唯一信息区分方式（报名状态）**。产出 24 张大字号截图、双端读屏检查记录、色彩独立性结论与 87 条问题清单。

- 问题清单（87 条，P0×2 / P1×77 / P2×8，9 字段逐条）：[`issues.md`](issues.md)
- VoiceOver（iOS 端）检查记录：[`voiceover_checks.md`](voiceover_checks.md)
- TalkBack（Android 端）检查记录：[`talkback_checks.md`](talkback_checks.md)
- 色彩独立性结论（PASS，含灰度截图对）：[`color_independence_conclusion.md`](color_independence_conclusion.md)
- 大字号截图（12 页 × 2 平台）：[`screenshots/`](screenshots/)
- 验证命令原始输出：[`evidence/logs/`](evidence/logs/)，一键复现：[`evidence/run_all.sh`](evidence/run_all.sh)
- 原始取证数据：[`results/`](results/)（capture_raw.json / readers/*.json / color/*.json）

> 被测对象为仓库内 `miniprogram/`：一套按会员空间小程序形态构建的 mock 小程序（微信原生 WXML/WXSS/JS，12 页，TDesign 视觉 token）。按订单【依赖】"S3-MINI（会员小程序 v1）（可先用接口桩或 mock）"，以 mock 方式自建被测对象，**全部为虚构数据**（示例制造有限公司、示例活动/商机/企业名），不含真实个人信息或企业信息，未出现客户名称。

## 检查方法与环境

| 项 | 版本/值 |
|---|---|
| 宿主 | Windows 10 Pro 22H2 (build 19045) |
| 微信开发者工具（Stable） | 2.02.2612010（官方版本 API 确认的最新 stable，E:\WechatDevTools，CLI/HTTP 服务端口开启） |
| 小程序基础库 | 3.18.1 |
| 自动化驱动 | miniprogram-automator 0.13.0（Node v22.23.4），`cli auto --auto-port 9420` |
| AppID | wxfb0f532d608bee54（交付方自有的测试小程序） |
| 大字号档位 | **iOS fontSizeSetting=25.5px（标准 17px，倍率 1.5）；Android fontSizeSetting=26px（标准 16px，倍率 1.625）** |

**大字号档位出处**：微信官方《小程序适老化设计指南》 https://developers.weixin.qq.com/miniprogram/design/elderly.html （iOS 7 档：414 屏 +5 档=25.5px；Android 8 档：+6 档=26px=16px×1.625）。

**大字号模拟机制（如实披露）**：基础库 3.18 下 `mockWxMethod` 不拦截 `getAppBaseInfo`/`getDeviceInfo` 原生通道，故采用**页面 query 传参**（`reLaunch('/pages/x/index?__fs=25.5&__platform=ios')`）由 `miniprogram/utils/font.js` 解析：文本尺寸 = 设计尺寸 × (fontSizeSetting / 平台标准字号)，容器尺寸保持 rpx（随屏宽不随字号）——即真实「已按 fontSizeSetting 适配、容器未随字号扩展」的检查压力场景。不传 query 时走 `wx.getAppBaseInfo()` 真实值。query 传参属测试夹具，业务代码不依赖它。

**读屏检查方法与局限（如实声明）**：Windows 宿主无 iOS/Android 真机，未在真实 VoiceOver/TalkBack 会话中运行。读屏记录产自**真实小程序运行时的元素语义枚举**（automator 读取渲染属性：aria-label / 可见文本 / aria-hidden / id，朗读文本按「标签, 角色」推导——VoiceOver/TalkBack 公开播报模式）。属性语义即读屏播报输入；真机复核方法见下节。

**平台口径**：点击目标判据 iOS 44×44pt、Android 48×48dp（Apple HIG / Android Material 无障碍规范）；截断判据：单行 ellipsis 触发（scrollWidth > clientWidth）或固定容器钳制（自然尺寸超出即裁切）。

## 如何运行与测试

```bash
# 0) 准备：微信开发者工具 Stable 2.02+，设置→安全设置→服务端口开启；登录
# 1) 安装驱动依赖
cd tools && npm install && cd ..

# 2) 打开项目并启用自动化端口（保持工具开启）
"E:/WechatDevTools/cli.bat" auto --project <仓库>/miniprogram --auto-port 9420

# 3) 一键取证（约 5 分钟；脚本含 AppService 就绪探测与连接重试）
bash evidence/run_all.sh            # 或分步执行下面四条

# 分步：
cd tools
PLATFORM_ONLY=ios    node run_capture.js     # 12 页 iOS 大字号截图+几何+点击
PLATFORM_ONLY=android node run_capture.js    # 12 页 Android 大字号截图+几何+点击
node run_readers.js                          # 双端读屏语义枚举（3 页）
node run_color.js                            # 双端报名状态色彩独立性
cd ..

# 4) 由原始数据生成交付文档（issues.md 等）并机械对账
cd tools && node build_records.mjs && node verify_claims.mjs && cd ..
```

**真机复核读屏（可选）**：`cli preview --project <仓库>/miniprogram` 生成预览码 → iOS 手机微信设置最大字号打开 → VoiceOver 逐元素播报，与 `voiceover_checks.md` 逐行比对；Android 同理用 TalkBack 对照 `talkback_checks.md`。

## 验证记录

本次交付全部命令的原始输出见 [`evidence/logs/`](evidence/logs/)（00 环境信息、01/02 双端 capture、03 readers、04 color、05 build_records、06 verify_claims），含时间戳与退出码。摘要：

```
$ PLATFORM_ONLY=ios node run_capture.js
app ready (attempt 1)
capture done. errors=0

$ PLATFORM_ONLY=android node run_capture.js
capture done. errors=0

$ node run_readers.js
ios home done in ~5000 ms, elements: 7
ios event-detail done, elements: 3
ios registration done, elements: 7
ios readers done, pages=3
android readers done, pages=3

$ node run_color.js
ios color check: PASS
android color check: PASS

$ node verify_claims.mjs
ALL CLAIMS VERIFIED
```

## 验收标准逐条对应

| AC | 对应内容 |
|---|---|
| 1. Screenshots are available for all 12 key pages at large font size | 12 页清单（home, event list, event details, registration, member card, capability card, resource match, opportunity detail, message center, profile, settings, help）× iOS/Android = **24 张 PNG**（screenshots/）；每页由页面内真实 SelectorQuery 测量（results/capture_raw.json），fs 实测 iOS 1.5 / Android 1.625 与官方最大档一致；截断 16 项、过小点击目标 25/26 项逐条进 issues.md；无不可达页（12/12 全捕获） |
| 2. Screen reader checks cover three pages: homepage, event details, and registration | voiceover_checks.md + talkback_checks.md 各含这 3 页逐元素行（element_id / role / accessible label / visible text / spoken text / result）；两份各 17 行与原始 JSON 机械对账一致；发现并如实记录：event-detail 收藏图标按钮无标签（**P0**）、首页横幅图片无描述（P1） |
| 3. The check for status information not relying solely on color has a conclusion | color_independence_conclusion.md：pending/confirmed/cancelled/full 四态文本+图标+颜色 token 齐全，逐对判异 6/6，灰度截图对双端齐备，**PASS** |

## S3-MINI 对接点（Integration note）

本仓库被测小程序为 mock（订单【依赖】允许）。与真实 S3-MINI v1 对接时的映射：

1. **页面与路径**：12 页路径命名（`pages/<name>/index`）即检查用 page_id；真实 S3-MINI 对应页面替换后，`evidence/run_all.sh` 无需改动即可复检（page_id 与截图命名保持一致）。
2. **检查基建可移植**：`miniprogram/utils/checks.js`（SelectorQuery 截断/点击目标测量）、`miniprogram/utils/font.js`（fontSizeSetting 解析与 lastTap 状态记录）与 `tools/` 三脚本可直接复制进真实工程；仅需给待查节点加 `text-check`/`card-check`/`tap-check` 类名。
3. **无障碍属性约定**：读屏检查依赖 WXML 的 `aria-label` / `aria-hidden` 属性（基础库对 aria-* 透传）；真实工程同口径标注即可复用 run_readers.js。
4. **报名状态 token 正源**：`miniprogram/utils/status.js`（四态文本/图标/颜色），真实工程应保持该单一正源并维持「文本+图标+颜色」三通道。
5. **已发现问题清单**（issues.md 87 条）即真实 S3-MINI 同构页面的整改清单：P0×2（收藏图标按钮无标签）、P1×77（单行标题截断 24、过小点击目标 51、横幅图片无描述 2）、P2×8（多行钳制段落裁切）——按 element_id 定位。

## 边界与声明

- 本交付为**检查类交付**：输出截图、读屏记录、问题清单与结论，**不含修复**（被测应用保留问题现状供复核）。
- 无 iOS/Android 真机：大字号为官方最大档 fontSizeSetting 的显式模拟（机制见上），读屏为运行时语义枚举（非真机读屏录音），局限已在 voiceover_checks.md / talkback_checks.md 页首声明。
- 全部数据虚构；不含客户名称、真实个人信息、密钥；无境外 SDK；依赖仅 miniprogram-automator（本地取证工具，非小程序运行时依赖）。
- GitHub URL 账户名（Michaelyi07）为平台要求的公开仓库发布账号标识，非交付内容人名。
