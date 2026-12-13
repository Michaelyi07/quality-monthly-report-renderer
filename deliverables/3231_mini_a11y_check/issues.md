# 问题清单 — 小程序无障碍与大字号检查（#S4-UAT-016 检查交付）

被测对象：本仓库 `miniprogram/`（真实微信小程序，微信开发者工具模拟器运行时，基础库 3.18.1；IDE 与宿主版本见 evidence/logs/00-environment.txt）。
检查条件：微信字体设置最大档（iOS fontSizeSetting=25.5px 倍率 1.5 / Android fontSizeSetting=26px 倍率 1.625，出处=微信官方《小程序适老化设计指南》）。
字段口径：page_id / platform / font_scale / element_id / check_type / observed / expected / severity / screenshot_path（截图在 screenshots/ 目录，与 issue 对应页面同图）。

严重级定义：P0：交互控件无可读标签（读屏不可用）或页面不可达；P1：文本截断致内容丢失 / 点击目标低于平台最小可点面积 / 传达信息的图片无可读描述 / 状态仅靠颜色区分；P2：多行钳制段落被裁切（预览性内容部分丢失）。

## 汇总

| check_type | iOS | Android |
|---|---|---|
| truncation | 16 | 16 |
| overflow | 0 | 0 |
| tap_target | 25 | 26 |
| tap_handler | 0 | 0 |
| label_missing | 1 | 1 |
| image_description | 1 | 1 |

## 逐条清单

