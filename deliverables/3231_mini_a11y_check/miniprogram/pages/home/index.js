const { measurePage } = require('../../utils/checks.js');
const STATUS = require('../../utils/status.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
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
        mk('e4', '新春会员联谊暨资源互换茶话会', '2027-01-08 15:00-18:00', '园区一号楼大堂', '限额 120 家', 'confirmed')
      ]
    });
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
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
