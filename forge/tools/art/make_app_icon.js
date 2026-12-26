// Draws the app icon and launch image, and writes every size the Android and
// iPhone projects need. Run from forge/: node tools/art/make_app_icon.js
// Needs Playwright. Store copies (512 and 1024) go to the folder given as an argument.
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const ROOT = path.join(__dirname, '..', '..');
const RES = path.join(ROOT, 'android/app/src/main/res');
const IOS = path.join(ROOT, 'ios/App/App/Assets.xcassets');
const FONT = fs.readFileSync(path.join(ROOT, 'frontend/app/vendor/fonts/bricolage-grotesque-latin-wght-normal.woff2')).toString('base64');

const INK = '#2b2f3a', GOLD = '#FFC53D', EDGE = '#D99A12', RIM = '#FFD97A';
const NAVY = '#13235B'; // same as --navy, so the launch image runs into the app's own opening screen
const CUP = 'M280 252h464v176c0 150-96 252-232 252S280 578 280 428z';
const BACK = '<rect x="-512" y="-512" width="2048" height="2048" fill="#2643A6"/><circle cx="512" cy="1080" r="640" fill="#1B3180"/><rect x="-512" y="1080" width="2048" height="700" fill="#1B3180"/>';
const TROPHY = `
  <path d="M310 330H196q-6 210 150 226M714 330h114q6 210-150 226" fill="none" stroke="${EDGE}" stroke-width="62"/>
  <path d="M452 640h120v150H452z" fill="${EDGE}"/>
  <rect x="338" y="794" width="348" height="76" rx="38" fill="${EDGE}"/><rect x="338" y="768" width="348" height="76" rx="38" fill="${GOLD}"/>
  <path d="${CUP}" transform="translate(0 34)" fill="${EDGE}"/><path d="${CUP}" fill="${GOLD}"/>
  <rect x="244" y="196" width="536" height="96" rx="48" fill="${RIM}"/>
  <g transform="translate(512 424) scale(7.8)">
    <path d="M-19 1q6-8 12 0M7 1q6-8 12 0" fill="none" stroke="${INK}" stroke-width="4.2" stroke-linecap="round"/>
    <path d="M-12 8h24q-1 14-12 14T-12 8z" fill="${INK}"/><path d="M-6 19.500q6-5 12 0-2.500 2.500-6 2.500t-6-2.500z" fill="#ef5d50"/>
  </g>`;
const FULL = '0 0 1024 1024';
const ADAPTIVE = '-256 -256 1536 1536'; // Android shows the middle 72 of 108dp
const svg = (inner, box = FULL, style = '') => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}" style="display:block;width:100vw;height:100vh;${style}">${inner}</svg>`;
const launch = `<div style="height:100vh;background:${NAVY};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:56px">
  <svg viewBox="160 190 704 690" style="width:640px">${TROPHY}</svg><div style="font:800 180px/1 B;letter-spacing:-6.500px;color:#fff">Forge</div></div>`;

(async () => {
  const browser = await chromium.launch();
  async function draw(html, file, w, h = w, clear = false) {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    await page.setContent(`<style>@font-face{font-family:B;font-weight:200 800;src:url(data:font/woff2;base64,${FONT})}*{margin:0}html,body{background:transparent;overflow:hidden}</style>${html}`);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: file, omitBackground: clear /* Apple refuses icons with transparency */ });
    await page.close();
  }
  for (const [name, k] of Object.entries({ ldpi: 0.75, mdpi: 1, hdpi: 1.5, xhdpi: 2, xxhdpi: 3, xxxhdpi: 4 })) {
    const f = (n) => path.join(RES, `mipmap-${name}`, `${n}.png`);
    await draw(svg(BACK + TROPHY, FULL, 'border-radius:20%'), f('ic_launcher'), 48 * k, 48 * k, true);
    await draw(svg(BACK + TROPHY, FULL, 'border-radius:50%'), f('ic_launcher_round'), 48 * k, 48 * k, true);
    await draw(svg(BACK, ADAPTIVE), f('ic_launcher_background'), 108 * k);
    await draw(svg(TROPHY, ADAPTIVE), f('ic_launcher_foreground'), 108 * k, 108 * k, true);
  }
  await draw(svg(BACK + TROPHY), path.join(IOS, 'AppIcon.appiconset/AppIcon-512@2x.png'), 1024);
  const store = process.argv[2];
  if (store) { await draw(svg(BACK + TROPHY), path.join(store, 'google-play-512.png'), 512); await draw(svg(BACK + TROPHY), path.join(store, 'app-store-1024.png'), 1024); }

  // Launch image: one square drawing, cropped for each Android size
  const master = path.join(ROOT, 'assets/splash.png');
  await draw(launch, master, 2732);
  const set = path.join(IOS, 'Splash.imageset');
  for (const f of fs.readdirSync(set).filter((f) => f.startsWith('Default@'))) fs.copyFileSync(master, path.join(set, f));
  const png = 'data:image/png;base64,' + fs.readFileSync(master).toString('base64');
  for (const dir of fs.readdirSync(RES)) {
    const file = path.join(RES, dir, 'splash.png');
    if (!fs.existsSync(file)) continue;
    const head = fs.readFileSync(file);
    await draw(`<img src="${png}" style="display:block;width:100vw;height:100vh;object-fit:cover">`, file, head.readUInt32BE(16), head.readUInt32BE(20));
  }
  await browser.close();
})();
