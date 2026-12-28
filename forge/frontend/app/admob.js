/**
 * admob.js — Rewarded Ad wrapper for Forge
 *
 * WHY A WRAPPER:
 *   Every rewarded-ad trigger (Entry Fee Recovery, Daily Lucky Draw,
 *   Double Winnings) needs the same load → show → reward-or-fail
 *   flow. Centralising it here means each trigger site only calls
 *   RewardedAd.show() and handles the boolean result.
 *
 *   Only rewarded ads are ever used in the app (see CLAUDE.md — Ads System).
 *   No banners, no interstitials.
 *
 * ⚠️ VERIFY BEFORE RELYING ON THIS:
 *   Event name strings and method names below match this plugin's stable
 *   history, but Capacitor community plugins do shift method/event names
 *   across majors. After `npm install`, open
 *   node_modules/@capacitor-community/admob/dist/esm/definitions.d.ts
 *   and confirm prepareRewardVideoAd / showRewardVideoAd and the
 *   RewardAdPluginEvents string values match what's used here before
 *   trusting this in production.
 */

/**
 * Google expires a loaded ad after an hour, so one preloaded at boot is dead
 * by the end of a long session. Reload a little before that.
 */
const AD_MAX_AGE_MS = 55 * 60 * 1000;

/** Longest a "back to home" tap may wait for an interstitial to load. */
const INTERSTITIAL_WAIT_MS = 3000;

const RewardedAd = {
  _initialized: false,
  _loaded: false,
  _loadedAt: 0,
  _loadPromise: null,

  // Google's official Android test ad unit ID for rewarded ads.
  // Swap PROD_AD_UNIT_ID in once you create a real ad unit in AdMob.
  // Never ship IS_TESTING as true.
  TEST_AD_UNIT_ID: 'ca-app-pub-3940256099942544/5224354917',
  TEST_AD_UNIT_ID_IOS: 'ca-app-pub-3940256099942544/1712485313',
  PROD_AD_UNIT_ID: 'ca-app-pub-4922314688440658/3665918421',
  PROD_AD_UNIT_ID_IOS: 'ca-app-pub-4922314688440658/4481125854',

  IS_TESTING: false,

  get _isIOS() {
    return window.Capacitor?.getPlatform?.() === 'ios';
  },

  get _adUnitId() {
    if (this.IS_TESTING) {
      return this._isIOS ? this.TEST_AD_UNIT_ID_IOS : this.TEST_AD_UNIT_ID;
    }
    return this._isIOS ? this.PROD_AD_UNIT_ID_IOS : this.PROD_AD_UNIT_ID;
  },

  get _plugin() {
    return window.Capacitor?.Plugins?.AdMob || null;
  },

  /** Call once at boot (native app only). Safe to call multiple times. */
  async init() {
    if (this._initialized) return;
    const plugin = this._plugin;
    if (!plugin || !window.Capacitor?.isNativePlatform?.() || !Consent.canRequestAds) return;

    try {
      await plugin.initialize({
        initializeForTesting: this.IS_TESTING,
        ...(Consent.isUnder16 && { tagForUnderAgeOfConsent: true }),
      });
      this._initialized = true;
      this._preload();
    } catch (e) {
      console.warn('[AdMob] Initialize failed:', e);
    }
  },

  get _isReady() {
    return this._loaded && Date.now() - this._loadedAt < AD_MAX_AGE_MS;
  },

  /** Concurrent callers share one load, so show() can wait for the boot preload. */
  _preload() {
    const plugin = this._plugin;
    if (!plugin || !Consent.canRequestAds || this._isReady) return Promise.resolve();
    if (this._loadPromise) return this._loadPromise;
    this._loaded = false;
    this._loadPromise = (async () => {
      try {
        await plugin.prepareRewardVideoAd({ adId: this._adUnitId, isTesting: this.IS_TESTING });
        this._loaded = true;
        this._loadedAt = Date.now();
      } catch (e) {
        console.warn('[AdMob] Preload failed:', e);
      } finally {
        this._loadPromise = null;
      }
    })();
    return this._loadPromise;
  },

  /** Swap the waiting ad for a new one. */
  reload() {
    this._loaded = false;
    return this._preload();
  },

  /**
   * Show a rewarded ad and wait for the outcome.
   * Resolves true only if the user watched to completion and earned
   * the reward. Resolves false on skip, failure, or on web/no-plugin.
   */
  async show() {
    const plugin = this._plugin;
    if (!plugin || !window.Capacitor?.isNativePlatform?.()) {
      console.warn('[AdMob] No plugin available (web build or plugin missing) — ad flow stubbed out, no real ad traffic generated');
      if (typeof Toast !== 'undefined') Toast.info('Ads only run on a real device build — this is stubbed out on localhost.');
      return false;
    }

    await Consent.check({ ask: true });
    await this.init();
    if (!this._isReady) await this._preload();
    if (!this._isReady) {
      if (typeof Toast !== 'undefined') Toast.error('Ad not ready yet — try again in a moment.');
      return false;
    }

    return new Promise(async (resolve) => {
      let rewarded = false;
      let rewardedHandle, dismissedHandle, failHandle;

      const cleanup = async () => {
        await rewardedHandle?.remove();
        await dismissedHandle?.remove();
        await failHandle?.remove();
        this._loaded = false;
        this._preload();
      };

      rewardedHandle  = await plugin.addListener('onRewardedVideoAdReward', () => { rewarded = true; });
      dismissedHandle = await plugin.addListener('onRewardedVideoAdDismissed', async () => {
        await cleanup();
        resolve(rewarded);
      });
      failHandle = await plugin.addListener('onRewardedVideoAdFailedToShow', async () => {
        await cleanup();
        resolve(false);
      });

      try {
        await plugin.showRewardVideoAd();
      } catch (e) {
        console.warn('[AdMob] Show failed:', e);
        await cleanup();
        resolve(false);
      }
    });
  },
};

