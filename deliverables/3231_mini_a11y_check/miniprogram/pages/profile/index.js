const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    items: ['我的报名', '我的需求', '我的能力卡', '账号与组织信息', '关于会员空间']
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTap(e) {
    const i = e.currentTarget.dataset.i;
    touch(this, 'profile-item-' + i);
    this.setData({ ['openedItem-' + i]: true });
    wx.showToast({ title: '已执行', icon: 'none' });
  }
});
