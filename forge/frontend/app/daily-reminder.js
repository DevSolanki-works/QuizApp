/**
 * daily-reminder.js — one phone reminder a day about the daily challenge.
 *
 * Only in the app, and only for players who turn it on in Settings. The phone
 * holds a week of reminders at a time, so one who stops opening Forge stops
 * hearing from it. A day whose challenge is already played gets none.
 */

const DailyReminder = {
  _HOUR: 18,  // on the phone's clock
  _IDS: [3001, 3002, 3003, 3004, 3005, 3006, 3007],
  // Set by older versions, up to four a day. An updated phone may still hold them.
  _OLD_IDS: [1001, 1002, 1003, 1004, 2001, 2002, 2003, 2004],
  _KEY: 'forge_daily_reminder',
  _queue: Promise.resolve(),

  _plugin() {
    return IS_NATIVE_APP ? window.Capacitor?.Plugins?.LocalNotifications : null;
  },

  /** Ask the phone for permission. False if reminders can't be shown. */
  async allow() {
    try {
      return (await this._plugin().requestPermissions()).display === 'granted';
    } catch (_) {
      return false;
    }
  },

  /** Note where the player stands: the challenge's day, whether it is played, and the days in a row. */
  update({ day, played, streak }) {
    try { localStorage.setItem(this._KEY, JSON.stringify({ day, played, streak: streak || 0 })); } catch (_) {}
    return this.refresh();
  },

  /** Replace the reminders on the phone with the right ones, or with none if they are off. */
  refresh() {
    // One at a time, or an older call could put back what a newer one removed.
    this._queue = this._queue.then(() => this._replace()).catch((e) => console.warn('[Reminder] Failed:', e));
    return this._queue;
  },

  async _replace() {
    const plugin = this._plugin();
    if (!plugin) return;
    await plugin.cancel({ notifications: [...this._IDS, ...this._OLD_IDS].map((id) => ({ id })) });
    const settings = JSON.parse(localStorage.getItem('forge_settings_v1') || '{}');
    if (!settings['streak-notif']) return;
    if ((await plugin.checkPermissions()).display !== 'granted') return;
    await plugin.schedule({ notifications: this._week(new Date()) });
  },

  /** The next seven reminders, leaving out a challenge that is already played. */
  _week(now) {
    const last = JSON.parse(localStorage.getItem(this._KEY) || 'null');
    const week = [];
    for (let ahead = 0; week.length < this._IDS.length; ahead++) {
      const at = new Date(now);
      at.setDate(at.getDate() + ahead);
      at.setHours(this._HOUR, 0, 0, 0);
      const day = this._challengeDay(at);
      if (at <= now || (last?.played && day === last.day)) continue;
      // The days in a row can only be kept going on the first day they are missing.
      const keeps = last?.streak && day === (last.played ? this._dayAfter(last.day) : last.day);
      week.push({
        id: this._IDS[week.length],
        title: keeps ? `Make it ${last.streak + 1} days in a row` : 'Today\'s ten questions are ready',
        body: keeps ? 'Today\'s ten questions are waiting for you.' : 'Everyone gets the same ten. You get one try.',
        schedule: { at, allowWhileIdle: true },
        smallIcon: 'ic_stat_forge',
      });
    }
    return week;
  },

  /** The challenge on at that moment. It changes at midnight in India. */
  _challengeDay(date) {
    return new Date(date.getTime() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
  },

  _dayAfter(day) {
    return new Date(Date.parse(day) + 24 * 3600 * 1000).toISOString().slice(0, 10);
  },
};

window.DailyReminder = DailyReminder;
