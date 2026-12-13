# 色彩独立性结论 — 报名状态（AC3）

检查对象：报名状态四值 pending / confirmed / cancelled / full（token 正源 = miniprogram/utils/status.js）。
判据（投标承诺原文）：去除颜色后 text/icon 逐对可区分 → PASS；任一状态仅靠颜色区分 → FAIL；PASS 须覆盖全部四态。

## 状态 token（真实运行时读取页面 data.states）

| 状态 | 文本标签 | 图标符号 | 颜色 token |
|---|---|---|---|
| pending | 待审核 | ◷ | #e37318 |
| confirmed | 已报名 | ✔ | #2ba471 |
| cancelled | 已取消 | ✖ | #d54941 |
| full | 已满员 | ⊘ | #6b6b6b |

## 逐对判异（6/6 对，两平台一致）

| 状态对 | 文本互异 | 图标互异 | 颜色互异 | 结论 |
|---|---|---|---|---|
| pending|confirmed | 是 | 是 | 是 | PASS |
| pending|cancelled | 是 | 是 | 是 | PASS |
| pending|full | 是 | 是 | 是 | PASS |
| confirmed|cancelled | 是 | 是 | 是 | PASS |
| confirmed|full | 是 | 是 | 是 | PASS |
| cancelled|full | 是 | 是 | 是 | PASS |

## 灰度取证

每平台在运行时切换 WXSS `filter: grayscale(1)`（grayMode）后截图：

- iOS：screenshots/registration.ios.max.gray.png（正常态对照 screenshots/registration.ios.max.png）
- Android：screenshots/registration.android.max.gray.png（正常态对照 screenshots/registration.android.max.png）

灰度下四状态以「文本标签 + 图标符号」区分（颜色失效后仍有两路独立信息通道），逐对判异 6/6 通过。

## 结论

**PASS** —— 报名状态 pending / confirmed / cancelled / full 四态均同时携带文本标签、图标符号、颜色 token 三通道信息；去色后文本与图标逐对互异，无任何状态仅靠颜色区分。颜色不是唯一的信息区分方式。
