// utils/font.js — 大字号检查的参数解析与 tap 状态记录
// 返工轮 1（2026-12-19）：移除 __fs/__platform 页面 query 模拟路径——
// fontSizeSetting 一律取 wx.getAppBaseInfo() 真实值（真机随「我-设置-通用-字体大小」
// 与系统字号设置变化），不再允许任何注入/伪造。
// 平台标准字号基准（微信官方《小程序适老化设计指南》）：iOS 17px / Android 16px。
const STANDARD = { ios: 17, android: 16, devtools: 16 };

function resolve(query) {
  const app = getApp();
  app.refreshFontInfo();
  const g = app.globalData;
  const platform = g.platform;
  const fsSetting = g.fontSizeSetting;
  const standard = STANDARD[platform] || 16;
  const fs = Math.round((fsSetting / standard) * 100) / 100;
  return { fs, platform, fontSizeSetting: fsSetting, standard };
}

// 每次交互在页面 data 记录 lastTap，供自动化脚本验证 handler 确实执行
function touch(page, id) {
  page.setData({ lastTap: String(id) + '#' + Date.now() });
}

module.exports = { resolve, touch, STANDARD };