| # | page_id | platform | font_scale | element_id | check_type | observed | expected | severity | screenshot_path |
|---|---|---|---|---|---|---|---|---|---|
| A11Y-001 | home | ios | max | event-title-0 | truncation | 大字号下文本自然宽度 336px 超出可视宽 254px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/home.ios.max.png |
| A11Y-002 | home | ios | max | event-title-1 | truncation | 大字号下文本自然宽度 336px 超出可视宽 254.6px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/home.ios.max.png |
| A11Y-003 | home | ios | max | event-signup-0 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/home.ios.max.png |
| A11Y-004 | home | ios | max | event-signup-1 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/home.ios.max.png |
| A11Y-005 | event-list | ios | max | event-title-0 | truncation | 大字号下文本自然宽度 336px 超出可视宽 254px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.ios.max.png |
| A11Y-006 | event-list | ios | max | event-title-1 | truncation | 大字号下文本自然宽度 432px 超出可视宽 251px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.ios.max.png |
| A11Y-007 | event-list | ios | max | event-title-2 | truncation | 大字号下文本自然宽度 288px 超出可视宽 254.3px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.ios.max.png |
| A11Y-008 | event-list | ios | max | event-title-3 | truncation | 大字号下文本自然宽度 336px 超出可视宽 254.6px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.ios.max.png |
| A11Y-009 | event-list | ios | max | event-signup-0 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/event-list.ios.max.png |
| A11Y-010 | event-list | ios | max | event-signup-1 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/event-list.ios.max.png |
| A11Y-011 | event-list | ios | max | event-signup-2 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/event-list.ios.max.png |
| A11Y-012 | event-list | ios | max | event-signup-3 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/event-list.ios.max.png |
| A11Y-013 | event-detail | ios | max | eventdetail-title | truncation | 大字号下多行钳制容器内文本自然高度 70px 超出容器高 49px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/event-detail.ios.max.png |
| A11Y-014 | event-detail | ios | max | eventdetail-desc | truncation | 大字号下多行钳制容器内文本自然高度 94.5px 超出容器高 78px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/event-detail.ios.max.png |
| A11Y-015 | event-detail | ios | max | eventdetail-btn-signup | tap_target | 点击目标实际尺寸 317x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/event-detail.ios.max.png |
| A11Y-016 | registration | ios | max | reg-count-minus | tap_target | 点击目标实际尺寸 33.3x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/registration.ios.max.png |
| A11Y-017 | registration | ios | max | reg-count-plus | tap_target | 点击目标实际尺寸 39.5x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/registration.ios.max.png |
| A11Y-018 | registration | ios | max | reg-btn-submit | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/registration.ios.max.png |
| A11Y-019 | member-card | ios | max | membercard-btn-show | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/member-card.ios.max.png |
| A11Y-020 | member-card | ios | max | membercard-btn-refresh | tap_target | 点击目标实际尺寸 73x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/member-card.ios.max.png |
| A11Y-021 | capability-card | ios | max | capability-btn-contact | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/capability-card.ios.max.png |
| A11Y-022 | resource-match | ios | max | match-name-0 | truncation | 大字号下文本自然宽度 240px 超出可视宽 232.2px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/resource-match.ios.max.png |
| A11Y-023 | resource-match | ios | max | match-name-1 | truncation | 大字号下文本自然宽度 264px 超出可视宽 232.7px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/resource-match.ios.max.png |
| A11Y-024 | resource-match | ios | max | match-name-2 | truncation | 大字号下文本自然宽度 288px 超出可视宽 235.5px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/resource-match.ios.max.png |
| A11Y-025 | resource-match | ios | max | match-btn-invite-0 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/resource-match.ios.max.png |
| A11Y-026 | resource-match | ios | max | match-btn-invite-1 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/resource-match.ios.max.png |
| A11Y-027 | resource-match | ios | max | match-btn-invite-2 | tap_target | 点击目标实际尺寸 98x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/resource-match.ios.max.png |
| A11Y-028 | opportunity-detail | ios | max | opp-title-text | truncation | 大字号下多行钳制容器内文本自然高度 70px 超出容器高 49px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/opportunity-detail.ios.max.png |
| A11Y-029 | opportunity-detail | ios | max | opp-desc | truncation | 大字号下多行钳制容器内文本自然高度 94.5px 超出容器高 78px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/opportunity-detail.ios.max.png |
| A11Y-030 | opportunity-detail | ios | max | opp-btn-share | tap_target | 点击目标实际尺寸 36.1x45px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/opportunity-detail.ios.max.png |
| A11Y-031 | opportunity-detail | ios | max | opp-btn-intent | tap_target | 点击目标实际尺寸 329.9x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/opportunity-detail.ios.max.png |
| A11Y-032 | message-center | ios | max | msg-title-text-0 | truncation | 大字号下文本自然宽度 382.5px 超出可视宽 322px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/message-center.ios.max.png |
| A11Y-033 | message-center | ios | max | msg-title-text-1 | truncation | 大字号下文本自然宽度 360px 超出可视宽 322px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/message-center.ios.max.png |
| A11Y-034 | message-center | ios | max | msg-title-text-2 | truncation | 大字号下文本自然宽度 337.5px 超出可视宽 336px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/message-center.ios.max.png |
| A11Y-035 | settings | ios | max | settings-switch-notify | tap_target | 点击目标实际尺寸 47x27px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/settings.ios.max.png |
| A11Y-036 | settings | ios | max | settings-btn-cache | tap_target | 点击目标实际尺寸 59x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/settings.ios.max.png |
| A11Y-037 | settings | ios | max | settings-btn-logout | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/settings.ios.max.png |
| A11Y-038 | help | ios | max | faq-q-0 | tap_target | 点击目标实际尺寸 342x35.7px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/help.ios.max.png |
| A11Y-039 | help | ios | max | faq-q-1 | tap_target | 点击目标实际尺寸 342x35.7px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/help.ios.max.png |
| A11Y-040 | help | ios | max | faq-q-2 | tap_target | 点击目标实际尺寸 342x35.7px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/help.ios.max.png |
| A11Y-041 | help | ios | max | help-btn-service | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 44x44px | P1 | screenshots/help.ios.max.png |
| A11Y-042 | home | ios | max | home-banner | image_description | 传达信息的图片（活动横幅）无可读描述（aria-label 缺失） | 传达信息的图片提供文本描述；纯装饰图片标记 aria-hidden | P1 | screenshots/home.ios.max.png |
| A11Y-043 | event-detail | ios | max | eventdetail-btn-fav | label_missing | 图标按钮无可读标签（aria-label 缺失，文本内容 "☆" 为纯符号，读屏无可朗读语义） | 每个交互控件有可朗读的 accessible label | P0 | screenshots/event-detail.ios.max.png |
| A11Y-044 | home | android | max | event-title-0 | truncation | 大字号下文本自然宽度 365.1px 超出可视宽 247.3px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/home.android.max.png |
| A11Y-045 | home | android | max | event-title-1 | truncation | 大字号下文本自然宽度 365.1px 超出可视宽 248.6px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/home.android.max.png |
| A11Y-046 | home | android | max | event-signup-0 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/home.android.max.png |
| A11Y-047 | home | android | max | event-signup-1 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/home.android.max.png |
| A11Y-048 | event-list | android | max | event-title-0 | truncation | 大字号下文本自然宽度 365.1px 超出可视宽 247.3px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.android.max.png |
| A11Y-049 | event-list | android | max | event-title-1 | truncation | 大字号下文本自然宽度 469.5px 超出可视宽 244.8px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.android.max.png |
| A11Y-050 | event-list | android | max | event-title-2 | truncation | 大字号下文本自然宽度 313px 超出可视宽 248.3px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.android.max.png |
| A11Y-051 | event-list | android | max | event-title-3 | truncation | 大字号下文本自然宽度 365.1px 超出可视宽 248.6px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/event-list.android.max.png |
| A11Y-052 | event-list | android | max | event-signup-0 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/event-list.android.max.png |
| A11Y-053 | event-list | android | max | event-signup-1 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/event-list.android.max.png |
| A11Y-054 | event-list | android | max | event-signup-2 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/event-list.android.max.png |
| A11Y-055 | event-list | android | max | event-signup-3 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/event-list.android.max.png |
| A11Y-056 | event-detail | android | max | eventdetail-title | truncation | 大字号下多行钳制容器内文本自然高度 76px 超出容器高 49px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/event-detail.android.max.png |
| A11Y-057 | event-detail | android | max | eventdetail-desc | truncation | 大字号下多行钳制容器内文本自然高度 102.7px 超出容器高 78px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/event-detail.android.max.png |
| A11Y-058 | event-detail | android | max | eventdetail-btn-fav | tap_target | 点击目标实际尺寸 47.9x47.9px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/event-detail.android.max.png |
| A11Y-059 | event-detail | android | max | eventdetail-btn-signup | tap_target | 点击目标实际尺寸 314.1x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/event-detail.android.max.png |
| A11Y-060 | registration | android | max | reg-count-minus | tap_target | 点击目标实际尺寸 34.5x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/registration.android.max.png |
| A11Y-061 | registration | android | max | reg-count-plus | tap_target | 点击目标实际尺寸 41.2x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/registration.android.max.png |
| A11Y-062 | registration | android | max | reg-btn-submit | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/registration.android.max.png |
| A11Y-063 | member-card | android | max | membercard-btn-show | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/member-card.android.max.png |
| A11Y-064 | member-card | android | max | membercard-btn-refresh | tap_target | 点击目标实际尺寸 76.9x43.3px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/member-card.android.max.png |
| A11Y-065 | capability-card | android | max | capability-btn-contact | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/capability-card.android.max.png |
| A11Y-066 | resource-match | android | max | match-name-0 | truncation | 大字号下文本自然宽度 260.8px 超出可视宽 222.7px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/resource-match.android.max.png |
| A11Y-067 | resource-match | android | max | match-name-1 | truncation | 大字号下文本自然宽度 286.9px 超出可视宽 223.2px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/resource-match.android.max.png |
| A11Y-068 | resource-match | android | max | match-name-2 | truncation | 大字号下文本自然宽度 313px 超出可视宽 226.2px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/resource-match.android.max.png |
| A11Y-069 | resource-match | android | max | match-btn-invite-0 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/resource-match.android.max.png |
| A11Y-070 | resource-match | android | max | match-btn-invite-1 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/resource-match.android.max.png |
| A11Y-071 | resource-match | android | max | match-btn-invite-2 | tap_target | 点击目标实际尺寸 104.8x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/resource-match.android.max.png |
| A11Y-072 | opportunity-detail | android | max | opp-title-text | truncation | 大字号下多行钳制容器内文本自然高度 76px 超出容器高 49px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/opportunity-detail.android.max.png |
| A11Y-073 | opportunity-detail | android | max | opp-desc | truncation | 大字号下多行钳制容器内文本自然高度 102.7px 超出容器高 78px，尾部内容被裁切 | 大字号下段落完整可见（容器高度随字号扩展） | P2 | screenshots/opportunity-detail.android.max.png |
| A11Y-074 | opportunity-detail | android | max | opp-btn-share | tap_target | 点击目标实际尺寸 38.2x47.9px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/opportunity-detail.android.max.png |
| A11Y-075 | opportunity-detail | android | max | opp-btn-intent | tap_target | 点击目标实际尺寸 327.8x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/opportunity-detail.android.max.png |
| A11Y-076 | message-center | android | max | msg-title-text-0 | truncation | 大字号下文本自然宽度 415.7px 超出可视宽 322px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/message-center.android.max.png |
| A11Y-077 | message-center | android | max | msg-title-text-1 | truncation | 大字号下文本自然宽度 391.2px 超出可视宽 322px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/message-center.android.max.png |
| A11Y-078 | message-center | android | max | msg-title-text-2 | truncation | 大字号下文本自然宽度 366.8px 超出可视宽 336px（单行 ellipsis），内容被截断 | 大字号下文本完整可见或提供不损失信息的展开方式 | P1 | screenshots/message-center.android.max.png |
| A11Y-079 | settings | android | max | settings-switch-notify | tap_target | 点击目标实际尺寸 47x27px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/settings.android.max.png |
| A11Y-080 | settings | android | max | settings-btn-cache | tap_target | 点击目标实际尺寸 62.4x29px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/settings.android.max.png |
| A11Y-081 | settings | android | max | settings-btn-logout | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/settings.android.max.png |
| A11Y-082 | help | android | max | faq-q-0 | tap_target | 点击目标实际尺寸 342x38.8px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/help.android.max.png |
| A11Y-083 | help | android | max | faq-q-1 | tap_target | 点击目标实际尺寸 342x38.8px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/help.android.max.png |
| A11Y-084 | help | android | max | faq-q-2 | tap_target | 点击目标实际尺寸 342x38.8px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/help.android.max.png |
| A11Y-085 | help | android | max | help-btn-service | tap_target | 点击目标实际尺寸 124x41px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp） | 点击目标 ≥ 48x48px | P1 | screenshots/help.android.max.png |
| A11Y-086 | home | android | max | home-banner | image_description | 传达信息的图片（活动横幅）无可读描述（aria-label 缺失） | 传达信息的图片提供文本描述；纯装饰图片标记 aria-hidden | P1 | screenshots/home.android.max.png |
| A11Y-087 | event-detail | android | max | eventdetail-btn-fav | label_missing | 图标按钮无可读标签（aria-label 缺失，文本内容 "☆" 为纯符号，读屏无可朗读语义） | 每个交互控件有可朗读的 accessible label | P0 | screenshots/event-detail.android.max.png |

