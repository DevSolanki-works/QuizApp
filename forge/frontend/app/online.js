/**
 * online.js — how many other people have Forge open, and how many of them are
 * waiting for a duel.
 *
 * While the app is on screen it tells the server so every 30 seconds, with a
 * random ID made at launch. The ID says nothing about the player and is never
 * saved. The answer is shown on the duel screen and on Home's Duel button.
 */

const Online = {
  _ID: Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16).padStart(2, '0')).join(''),
  _EVERY_MS: 30000,
  _listeners: [],
  _askedAt: 0,

  /** { online, waiting }, both without this player, or null until the server has answered. */
  last: null,

  /** Call once at launch. */
  start() {
    this._ask();
    setInterval(() => this._ask(), this._EVERY_MS);
    document.addEventListener('visibilitychange', () => this.refresh());
  },

  /** `fn` runs on every answer, and now if there is one already. */
  onChange(fn) {
    this._listeners.push(fn);
    if (this.last) fn(this.last);
  },

  /** Ask again now, unless we just did. */
  refresh() {
    if (Date.now() - this._askedAt > 3000) this._ask();
  },

  async _ask() {
    if (document.hidden) return;  // not looking at it, so not online
    this._askedAt = Date.now();
    try {
      const r = await fetch(`${API_BASE}/online?id=${this._ID}`, { method: 'POST' });
      if (!r.ok) return;
      this.last = await r.json();
      this._listeners.forEach(fn => fn(this.last));
    } catch (_) { /* offline: keep what we had, the next one may work */ }
  },
};
