# TalkBack 读屏检查记录（Android 端）

- 检查页：homepage（home）、event details（event-detail）、registration —— 共 3 页，AC2 口径逐字覆盖。
- 方法：微信开发者工具模拟器真实运行时中枚举交互控件与图片，读取其语义属性（aria-label / 可见文本 / aria-hidden / id）；朗读文本按「标签, 角色」推导（TalkBack公开播报模式）。
- **局限声明**：本记录产自运行时元素语义枚举，未在真实 TalkBack 会话中运行（Windows 宿主无 iOS/Android 真机与读屏环境）；属性语义与读屏播报输入一致，实际播报以真机为准。验收方如需真机复核，按 README 在真机打开本仓库 mini-program 即可。
- 判据：交互控件无可朗读语义 = P0；传达信息的图片无描述 = P1；纯装饰图片标记 aria-hidden 后排除（不计缺陷）。

## homepage（page_id=home）

| element_id | role | accessible label (aria-label) | visible text | spoken text（推导） | result |
|---|---|---|---|---|---|
| event-signup-0 | button | 报名 会员企业供需对接会（第六期） | 立即报名 | 报名 会员企业供需对接会（第六期）, 按钮 | pass |
| event-signup-1 | button | 报名 新春会员联谊暨资源互换茶话会 | 立即报名 | 报名 新春会员联谊暨资源互换茶话会, 按钮 | pass |
| home-entry-events | button | — | 🗓活动报名 | 🗓活动报名, 按钮 | pass |
| home-entry-match | button | — | 🔗资源对接 | 🔗资源对接, 按钮 | pass |
| home-entry-card | button | — | 💳我的卡片 | 💳我的卡片, 按钮 | pass |
| home-entry-help | button | — | ❓帮助中心 | ❓帮助中心, 按钮 | pass |
| home-banner | image | — | — | — | informative_image_no_description |

## event details（page_id=event-detail）

| element_id | role | accessible label (aria-label) | visible text | spoken text（推导） | result |
|---|---|---|---|---|---|
| eventdetail-btn-signup | button | 立即报名本场活动 | 立即报名 | 立即报名本场活动, 按钮 | pass |
| eventdetail-btn-fav | button | — | ☆ | — | unlabeled_interactive |
| eventdetail-hero | image | — | — | — | decorative_hidden |

## registration（page_id=registration）

| element_id | role | accessible label (aria-label) | visible text | spoken text（推导） | result |
|---|---|---|---|---|---|
| reg-count-minus | button | 减少随行人数 | − | 减少随行人数, 按钮 | pass |
| reg-count-plus | button | 增加随行人数 | ＋ | 增加随行人数, 按钮 | pass |
| reg-btn-submit | button | 提交报名 | 提交报名 | 提交报名, 按钮 | pass |
| reg-status-pending | text | 报名状态：待审核 | ◷待审核 | 报名状态：待审核, 文本 | pass |
| reg-status-confirmed | text | 报名状态：已报名 | ✔已报名 | 报名状态：已报名, 文本 | pass |
| reg-status-cancelled | text | 报名状态：已取消 | ✖已取消 | 报名状态：已取消, 文本 | pass |
| reg-status-full | text | 报名状态：已满员 | ⊘已满员 | 报名状态：已满员, 文本 | pass |