window.RewardedAd = RewardedAd;

/**
 * Interstitial — plain, non-rewarded, no reward disclosure needed.
 * Used as the Quick Pick "every 2nd game" placement and as the fallback
 * floor when a player consistently skips the Custom Topic Rewarded
 * Interstitial.
 */
const Interstitial = {
  _loaded: false,
  _loadedAt: 0,
  _loadPromise: null,
  _closeListeners: null,
  TEST_AD_UNIT_ID: 'ca-app-pub-3940256099942544/1033173712',
  TEST_AD_UNIT_ID_IOS: 'ca-app-pub-3940256099942544/4411468910',
  PROD_AD_UNIT_ID: 'ca-app-pub-4922314688440658/3840946730',
  PROD_AD_UNIT_ID_IOS: 'ca-app-pub-4922314688440658/1244965723',
  IS_TESTING: false,

  get _isIOS() {
    return window.Capacitor?.getPlatform?.() === 'ios';
  },

  get _adUnitId() {
    if (this.IS_TESTING) {
      return this._isIOS ? this.TEST_AD_UNIT_ID_IOS : this.TEST_AD_UNIT_ID;
    }
    return this._isIOS ? this.PROD_AD_UNIT_ID_IOS : this.PROD_AD_UNIT_ID;
  },
  get _plugin() {
    return window.Capacitor?.Plugins?.AdMob || null;
  },

  get _isReady() {
    return this._loaded && Date.now() - this._loadedAt < AD_MAX_AGE_MS;
  },

  /** Concurrent callers share one load, so show() can wait for the boot preload. */
  _preload() {
    const plugin = this._plugin;
    if (!plugin || !Consent.canRequestAds || this._isReady) return Promise.resolve();
    if (this._loadPromise) return this._loadPromise;
    this._loaded = false;
    this._loadPromise = (async () => {
      try {
        await plugin.prepareInterstitial({ adId: this._adUnitId, isTesting: this.IS_TESTING });
        this._loaded = true;
        this._loadedAt = Date.now();
      } catch (e) {
        console.warn('[Interstitial] Preload failed:', e);
      } finally {
        this._loadPromise = null;
      }
    })();
    return this._loadPromise;
  },

  /** Swap the waiting ad for a new one. */
  reload() {
    this._loaded = false;
    return this._preload();
  },

  /**
   * Load the next ad only once this one has closed. The plugin keeps one ad
   * per ad unit and drops it on close, so an ad loaded while another is still
   * on screen would be thrown away with it.
   */
  _listenForClose(plugin) {
    if (!this._closeListeners) {
      const reload = () => this.reload();
      this._closeListeners = Promise.all([
        plugin.addListener('interstitialAdDismissed', reload),
        plugin.addListener('interstitialAdFailedToShow', reload),
      ]);
    }
    return this._closeListeners;
  },

  async show() {
    const plugin = this._plugin;
    if (!plugin || !window.Capacitor?.isNativePlatform?.()) return false;
    if (!this._isReady) {
      await Promise.race([
        Consent.check().then(() => RewardedAd.init()).then(() => this._preload()),
        new Promise((resolve) => setTimeout(resolve, INTERSTITIAL_WAIT_MS)),
      ]);
    }
    if (!this._isReady) return false;
    try {
      await this._listenForClose(plugin);
      await plugin.showInterstitial();
      this._loaded = false;
      return true;
    } catch (e) {
      console.warn('[Interstitial] Show failed:', e);
      this._loaded = false;
      this._preload();
      return false;
    }
  },
};
window.Interstitial = Interstitial;

