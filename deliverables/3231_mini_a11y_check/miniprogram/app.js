// app.js — 全局字号参数与状态
// fontSizeSetting 取自 wx.getAppBaseInfo()（微信官方 API，随「我-设置-通用-字体大小」变化）。
// 大字号档位（自动化验证时由 miniprogram-automator mockWxMethod 注入）：
//   iOS    最大档(+5) fontSizeSetting=25.5px，标准 17px → 倍率 1.5
//   Android 最大档(+6) fontSizeSetting=26px，  标准 16px → 倍率 1.625
// 出处：微信官方《小程序适老化设计指南》 developers.weixin.qq.com/miniprogram/design/elderly.html
App({
  globalData: {
    fontSizeSetting: null,   // px，来自 wx.getAppBaseInfo()
    fontScale: 1,            // fontSizeSetting / 平台标准字号
    platform: 'devtools',    // 来自 wx.getDeviceInfo().platform（验证时 mock 为 ios/android）
    standardFont: 16,        // 平台标准字号基准（iOS 17 / Android 16，由 deviceInfo 决定）
    debugNavOpen: false      // 采集脚手架浮层状态（跨页保持）
  },
  onLaunch() {
    this.refreshFontInfo();
  },
  refreshFontInfo() {
    let info = {};
    let device = {};
    try { info = wx.getAppBaseInfo() || {}; } catch (e) { info = {}; }
    try { device = wx.getDeviceInfo() || {}; } catch (e) { device = {}; }
    const platform = device.platform || 'devtools';
    const standard = platform === 'ios' ? 17 : 16;
    const fs = typeof info.fontSizeSetting === 'number' && info.fontSizeSetting > 0 ? info.fontSizeSetting : standard;
    this.globalData.fontSizeSetting = fs;
    this.globalData.platform = platform;
    this.globalData.standardFont = standard;
    this.globalData.fontScale = fs / standard;
  }
});
