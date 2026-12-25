/**
 * daily.js — the daily challenge: ten questions a day, the same for everyone.
 *
 * It is a Solo game in a special room, so the game and results screens play it
 * as usual. The server picks the questions, allows one try per account and
 * keeps the board. Guests have no account, so their one try is remembered here,
 * on the device, and doesn't go on the board.
 */

const Daily = {
  _GUEST_KEY: 'forge_daily_guest',
  _roomCode: '',

  /** Whether the current game, or the one just finished, is the daily challenge. */
  isOn() {
    return !!this._roomCode && this._roomCode === State.roomCode;
  },

  /**
   * Today's challenge, or null if the server has none or can't be reached.
   * `played` is true once this player's try is used; `mine` is their result, if known.
   */
  async load() {
    try {
      const query = State.user?.id ? `?user_id=${encodeURIComponent(State.user.id)}` : '';
      const r = await fetch(`${API_BASE}/daily${query}`);
      if (!r.ok) return null;
      const today = await r.json();
      const guest = this._guestTry();
      if (!today.mine && guest?.day === today.day) {
        today.played = true;
        today.asGuest = true;
        if (guest.score != null) today.mine = { score: guest.score, correct: guest.correct };
      } else {
        today.played = !!today.mine;
      }
      return today;
    } catch (e) {
      console.warn('[Daily] Could not load:', e);
      return null;
    }
  },

  /** Open a room for today's challenge and start it. `onFail` runs if it doesn't start. */
  async play(onFail) {
    let done = false;
    const fail = (message) => {
      if (done) return;
      done = true;
      this._stopListening();
      if (State.ws) { State.ws.close(); State.ws = null; }
      State.roomCode = '';
      Toast.error(message);
      onFail();
    };

    const name = ensurePlayerName();
    try {
      const room = await API.createRoom(name, 'solo', true);
      if (State.currentScreen !== 'daily') return;  // they went elsewhere meanwhile
      State.roomCode    = room.room_code;
      State.isHost      = true;
      State.playMode    = 'solo';
      State.resultStats = null;
      State.players     = [name];
      State.scores      = {};
      State.teams       = {};
      State.teamScores  = {};
      this._roomCode    = room.room_code;
      Session.save();
    } catch (e) {
      console.error('[Daily] Could not create the room:', e);
      fail('Could not start the challenge. Try again.');
      return;
    }

    WS.on('PLAYER_JOINED', () => {  // connected
      WS.off('PLAYER_JOINED');
      WS.send({ action: 'start_game' });
    });
    WS.on('GAME_STARTING', (data) => {
      done = true;
      this._stopListening();
      State.topic       = data.topic;
      State.mode        = data.mode;
      State.timeLimitMs = data.time_limit_ms;
      State.totalQ      = data.total_questions;
      State.phase       = 'question';
      if (!State.user) this._saveGuestTry({ day: data.daily });
      Analytics.track('game_started', { play_mode: 'daily', is_quick_pick: 'false', difficulty: data.mode });
      goTo('game');
    });
    WS.on('ERROR', (data) => fail(data.message || 'Could not start the challenge. Try again.'));
    WS.connect(State.roomCode, name);
    setTimeout(() => {
      if (State.currentScreen === 'daily') fail('Could not start the challenge. Try again.');
    }, 12000);
  },

  /** Keep a guest's score for the rest of the day. */
  finished(score, correct) {
    const guest = this._guestTry();
    if (!State.user && guest) this._saveGuestTry({ day: guest.day, score, correct });
  },

  /** "5 h 12 min" until the next challenge. */
  timeLeft(seconds) {
    const minutes = Math.max(1, Math.ceil(seconds / 60));
    const hours = Math.floor(minutes / 60);
    return hours ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
  },

  _stopListening() {
    ['PLAYER_JOINED', 'GAME_STARTING', 'ERROR'].forEach((type) => WS.off(type));
  },

  _guestTry() {
    try { return JSON.parse(localStorage.getItem(this._GUEST_KEY)); } catch (_) { return null; }
  },

  _saveGuestTry(result) {
    try { localStorage.setItem(this._GUEST_KEY, JSON.stringify(result)); } catch (_) {}
  },
};

window.Daily = Daily;
