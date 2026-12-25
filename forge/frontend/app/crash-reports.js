/**
 * crash-reports.js — sends JavaScript errors to Firebase Crashlytics.
 *
 * Native crashes need no code here: the plugin's SDK catches those by itself
 * on Android and iPhone. But nearly all of Forge is JavaScript inside a web
 * view, and an error there never crashes the app, so nobody would hear of it.
 * This file reports those as "non-fatal" issues.
 *
 * PRIVACY: players can be 13. Never call setUserId, and never put names,
 * topics, answers or room codes in a report. Messages go through _clean().
 * The privacy page and both store forms describe exactly this; change them
 * first if this file starts sending more.
 */

const CrashReports = {
  MAX_PER_LAUNCH: 10,
  _seen: new Set(),

  get _plugin() {
    if (!window.Capacitor?.isNativePlatform?.()) return null;
    return window.Capacitor?.Plugins?.FirebaseCrashlytics || null;
  },

  /** A lost connection is the phone's problem, not a bug in Forge. */
  _isNoise(message) {
    return !message
      || /^Script error\.?$/i.test(message)
      || /failed to fetch|load failed|networkerror|network request failed|network connection was lost|appears to be offline|request timed out|aborted|ResizeObserver loop/i.test(message);
  },

  /** Remove anything that could point to a person or open their account. */
  _clean(text) {
    return String(text)
      .replace(/\beyJ[\w-]+(\.[\w-]+)*/g, '[token]')
      .replace(/[^\s@"'<>]+@[^\s@"'<>]+\.[^\s@"'<>]+/g, '[email]')
      .replace(/((?:https?|wss?|capacitor):\/\/[^\s?#"')]+)[?#][^\s"')]*/gi, '$1')
      .replace(/(\/ws\/)[^\s"')]+/g, '$1[room]')
      .replace(/\b[0-9a-f]{8}-[0-9a-f-]{27}\b/gi, '[id]')
      .replace(/\b\d{9,}\b/g, '[id]')
      .slice(0, 300);
  },

  /** "at fn (file:1:2)" on Android, "fn@file:1:2" on iPhone. */
  _frames(stack) {
    const frames = [];
    for (const line of String(stack || '').split('\n')) {
      const m = line.match(/^\s*at (?:(.*?) \()?(.+?):(\d+)(?::\d+)?\)?$/)
             || line.match(/^\s*(?:(.*?)@)?(.+?):(\d+)(?::\d+)?$/);
      if (!m) continue;
      frames.push({
        functionName: m[1] || '(anonymous)',
        fileName: this._clean(m[2]).replace(/^(?:https?|capacitor):\/\/localhost\/?/, '') || 'index.html',
        lineNumber: Number(m[3]),
      });
      if (frames.length === 20) break;
    }
    return frames;
  },

  /** Report an error that was caught, or that nothing caught. Never throws. */
  async record(error, where = '') {
    try {
      const plugin = this._plugin;
      const raw = (error && error.message) || (typeof error === 'string' ? error : '');
      if (!plugin || this._isNoise(raw)) return false;

      const name = (error && error.name) || 'Error';
      const message = this._clean(`${where ? where + ': ' : ''}${name}: ${raw}`);
      if (this._seen.has(message) || this._seen.size >= this.MAX_PER_LAUNCH) return false;
      this._seen.add(message);

      let screen = 'boot';
      try { screen = State.currentScreen || 'boot'; } catch (_) { /* before index.html's script */ }
      await plugin.setCustomKey({ key: 'screen', value: String(screen), type: 'string' });

      const stacktrace = this._frames(error && error.stack);
      await plugin.recordException(stacktrace.length ? { message, stacktrace } : { message });
      return true;
    } catch (e) {
      console.warn('[CrashReports] could not record:', e);
      return false;
    }
  },

  _testTaps: 0,
  /**
   * Seven taps on the Settings title send one harmless test report, to check
   * on a real phone that a new release still reports. It arrives after the
   * app is next opened, because Crashlytics sends non-fatal reports then.
   */
  async testTap() {
    if (++this._testTaps < 7) return;
    this._testTaps = 0;
    const sent = await this.record(new Error('Test report from Settings'), 'test');
    if (sent && typeof Toast !== 'undefined') Toast.success('Test report saved. Close and reopen Forge to send it.');
  },
};

window.addEventListener('error', e => {
  // Failed <img>/<script> loads don't bubble here; e.error is the real thing.
  CrashReports.record(e.error || { message: e.message, stack: `@${e.filename}:${e.lineno}` });
});
window.addEventListener('unhandledrejection', e => { CrashReports.record(e.reason); });

window.CrashReports = CrashReports;
