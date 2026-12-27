/**
 * daily.js — the daily challenge: ten questions a day, the same for everyone.
 *
 * It is a Solo game in a special room, so the game and results screens play it
 * as usual. The server picks the questions, allows one try per account and
 * keeps the board. Guests have no account, so their one try is remembered here,
 * on the device, and doesn't go on the board.
 *
 * Playing on days in a row builds a streak, which the server counts and pays a
 * bonus for. Whoever missed one day can get theirs back the day after with an
 * ad, before playing. Say "days in a row": in a game, a streak is right answers in a row.
 */

const Daily = {
  _GUEST_KEY: 'forge_daily_guest',
  _LAST_KEY: 'forge_daily_last',
  _roomCode: '',
  _marks: [],  // which questions were right, for the picture they can share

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
      DailyReminder.update(today);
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
      this._marks       = [];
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

  /** Note whether question `index` was answered right. */
  mark(index, right) {
    this._marks[index] = right;
  },

  /** Keep the result for the rest of the day: a guest's score, and what the shared picture shows. */
  finished(score, correct) {
    const guest = this._guestTry();
    if (!State.user && guest) this._saveGuestTry({ day: guest.day, score, correct });
    const day = State.user ? State.resultStats?.daily?.day : guest?.day;
    if (day) DailyReminder.update({ day, played: true, streak: State.user ? State.resultStats.daily.streak : 0 });
    try {
      localStorage.setItem(this._LAST_KEY, JSON.stringify({ day, player: State.user?.id || '', marks: this._marks }));
    } catch (_) {}
  },

  /** Share today's result as a picture. */
  share(day, { score, correct }, streak) {
    let last = null;
    try { last = JSON.parse(localStorage.getItem(this._LAST_KEY)); } catch (_) {}
    // Some are missing if they reconnected mid-game or played on another phone.
    const marks = last?.day === day && last.player === (State.user?.id || '') ? Array.from(last.marks, Boolean) : [];
    const known = marks.length === 10 && marks.filter(Boolean).length === correct;
    return DailyShare.share({ score, correct, streak, marks: known ? marks : undefined });
  },

  /** The days in a row this player can get back with an ad, or 0. Only the app has ads. */
  lost(today) {
    return IS_NATIVE_APP && typeof RewardedAd !== 'undefined' && State.user && today?.lost_streak || 0;
  },

  /** A flame that grows with the days in a row. */
  flame(streak) {
    const size = streak >= 30 ? 56 : streak >= 7 ? 48 : streak >= 3 ? 40 : 32;
    return `<svg class="ico ${streak ? 'c-fire' : 'c-out'}" style="font-size:${size}px"><use href="#i-fire"/></svg>`;
  },

  /** "Day 1" or "4 days in a row". */
  daysText(streak) {
    return streak === 1 ? 'Day 1' : `${streak} days in a row`;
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
