const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: { fs: 1, platform: '', checkResults: null, shared: false, intentSent: false },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'share') {
      touch(this, 'opp-btn-share');
      this.setData({ shared: true });
      wx.showToast({ title: '已转发', icon: 'none' });
    } else if (act === 'intent') {
      touch(this, 'opp-btn-intent');
      this.setData({ intentSent: true });
      wx.showToast({ title: '已表达合作意向', icon: 'none' });
    }
  }
});