/**
 * RewardedInterstitial — auto-shows (no opt-in tap) at natural transitions,
 * still pays out a reward on completion. Used for the Custom Topic "watch
 * to get +1 free generation" flow. Google's own reward-ad policies still
 * require the reward be disclosed BEFORE the ad plays even though there's
 * no tap-to-opt-in step — callers of show() are responsible for surfacing
 * that disclosure themselves before calling this.
 */
const RewardedInterstitial = {
  _initialized: false,
  _loaded: false,
  _loading: false,

  // Google's official Android test ad unit ID for rewarded interstitials.
  TEST_AD_UNIT_ID: 'ca-app-pub-3940256099942544/5354046379',
  PROD_AD_UNIT_ID: 'ca-app-pub-4922314688440658/2971130886',

  IS_TESTING: false,

  get _adUnitId() {
    return this.IS_TESTING ? this.TEST_AD_UNIT_ID : this.PROD_AD_UNIT_ID;
  },

  get _plugin() {
    return window.Capacitor?.Plugins?.AdMob || null;
  },

  async init() {
    if (this._initialized) return;
    const plugin = this._plugin;
    if (!plugin || !window.Capacitor?.isNativePlatform?.()) return;
    this._initialized = true;
    this._preload();
  },

  async _preload() {
    const plugin = this._plugin;
    if (!plugin || !Consent.canRequestAds || this._loading || this._loaded) return;
    this._loading = true;
    try {
      await plugin.prepareRewardInterstitialAd({
        adId: this._adUnitId,
        isTesting: this.IS_TESTING,
      });
      this._loaded = true;
    } catch (e) {
      console.warn('[RewardedInterstitial] Preload failed:', e);
      this._loaded = false;
    } finally {
      this._loading = false;
    }
  },

  /**
   * Show the rewarded interstitial. Resolves true only if the reward
   * event fired before dismissal. Resolves false on skip/fail/web.
   */
  async show() {
    const plugin = this._plugin;
    if (!plugin || !window.Capacitor?.isNativePlatform?.()) {
      console.warn('[RewardedInterstitial] No plugin available (web build) — stubbed out');
      return false;
    }

    await this.init();
    if (!this._loaded) await this._preload();
    if (!this._loaded) {
      console.warn('[RewardedInterstitial] Not ready — skipping this trigger silently');
      return false;
    }

    return new Promise(async (resolve) => {
      let rewarded = false;
      let rewardedHandle, dismissedHandle, failHandle;

      const cleanup = async () => {
        await rewardedHandle?.remove();
        await dismissedHandle?.remove();
        await failHandle?.remove();
        this._loaded = false;
        this._preload();
      };

      rewardedHandle  = await plugin.addListener('onRewardedInterstitialAdReward', () => { rewarded = true; });
      dismissedHandle = await plugin.addListener('onRewardedInterstitialAdDismissed', async () => {
        await cleanup();
        resolve(rewarded);
      });
      failHandle = await plugin.addListener('onRewardedInterstitialAdFailedToShow', async () => {
        await cleanup();
        resolve(false);
      });

      try {
        await plugin.showRewardInterstitialAd();
      } catch (e) {
        console.warn('[RewardedInterstitial] Show failed:', e);
        await cleanup();
        resolve(false);
      }
    });
  },
};

