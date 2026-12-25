/**
 * sound.js — music and sound effects for Forge
 *
 * The files in audio/ are built by forge/tools/audio/make_audio.py. They are
 * Forge's own, so there is no licence to track.
 *
 * Screens say what happened (Sound.correct(), Sound.win()) and never touch the
 * audio context. Only two settings matter here: sfxEnabled and bgmEnabled,
 * both kept in forge_settings_v1 by the Settings screen.
 */

/** Must match LOOP_PAD in make_audio.py. */
const LOOP_PAD = 0.5;

/** Exact loop lengths: 16 bars at 96 and 120 beats a minute. */
const MUSIC_SECONDS = { menu: 40, game: 32 };

/** Music sits well under the effects; the game loop is quieter still. */
const MUSIC_LEVEL = { menu: 0.42, game: 0.3 };
const MUSIC_FADE_S = 0.6;

/** Semitones the "correct" chime climbs per answer in a streak (D pentatonic). */
const STREAK_STEPS = [0, 2, 4, 7, 9, 12];

const EFFECTS = [
  'tap', 'lock', 'question', 'tick', 'spin', 'correct', 'wrong', 'timeup',
  'streak', 'join', 'start', 'alert', 'reward', 'buy', 'win', 'finish', 'lose',
  'fifty', 'freeze', 'double', 'steal',
];

const Sound = {
  _ctx        : null,
  _masterGain : null,
  _musicBus   : null,
  _unlocked   : false,
  _files      : {},     // name → Promise<ArrayBuffer>
  _buffers    : {},     // name → AudioBuffer
  _track      : null,   // music that should be playing: 'menu' | 'game' | null
  _playing    : null,   // { track, source, gain } that is playing
  _paused     : false,  // app in background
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

  /** Call from a real tap: phones keep audio off until then, and again after a call. */
  unlock() {
    this.init();
    if (!this._ctx || this._paused) return;
    this._adShowing = false; // a tap can't reach the page through an ad
    if (this._ctx.state !== 'running') this._ctx.resume().catch(() => {});
    if (this._unlocked) return;
    this._unlocked = true;
    // The first tap can land on a screen that never asks for music itself.
    if (!this._track) this._track = 'menu';
    this._syncMusic();
  },

  _fetch(name) {
    if (!this._files[name]) {
      this._files[name] = fetch(`audio/${name}.mp3`).then(res => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.arrayBuffer();
      });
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
    this._paused = true;
    this.stopSpin();
    this._ctx?.suspend().catch(() => {});
  },

  resume() {
    this._paused = false;
    if (this._ctx && this._unlocked && !this._adShowing) this._ctx.resume().catch(() => {});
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

  _duck(seconds) {
    const level = this._musicBus.gain;
    const now = this._ctx.currentTime;
    level.cancelScheduledValues(now);
    level.setTargetAtTime(0.35, now, 0.03);
    level.setTargetAtTime(1, now + seconds, 0.25);
  },

  click()      { this._play('tap'); },
  lock()       { this._play('lock'); },
  question()   { this._play('question'); },
  playerJoin() { this._play('join'); },
  gameStart()  { this._play('start', { duck: 0.9 }); },
  alert()      { this._play('alert', { duck: 1 }); },
  wrong()      { this._play('wrong', { duck: 0.4 }); },
  timeUp()     { this._play('timeup', { duck: 0.5 }); },
  reward()     { this._play('reward', { duck: 1 }); },
  buy()        { this._play('buy', { duck: 0.4 }); },
  win()        { this._play('win', { duck: 2 }); },
  lose()       { this._play('lose', { duck: 1.6 }); },
  gameOver()   { this._play('finish', { duck: 1.5 }); },

  /** Rises in pitch over the last seconds of the timer. */
  tick(secondsLeft = 5) {
    this._play('tick', { semitones: Math.max(0, 5 - secondsLeft) * 0.5 });
  },

  /** Each answer in a streak chimes higher; every third one gets a flourish. */
  correct(streak = 1) {
    if (streak >= 3 && streak % 3 === 0) {
      this._play('streak', { duck: 0.8 });
      return;
    }
    const step = Math.min(Math.max(streak, 1), STREAK_STEPS.length) - 1;
    this._play('correct', { semitones: STREAK_STEPS[step], duck: 0.5 });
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

  startBgMusic()   { this._setTrack('menu'); },
  startGameMusic() { this._setTrack('game'); },
  stopBgMusic()    { this._setTrack(null); },

  /** For the Settings toggle: the track that belongs here comes back when on. */
  setMusicEnabled(on) {
    this.bgmEnabled = on;
    if (on && !this._track) this._track = 'menu';
    this._syncMusic();
  },

  _setTrack(track) {
    this._track = track;
    this._syncMusic();
  },

  /** Make what is playing match what should be, fading between the two. */
  async _syncMusic() {
    if (!this._unlocked) return;
    const wanted = () => (this.bgmEnabled ? this._track : null);
    if ((this._playing?.track || null) === wanted()) return;

    if (this._playing) {
      const { source, gain } = this._playing;
      this._playing = null;
      gain.gain.setTargetAtTime(0, this._ctx.currentTime, MUSIC_FADE_S / 4);
      source.stop(this._ctx.currentTime + MUSIC_FADE_S * 1.5);
    }

    const track = wanted();
    if (!track) return;
    const buffer = await this._load(`music_${track}`);
    // The player may have moved on while it loaded.
    if (!buffer || this._playing || wanted() !== track) return;

    const source = this._ctx.createBufferSource();
    source.buffer = buffer;
    source.loop = true;
    // Any window exactly one loop long repeats cleanly; this one stays clear
    // of the silence an MP3 decoder may leave at either end.
    source.loopStart = LOOP_PAD / 2;
    source.loopEnd = LOOP_PAD / 2 + MUSIC_SECONDS[track];
    const gain = this._ctx.createGain();
    gain.gain.value = 0;
    gain.gain.setTargetAtTime(MUSIC_LEVEL[track], this._ctx.currentTime, MUSIC_FADE_S / 3);
    source.connect(gain);
    gain.connect(this._musicBus);
    source.start(0, LOOP_PAD);
    this._playing = { track, source, gain };
  },

  /* ── Volume ────────────────────────────────────────────── */

  setVolume(val) {
    this.muted = val === 0;
    if (!this._masterGain) return;
    this._masterGain.gain.setTargetAtTime(val, this._ctx.currentTime, 0.05);
  },
};

window.Sound = Sound;
