/**
 * daily-share.js — a picture of your daily challenge score, for WhatsApp,
 * Instagram and the like.
 *
 * The picture is drawn on the phone, so it costs nothing and nothing is
 * uploaded. It shows which questions were right, never the questions, so it
 * doesn't spoil the day for anyone. The drawings are an SVG; the words are
 * added on the canvas, because an SVG picture can't use the app's font.
 */

const DailyShare = {
  LINK: 'https://www.forgetrivia.online/get',
  _W: 1080,
  _H: 1350,
  _busy: false,

  /** Open the share sheet. `result` is { score, correct, streak, marks }; marks may be missing. */
  async share(result) {
    if (this._busy) return;
    this._busy = true;
    const text = `I got ${result.correct}/10 on today's Forge daily challenge. Can you beat me? ${this.LINK}`;
    try {
      const canvas = await this.draw(result);
      const { Share, Filesystem } = window.Capacitor?.Plugins || {};
      let method = 'share_sheet';
      if (window.Capacitor?.isNativePlatform?.() && Share && Filesystem) {
        const { uri } = await Filesystem.writeFile({
          path: 'forge-daily.png', directory: 'CACHE', data: canvas.toDataURL('image/png').split(',')[1],
        });
        await Share.share({ text, files: [uri], dialogTitle: 'Share your score' });
      } else {
        const blob = await new Promise((done) => canvas.toBlob(done, 'image/png'));
        const file = new File([blob], 'forge-daily.png', { type: 'image/png' });
        if (navigator.canShare?.({ files: [file] })) await navigator.share({ text, files: [file] });
        else method = await this._save(blob, text);
      }
      Analytics.logEvent('daily_shared', { method, correct: result.correct, streak: result.streak || 0 });
    } catch (e) {
      if (e?.name === 'AbortError' || /cancel/i.test(e?.message || '')) return;  // they closed the sheet
      console.error('[DailyShare] Could not share:', e);
      Toast.error("Couldn't share your score. Try again.");
    } finally {
      this._busy = false;
    }
  },

  /** Browsers without a share sheet: download the picture and copy the words. */
  async _save(blob, text) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'forge-daily.png';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    const copied = await navigator.clipboard?.writeText(text).then(() => true, () => false);
    Toast.success(copied ? 'Picture saved and link copied.' : 'Picture saved.');
    return 'download';
  },

  /** Draw the picture. Returns a canvas. */
  async draw({ score, correct, streak = 0, marks }) {
    const canvas = document.createElement('canvas');
    canvas.width = this._W;
    canvas.height = this._H;
    const ctx = canvas.getContext('2d');
    const [background] = await Promise.all([
      this._image(this._drawing(correct, streak, marks)),
      document.fonts.load("800 40px 'Bricolage Grotesque'"),
      document.fonts.load("600 40px 'Bricolage Grotesque'"),
    ]);
    ctx.drawImage(background, 0, 0);

    const write = (words, x, y, size, color, { weight = 800, align = 'left', spacing = -0.02 } = {}) => {
      ctx.font = `${weight} ${size}px 'Bricolage Grotesque', system-ui, sans-serif`;
      if ('letterSpacing' in ctx) ctx.letterSpacing = `${size * spacing}px`;
      ctx.textAlign = align;
      ctx.fillStyle = color;
      ctx.fillText(words, x, y);
    };
    const date = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', timeZone: 'Asia/Kolkata' });
    write('Forge', 80, 140, 72, '#fff');
    write(date, 1000, 134, 40, '#FFD9A0', { weight: 600, align: 'right', spacing: 0 });
    write('Daily challenge', 80, 268, 56, '#fff');
    write(`${correct}/10`, 66, 540, 300, '#FFD9A0', { spacing: -0.05 });
    write(`${score.toLocaleString('en-GB')} points`, 80, 640, 60, '#fff');
    if (streak > 1) write(`${streak} days in a row`, 158, 1086, 52, '#fff');
    write('Can you beat me?', 80, 1236, 68, '#1B1A1D');
    write('forgetrivia.online/get', 80, 1298, 38, '#1B1A1D', { weight: 600, spacing: 0 });
    return canvas;
  },

  _drawing(correct, streak, marks) {
    const mood = correct >= 7 ? 'grin' : correct >= 4 ? 'happy' : 'think';
    const blocks = marks
      ? marks.map((right, i) => Art.blockSvg(right ? 'green' : 'red', right ? 'happy' : 'sad',
        80 + (i % 5) * 195, 688 + Math.floor(i / 5) * 172, 140)).join('')
      : ['yellow', 'green', 'blue'].map((color, i) => Art.blockSvg(color, ['wink', 'wow', 'happy'][i], 80 + i * 318, 716, 280)).join('');
    const flame = document.getElementById('i-fire').innerHTML;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${this._W}" height="${this._H}" viewBox="0 0 ${this._W} ${this._H}">
      <rect width="1080" height="1350" fill="#13235B"/>
      <circle cx="960" cy="560" r="560" fill="#1B3180"/><circle cx="960" cy="560" r="360" fill="#2643A6"/>
      <rect y="1140" width="1080" height="210" fill="#FFC22E"/>
      ${Art.blockSvg('yellow', mood, 730, 316, 260, 7)}
      ${blocks}
      ${streak > 1 ? `<svg x="76" y="1034" width="68" height="68" viewBox="0 0 256 256" fill="#FF7A24">${flame}</svg>` : ''}
    </svg>`;
  },

  _image(svg) {
    return new Promise((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = () => reject(new Error('The picture could not be drawn'));
      image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
    });
  },
};

window.DailyShare = DailyShare;
