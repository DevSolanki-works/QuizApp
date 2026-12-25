/**
 * invite.js — one-tap room invites.
 *
 * Sharing: the lobby's INVITE FRIENDS button opens the phone's share sheet
 * with a link like https://www.forgetrivia.online/join/AB12.
 *
 * Opening: that link lands in the app in one of two ways, both handled here.
 *   - Android opens the app straight from the link (App Links: the manifest's
 *     autoVerify filter plus /.well-known/assetlinks.json on the website).
 *   - Otherwise the website's join page shows an Open button, which uses the
 *     app's own address: forgetrivia://join/AB12.
 */

const Invite = {
  // www on purpose: the bare domain redirects, and App Links don't follow redirects.
  BASE_URL: 'https://www.forgetrivia.online/join/',

  // Android reports the launch link twice: getLaunchUrl() and appUrlOpen.
  _REPEAT_MS: 5000,
  _lastCode: '',
  _lastAt: 0,

  /** Room code in an invite link, or '' if the link is something else. */
  codeFromUrl(url) {
    const match = /^(?:https:\/\/(?:www\.)?forgetrivia\.online|forgetrivia:\/)\/join\/([a-z0-9]{4})\/?(?:[?#].*)?$/i
      .exec(url || '');
    return match ? match[1].toUpperCase() : '';
  },

  /** Listen for invite links. Call once, when the first screen is up. */
  async init() {
    const app = window.Capacitor?.Plugins?.App;
    if (!app || !window.Capacitor?.isNativePlatform?.()) return;
    try {
      app.addListener('appUrlOpen', ({ url }) => this.open(url));
      const launch = await app.getLaunchUrl();
      if (launch?.url) await this.open(launch.url);
    } catch (e) {
      console.warn('[Invite] Could not read the launch link:', e);
    }
  },

  async open(url) {
    const code = this.codeFromUrl(url);
    if (!code) return;
    const now = Date.now();
    if (code === this._lastCode && now - this._lastAt < this._REPEAT_MS) return;
    this._lastCode = code;
    this._lastAt = now;

    if (State.currentScreen === 'lobby' && State.roomCode === code) return;
    if (State.currentScreen === 'game' || State.currentScreen === 'duel') {
      Toast.info(`Finish your game first, then join room ${code}.`);
      return;
    }

    Toast.info(`Joining room ${code}...`);
    // The Daily Reward screen must not open on top of the lobby.
    State._skipDailyRewardOnce = true;
    State._dailyRewardCheckedThisSession = true;
    const joined = await this.join(code);
    Analytics.logEvent('invite_opened', { joined });
  },

  /** Join a room as a guest. Says what went wrong, and returns false, if it can't. */
  async join(code) {
    const name = ensurePlayerName();
    let room;
    try {
      room = await API.getRoom(code);
    } catch (e) {
      console.error('[Invite] Join failed:', e);
      Toast.error('Room not found. Ask your friend for a new invite.');
      return false;
    }
    if (State.currentScreen === 'game') return false;  // they started one while we were waiting
    if (room.play_mode === 'solo') { Toast.error('Solo rooms are private.'); return false; }

    State.playerName  = name;
    State.roomCode    = code;
    State.isHost      = false;
    State.playMode    = room.play_mode || 'classic';
    State.resultStats = null;
    State.players     = [];
    State.teams       = room.teams      || {};
    State.teamNames   = room.team_names || { A: 'Red Dragons', B: 'Blue Phoenix' };
    State.teamScores  = {};
    Session.save();
    WS.connect(State.roomCode, State.playerName);
    await goTo('lobby');
    return true;
  },

  /** Open the share sheet for a room; copies the link where there isn't one. */
  async share(code) {
    const url  = this.BASE_URL + code;
    const text = `Play trivia with me on Forge! Room code: ${code}`;
    const plugin = window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.Share;
    try {
      if (plugin) await plugin.share({ title: 'Join my Forge room', text, url, dialogTitle: 'Invite friends' });
      else if (navigator.share) await navigator.share({ title: 'Join my Forge room', text, url });
      else return this._copy(text, url);
    } catch (e) {
      if (e?.name === 'AbortError' || /cancel/i.test(e?.message || '')) return;  // they closed the sheet
      console.warn('[Invite] Share sheet failed:', e);
      return this._copy(text, url);
    }
    Analytics.logEvent('invite_shared', { method: 'share_sheet' });
  },

  async _copy(text, url) {
    try {
      await navigator.clipboard.writeText(`${text}\n${url}`);
      Toast.success('Invite copied. Paste it to your friends!');
      Analytics.logEvent('invite_shared', { method: 'copy' });
    } catch (_) {
      Toast.info(`Room code: ${State.roomCode}`);
    }
  },
};

window.Invite = Invite;
