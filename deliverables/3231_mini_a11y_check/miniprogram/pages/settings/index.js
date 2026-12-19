const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: { fs: 1, platform: '', checkResults: null, notifyOn: true, cacheCleared: false, loggedOut: false },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onNotifyChange(e) {
    touch(this, 'settings-switch-notify');
    this.setData({ notifyOn: !!(e && e.detail && e.detail.value) });
  },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'notify') {
      touch(this, 'settings-switch-notify');
      this.setData({ notifyOn: !this.data.notifyOn });
    } else if (act === 'cache') {
      touch(this, 'settings-btn-cache');
      this.setData({ cacheCleared: true });
      wx.showToast({ title: '缓存已清除', icon: 'none' });
    } else if (act === 'logout') {
      touch(this, 'settings-btn-logout');
      this.setData({ loggedOut: true });
      wx.showToast({ title: '已退出登录', icon: 'none' });
    }
  }
});
