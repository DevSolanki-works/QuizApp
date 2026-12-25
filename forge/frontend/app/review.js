/**
 * review.js — asks for a store rating after a win.
 *
 * Uses Google's and Apple's own rating sheets. Both stores decide whether the
 * sheet really appears (Apple shows it at most 3 times a year) and don't say
 * whether it did. Their rules: never tie it to a button, never ask a "do you
 * like the app?" question first, and never reward a rating.
 */

const Review = {
  KEY: 'forge_review_v1',
  MIN_GAMES: 3,                          // finished games before the first ask
  DAYS_BETWEEN_ASKS: 60,
  DELAY_MS: 2500,                        // let the win sink in first

  _timer: null,

  _load() {
    try { return JSON.parse(localStorage.getItem(this.KEY)) || {}; }
    catch (_) { return {}; }
  },
  _save(data) {
    try { localStorage.setItem(this.KEY, JSON.stringify(data)); } catch (_) {}
  },

  /** Call once for every finished game, when its results appear. */
  gameFinished(won) {
    this._cancel();
    const data = this._load();
    data.games = (data.games || 0) + 1;
    this._save(data);

    const plugin = window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.InAppReview;
    const askedRecently = Date.now() - (data.askedAt || 0) < this.DAYS_BETWEEN_ASKS * 86400000;
    if (!won || !plugin || IS_FIRE_OS || data.games < this.MIN_GAMES || askedRecently) return;

    // Any tap means they are busy (watching an ad, leaving, playing again),
    // so leave them alone and wait for the next win.
    document.addEventListener('pointerdown', this._cancel, true);
    this._timer = setTimeout(() => {
      this._cancel();
      if (State.currentScreen !== 'results' || document.hidden) return;
      this._save({ ...this._load(), askedAt: Date.now() });
      plugin.requestReview().catch(e => console.warn('[Review] Request failed:', e));
      Analytics.logEvent('review_requested', { play_mode: State.playMode });
    }, this.DELAY_MS);
  },

  _cancel() {
    clearTimeout(Review._timer);
    document.removeEventListener('pointerdown', Review._cancel, true);
  },
};

window.Review = Review;
