/**
 * sound.js — music and sound effects for Forge
 *
 * The files in audio/ are built in forge/tools/audio: the effects by
 * make_audio.py and the music by make_music.py. The sounds in TONES are the
 * app's original ones, which Dev chose to keep; they are played live.
 *
 * Screens say what happened (Sound.correct(), Sound.win()) and never touch the
 * audio context. Only two settings matter here: sfxEnabled and bgmEnabled,
 * both kept in forge_settings_v1 by the Settings screen.
 */

/** Must match LOOP_PAD in make_music.py. */
const LOOP_PAD = 0.5;

/**
 * Loops for each place. Every game moves both places on to their next loop, in
 * a cycle, so Home sounds different after each one. Opening the app always
 * starts with the first loop, Dev's favourite. `seconds` is the exact loop
 * length make_music.py prints. The files are equally loud; `level` keeps them
 * well under the effects, and the game ones quieter still.
 */
const MUSIC = {
  menu: [
    { name: 'music_blocks', seconds: 68.571429, level: 0.42 },
    { name: 'music_hop',    seconds: 66.207347, level: 0.42 },
    { name: 'music_sunny',  seconds: 73.846712, level: 0.42 },
  ],
  game: [
    { name: 'music_blocks_game', seconds: 68.571429, level: 0.23 },
    { name: 'music_hop_game',    seconds: 66.207347, level: 0.23 },
    { name: 'music_sunny_game',  seconds: 73.846712, level: 0.23 },
  ],
};
const MUSIC_FADE_S = 0.6;

/** Coming back after this long counts as opening the app again. */
const REOPEN_AFTER_MS = 60000;

/** Answers in a row that get the streak sound instead of the usual chime. */
const STREAK_SOUND_AT = [3, 5];

const EFFECTS = [
  'question', 'tick', 'spin', 'wrong', 'timeup', 'streak', 'join', 'alert',
  'buy', 'win', 'finish', 'lose', 'fifty', 'freeze', 'double', 'steal',
];

/** Notes as [start s, frequency Hz, length s, volume]. */
const TONES = {
  click: { wave: 'sine', notes: [[0, 700, 0.06, 0.22]] },
  chime: {
    wave: 'sine',
    notes: [[0, 523, 0.15, 0.45], [0.10, 659, 0.15, 0.45], [0.20, 784, 0.20, 0.45], [0.32, 1047, 0.35, 0.40]],
  },
  start: {
    wave: 'square',
    notes: [[0, 523, 0.14, 0.28], [0.14, 659, 0.14, 0.28], [0.28, 784, 0.14, 0.28], [0.42, 1047, 0.14, 0.28]],
  },
};