window.RewardedInterstitial = RewardedInterstitial;

/**
 * ATT — App Tracking Transparency flow (iOS only).
 *
 * WHY THIS EXISTS SEPARATELY FROM RewardedAd/Interstitial:
 *   ATT is a one-time, OS-level permission (like notifications), not an
 *   ad-format wrapper — but it gates whether ad SDKs can request
 *   IDFA-personalized ads at all, so it must resolve before any ad
 *   init/preload happens on iOS. Android has no ATT equivalent and
 *   always no-ops through isIOSNative().
 *
 * FLOW:
 *   1. First-ever app open on iOS: show our own neutral pre-explainer
 *      (index.html #att-explainer-modal) BEFORE the real system prompt —
 *      Apple explicitly permits this ("soft ask" screens), provided the
 *      CTA doesn't imply tracking is required and the real system
 *      dialog still appears afterward untouched.
 *   2. Tapping Continue calls the real requestTrackingAuthorization().
 *   3. Every later app open: skip our explainer (already shown once,
 *      tracked in localStorage) and call requestTrackingAuthorization()
 *      directly — iOS returns the already-decided status silently with
 *      no repeat prompt, which is standard ATT behavior, not a bug.
 */
const ATT = {
  STORAGE_KEY: 'forge_att_explainer_shown_v1',

  get _plugin() {
    return window.Capacitor?.Plugins?.AdMob || null;
  },

  isIOSNative() {
    return !!window.Capacitor?.isNativePlatform?.()
      && document.documentElement.dataset.forgeOs === 'ios';
  },

  /**
   * Calls the real native tracking-authorization prompt.
   * Resolves to the status string ('authorized'|'denied'|'restricted'|
   * 'notDetermined'|'unavailable'|'error') — never throws, since a
   * failure here must never block app boot.
   */
  async requestAuthorization() {
    const plugin = this._plugin;
    if (!plugin || typeof plugin.requestTrackingAuthorization !== 'function') {
      console.warn('[ATT] requestTrackingAuthorization not available on this plugin version.');
      return 'unavailable';
    }
    try {
      const result = await plugin.requestTrackingAuthorization();
      return result?.status || 'unknown';
    } catch (e) {
      console.warn('[ATT] requestTrackingAuthorization failed:', e);
      return 'error';
    }
  },
};

window.ATT = ATT;

/**
 * Boot-sequence entry point. Resolves once it's safe to proceed to
 * AdMob init — either because ATT doesn't apply (Android/web), or
 * because the user has responded to tracking authorization (via our
 * pre-explainer on first run, or silently on every run after).
 */
async function _maybeRunATTFlow() {
  if (!window.ATT || !ATT.isIOSNative()) return; // Android/web — no-op
  if (Consent.isUnder16) return; // never tracked, so nothing to ask

  let alreadyShown = false;
  try { alreadyShown = localStorage.getItem(ATT.STORAGE_KEY) === '1'; } catch (_) {}

  if (alreadyShown) {
    // Already asked before — request again silently. iOS returns the
    // existing decision with no UI shown a second time; this just keeps
    // the SDK's own state in sync every session.
    await ATT.requestAuthorization();
    return;
  }

  await new Promise((resolve) => {
    const modal = document.getElementById('att-explainer-modal');
    if (!modal) { resolve(); return; } // defensive — never block boot on a missing element
    modal.style.display = 'flex';
    window._attResolveBoot = resolve;
  });
}

/** Called when the user taps "Continue" on the pre-explainer. */
async function _attContinue() {
  const modal = document.getElementById('att-explainer-modal');
  if (modal) modal.style.display = 'none';

  const status = await ATT.requestAuthorization();
  if (status && status !== 'error' && status !== 'unavailable' && status !== 'notDetermined') {
    try { localStorage.setItem(ATT.STORAGE_KEY, '1'); } catch (_) {}
  }
  if (typeof Analytics !== 'undefined') {
    Analytics.logEvent?.('att_prompt_responded', { status }).catch?.(() => {});
  }

  if (window._attResolveBoot) {
    window._attResolveBoot();
    window._attResolveBoot = null;
  }
}
window._maybeRunATTFlow = _maybeRunATTFlow;
window._attContinue = _attContinue;
