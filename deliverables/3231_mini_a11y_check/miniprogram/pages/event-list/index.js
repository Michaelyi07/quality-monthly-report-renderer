const { measurePage } = require('../../utils/checks.js');
const STATUS = require('../../utils/status.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    activeTab: 'all',
    events: []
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
        mk('e2', '政策申报实务：专精特新与高新技术企业', '2026-12-24 09:30-12:00', '线上直播', '不限名额', 'full'),
        mk('e3', '跨境物流成本优化闭门研讨', '2026-12-28 13:30-16:30', '园区会议中心 A2 贵宾室', '限额 24 家', 'cancelled'),
        mk('e4', '新春会员联谊暨资源互换茶话会', '2027-01-08 15:00-18:00', '园区一号楼大堂', '限额 120 家', 'confirmed')
      ]
    });
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTab(e) {
    touch(this, e.currentTarget.id);
    this.setData({ activeTab: e.currentTarget.dataset.tab });
    wx.showToast({ title: '已切换筛选', icon: 'none' });
  },
  onTap(e) {
    const i = e.currentTarget.dataset.i;
    touch(this, 'event-signup-' + i);
    this.setData({ ['signupDone-' + i]: true });
    wx.showToast({ title: '已进入报名', icon: 'none' });
  }
});
