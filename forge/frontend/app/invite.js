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
 *
 * Friend links (friends.js) come in the same two ways, as /friend/ABCD2345.
 */

const Invite = {
  // www on purpose: the bare domain redirects, and App Links don't follow redirects.
  BASE_URL: 'https://www.forgetrivia.online/join/',

  // Android reports the launch link twice: getLaunchUrl() and appUrlOpen.
  _REPEAT_MS: 5000,
  _lastUrl: '',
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
    const friend = Friends.codeFromUrl(url);
    if (!code && !friend) return;
    const now = Date.now();
    if (url === this._lastUrl && now - this._lastAt < this._REPEAT_MS) return;
    this._lastUrl = url;
    this._lastAt = now;
    if (friend) { Friends.open(friend); return; }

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

  /** Join someone's room. Says what went wrong, and returns false, if it can't. */
  async join(code) {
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

    let name = await roomPlayerName();
    if (!name || State.currentScreen === 'game') return false;
    // Two guests can pick the same nickname, and a room needs different ones.
    const taken = room.connected || [];
    if (!State.user) for (let n = 2, plain = name; taken.includes(name); n++) name = `${plain} ${n}`;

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
  share(code) {
    return this.send({
      title: 'Join my Forge room',
      text: `Play trivia with me on Forge! Room code: ${code}`,
      url: this.BASE_URL + code,
      dialogTitle: 'Invite friends',
      event: 'invite_shared',
      fallback: `Room code: ${code}`,
    });
  },

  /** Share a link. `event` is logged; `fallback` is shown where nothing else works. */
  async send({ title, text, url, dialogTitle, event, fallback }) {
    const plugin = window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.Share;
    try {
      if (plugin) await plugin.share({ title, text, url, dialogTitle });
      else if (navigator.share) await navigator.share({ title, text, url });
      else return this._copy(text, url, event, fallback);
    } catch (e) {
      if (e?.name === 'AbortError' || /cancel/i.test(e?.message || '')) return;  // they closed the sheet
      console.warn('[Invite] Share sheet failed:', e);
      return this._copy(text, url, event, fallback);
    }
    Analytics.logEvent(event, { method: 'share_sheet' });
  },

  async _copy(text, url, event, fallback) {
    try {
      await navigator.clipboard.writeText(`${text}\n${url}`);
      Toast.success('Invite copied. Paste it to your friends!');
      Analytics.logEvent(event, { method: 'copy' });
    } catch (_) {
      Toast.info(fallback);
    }
  },
};

window.Invite = Invite;