## 页面覆盖（12/12，无不可达页）

| page_id | 页面 | iOS 截图 | Android 截图 | fs 实测 |
|---|---|---|---|---|
| home | home（首页） | screenshots/home.ios.max.png | screenshots/home.android.max.png | ios fs=1.5 / android fs=1.63 |
| event-list | event list（活动列表） | screenshots/event-list.ios.max.png | screenshots/event-list.android.max.png | ios fs=1.5 / android fs=1.63 |
| event-detail | event details（活动详情） | screenshots/event-detail.ios.max.png | screenshots/event-detail.android.max.png | ios fs=1.5 / android fs=1.63 |
| registration | registration（活动报名） | screenshots/registration.ios.max.png | screenshots/registration.android.max.png | ios fs=1.5 / android fs=1.63 |
| member-card | member card（会员卡片） | screenshots/member-card.ios.max.png | screenshots/member-card.android.max.png | ios fs=1.5 / android fs=1.63 |
| capability-card | capability card（企业能力卡） | screenshots/capability-card.ios.max.png | screenshots/capability-card.android.max.png | ios fs=1.5 / android fs=1.63 |
| resource-match | resource match（资源对接） | screenshots/resource-match.ios.max.png | screenshots/resource-match.android.max.png | ios fs=1.5 / android fs=1.63 |
| opportunity-detail | opportunity detail（商机详情） | screenshots/opportunity-detail.ios.max.png | screenshots/opportunity-detail.android.max.png | ios fs=1.5 / android fs=1.63 |
| message-center | message center（消息中心） | screenshots/message-center.ios.max.png | screenshots/message-center.android.max.png | ios fs=1.5 / android fs=1.63 |
| profile | profile（我的） | screenshots/profile.ios.max.png | screenshots/profile.android.max.png | ios fs=1.5 / android fs=1.63 |
| settings | settings（设置） | screenshots/settings.ios.max.png | screenshots/settings.android.max.png | ios fs=1.5 / android fs=1.63 |
| help | help（帮助中心） | screenshots/help.ios.max.png | screenshots/help.android.max.png | ios fs=1.5 / android fs=1.63 |

## 已验证通过项（留证）

- 全部 24 张截图捕获成功（12 页 × 2 平台），fs 实测与官方最大档一致（iOS 1.5 / Android 1.625）。
- 全部 主按钮点击 handler 均生效（tap 状态 diff 全部通过，无死亡按钮）——两平台合计 76 个点击全部触发成功。
- 卡片容器水平溢出：0（scrollWidth ≤ clientWidth+1 全过）。
- 报名状态色彩独立性：PASS（见 color_independence_conclusion.md）。
- 读屏：registration 页 7 个元素语义全过；event-detail 收藏按钮为唯一 P0（见清单）；首页横幅图片缺描述为 P1。
- 装饰图片（hero 二维码头像消息图标）均正确标记 aria-hidden 并在语义枚举中排除。