const Sound = {
  _ctx        : null,
  _masterGain : null,
  _musicBus   : null,
  _unlocked   : false,
  _files      : {},     // name → Promise<ArrayBuffer>
  _buffers    : {},     // name → AudioBuffer
  _place      : null,   // whose music should be playing: 'menu' | 'game' | null
  _playing    : null,   // { place, source, gain } that is playing
  _turn       : 0,      // games started since the app was opened
  _music      : null,   // { name, buffer } last decoded loop
  _paused     : false,  // app in background
  _pausedAt   : 0,
  _adShowing  : false,
  _spinTimers : [],
  sfxEnabled  : true,
  bgmEnabled  : true,
  muted       : false,

  /* ── Setup ─────────────────────────────────────────────── */

  init() {
    if (this._ctx) return;
    try {
      this._ctx = new (window.AudioContext || window.webkitAudioContext)();
    } catch (e) {
      console.warn('[Sound] Web Audio API unavailable:', e);
      return;
    }
    let volume = 1;
    try {
      const s = JSON.parse(localStorage.getItem('forge_settings_v1') || '{}');
      if (s.volume != null) volume = s.volume / 100;
      this.sfxEnabled = s.sfx !== false;
      this.bgmEnabled = s.bgm !== false;
    } catch (_) {}
    this.muted = volume === 0;
    this._masterGain = this._ctx.createGain();
    this._masterGain.gain.value = volume;
    this._masterGain.connect(this._ctx.destination);
    this._musicBus = this._ctx.createGain();
    this._musicBus.connect(this._masterGain);
    EFFECTS.forEach(name => this._load(name));
  },

  /** Fetch the effects early so the first tap already has a sound. */
  preload() {
    EFFECTS.forEach(name => this._fetch(name));
  },

  /**
   * Start the music as the app opens. Both app shells allow sound without a
   * tap; where it isn't allowed (a browser), unlock() starts it instead.
   */
  async autoStart() {
    if (this._unlocked || document.hidden) return;
    this.init();
    if (!this._ctx) return;
    // Where a tap is needed, this stays pending until unlock() has run.
    try { await this._ctx.resume(); } catch (_) { return; }
    if (this._ctx.state === 'running' && !this._paused && !this._adShowing) this._begin();
  },

  /** Call from a real tap: starts audio if it is still off, and again after a call. */
  unlock() {
    this.init();
    if (!this._ctx || this._paused) return;
    this._adShowing = false; // a tap can't reach the page through an ad
    if (this._ctx.state !== 'running') this._ctx.resume().catch(() => {});
    this._begin();
  },

  _begin() {
    if (this._unlocked) return;
    this._unlocked = true;
    // The app can open on a screen that never asks for music itself.
    if (!this._place) this._place = 'menu';
    this._syncMusic();
  },

  /**
   * The iPhone app shell serves media files without an HTTP status, so there
   * `status` is 0 and `ok` is false although the file is fine. A missing file
   * makes fetch itself fail.
   */
  async _read(name) {
    const res = await fetch(`audio/${name}.mp3`);
    if (!res.ok && res.status !== 0) throw new Error(`HTTP ${res.status}`);
    return res.arrayBuffer();
  },

  _fetch(name) {
    if (!this._files[name]) {
      this._files[name] = this._read(name);
      this._files[name].catch(() => { delete this._files[name]; });
    }
    return this._files[name];
  },

  async _load(name) {
    if (this._buffers[name]) return this._buffers[name];
    try {
      const data = await this._fetch(name);
      // decodeAudioData empties the buffer it is given, so hand it a copy.
      this._buffers[name] = await this._ctx.decodeAudioData(data.slice(0));
      return this._buffers[name];
    } catch (e) {
      console.warn('[Sound] Could not load', name, e);
      return null;
    }
  },

  /* ── App in background, ads ────────────────────────────── */

  suspend() {
    if (!this._paused) this._pausedAt = Date.now();
    this._paused = true;
    this.stopSpin();
    this._ctx?.suspend().catch(() => {});
  },

  resume() {
    if (this._paused && Date.now() - this._pausedAt >= REOPEN_AFTER_MS) this._restartCycle();
    this._paused = false;
    if (this._adShowing) return;
    if (this._unlocked) this._ctx.resume().catch(() => {});
    else this.autoStart(); // the app opened in the background
  },

  /** Back to the first loop, unless a game is on. */
  _restartCycle() {
    if (this._place === 'game' || !this._turn) return;
    this._turn = 0;
    this._fadeOutMusic();
    this._syncMusic();
  },

  /** An ad has its own sound, and on iPhone it doesn't put the app in the background. */
  watchAds() {
    const plugin = window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.AdMob;
    if (!plugin) return;
    const on = (event, showing) => plugin.addListener(event, () => {
      this._adShowing = showing;
      if (showing) this._ctx?.suspend().catch(() => {});
      else if (!this._paused) this.resume();
    });
    ['onRewardedVideoAd', 'interstitialAd', 'onRewardedInterstitialAd'].forEach(kind => {
      on(`${kind}Showed`, true);
      on(`${kind}Dismissed`, false);
      on(`${kind}FailedToShow`, false);
    });
  },

  /* ── Effects ───────────────────────────────────────────── */

  /**
   * @param {object} [opts]
   * @param {number} [opts.semitones] — shift the pitch
   * @param {number} [opts.volume]
   * @param {number} [opts.duck] — seconds to pull the music back for
   */
  _play(name, { semitones = 0, volume = 1, duck = 0 } = {}) {
    if (!this.sfxEnabled || !this._unlocked || this._ctx.state !== 'running') return;
    const buffer = this._buffers[name];
    if (!buffer) return;
    const source = this._ctx.createBufferSource();
    source.buffer = buffer;
    source.playbackRate.value = 2 ** (semitones / 12);
    const gain = this._ctx.createGain();
    gain.gain.value = volume;
    source.connect(gain);
    gain.connect(this._masterGain);
    source.start();
    if (duck) this._duck(duck);
  },

  _playTones(name, duck = 0) {
    if (!this.sfxEnabled || !this._unlocked || this._ctx.state !== 'running') return;
    const { wave, notes } = TONES[name];
    const now = this._ctx.currentTime;
    notes.forEach(([at, freq, length, volume]) => {
      const osc = this._ctx.createOscillator();
      osc.type = wave;
      osc.frequency.value = freq;
      const gain = this._ctx.createGain();
      gain.gain.setValueAtTime(volume, now + at);
      gain.gain.exponentialRampToValueAtTime(0.001, now + at + length);
      osc.connect(gain);
      gain.connect(this._masterGain);
      osc.start(now + at);
      osc.stop(now + at + length + 0.02);
    });
    // These are in C and the music is in D, so it drops almost out of the way.
    if (duck) this._duck(duck, 0.08);
  },

  _duck(seconds, to = 0.35) {
    const level = this._musicBus.gain;
    const now = this._ctx.currentTime;
    level.cancelScheduledValues(now);
    level.setTargetAtTime(to, now, 0.03);
    level.setTargetAtTime(1, now + seconds, 0.25);
  },

  click()      { this._playTones('click'); },
  question()   { this._play('question'); },
  playerJoin() { this._play('join'); },
  gameStart()  { this._playTones('start', 0.6); },
  alert()      { this._play('alert', { duck: 1 }); },
  wrong()      { this._play('wrong', { duck: 0.4 }); },
  timeUp()     { this._play('timeup', { duck: 0.5 }); },
  reward()     { this._playTones('chime', 0.7); },
  buy()        { this._play('buy', { duck: 0.4 }); },
  win()        { this._play('win', { duck: 2 }); },
  lose()       { this._play('lose', { duck: 1.6 }); },
  gameOver()   { this._play('finish', { duck: 1.5 }); },

  /** Rises in pitch over the last seconds of the timer. */
  tick(secondsLeft = 5) {
    this._play('tick', { semitones: Math.max(0, 5 - secondsLeft) * 0.5 });
  },

  correct(streak = 1) {
    if (STREAK_SOUND_AT.includes(streak)) this._play('streak', { duck: 0.8 });
    else                                  this._playTones('chime', 0.7);
  },

  /** @param {string} id — power-up id from powerups.py */
  powerup(id) {
    const name = { fifty_fifty: 'fifty', time_freeze: 'freeze', double_points: 'double', time_steal: 'steal' }[id];
    if (name) this._play(name, { duck: 0.5 });
  },

  /** One peg going past. */
  peg() { this._play('spin'); },

  /**
   * Pegs for a wheel turned by a CSS transition, slowing down as it does.
   * @param {number} pegs — how many go past in total
   * @param {number} seconds — transition duration
   * @param {number[]} bezier — the transition's cubic-bezier values
   */
  spinWheel(pegs, seconds, [x1, y1, x2, y2]) {
    this.stopSpin();
    const at = (a, b, u) => 3 * a * u * (1 - u) ** 2 + 3 * b * u * u * (1 - u) + u ** 3;
    let peg = 1;
    let last = -1;
    for (let u = 0; u <= 1; u += 0.001) {
      if (at(y1, y2, u) * pegs < peg) continue;
      peg = Math.floor(at(y1, y2, u) * pegs) + 1;
      const time = at(x1, x2, u) * seconds;
      if (time - last < 0.05) continue; // too fast to hear apart
      last = time;
      this._spinTimers.push(setTimeout(() => this.peg(), time * 1000));
    }
  },

  stopSpin() {
    this._spinTimers.forEach(clearTimeout);
    this._spinTimers = [];
  },

  /* ── Music ─────────────────────────────────────────────── */

  startBgMusic()   { this._setPlace('menu'); },
  stopBgMusic()    { this._setPlace(null); },

  startGameMusic() {
    if (this._place !== 'game') this._turn += 1;
    this._setPlace('game');
  },

  /** The first game plays the first game loop; Home then plays its second. */
  _loopFor(place) {
    const turn = place === 'game' ? Math.max(0, this._turn - 1) : this._turn;
    return MUSIC[place][turn % MUSIC[place].length];
  },

  /** For the Settings toggle: the music that belongs here comes back when on. */
  setMusicEnabled(on) {
    this.bgmEnabled = on;
    if (on && !this._place) this._place = 'menu';
    this._syncMusic();
  },

  _setPlace(place) {
    this._place = place;
    this._syncMusic();
  },

  /** Make what is playing match what should be, fading between the two. */
  async _syncMusic() {
    if (!this._unlocked) return;
    const wanted = () => (this.bgmEnabled ? this._place : null);
    if ((this._playing?.place || null) === wanted()) return;
    this._fadeOutMusic();

    const place = wanted();
    if (!place) return;
    const loop = this._loopFor(place);
    const buffer = await this._loadMusic(loop.name);
    // The player may have moved on while it loaded.
    if (!buffer || this._playing || wanted() !== place) return;

    const source = this._ctx.createBufferSource();
    source.buffer = buffer;
    source.loop = true;
    // Any window exactly one loop long repeats cleanly; this one stays clear
    // of the silence an MP3 decoder may leave at either end.
    source.loopStart = LOOP_PAD / 2;
    source.loopEnd = LOOP_PAD / 2 + loop.seconds;
    const gain = this._ctx.createGain();
    gain.gain.value = 0;
    gain.gain.setTargetAtTime(loop.level, this._ctx.currentTime, MUSIC_FADE_S / 3);
    source.connect(gain);
    gain.connect(this._musicBus);
    source.start(0, LOOP_PAD);
    this._playing = { place, source, gain };
  },

  _fadeOutMusic() {
    if (!this._playing) return;
    const { source, gain } = this._playing;
    this._playing = null;
    gain.gain.setTargetAtTime(0, this._ctx.currentTime, MUSIC_FADE_S / 4);
    source.stop(this._ctx.currentTime + MUSIC_FADE_S * 1.5);
  },

  /** Keeps only the last loop decoded: each one takes about 25 MB of memory. */
  async _loadMusic(name) {
    if (this._music?.name === name) return this._music.buffer;
    try {
      const buffer = await this._ctx.decodeAudioData(await this._read(name));
      this._music = { name, buffer };
      return buffer;
    } catch (e) {
      console.warn('[Sound] Could not load', name, e);
      return null;
    }
  },

  /* ── Volume ────────────────────────────────────────────── */

  setVolume(val) {
    this.muted = val === 0;
    if (!this._masterGain) return;
    this._masterGain.gain.setTargetAtTime(val, this._ctx.currentTime, 0.05);
  },
};

window.Sound = Sound;
