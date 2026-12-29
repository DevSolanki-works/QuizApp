/**
 * consent.js: the privacy message for players in Europe, the UK and Switzerland.
 *
 * Google decides by location who has to be asked (its User Messaging Platform,
 * which ships inside the AdMob plugin). Everyone else sees nothing. Where it
 * applies, players say first whether they are 16, because that is the highest
 * age at which these countries let someone consent for themselves:
 *   16 or older: Google's own form, written and published in AdMob.
 *   Under 16:    no form, no personalised ads, no usage data.
 *
 * No ad may load and no usage data may be sent before `canRequestAds` is true.
 *
 * If no message is published in AdMob, Google answers every player in the
 * world with an error and no ads load. So never unpublish it.
 */
const Consent = {
  STORAGE_KEY: 'forge_privacy_choice_v1',

  /** Longest to wait for Google before going on with the last known answer. */
  TIMEOUT_MS: 8000,

  /** True once Google says ads may be requested in this session. */
  canRequestAds: false,

  /** True where the player must be able to change their choice later. */
  hasOptions: false,

  _running: null,

  get _plugin() {
    if (!window.Capacitor?.isNativePlatform?.()) return null;
    return window.Capacitor.Plugins?.AdMob || null;
  },

  _saved() {
    try { return JSON.parse(localStorage.getItem(this.STORAGE_KEY)) || {}; } catch (_) { return {}; }
  },

  _save(changes) {
    try { localStorage.setItem(this.STORAGE_KEY, JSON.stringify({ ...this._saved(), ...changes })); } catch (_) {}
  },

  /** The player said they are under 16. Kept on this device only. */
  get isUnder16() {
    return this._saved().age === 'under16';
  },

  /**
   * May ads be requested? Asks Google again if that is still open, for example
   * because the phone was offline at launch. `ask` allows showing the message;
   * leave it out where the player is not waiting for an ad.
   */
  async check({ ask = false } = {}) {
    if (!this._plugin) return false;
    if (this._running) await this._running;
    if (!this.canRequestAds) {
      this._running = this._resolve(ask).finally(() => { this._running = null; });
      await this._running;
    }
    return this.canRequestAds;
  },

  async _resolve(ask) {
    try {
      let info = await this._request();
      if (info.status === 'REQUIRED') {
        // An earlier version, or an answer that has run out, may have left it on.
        await Analytics.disable();
        if (ask) info = await this._askPlayer(info);
      }
      this._apply(info);
    } catch (e) {
      console.warn('[Consent] Could not check, using the last answer:', e);
      const last = this._saved();
      this.canRequestAds = last.canRequestAds === true;
      this.hasOptions = last.hasOptions === true;
    }
    if (this.canRequestAds && !this.isUnder16) await Analytics.init();
    else if (this.isUnder16) await Analytics.disable();
  },

  async _askPlayer(info) {
    if (!this._saved().age) {
      this._save({ age: await this._askAge() });
      if (this.isUnder16) return this._request();
    }
    if (!info.isConsentFormAvailable) return info;
    return this._plugin.showConsentForm();
  },

  _request() {
    const request = this._plugin.requestConsentInfo(this.isUnder16 ? { tagForUnderAgeOfConsent: true } : {});
    const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error('timed out')), this.TIMEOUT_MS));
    return Promise.race([request, timeout]);
  },

  _apply(info) {
    this.canRequestAds = info.canRequestAds === true;
    this.hasOptions = info.privacyOptionsRequirementStatus === 'REQUIRED';
    this._save({ canRequestAds: this.canRequestAds, hasOptions: this.hasOptions });
  },

  _askAge() {
    const sheet = document.getElementById('age-modal');
    sheet.style.display = 'flex';
    return new Promise((resolve) => {
      this._answerAge = (age) => {
        sheet.style.display = 'none';
        resolve(age);
      };
    });
  },

  /** Settings > Privacy choices: Google's form again, to change or withdraw. */
  async showOptions() {
    try {
      await this._plugin.showPrivacyOptionsForm();
      this._apply(await this._request());
    } catch (e) {
      console.warn('[Consent] Options form failed:', e);
      Toast.error('Could not open your privacy choices. Please try again.');
      return;
    }
    // The ads already loaded were chosen under the old answer.
    RewardedAd.reload();
    Interstitial.reload();
  },
};

window.Consent = Consent;
