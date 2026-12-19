const { measurePage } = require('../../utils/checks.js');
const STATUS = require('../../utils/status.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    events: [],
    debugNavOpen: false,
    debugPages: ['home','event-list','event-detail','registration','member-card',
      'capability-card','resource-match','opportunity-detail','message-center',
      'profile','settings','help']
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
    const mk = (id, title, time, place, quota, state) => ({
      id, title, time, place, quota,
      stateLabel: STATUS[state].label,
      stateIcon: STATUS[state].icon,
      stateColor: STATUS[state].color,
      stateTheme: STATUS[state].tagTheme
    });
    this.setData({
      events: [
        mk('e1', '会员企业供需对接会（第六期）', '2026-12-20 14:00-17:00', '园区会议中心 B1 报告厅', '限额 80 家', 'pending'),
        mk('e4', '新春会员联谊暨资源互换茶话会', '2027-01-08 15:00-18:00', '园区一号楼大堂', '限额 120 家', 'confirmed')
      ]
    });
  },
  onShow() {
    if (getApp().globalData.debugNavOpen) this.setData({ debugNavOpen: true });
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onBannerTap() {
    // 采集脚手架：连点 5 次 banner 弹出检查采集导航浮层
    const n = (this.data._bannerTaps || 0) + 1;
    this.setData({ _bannerTaps: n });
    if (n >= 5) this.setData({ debugNavOpen: true, _bannerTaps: 0 });
  },
  onDebugNav(e) {
    const page = e.currentTarget.dataset.page;
    getApp().globalData.debugNavOpen = true;  // 跨页保持浮层
    touch(this, 'debugnav-' + page);
    wx.reLaunch({ url: '/pages/' + page + '/index' });
  },
  onDebugNavClose() {
    getApp().globalData.debugNavOpen = false;
    this.setData({ debugNavOpen: false });
  },
  noop() {},
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    const i = e.currentTarget.dataset.i;
    if (act === 'signup') {
      touch(this, 'event-signup-' + i);
      this.setData({ ['signupDone-' + i]: true });
      wx.showToast({ title: '已进入报名', icon: 'none' });
    } else {
      touch(this, e.currentTarget.id);
      wx.showToast({ title: '已执行', icon: 'none' });
    }
  }
});
