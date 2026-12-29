/**
 * analytics.js — Firebase Analytics wrapper for Forge
 *
 * WHY FIREBASE OVER POSTHOG:
 *   Linked to AdMob (via AdMob Settings → Linked services), Firebase
 *   correlates ad revenue directly with retention/engagement data in one
 *   dashboard — which PostHog has no visibility into at all. Given
 *   monetization is a core goal, this beats a general-purpose analytics
 *   tool for Forge specifically.
 *
 * ⚠️ VERIFY BEFORE RELYING ON THIS:
 *   Method names below match @capacitor-firebase/analytics's documented
 *   API as of writing, but confirm against the actual installed version
 *   before trusting screen-tracking calls in production:
 *   node_modules/@capacitor-firebase/analytics/dist/esm/definitions.d.ts
 */

const Analytics = {
  _ready: false,
  _userId: null,

  /**
   * What happens before Google has said whether this player must be asked for
   * consent, which can take seconds on a slow phone. Sent once collection
   * starts; thrown away (null) as soon as collection has to stay off.
   */
  _waiting: [],
  MAX_WAITING: 50,

  get _plugin() {
    return window.Capacitor?.Plugins?.FirebaseAnalytics || null;
  },

  /**
   * Starts collecting. Only consent.js calls this: collection is off in both
   * native projects until the player's privacy choice allows it.
   */
  async init() {
    if (this._ready) return;
    const plugin = this._plugin;
    if (!plugin || !window.Capacitor?.isNativePlatform?.()) return;
    try {
      await plugin.setEnabled({ enabled: true });
      this._ready = true;
      if (this._userId) await this.identify(this._userId);
      const waiting = this._waiting || [];
      this._waiting = [];
      for (const send of waiting) await send();
    } catch (e) {
      console.warn('[Analytics] init failed:', e);
    }
  },

  /** Stops collecting. The phone remembers it for later launches. */
  async disable() {
    this._ready = false;
    this._waiting = null;
    try {
      await this._plugin?.setEnabled({ enabled: false });
    } catch (e) {
      console.warn('[Analytics] disable failed:', e);
    }
  },

  _later(send) {
    if (this._waiting && this._waiting.length < this.MAX_WAITING) this._waiting.push(send);
  },

  /** Log a named event with optional params. */
  async track(eventName, params = {}) {
    const plugin = this._plugin;
    if (!plugin) return;
    if (!this._ready) return this._later(() => this.track(eventName, params));
    // Firebase takes text and numbers only.
    const clean = Object.fromEntries(Object.entries(params)
      .map(([key, value]) => [key, typeof value === 'boolean' ? String(value) : value]));
    try {
      await plugin.logEvent({ name: eventName, params: clean });
    } catch (e) {
      console.warn('[Analytics] track failed:', eventName, e);
    }
  },

  /** Alias for track() — several screens call logEvent; keep both valid. */
  async logEvent(eventName, params = {}) {
    return this.track(eventName, params);
  },

  /**
   * Tag events with the signed-in account. Not where players choose about
   * their data: they can refuse, and this app is not told what they picked.
   */
  async identify(userId) {
    this._userId = userId; // init() sends it if collection starts later
    const plugin = this._plugin;
    if (!plugin || !this._ready || !userId) return;
    try {
      await plugin.setUserId({ userId: Consent.hasOptions ? null : userId });
    } catch (e) {
      console.warn('[Analytics] identify failed:', e);
    }
  },

  /** Call on sign-out so subsequent events aren't misattributed. */
  async reset() {
    this._userId = null;
    const plugin = this._plugin;
    if (!plugin || !this._ready) return;
    try {
      await plugin.setUserId({ userId: null });
    } catch (e) {
      console.warn('[Analytics] reset failed:', e);
    }
  },

  /** Log a screen view — call this from the router. */
  async screen(screenName) {
    const plugin = this._plugin;
    if (!plugin) return;
    if (!this._ready) return this._later(() => this.screen(screenName));
    try {
      await plugin.setCurrentScreen({ screenName });
    } catch (e) {
      console.warn('[Analytics] screen failed:', e);
    }
  },
};

window.Analytics = Analytics;