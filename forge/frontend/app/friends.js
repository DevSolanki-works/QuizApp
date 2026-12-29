/**
 * friends.js — friends, and how they do against each other on the daily challenge.
 *
 * Every player has a private code. They share a link with it, like
 * https://www.forgetrivia.online/friend/ABCD2345; whoever opens it can ask to
 * be friends, and the owner accepts. There is no search on purpose: Forge has
 * teenagers, so only people who were given a code can ask.
 *
 * The board is half of Ranks (screens/leaderboard.html), and today's is also
 * on the daily challenge (screens/daily.html). The server holds everything.
 * Links arrive through invite.js.
 */

const Friends = {
  BASE_URL: 'https://www.forgetrivia.online/friend/',
  off: false,        // the server has no friends list
  pendingCode: '',   // from a link, waiting for a sign-in or the end of a game
  pendingAdd: false, // Home's Add friend button, waiting for the board or a sign-in

  _FRESH_MS: 5 * 60 * 1000,
  _board: null,
  _owner: '',
  _loadedAt: 0,

  /** The latest board of the signed-in player, or null. */
  get board() {
    return State.user && this._owner === State.user.id ? this._board : null;
  },

  /** How many people wait for an answer. */
  get waiting() {
    return this.board?.requests.length || 0;
  },

  /** Whether the friends tab has something to show. */
  get any() {
    return !!this.board && this.board.players.length + this.board.requests.length + this.board.sent.length > 1;
  },

  load() { return this._call(''); },
  accept(id) { return this._call('/accept', { id }); },
  remove(id) { return this._call('/remove', { id }); },
  newCode() { return this._call('/new-code'); },
  ask(code) { return this._call('/ask', { code }); },

  /** Call the server, which answers with the whole board each time. Throws if it can't. */
  async _call(path, body = {}) {
    const userId = State.user?.id;
    if (!userId || !await waitForSupabase()) throw new Error('Not signed in');
    // getSession() also renews an expired sign-in, which State.user may still hold.
    const { data } = await _initSupabase().auth.getSession();
    if (!data?.session) throw new Error('Not signed in');
    const r = await fetch(`${API_BASE}/friends${path}`, {
      method : 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${data.session.access_token}` },
      body   : JSON.stringify({ user_id: userId, ...body }),
    });
    this.off = r.status === 404;
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    this._board = await r.json();
    this._owner = userId;
    this._loadedAt = Date.now();
    renderTabs(State.currentScreen);  // the dot on Ranks
    return this._board;
  },

  /** On Home: look for new requests now and then, and go on with a link that had to wait. */
  async onHome() {
    if (!State.user) return;
    if (this.pendingCode || this.pendingAdd) { this._showRanks(); return; }
    if (this.off || (this.board && Date.now() - this._loadedAt < this._FRESH_MS)) return;
    try { await this.load(); } catch (e) { console.warn('[Friends] Could not load:', e); }
  },

  /** Players in order by one of LB_STATS: { place, name, you, id, value, note }. Without a result: value null, no place. */
  ranked(stat) {
    const rows = this.board.players.map(({ id, name, you, ...has }) => {
      const value = stat === 'today' ? has.today?.score : stat === 'week' ? (has.week.days ? has.week.score : null)
        : stat === 'streak' ? has.streak || null : has[stat];
      const note = this.note(stat, stat === 'today' ? has.today?.correct : has.week.days);
      return { id, name, you, value: value ?? null, note };
    }).sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
    rows.forEach((row) => { row.place = row.value === null ? '' : rows.findIndex((other) => other.value === row.value) + 1; });
    return rows;
  },

  /** What stands beside a daily challenge score: right answers today, or days played this week. */
  note(stat, detail) {
    return stat === 'today' ? `${detail}/10` : stat === 'week' ? `${detail} ${detail === 1 ? 'day' : 'days'}` : '';
  },

  /** Friend code in a link, or '' if the link is something else. */
  codeFromUrl(url) {
    const match = /^(?:https:\/\/(?:www\.)?forgetrivia\.online|forgetrivia:\/)\/friend\/([a-z0-9]{8})\/?(?:[?#].*)?$/i.exec(url || '');
    return match ? match[1].toUpperCase() : '';
  },

  /** Someone opened a friend's link. Never asks by itself: the player confirms it on the sheet. */
  open(code) {
    this.pendingCode = code;
    Analytics.logEvent('friend_link_opened', { signed_in: !!State.user });
    if (['game', 'duel', 'lobby', 'tutorial-intro', 'tutorial-summary'].includes(State.currentScreen) || State._inTutorial) {
      Toast.info('You can add your friend when you are back on Home.');
    } else if (!State.user) {
      Toast.info('Sign in to add your friend.');
      openSignIn();
    } else {
      this._showRanks();
    }
  },

  /** Home's Add friend button. */
  add() {
    this.pendingAdd = true;
    if (State.user) this._showRanks();
    else openSignIn();
  },

  _showRanks() {
    // The daily reward must not open on top of it.
    State._skipDailyRewardOnce = true;
    goTo('leaderboard');  // it picks up pendingCode and pendingAdd
  },

  /** "ABCD 2345", easier to read out. */
  spaced(code) {
    return `${code.slice(0, 4)} ${code.slice(4)}`;
  },

  share(code) {
    return Invite.send({
      title: 'Add me on Forge',
      text: "Let's see who does better on the Forge daily challenge. Add me as a friend:",
      url: this.BASE_URL + code,
      dialogTitle: 'Add a friend',
      event: 'friend_link_shared',
      fallback: `Your friend code: ${this.spaced(code)}`,
    });
  },
};

window.Friends = Friends;
