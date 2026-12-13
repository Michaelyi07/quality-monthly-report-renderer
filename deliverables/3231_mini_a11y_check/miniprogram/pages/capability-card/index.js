const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    tags: ['生产代工', '检测认证', '物流仓储', '模具开发', '表面处理'],
    contacted: false
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'contact') {
      touch(this, 'capability-btn-contact');
      this.setData({ contacted: true });
      wx.showToast({ title: '已发起联系', icon: 'none' });
    }
  }
});
