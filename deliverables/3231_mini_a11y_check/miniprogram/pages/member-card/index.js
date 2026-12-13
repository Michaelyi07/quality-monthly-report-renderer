const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: { fs: 1, platform: '', checkResults: null, qrShown: false, refreshed: false },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'show') {
      touch(this, 'membercard-btn-show');
      this.setData({ qrShown: true });
      wx.showToast({ title: '二维码已展示', icon: 'none' });
    } else if (act === 'refresh') {
      touch(this, 'membercard-btn-refresh');
      this.setData({ refreshed: true });
      wx.showToast({ title: '已刷新', icon: 'none' });
    }
  }
});
